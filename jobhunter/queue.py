"""Work queue in data/jobs.db (same SQLite). JSON-mode file fallback.

Never invents a second production database. JOBS_STORE=sqlite uses
``work_queue`` inside jobs.db. Tests with JOBS_STORE=json use a lock file
next to the active jobs path so they stay isolated.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jobhunter.platform.lock import LOCK_EX, LOCK_UN, flock
from jobhunter.platform.paths import jobs_db_path, logs_dir, repo_root

_ROOT = repo_root()
if str(_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "scripts"))

_WORK_QUEUE_SQL = """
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

_TERMINAL = frozenset({"done", "error"})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _use_sqlite() -> bool:
    try:
        import jobs_db

        return bool(jobs_db.use_jobs_db())
    except Exception:
        return (os.environ.get("JOBS_STORE") or "").strip().lower() in (
            "sqlite",
            "db",
            "sql",
        )


def _json_queue_path() -> Path:
    env = (os.environ.get("JOBHUNTER_QUEUE_FILE") or "").strip()
    if env:
        return Path(env).expanduser()
    return logs_dir() / "work_queue.json"


def ensure_schema(db_path: Path | None = None) -> None:
    import jobs_db

    path = Path(db_path) if db_path is not None else jobs_db.get_db_path()
    if not jobs_db.db_file_exists(path):
        jobs_db.init_db(path)
    with jobs_db.connect(path) as conn:
        conn.executescript(_WORK_QUEUE_SQL)


def enqueue(
    kind: str,
    job_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    kind_s = str(kind or "").strip()
    if not kind_s:
        raise ValueError("queue kind required")
    body = payload if isinstance(payload, dict) else {}
    if _use_sqlite():
        return _sqlite_enqueue(kind_s, job_id, body)
    return _json_enqueue(kind_s, job_id, body)


def _task_priority(payload: Any) -> int:
    if not isinstance(payload, dict):
        return 0
    try:
        return int(payload.get("priority") or 0)
    except (TypeError, ValueError):
        return 0


def claim_next(kinds: list[str] | None = None) -> dict[str, Any] | None:
    if _use_sqlite():
        return _sqlite_claim(kinds)
    return _json_claim(kinds)


def complete(
    task_id: int,
    *,
    ok: bool,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    http_status: int = 200,
) -> None:
    payload = {
        "http_status": int(http_status),
        "body": result if isinstance(result, dict) else {},
    }
    if _use_sqlite():
        _sqlite_complete(task_id, ok=ok, result=payload, error=error)
        return
    _json_complete(task_id, ok=ok, result=payload, error=error)


def get_task(task_id: int) -> dict[str, Any] | None:
    if _use_sqlite():
        return _sqlite_get(task_id)
    return _json_get(task_id)


def public_task_view(task: dict[str, Any] | None) -> dict[str, Any] | None:
    """Sanitize a work_queue row for GET /api/work-queue/<id> (no payloads)."""
    if not isinstance(task, dict):
        return None
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    body = result.get("body") if isinstance(result.get("body"), dict) else {}
    try:
        http_status = int(
            result.get("http_status")
            or (200 if task.get("status") == "done" else 0)
            or 0
        )
    except (TypeError, ValueError):
        http_status = 0
    return {
        "id": task.get("id"),
        "kind": task.get("kind"),
        "job_id": task.get("job_id"),
        "status": task.get("status"),
        "error": task.get("error"),
        "http_status": http_status or None,
        "body": body if isinstance(body, dict) else {},
        "done": task.get("status") in _TERMINAL,
    }


def wait_for_task(task_id: int, timeout_s: float = 90.0) -> dict[str, Any]:
    deadline = time.monotonic() + max(0.2, float(timeout_s))
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        last = get_task(task_id)
        if last and last.get("status") in _TERMINAL:
            return last
        time.sleep(0.05)
    return {
        "id": task_id,
        "status": "error",
        "error": "timeout",
        "result": {
            "http_status": 504,
            "body": {"ok": False, "reason": "timeout", "error": "worker timeout"},
        },
    }


def depth(status: str = "pending") -> int:
    if _use_sqlite():
        return _sqlite_depth(status)
    return _json_depth(status)


def release_running(task_id: int, payload: dict[str, Any]) -> bool:
    """Put a running task back to pending (browser phase yields to faster work)."""
    if _use_sqlite():
        return _sqlite_release(int(task_id), payload)
    return _json_release(int(task_id), payload)


_STALE_RUNNING_ERROR = "stale_running_reclaim"


def _parse_queue_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def reclaim_stale_running(
    *,
    max_age_minutes: float = 20.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Mark orphan ``running`` rows as ``error`` (does not re-pend).

    Uses ``started_at``, else ``updated_at``. Rows with no parseable timestamp
    are treated as stale. Default **20 minutes** suits enrich/resolve browser
    phases; tune via ``JOBHUNTER_STALE_RUNNING_MINUTES`` in the worker loop.
    """
    if _use_sqlite():
        return _sqlite_reclaim_stale_running(
            max_age_minutes=max_age_minutes, dry_run=dry_run
        )
    return _json_reclaim_stale_running(max_age_minutes=max_age_minutes, dry_run=dry_run)


def active_job_ids(kinds: list[str] | None = None) -> set[str]:
    """Job ids with pending or running tasks (optional kind filter)."""
    if _use_sqlite():
        return _sqlite_active_job_ids(kinds)
    return _json_active_job_ids(kinds)


def queue_stats() -> dict[str, int]:
    return {
        "pending": depth("pending"),
        "running": depth("running"),
        "done": depth("done"),
        "error": depth("error"),
    }


_QUEUE_PROBE_MEMO: dict[str, Any] = {"t": 0.0, "stats": None}
_QUEUE_PROBE_TTL_S = 2.0
_HEALTH_BUSY_TIMEOUT_MS = 150
_HEALTH_CONNECT_TIMEOUT_S = 0.15


def queue_stats_probe() -> dict[str, int] | str:
    """Health-path queue depth. Memoized; never ensure_schema or 60s sqlite.

    On SQLite busy (~50ms): return ``\"busy\"`` so GET /api/health can mark
    degraded without a 60s sqlite wait.
    """
    now = time.monotonic()
    memo = _QUEUE_PROBE_MEMO
    cached = memo.get("stats")
    if isinstance(cached, dict) and (now - float(memo.get("t") or 0)) < _QUEUE_PROBE_TTL_S:
        return cached
    if not _use_sqlite():
        stats = queue_stats()
        memo["t"] = now
        memo["stats"] = stats
        return stats
    try:
        stats = _sqlite_queue_stats_hot()
    except Exception:
        # Transient WAL lock under poll writes — prefer last good memo over
        # flapping /api/health to degraded queue_busy every probe miss.
        cached = memo.get("stats")
        if isinstance(cached, dict):
            return cached
        return "busy"
    memo["t"] = now
    memo["stats"] = stats
    return stats


def _sqlite_queue_stats_hot() -> dict[str, int]:
    """GROUP BY work_queue.status with short busy timeout. No schema create."""
    import sqlite3

    import jobs_db

    path = jobs_db.get_db_path()
    empty = {"pending": 0, "running": 0, "done": 0, "error": 0}
    if not jobs_db.db_file_exists(path):
        return empty
    # jobs_db has connect(readonly=..., fast=...), not connect_readonly().
    conn = jobs_db.connect(path, readonly=True, fast=True)
    try:
        conn.execute(f"PRAGMA busy_timeout={int(_HEALTH_BUSY_TIMEOUT_MS)}")
        try:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM work_queue GROUP BY status"
            ).fetchall()
        except sqlite3.OperationalError as e:
            is_busy = getattr(jobs_db, "is_sqlite_busy", None)
            if callable(is_busy) and is_busy(e):
                raise
            if "locked" in str(e).lower() or "busy" in str(e).lower():
                raise
            return empty
    finally:
        conn.close()
    out = dict(empty)
    for row in rows:
        status = str(row["status"] if "status" in row.keys() else row[0] or "")
        n = int(row["n"] if "n" in row.keys() else row[1] or 0)
        if status in out:
            out[status] = n
    return out


# --- SQLite ---------------------------------------------------------------


def _sqlite_enqueue(kind: str, job_id: str | None, payload: dict) -> int:
    import jobs_db

    ensure_schema()
    now = _now()
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "INSERT INTO work_queue "
            "(kind, job_id, payload_json, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?)",
            (
                kind,
                str(job_id) if job_id else None,
                json.dumps(payload, separators=(",", ":")),
                now,
                now,
            ),
        )
        conn.execute("COMMIT")
        return int(cur.lastrowid)


def _sqlite_claim(kinds: list[str] | None) -> dict[str, Any] | None:
    import jobs_db

    ensure_schema()
    now = _now()
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if kinds:
            placeholders = ",".join("?" * len(kinds))
            row = conn.execute(
                f"SELECT id, kind, job_id, payload_json FROM work_queue "
                f"WHERE status='pending' AND kind IN ({placeholders}) "
                f"ORDER BY COALESCE(CAST(json_extract(payload_json, '$.priority') AS INTEGER), 0) DESC, "
                f"id ASC LIMIT 1",
                tuple(kinds),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id, kind, job_id, payload_json FROM work_queue "
                "WHERE status='pending' "
                "ORDER BY COALESCE(CAST(json_extract(payload_json, '$.priority') AS INTEGER), 0) DESC, "
                "id ASC LIMIT 1"
            ).fetchone()
        if row is None:
            conn.execute("COMMIT")
            return None
        conn.execute(
            "UPDATE work_queue SET status='running', started_at=?, updated_at=? "
            "WHERE id=?",
            (now, now, int(row["id"])),
        )
        conn.execute("COMMIT")
        payload = _loads(row["payload_json"])
        return {
            "id": int(row["id"]),
            "kind": str(row["kind"]),
            "job_id": row["job_id"],
            "payload": payload,
            "status": "running",
        }


def _sqlite_release(task_id: int, payload: dict) -> bool:
    import jobs_db

    now = _now()
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE work_queue SET status='pending', payload_json=?, "
            "started_at=NULL, updated_at=? WHERE id=? AND status='running'",
            (json.dumps(payload, separators=(",", ":")), now, int(task_id)),
        )
        conn.execute("COMMIT")
        return int(cur.rowcount or 0) > 0


def _stale_running_result_json() -> str:
    return json.dumps(
        {
            "http_status": 500,
            "body": {"ok": False, "reason": _STALE_RUNNING_ERROR},
        },
        separators=(",", ":"),
    )


def _sqlite_reclaim_stale_running(
    *, max_age_minutes: float, dry_run: bool
) -> dict[str, Any]:
    import jobs_db

    ensure_schema()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(0.0, max_age_minutes))
    before = dict(queue_stats())
    now = _now()
    result_payload = _stale_running_result_json()
    ids: list[int] = []
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        for row in conn.execute(
            "SELECT id, started_at, updated_at FROM work_queue WHERE status='running'"
        ):
            ts = _parse_queue_ts(row["started_at"]) or _parse_queue_ts(row["updated_at"])
            if ts is None or ts <= cutoff:
                ids.append(int(row["id"]))
        marked = 0
        if dry_run:
            conn.execute("ROLLBACK")
            marked = len(ids)
        else:
            if ids:
                placeholders = ",".join("?" * len(ids))
                cur = conn.execute(
                    "UPDATE work_queue SET status='error', error=?, "
                    "finished_at=?, updated_at=?, result_json=? "
                    f"WHERE status='running' AND id IN ({placeholders})",
                    (_STALE_RUNNING_ERROR, now, now, result_payload, *ids),
                )
                marked = int(cur.rowcount or 0)
            conn.execute("COMMIT")
    after = dict(queue_stats())
    return {
        "dry_run": dry_run,
        "max_age_minutes": max_age_minutes,
        "marked": marked,
        "before": before,
        "after": after,
    }


def _sqlite_complete(
    task_id: int, *, ok: bool, result: dict, error: str | None
) -> None:
    import jobs_db

    now = _now()
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE work_queue SET status=?, result_json=?, error=?, "
            "finished_at=?, updated_at=? WHERE id=?",
            (
                "done" if ok else "error",
                json.dumps(result, separators=(",", ":")),
                (error or "")[:500] or None,
                now,
                now,
                int(task_id),
            ),
        )
        conn.execute("COMMIT")


def _sqlite_get(task_id: int) -> dict[str, Any] | None:
    import jobs_db

    ensure_schema()
    with jobs_db.connect(jobs_db.get_db_path()) as conn:
        row = conn.execute(
            "SELECT id, kind, job_id, payload_json, status, result_json, error "
            "FROM work_queue WHERE id=?",
            (int(task_id),),
        ).fetchone()
    if row is None:
        return None
    return _row_to_task(row)


def _sqlite_depth(status: str) -> int:
    import jobs_db

    if not jobs_db.db_file_exists(jobs_db.get_db_path()):
        return 0
    try:
        ensure_schema()
        with jobs_db.connect(jobs_db.get_db_path()) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM work_queue WHERE status=?",
                (status,),
            ).fetchone()
        return int(row["n"]) if row else 0
    except Exception:
        return 0


def _sqlite_active_job_ids(kinds: list[str] | None) -> set[str]:
    import jobs_db

    if not jobs_db.db_file_exists(jobs_db.get_db_path()):
        return set()
    try:
        ensure_schema()
        with jobs_db.connect(jobs_db.get_db_path()) as conn:
            if kinds:
                placeholders = ",".join("?" * len(kinds))
                rows = conn.execute(
                    f"SELECT DISTINCT job_id FROM work_queue "
                    f"WHERE status IN ('pending','running') "
                    f"AND kind IN ({placeholders}) AND job_id IS NOT NULL",
                    tuple(str(k) for k in kinds),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT job_id FROM work_queue "
                    "WHERE status IN ('pending','running') AND job_id IS NOT NULL"
                ).fetchall()
        out: set[str] = set()
        for row in rows or []:
            jid = row["job_id"] if "job_id" in row.keys() else row[0]
            if jid:
                out.add(str(jid))
        return out
    except Exception:
        return set()


def _row_to_task(row: Any) -> dict[str, Any]:
    result = _loads(row["result_json"] if "result_json" in row.keys() else None)
    return {
        "id": int(row["id"]),
        "kind": str(row["kind"]),
        "job_id": row["job_id"],
        "payload": _loads(row["payload_json"]) if "payload_json" in row.keys() else {},
        "status": str(row["status"]),
        "result": result,
        "error": row["error"] if "error" in row.keys() else None,
    }


# --- JSON fallback (tests / JOBS_STORE=json) ------------------------------


def _json_lock_path() -> Path:
    return Path(str(_json_queue_path()) + ".lock")


def _load_json_unlocked() -> dict[str, Any]:
    path = _json_queue_path()
    if not path.is_file():
        return {"next_id": 1, "tasks": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"next_id": 1, "tasks": []}
    if not isinstance(data, dict):
        return {"next_id": 1, "tasks": []}
    data.setdefault("next_id", 1)
    data.setdefault("tasks", [])
    return data


def _save_json_unlocked(data: dict[str, Any]) -> None:
    path = _json_queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _with_json(fn):
    lock = _json_lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch(exist_ok=True)
    with open(lock, "r+") as fh:
        flock(fh, LOCK_EX)
        try:
            return fn()
        finally:
            flock(fh, LOCK_UN)


def _json_enqueue(kind: str, job_id: str | None, payload: dict) -> int:
    def _do() -> int:
        data = _load_json_unlocked()
        tid = int(data.get("next_id") or 1)
        data["next_id"] = tid + 1
        now = _now()
        data["tasks"].append(
            {
                "id": tid,
                "kind": kind,
                "job_id": job_id,
                "payload": payload,
                "status": "pending",
                "result": None,
                "error": None,
                "created_at": now,
                "updated_at": now,
            }
        )
        _save_json_unlocked(data)
        return tid

    return _with_json(_do)


def _json_claim(kinds: list[str] | None) -> dict[str, Any] | None:
    def _do() -> dict[str, Any] | None:
        data = _load_json_unlocked()
        pending = [
            task
            for task in data["tasks"]
            if task.get("status") == "pending"
            and (not kinds or task.get("kind") in kinds)
        ]
        if not pending:
            return None
        pending.sort(
            key=lambda task: (
                -_task_priority(task.get("payload")),
                int(task.get("id") or 0),
            )
        )
        task = pending[0]
        task["status"] = "running"
        task["started_at"] = _now()
        task["updated_at"] = task["started_at"]
        _save_json_unlocked(data)
        return dict(task)

    return _with_json(_do)


def _json_release(task_id: int, payload: dict) -> bool:
    def _do() -> bool:
        data = _load_json_unlocked()
        now = _now()
        for task in data["tasks"]:
            if int(task.get("id") or 0) != int(task_id):
                continue
            if task.get("status") != "running":
                return False
            task["status"] = "pending"
            task["payload"] = dict(payload)
            task["started_at"] = None
            task["updated_at"] = now
            _save_json_unlocked(data)
            return True
        return False

    return bool(_with_json(_do))


def _json_reclaim_stale_running(*, max_age_minutes: float, dry_run: bool) -> dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=max(0.0, max_age_minutes))
    before = dict(queue_stats())
    result_payload = json.loads(_stale_running_result_json())

    def _do() -> int:
        data = _load_json_unlocked()
        now = _now()
        marked = 0
        for task in data.get("tasks") or []:
            if task.get("status") != "running":
                continue
            ts = _parse_queue_ts(task.get("started_at")) or _parse_queue_ts(
                task.get("updated_at")
            )
            if ts is not None and ts > cutoff:
                continue
            marked += 1
            if dry_run:
                continue
            task["status"] = "error"
            task["error"] = _STALE_RUNNING_ERROR
            task["finished_at"] = now
            task["updated_at"] = now
            task["result"] = result_payload
        if not dry_run and marked:
            _save_json_unlocked(data)
        return marked

    marked = int(_with_json(_do))
    after = dict(queue_stats())
    return {
        "dry_run": dry_run,
        "max_age_minutes": max_age_minutes,
        "marked": marked,
        "before": before,
        "after": after,
    }


def _json_complete(task_id: int, *, ok: bool, result: dict, error: str | None) -> None:
    def _do() -> None:
        data = _load_json_unlocked()
        now = _now()
        for task in data["tasks"]:
            if int(task.get("id") or 0) != int(task_id):
                continue
            task["status"] = "done" if ok else "error"
            task["result"] = result
            task["error"] = error
            task["finished_at"] = now
            task["updated_at"] = now
            break
        _save_json_unlocked(data)

    _with_json(_do)


def _json_get(task_id: int) -> dict[str, Any] | None:
    def _do() -> dict[str, Any] | None:
        data = _load_json_unlocked()
        for task in data["tasks"]:
            if int(task.get("id") or 0) == int(task_id):
                return dict(task)
        return None

    return _with_json(_do)


def _json_depth(status: str) -> int:
    def _do() -> int:
        data = _load_json_unlocked()
        return sum(1 for t in data["tasks"] if t.get("status") == status)

    if not _json_queue_path().is_file():
        return 0
    return _with_json(_do)


def _json_active_job_ids(kinds: list[str] | None) -> set[str]:
    def _do() -> set[str]:
        data = _load_json_unlocked()
        out: set[str] = set()
        kind_set = {str(k) for k in (kinds or ())} if kinds else None
        for task in data.get("tasks") or []:
            if task.get("status") not in ("pending", "running"):
                continue
            if kind_set is not None and str(task.get("kind") or "") not in kind_set:
                continue
            jid = task.get("job_id")
            if jid:
                out.add(str(jid))
        return out

    if not _json_queue_path().is_file():
        return set()
    return _with_json(_do)


def _loads(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        out = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    return out if isinstance(out, dict) else {}
