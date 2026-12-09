"""Per-user portal notes, opened marks, follows, visits, and filter-share codes.

Stored in ``data/user_portal.db`` (same file as accounts). Writes are indexed
and never touch ``jobs.db``. No email is sent from this module.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import time
from typing import Any

from portal_extras_logic import sanitize_share_filters, valid_reminder
from user_portal_db import connect_portal_db

MAX_NOTE_CHARS = 4000
MAX_CHECK_ITEMS = 20
MAX_CHECK_TEXT = 200
MAX_JOB_ID = 128
MAX_FOLLOWS = 500
MAX_SHARES = 30
MAX_SEEN_RETURN = 5000
MAX_SEEN_PAYLOAD = 2000
MAX_SEEN_BATCH = 100
_JOB_ID_RE = re.compile(r"^[^\s\x00-\x1f\\/]{1,128}$")
_CHECK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9_]{4,32}$")

_SCHEMA = """
-- The portal no longer hides jobs. show_hidden / hide_seen and 'dismissed' rows are
-- unread leftovers, kept so old and new files share one shape. 'seen' rows are opened marks.
CREATE TABLE IF NOT EXISTS user_extras_meta (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  rev INTEGER NOT NULL DEFAULT 1,
  last_visit_at INTEGER,
  previous_visit_at INTEGER,
  show_hidden INTEGER NOT NULL DEFAULT 0,
  hide_seen INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_hidden_jobs (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('seen', 'dismissed')),
  created_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, job_id)
);
CREATE INDEX IF NOT EXISTS idx_user_hidden_user
  ON user_hidden_jobs(user_id);

CREATE TABLE IF NOT EXISTS user_company_follows (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  company_key TEXT NOT NULL,
  company_label TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, company_key)
);
CREATE INDEX IF NOT EXISTS idx_user_follows_user
  ON user_company_follows(user_id);

CREATE TABLE IF NOT EXISTS user_job_notes (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  checklist_json TEXT NOT NULL DEFAULT '[]',
  reminder_date TEXT NOT NULL DEFAULT '',
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, job_id)
);
CREATE INDEX IF NOT EXISTS idx_user_job_notes_user
  ON user_job_notes(user_id);

CREATE TABLE IF NOT EXISTS user_filter_shares (
  code TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  filters_json TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_filter_shares_user
  ON user_filter_shares(user_id, created_at);
"""

_ensured: set[str] = set()


class ExtrasError(ValueError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _ensure(conn: sqlite3.Connection) -> None:
    key = ""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        key = str(row[2] if row is not None else "")
    except sqlite3.Error:
        key = ""
    if key and key in _ensured:
        return
    conn.executescript(_SCHEMA)
    if key:
        _ensured.add(key)


def _connect(path: Any) -> sqlite3.Connection:
    conn = connect_portal_db(path)
    _ensure(conn)
    return conn


def _now() -> int:
    return int(time.time())


def _bump(conn: sqlite3.Connection, user_id: int) -> int:
    conn.execute(
        """
        INSERT INTO user_extras_meta (user_id, rev)
        VALUES (?, 1)
        ON CONFLICT(user_id) DO UPDATE SET rev = rev + 1
        """,
        (int(user_id),),
    )
    row = conn.execute(
        "SELECT rev FROM user_extras_meta WHERE user_id = ?",
        (int(user_id),),
    ).fetchone()
    return int(row["rev"] if row is not None else 1)


def _write(path: Any, user_id: int, fn: Any) -> Any:
    conn = _connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            result = fn(conn)
            rev = _bump(conn, user_id)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    if isinstance(result, dict):
        result["rev"] = rev
        return result
    return {"rev": rev, "result": result}


def clean_job_id(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text or len(text) > MAX_JOB_ID or not _JOB_ID_RE.match(text):
        raise ExtrasError("Job id is missing or not usable.")
    return text


def clean_company(raw: Any) -> tuple[str, str]:
    label = " ".join(str(raw or "").strip().split())
    if not label or len(label) > 200:
        raise ExtrasError("Company name is missing or too long.")
    return label.lower(), label


def _clean_checklist(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ExtrasError("Checklist must be a list.")
    if len(raw) > MAX_CHECK_ITEMS:
        raise ExtrasError(f"Checklist is limited to {MAX_CHECK_ITEMS} items.")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ExtrasError("Checklist item must be an object.")
        ident = str(item.get("id") or "").strip()
        if not _CHECK_ID_RE.match(ident):
            raise ExtrasError("Checklist item id is not usable.")
        if ident in seen:
            raise ExtrasError("Checklist item ids must be unique.")
        seen.add(ident)
        text = str(item.get("text") if item.get("text") is not None else "").strip()
        if not text:
            raise ExtrasError("Checklist item text is empty.")
        if len(text) > MAX_CHECK_TEXT:
            raise ExtrasError(f"Checklist item is longer than {MAX_CHECK_TEXT} characters.")
        out.append({"id": ident, "text": text, "done": bool(item.get("done"))})
    return out


def get_bundle(user_id: int, *, path: Any = None) -> dict[str, Any]:
    conn = _connect(path)
    try:
        meta = conn.execute(
            """
            SELECT rev, last_visit_at, previous_visit_at
            FROM user_extras_meta WHERE user_id = ?
            """,
            (int(user_id),),
        ).fetchone()
        seen_rows = conn.execute(
            """
            SELECT job_id FROM user_hidden_jobs
            WHERE user_id = ? AND kind = 'seen'
            ORDER BY created_at DESC, job_id
            LIMIT ?
            """,
            (int(user_id), MAX_SEEN_RETURN),
        ).fetchall()
        follows = conn.execute(
            """
            SELECT company_key, company_label FROM user_company_follows
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (int(user_id),),
        ).fetchall()
        notes = conn.execute(
            """
            SELECT job_id, note, checklist_json, reminder_date, updated_at
            FROM user_job_notes WHERE user_id = ?
            """,
            (int(user_id),),
        ).fetchall()
    finally:
        conn.close()
    note_map: dict[str, Any] = {}
    for row in notes:
        try:
            checklist = json.loads(row["checklist_json"] or "[]")
        except json.JSONDecodeError:
            checklist = []
        if not isinstance(checklist, list):
            checklist = []
        note_map[str(row["job_id"])] = {
            "note": row["note"] or "",
            "checklist": checklist,
            "reminder_date": row["reminder_date"] or "",
            "updated_at": int(row["updated_at"] or 0),
        }
    return {
        "ok": True,
        "rev": int(meta["rev"]) if meta is not None else 0,
        "last_visit_at": int(meta["last_visit_at"]) if meta is not None and meta["last_visit_at"] else None,
        "previous_visit_at": (
            int(meta["previous_visit_at"])
            if meta is not None and meta["previous_visit_at"]
            else None
        ),
        "seen": [str(row["job_id"]) for row in seen_rows],
        "follows": [
            {"key": str(row["company_key"]), "label": str(row["company_label"] or "")}
            for row in follows
        ],
        "notes": note_map,
    }


def seen_ids(user_id: int, *, path: Any = None, limit: int = MAX_SEEN_PAYLOAD) -> list[str]:
    """Opened job ids for the auth payload, newest first."""
    conn = _connect(path)
    try:
        rows = conn.execute(
            """
            SELECT job_id FROM user_hidden_jobs
            WHERE user_id = ? AND kind = 'seen'
            ORDER BY created_at DESC, job_id
            LIMIT ?
            """,
            (int(user_id), int(limit)),
        ).fetchall()
    finally:
        conn.close()
    return [str(row["job_id"]) for row in rows]


def seen_digest(ids: list[str]) -> str:
    return hashlib.blake2b("\n".join(ids).encode("utf-8"), digest_size=4).hexdigest()


def mark_seen(user_id: int, job_ids: Any, *, path: Any = None) -> dict[str, Any]:
    """Batch "opened" marks. A leftover dismissal row for the job becomes an opened mark."""
    if not isinstance(job_ids, list):
        raise ExtrasError("Seen ids must be a list.")
    if len(job_ids) > MAX_SEEN_BATCH:
        raise ExtrasError(f"At most {MAX_SEEN_BATCH} seen ids per request.")
    clean: list[str] = []
    for raw in job_ids:
        ident = clean_job_id(raw)
        if ident not in clean:
            clean.append(ident)
    if not clean:
        return {"ok": True, "added": 0}

    def run(conn: sqlite3.Connection) -> dict[str, Any]:
        now = _now()
        added = 0
        for ident in clean:
            cur = conn.execute(
                """
                INSERT INTO user_hidden_jobs (user_id, job_id, kind, created_at)
                VALUES (?, ?, 'seen', ?)
                ON CONFLICT(user_id, job_id) DO UPDATE SET
                  kind = 'seen',
                  created_at = excluded.created_at
                WHERE user_hidden_jobs.kind = 'dismissed'
                """,
                (int(user_id), ident, now),
            )
            added += int(cur.rowcount or 0)
        return {"ok": True, "added": added}

    return _write(path, user_id, run)


def set_follow(
    user_id: int,
    company: Any,
    *,
    follow: bool,
    path: Any = None,
) -> dict[str, Any]:
    key, label = clean_company(company)

    def run(conn: sqlite3.Connection) -> dict[str, Any]:
        if not follow:
            conn.execute(
                "DELETE FROM user_company_follows WHERE user_id = ? AND company_key = ?",
                (int(user_id), key),
            )
            return {"ok": True, "key": key, "follow": False}
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM user_company_follows WHERE user_id = ?",
            (int(user_id),),
        ).fetchone()
        existing = conn.execute(
            "SELECT 1 FROM user_company_follows WHERE user_id = ? AND company_key = ?",
            (int(user_id), key),
        ).fetchone()
        if existing is None and count is not None and int(count["n"]) >= MAX_FOLLOWS:
            raise ExtrasError(f"Follow list is limited to {MAX_FOLLOWS} companies.")
        conn.execute(
            """
            INSERT INTO user_company_follows (user_id, company_key, company_label, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, company_key) DO UPDATE SET
              company_label = excluded.company_label
            """,
            (int(user_id), key, label, _now()),
        )
        return {"ok": True, "key": key, "label": label, "follow": True}

    return _write(path, user_id, run)


def save_note(
    user_id: int,
    job_id: Any,
    *,
    note: Any = "",
    checklist: Any = None,
    reminder_date: Any = "",
    path: Any = None,
) -> dict[str, Any]:
    clean = clean_job_id(job_id)
    text = str(note or "")
    if len(text) > MAX_NOTE_CHARS:
        raise ExtrasError(f"Note is longer than {MAX_NOTE_CHARS} characters.")
    try:
        reminder = valid_reminder(reminder_date)
    except ValueError as exc:
        raise ExtrasError(str(exc)) from exc
    items = _clean_checklist(checklist)
    text = text.strip()

    def run(conn: sqlite3.Connection) -> dict[str, Any]:
        if not text and not items and not reminder:
            conn.execute(
                "DELETE FROM user_job_notes WHERE user_id = ? AND job_id = ?",
                (int(user_id), clean),
            )
            return {"ok": True, "job_id": clean, "cleared": True}
        conn.execute(
            """
            INSERT INTO user_job_notes
              (user_id, job_id, note, checklist_json, reminder_date, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, job_id) DO UPDATE SET
              note = excluded.note,
              checklist_json = excluded.checklist_json,
              reminder_date = excluded.reminder_date,
              updated_at = excluded.updated_at
            """,
            (int(user_id), clean, text, json.dumps(items, separators=(",", ":")), reminder, _now()),
        )
        return {
            "ok": True,
            "job_id": clean,
            "note": text,
            "checklist": items,
            "reminder_date": reminder,
            "cleared": False,
        }

    return _write(path, user_id, run)


def mark_visit(user_id: int, *, path: Any = None, now: int | None = None) -> dict[str, Any]:
    stamp = int(now if now is not None else _now())

    def run(conn: sqlite3.Connection) -> dict[str, Any]:
        row = conn.execute(
            "SELECT last_visit_at FROM user_extras_meta WHERE user_id = ?",
            (int(user_id),),
        ).fetchone()
        previous = int(row["last_visit_at"]) if row is not None and row["last_visit_at"] else None
        conn.execute(
            """
            INSERT INTO user_extras_meta (user_id, rev, last_visit_at, previous_visit_at)
            VALUES (?, 1, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
              previous_visit_at = user_extras_meta.last_visit_at,
              last_visit_at = excluded.last_visit_at
            """,
            (int(user_id), stamp, previous),
        )
        return {
            "ok": True,
            "last_visit_at": stamp,
            "previous_visit_at": previous,
        }

    return _write(path, user_id, run)


def create_share(user_id: int, filters: Any, *, path: Any = None) -> dict[str, Any]:
    try:
        clean = sanitize_share_filters(filters)
    except ValueError as exc:
        raise ExtrasError(str(exc)) from exc
    payload = json.dumps(clean, separators=(",", ":"), sort_keys=True)
    if len(payload) > 4000:
        raise ExtrasError("Filter share is too large.")

    def run(conn: sqlite3.Connection) -> dict[str, Any]:
        rows = conn.execute(
            """
            SELECT code FROM user_filter_shares
            WHERE user_id = ? ORDER BY created_at ASC
            """,
            (int(user_id),),
        ).fetchall()
        overflow = len(rows) - (MAX_SHARES - 1)
        if overflow > 0:
            old = [str(row["code"]) for row in rows[:overflow]]
            conn.executemany(
                "DELETE FROM user_filter_shares WHERE code = ? AND user_id = ?",
                [(code, int(user_id)) for code in old],
            )
        code = ""
        for _ in range(6):
            candidate = secrets.token_urlsafe(6).replace("-", "_")[:12]
            if not _CODE_RE.match(candidate):
                continue
            exists = conn.execute(
                "SELECT 1 FROM user_filter_shares WHERE code = ?",
                (candidate,),
            ).fetchone()
            if exists is None:
                code = candidate
                break
        if not code:
            raise ExtrasError("Could not store a filter code.", status=500)
        conn.execute(
            """
            INSERT INTO user_filter_shares (code, user_id, filters_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (code, int(user_id), payload, _now()),
        )
        return {"ok": True, "code": code, "path": "/portal?share=" + code, "filters": clean}

    return _write(path, user_id, run)


def read_share(code: Any, *, path: Any = None) -> dict[str, Any]:
    """Any signed-in portal user may resolve a code. Payload is filters only."""
    text = str(code or "").strip()
    if not _CODE_RE.match(text):
        raise ExtrasError("Filter code is not usable.")
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT filters_json FROM user_filter_shares WHERE code = ?",
            (text,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ExtrasError("Filter link was not found.", status=404)
    try:
        parsed = json.loads(row["filters_json"] or "{}")
    except json.JSONDecodeError as exc:
        raise ExtrasError("Filter link is unreadable.", status=404) from exc
    filters = sanitize_share_filters(parsed if isinstance(parsed, dict) else {})
    return {"ok": True, "code": text, "filters": filters}
