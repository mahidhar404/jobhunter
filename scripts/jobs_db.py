#!/usr/bin/env python3
"""SQLite jobs store (WAL) — source of truth when enabled.

Replaces monolithic jobs.json read-modify-write for concurrent-safe
row updates and batch ingest. jobs.json remains an export/backup.

Enablement (see also jobs_lock.use_jobs_db):
  JOBS_STORE=auto     use DB if data/jobs.db exists and has rows (default)
  JOBS_STORE=sqlite   always use DB (init empty schema if needed)
  JOBS_STORE=json     force legacy JSON path

CLI:
  .venv/bin/python3 scripts/jobs_db.py init
  .venv/bin/python3 scripts/jobs_db.py import [--jobs-json PATH]
  .venv/bin/python3 scripts/jobs_db.py export [--out PATH]
  .venv/bin/python3 scripts/jobs_db.py status
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "jobs.db"
DEFAULT_JOBS_JSON = ROOT / "jobs.json"

# Hot columns mirrored from the job blob for indexes / cheap filters.
# Full record always lives in payload_json.
_HOT_COLUMNS = (
    "id",
    "company",
    "title",
    "status",
    "location",
    "source",
    "date_posted",
    "date_posted_fallback",
    "date_posted_source",
    "created_at",
    "updated_at",
    "apply_url",
    "job_url",
    "company_key",
    "salary_min",
    "salary_max",
    "salary_min_fallback",
    "salary_max_fallback",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY NOT NULL,
    company TEXT,
    title TEXT,
    status TEXT,
    location TEXT,
    source TEXT,
    date_posted TEXT,
    date_posted_fallback TEXT,
    date_posted_source TEXT,
    created_at TEXT,
    updated_at TEXT,
    apply_url TEXT,
    job_url TEXT,
    company_key TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_min_fallback REAL,
    salary_max_fallback REAL,
    source_names_json TEXT,
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_date_posted ON jobs(date_posted);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_jobs_updated_at ON jobs(updated_at);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS work_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    job_id TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    result_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_work_queue_status ON work_queue(status);
CREATE INDEX IF NOT EXISTS idx_work_queue_kind_status ON work_queue(kind, status);
"""

_UPSERT_SQL = """
INSERT INTO jobs (
    id, company, title, status, location, source,
    date_posted, date_posted_fallback, date_posted_source,
    created_at, updated_at, apply_url, job_url, company_key,
    salary_min, salary_max, salary_min_fallback, salary_max_fallback,
    source_names_json, payload_json
) VALUES (
    ?, ?, ?, ?, ?, ?,
    ?, ?, ?,
    ?, ?, ?, ?, ?,
    ?, ?, ?, ?,
    ?, ?
)
ON CONFLICT(id) DO UPDATE SET
    company=excluded.company,
    title=excluded.title,
    status=excluded.status,
    location=excluded.location,
    source=excluded.source,
    date_posted=excluded.date_posted,
    date_posted_fallback=excluded.date_posted_fallback,
    date_posted_source=excluded.date_posted_source,
    created_at=excluded.created_at,
    updated_at=excluded.updated_at,
    apply_url=excluded.apply_url,
    job_url=excluded.job_url,
    company_key=excluded.company_key,
    salary_min=excluded.salary_min,
    salary_max=excluded.salary_max,
    salary_min_fallback=excluded.salary_min_fallback,
    salary_max_fallback=excluded.salary_max_fallback,
    source_names_json=excluded.source_names_json,
    payload_json=excluded.payload_json
"""

# Module-level path override (tests / dashboard can re-point).
_db_path: Path = DEFAULT_DB_PATH
_write_lock = threading.RLock()


def set_db_path(path: Path | str | None) -> Path:
    """Set the active DB path (tests / alternate data dirs)."""
    global _db_path
    _db_path = Path(path) if path else DEFAULT_DB_PATH
    return _db_path


def get_db_path() -> Path:
    return _db_path


def jobs_store_mode() -> str:
    """Return normalized JOBS_STORE mode: auto | sqlite | json."""
    raw = (os.environ.get("JOBS_STORE") or "auto").strip().lower()
    if raw in ("sqlite", "db", "sql"):
        return "sqlite"
    if raw in ("json", "jobs.json", "file"):
        return "json"
    return "auto"


def db_file_exists(path: Path | None = None) -> bool:
    p = Path(path) if path is not None else _db_path
    return p.is_file() and p.stat().st_size > 0


def db_is_populated(path: Path | None = None) -> bool:
    """True when DB exists and jobs table has at least one row."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return False
    try:
        with connect(p) as conn:
            row = conn.execute("SELECT 1 FROM jobs LIMIT 1").fetchone()
            return row is not None
    except sqlite3.Error:
        return False


def use_jobs_db(path: Path | None = None) -> bool:
    """Whether callers should prefer SQLite over jobs.json."""
    mode = jobs_store_mode()
    if mode == "json":
        return False
    if mode == "sqlite":
        return True
    return db_is_populated(path)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(
    path: Path | None = None,
    *,
    readonly: bool = False,
    fast: bool = False,
) -> sqlite3.Connection:
    """Open a connection with WAL + sensible defaults.

    ``readonly=True`` uses a URI ``mode=ro`` connection and never mkdir.
    ``fast=True`` shortens busy timeout (dashboard list/resume hot path).
    """
    p = Path(path) if path is not None else _db_path
    timeout = 2.0 if fast else 60.0
    busy_ms = 2000 if fast else 60000
    if readonly:
        uri = p.resolve().as_uri()
        uri += "&mode=ro" if "?" in uri else "?mode=ro"
        conn = sqlite3.connect(
            uri,
            uri=True,
            timeout=timeout,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute(f"PRAGMA busy_timeout={busy_ms}")
        return conn
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(p),
        timeout=timeout,
        isolation_level=None,  # autocommit; we BEGIN explicitly
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={busy_ms}")
    return conn


def init_db(path: Path | None = None) -> Path:
    """Create schema (idempotent). Returns DB path."""
    p = Path(path) if path is not None else _db_path
    with connect(p) as conn:
        conn.executescript(_SCHEMA_SQL)
        _ensure_meta(conn, "revision", "0")
        _ensure_meta(conn, "imported_at", "")
        _ensure_meta(conn, "schema_version", "1")
        conn.execute("BEGIN")
        conn.execute("COMMIT")
    return p


def _ensure_meta(conn: sqlite3.Connection, key: str, default: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
        (key, default),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute(
        "SELECT value FROM meta WHERE key = ?", (key,)
    ).fetchone()
    return str(row["value"]) if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_revision(
    path: Path | None = None,
    *,
    readonly: bool = False,
    fast: bool = False,
) -> int:
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    with connect(p, readonly=readonly, fast=fast) as conn:
        try:
            return int(get_meta(conn, "revision", "0") or 0)
        except (TypeError, ValueError):
            return 0


def bump_revision(conn: sqlite3.Connection) -> int:
    cur = int(get_meta(conn, "revision", "0") or 0) + 1
    set_meta(conn, "revision", str(cur))
    return cur


def job_count(path: Path | None = None) -> int:
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    with connect(p) as conn:
        row = conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()
        return int(row["n"]) if row else 0


def _json_dumps(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def _source_names_json(job: dict) -> str | None:
    names = job.get("source_names")
    if isinstance(names, list):
        return _json_dumps(names)
    return None


def _row_tuple(job: dict) -> tuple:
    jid = str(job.get("id") or "").strip()
    if not jid:
        raise ValueError("job missing id")
    payload = dict(job)
    payload["id"] = jid
    return (
        jid,
        job.get("company"),
        job.get("title"),
        job.get("status"),
        job.get("location"),
        job.get("source"),
        job.get("date_posted"),
        job.get("date_posted_fallback"),
        job.get("date_posted_source"),
        job.get("created_at"),
        job.get("updated_at"),
        job.get("apply_url"),
        job.get("job_url"),
        job.get("company_key"),
        job.get("salary_min"),
        job.get("salary_max"),
        job.get("salary_min_fallback"),
        job.get("salary_max_fallback"),
        _source_names_json(job),
        _json_dumps(payload),
    )


def _payload_from_row(row: sqlite3.Row | tuple) -> dict:
    if isinstance(row, sqlite3.Row):
        raw = row["payload_json"]
    else:
        raw = row[0]
    job = json.loads(raw)
    if not isinstance(job, dict):
        raise ValueError("payload_json is not an object")
    return job


@contextmanager
def write_serial() -> Iterator[None]:
    """Serialize in-process read-modify-write callers (same as JSON flock scope)."""
    with _write_lock:
        yield


@contextmanager
def transaction(path: Path | None = None, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
    """Exclusive (BEGIN IMMEDIATE) or deferred write transaction."""
    p = Path(path) if path is not None else _db_path
    with _write_lock:
        conn = connect(p)
        try:
            conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


def upsert_job(job: dict, *, path: Path | None = None, bump: bool = True) -> None:
    """Insert or replace one job. Opens its own transaction."""
    upsert_jobs_batch([job], path=path, bump=bump)


def upsert_jobs_batch(
    jobs: Iterable[dict],
    *,
    path: Path | None = None,
    bump: bool = True,
) -> int:
    """Upsert many jobs in one transaction. Returns count written."""
    rows = [_row_tuple(j) for j in jobs]
    if not rows:
        return 0
    with transaction(path) as conn:
        conn.executemany(_UPSERT_SQL, rows)
        if bump:
            bump_revision(conn)
    return len(rows)


def update_job_fields(
    job_id: str,
    fields: dict,
    *,
    path: Path | None = None,
    set_updated_at: bool = True,
) -> dict | None:
    """Patch fields on one job; returns updated job or None if missing."""
    jid = str(job_id).strip()
    if not jid:
        return None
    with transaction(path) as conn:
        row = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (jid,)
        ).fetchone()
        if row is None:
            return None
        job = _payload_from_row(row)
        for key, value in fields.items():
            if value is _UNSET:
                continue
            job[key] = value
        if set_updated_at and "updated_at" not in fields:
            job["updated_at"] = now_iso()
        conn.execute(_UPSERT_SQL, _row_tuple(job))
        bump_revision(conn)
        return job


# Sentinel so callers can clear a field to None explicitly vs skip.
_UNSET = object()


def delete_job(job_id: str, *, path: Path | None = None) -> bool:
    jid = str(job_id).strip()
    if not jid:
        return False
    with transaction(path) as conn:
        cur = conn.execute("DELETE FROM jobs WHERE id = ?", (jid,))
        if cur.rowcount:
            bump_revision(conn)
            return True
        return False


def delete_jobs_not_in(
    keep_ids: Iterable[str],
    *,
    path: Path | None = None,
) -> int:
    """Delete rows whose id is not in keep_ids. Returns deleted count."""
    keep = {str(i) for i in keep_ids if i}
    with transaction(path) as conn:
        if not keep:
            cur = conn.execute("DELETE FROM jobs")
            n = cur.rowcount
        else:
            # Chunk to stay under SQLite variable limits.
            existing = {
                r["id"]
                for r in conn.execute("SELECT id FROM jobs").fetchall()
            }
            to_delete = sorted(existing - keep)
            n = 0
            for i in range(0, len(to_delete), 400):
                chunk = to_delete[i : i + 400]
                placeholders = ",".join("?" * len(chunk))
                cur = conn.execute(
                    f"DELETE FROM jobs WHERE id IN ({placeholders})",
                    chunk,
                )
                n += cur.rowcount
        if n:
            bump_revision(conn)
        return n


# Sidebar queue buckets — keep in sync with dashboard/stats_aggregate.py.
_STUCK_STATUSES = frozenset({"stuck", "blocked_captcha"})
_READY_STATUSES = frozenset({"ready_for_review"})
_PROGRESS_STATUSES = frozenset(
    {"tailoring", "navigating", "filling", "resuming", "resume_ready"}
)
_OPEN_STATUSES = frozenset({"discovered", "cancelled"})
_LEGACY_SKIP_STATUSES = frozenset(
    {"skipped_manual", "skipped_duplicate", "skipped_contract", "skipped_easy_apply"}
)
_DELETED_STATUSES = frozenset({"deleted"}) | _LEGACY_SKIP_STATUSES
_APPLIED_STATUSES = frozenset({"applied"})
_NON_OPEN_STATUSES = (
    _DELETED_STATUSES
    | _STUCK_STATUSES
    | _READY_STATUSES
    | _PROGRESS_STATUSES
    | _APPLIED_STATUSES
)
# Recovered / needs_url stubs are excluded from Open counts (match UI).
_OPEN_STUB_SQL = """(
    COALESCE(json_extract(payload_json, '$.needs_url'), 0) = 1
    OR (
        lower(COALESCE(source, '')) = 'recovered'
        AND COALESCE(apply_url, '') = ''
        AND COALESCE(job_url, '') = ''
    )
)"""


def queue_bucket_status(status: Any) -> str:
    """Match dashboard ``queue_bucket`` without importing the dashboard."""
    text = status if isinstance(status, str) else ""
    if text in _DELETED_STATUSES:
        return "deleted"
    if text in _STUCK_STATUSES:
        return "stuck"
    if text in _READY_STATUSES:
        return "ready"
    if text in _PROGRESS_STATUSES:
        return "progress"
    if text in _APPLIED_STATUSES:
        return "applied"
    return "open"


def get_job(
    job_id: str,
    *,
    path: Path | None = None,
    readonly: bool = False,
    fast: bool = False,
) -> dict | None:
    jid = str(job_id).strip()
    if not jid:
        return None
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    with connect(p, readonly=readonly, fast=fast) as conn:
        row = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (jid,)
        ).fetchone()
        if row is None:
            return None
        return _payload_from_row(row)


def _stamp_where(
    *,
    status: str | None,
    statuses: Iterable[str] | None,
    queue: str | None,
    exclude_open_stubs: bool,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    elif statuses:
        wanted = [str(s) for s in statuses if s is not None]
        if wanted:
            placeholders = ",".join("?" * len(wanted))
            clauses.append(f"status IN ({placeholders})")
            params.extend(wanted)
    elif queue and queue != "all":
        if queue == "open":
            placeholders = ",".join("?" * len(_NON_OPEN_STATUSES))
            clauses.append(
                f"(status IS NULL OR status NOT IN ({placeholders}))"
            )
            params.extend(sorted(_NON_OPEN_STATUSES))
            exclude_open_stubs = True
        elif queue == "deleted":
            wanted = sorted(_DELETED_STATUSES)
            placeholders = ",".join("?" * len(wanted))
            clauses.append(f"status IN ({placeholders})")
            params.extend(wanted)
        elif queue == "stuck":
            wanted = sorted(_STUCK_STATUSES)
            placeholders = ",".join("?" * len(wanted))
            clauses.append(f"status IN ({placeholders})")
            params.extend(wanted)
        elif queue == "ready":
            wanted = sorted(_READY_STATUSES)
            placeholders = ",".join("?" * len(wanted))
            clauses.append(f"status IN ({placeholders})")
            params.extend(wanted)
        elif queue == "progress":
            wanted = sorted(_PROGRESS_STATUSES)
            placeholders = ",".join("?" * len(wanted))
            clauses.append(f"status IN ({placeholders})")
            params.extend(wanted)
        elif queue == "applied":
            clauses.append("status = ?")
            params.append("applied")
    if exclude_open_stubs:
        clauses.append(f"NOT {_OPEN_STUB_SQL}")
    if not clauses:
        return "", params
    return " WHERE " + " AND ".join(clauses), params


def list_stamps(
    *,
    path: Path | None = None,
    status: str | None = None,
    statuses: Iterable[str] | None = None,
    queue: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    readonly: bool = False,
    fast: bool = False,
    exclude_open_stubs: bool = False,
    live_first: bool = False,
) -> list[dict]:
    """Return job payloads (stamp list consumers strip JD themselves).

    Optional status / queue / limit / offset. ``readonly`` + ``fast`` is the
    dashboard list-miss path — never hydrate the full store.
    Order: created_at DESC then id. ``live_first`` puts nest/deleted last
    (mixed first-page caseload).
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    where, params = _stamp_where(
        status=status,
        statuses=statuses,
        queue=queue,
        exclude_open_stubs=exclude_open_stubs,
    )
    sql = "SELECT payload_json FROM jobs" + where
    if live_first:
        nest = sorted(_DELETED_STATUSES)
        nest_ph = ",".join("?" * len(nest)) if nest else "NULL"
        sql += (
            f" ORDER BY CASE WHEN status IN ({nest_ph}) THEN 1 ELSE 0 END, "
            "created_at DESC, id ASC"
        )
        params.extend(nest)
    else:
        sql += " ORDER BY created_at DESC, id ASC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
        off = max(0, int(offset or 0))
        if off:
            sql += " OFFSET ?"
            params.append(off)
    with connect(p, readonly=readonly, fast=fast) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_payload_from_row(r) for r in rows]


def count_stamps(
    *,
    path: Path | None = None,
    status: str | None = None,
    statuses: Iterable[str] | None = None,
    queue: str | None = None,
    readonly: bool = True,
    fast: bool = True,
    exclude_open_stubs: bool = False,
) -> int:
    """COUNT(*) for a stamp query — no payload hydration."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    where, params = _stamp_where(
        status=status,
        statuses=statuses,
        queue=queue,
        exclude_open_stubs=exclude_open_stubs,
    )
    sql = "SELECT COUNT(*) AS n FROM jobs" + where
    with connect(p, readonly=readonly, fast=fast) as conn:
        row = conn.execute(sql, params).fetchone()
    return int(row["n"]) if row else 0


def count_jobs_by_queue(
    *,
    path: Path | None = None,
    readonly: bool = True,
    fast: bool = True,
) -> dict[str, int]:
    """Sidebar counts via SQL GROUP BY — never hydrate 19k payloads."""
    counts = {
        "open": 0,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return counts
    with connect(p, readonly=readonly, fast=fast) as conn:
        for row in conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"):
            bucket = queue_bucket_status(row["status"])
            if bucket in counts:
                counts[bucket] += int(row["n"])
        stub_rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM jobs "
            f"WHERE {_OPEN_STUB_SQL} GROUP BY status"
        ).fetchall()
    for row in stub_rows:
        if queue_bucket_status(row["status"]) == "open":
            counts["open"] = max(0, counts["open"] - int(row["n"]))
    return counts


def load_all_as_dict(*, path: Path | None = None) -> dict:
    """Shape compatible with jobs.json: {\"jobs\": [...], \"revision\": N}."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return {"jobs": [], "revision": 0}
    with connect(p) as conn:
        revision = int(get_meta(conn, "revision", "0") or 0)
        rows = conn.execute(
            "SELECT payload_json FROM jobs ORDER BY created_at DESC, id ASC"
        ).fetchall()
    return {
        "jobs": [_payload_from_row(r) for r in rows],
        "revision": revision,
    }


def replace_all_jobs(
    jobs: list[dict],
    *,
    path: Path | None = None,
    revision: int | None = None,
) -> int:
    """Replace entire jobs table contents (import / RMW sync)."""
    rows = [_row_tuple(j) for j in jobs if j.get("id")]
    with transaction(path) as conn:
        conn.execute("DELETE FROM jobs")
        if rows:
            conn.executemany(_UPSERT_SQL, rows)
        if revision is None:
            bump_revision(conn)
        else:
            set_meta(conn, "revision", str(int(revision)))
        set_meta(conn, "imported_at", now_iso())
    return len(rows)


def apply_rmw_diff(
    before_by_id: dict[str, str],
    after_jobs: list[dict],
    *,
    path: Path | None = None,
    allow_purge: bool = False,
) -> dict:
    """Apply a locked_jobs_for_write-style mutation.

    before_by_id maps id -> fingerprint (compact JSON). Jobs whose
    fingerprint changed (or are new) are upserted; ids missing from
    after_jobs are deleted unless that would collapse the store.

    Under BEGIN IMMEDIATE, re-check that touched rows still match
    ``before_by_id`` so a concurrent process cannot silently clobber
    mid-yield updates (lost-update race across dashboard + scripts).
    """
    after_by_id: dict[str, dict] = {}
    for job in after_jobs:
        jid = str(job.get("id") or "").strip()
        if jid:
            after_by_id[jid] = job

    on_disk_n = len(before_by_id)
    new_n = len(after_by_id)
    if not allow_purge:
        if on_disk_n > 0 and new_n <= 0:
            raise RuntimeError(
                f"refusing to write empty jobs list over {on_disk_n} on-disk job(s)"
            )
        if on_disk_n >= 10 and new_n < on_disk_n * 0.5:
            raise RuntimeError(
                f"refusing to collapse jobs {on_disk_n} → {new_n}"
            )

    to_upsert: list[dict] = []
    for jid, job in after_by_id.items():
        fp = _fingerprint(job)
        if before_by_id.get(jid) != fp:
            to_upsert.append(job)
    to_delete = sorted(set(before_by_id) - set(after_by_id))
    touched = {str(j.get("id") or "").strip() for j in to_upsert}
    touched.update(to_delete)

    with transaction(path) as conn:
        if touched:
            # Optimistic concurrency: refuse if another writer changed a row
            # we are about to upsert/delete since the RMW snapshot.
            placeholders = ",".join("?" * len(touched))
            rows = conn.execute(
                f"SELECT id, payload_json FROM jobs WHERE id IN ({placeholders})",
                sorted(touched),
            ).fetchall()
            current: dict[str, str] = {}
            for row in rows:
                jid = str(row[0])
                try:
                    payload = json.loads(row[1])
                except (TypeError, json.JSONDecodeError):
                    payload = None
                if isinstance(payload, dict):
                    current[jid] = _fingerprint(payload)
            for jid in touched:
                expected = before_by_id.get(jid)
                got = current.get(jid)
                if expected != got:
                    raise RuntimeError(
                        f"jobs RMW conflict on id={jid!r}: "
                        "row changed since snapshot (concurrent writer)"
                    )
        if to_upsert:
            conn.executemany(_UPSERT_SQL, [_row_tuple(j) for j in to_upsert])
        for i in range(0, len(to_delete), 400):
            chunk = to_delete[i : i + 400]
            if not chunk:
                continue
            placeholders = ",".join("?" * len(chunk))
            conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                chunk,
            )
        rev = bump_revision(conn) if (to_upsert or to_delete) else int(
            get_meta(conn, "revision", "0") or 0
        )
    return {
        "upserted": len(to_upsert),
        "deleted": len(to_delete),
        "revision": rev,
        "total": new_n,
    }


def _fingerprint(job: dict) -> str:
    return json.dumps(job, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint_jobs(jobs: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    for job in jobs:
        jid = str(job.get("id") or "").strip()
        if jid:
            out[jid] = _fingerprint(job)
    return out


def import_from_jobs_json(
    jobs_json: Path | str | None = None,
    *,
    path: Path | None = None,
    replace: bool = True,
) -> dict:
    """One-time (or refresh) import from jobs.json into SQLite."""
    src = Path(jobs_json) if jobs_json else DEFAULT_JOBS_JSON
    if not src.is_file():
        raise FileNotFoundError(f"jobs.json not found: {src}")
    data = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("jobs.json root must be an object")
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("jobs.json missing jobs array")
    revision = data.get("revision")
    try:
        rev_int = int(revision) if revision is not None else None
    except (TypeError, ValueError):
        rev_int = None

    init_db(path)
    if replace:
        n = replace_all_jobs(jobs, path=path, revision=rev_int)
    else:
        n = upsert_jobs_batch(jobs, path=path, bump=False)
        with transaction(path) as conn:
            if rev_int is not None:
                set_meta(conn, "revision", str(rev_int))
            else:
                bump_revision(conn)
            set_meta(conn, "imported_at", now_iso())

    return {
        "imported": n,
        "source": str(src),
        "db": str(Path(path) if path is not None else _db_path),
        "revision": get_revision(path),
    }


def export_to_jobs_json(
    out_path: Path | str | None = None,
    *,
    path: Path | None = None,
    indent: int | None = None,
) -> dict:
    """Export DB → jobs.json (backup). Does not delete the DB."""
    dest = Path(out_path) if out_path else DEFAULT_JOBS_JSON
    data = load_all_as_dict(path=path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    text = (
        json.dumps(data, indent=indent, ensure_ascii=False)
        if indent is not None
        else json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    )
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, dest)
    return {
        "exported": len(data.get("jobs") or []),
        "out": str(dest),
        "revision": data.get("revision", 0),
    }


def stamp_path_for_cache() -> Path:
    """File whose mtime should gate /api/jobs cache when DB is active."""
    return _db_path if use_jobs_db() else DEFAULT_JOBS_JSON


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="jobs SQLite store tools")
    parser.add_argument(
        "--db",
        default=None,
        help=f"DB path (default: {DEFAULT_DB_PATH})",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Create empty schema")

    p_imp = sub.add_parser("import", help="Import from jobs.json")
    p_imp.add_argument(
        "--jobs-json",
        default=str(DEFAULT_JOBS_JSON),
        help="Source jobs.json path",
    )
    p_imp.add_argument(
        "--merge",
        action="store_true",
        help="Upsert without wiping rows first (default: replace)",
    )

    p_exp = sub.add_parser("export", help="Export DB to jobs.json")
    p_exp.add_argument(
        "--out",
        default=str(DEFAULT_JOBS_JSON),
        help="Destination JSON path",
    )
    p_exp.add_argument("--indent", type=int, default=None)

    sub.add_parser("status", help="Print DB path, count, revision")

    args = parser.parse_args(argv)
    if args.db:
        set_db_path(args.db)

    if args.cmd == "init":
        p = init_db()
        print(json.dumps({"ok": True, "db": str(p), "count": job_count()}))
        return 0

    if args.cmd == "import":
        stats = import_from_jobs_json(
            args.jobs_json,
            replace=not args.merge,
        )
        print(json.dumps(stats, indent=2))
        return 0

    if args.cmd == "export":
        stats = export_to_jobs_json(args.out, indent=args.indent)
        print(json.dumps(stats, indent=2))
        return 0

    if args.cmd == "status":
        p = get_db_path()
        info = {
            "db": str(p),
            "exists": db_file_exists(p),
            "populated": db_is_populated(p),
            "count": job_count(p),
            "revision": get_revision(p),
            "JOBS_STORE": jobs_store_mode(),
            "use_jobs_db": use_jobs_db(p),
        }
        print(json.dumps(info, indent=2))
        return 0

    parser.error(f"unknown command {args.cmd!r}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
