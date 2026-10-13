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
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "jobs.db"
DEFAULT_JOBS_JSON = ROOT / "jobs.json"

# List / health hot path — never inherit connect() 60s busy_timeout.
HOT_BUSY_TIMEOUT_MS = 150
HOT_CONNECT_TIMEOUT_S = 0.15
# Tailscale Serve 502s around ~10s. Abort stamp SQL before that.
HOT_QUERY_DEADLINE_S = 5.0
# Open recovered stubs (needs_url) — hot columns + json_extract, no payload walk.
_OPEN_STUB_SQL = (
    "(COALESCE(json_extract(payload_json, '$.needs_url'), 0) = 1 "
    "OR (lower(COALESCE(source, '')) = 'recovered' "
    "AND IFNULL(apply_url, '') = '' AND IFNULL(job_url, '') = ''))"
)


class JobsDbBusy(Exception):
    """SQLite was locked/busy on a short-timeout readonly probe."""


def is_sqlite_busy(exc: BaseException) -> bool:
    if isinstance(exc, JobsDbBusy):
        return True
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg or "interrupt" in msg


def _hot_fetchall(conn: sqlite3.Connection, sql: str, params: list[Any]) -> list:
    """Run a stamp SELECT; abort before Tailscale Serve's ~10s 502 window."""
    deadline = time.monotonic() + HOT_QUERY_DEADLINE_S

    def _tick() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_tick, 20_000)
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as e:
        if is_sqlite_busy(e) or "interrupt" in str(e).lower():
            raise JobsDbBusy("list_stamps deadline") from e
        raise
    finally:
        try:
            conn.set_progress_handler(None, 0)
        except Exception:
            pass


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

CREATE TABLE IF NOT EXISTS url_keys (
    key TEXT PRIMARY KEY NOT NULL
);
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


def sqlite_readonly_uri(path: Path | str) -> str:
    """URI for ``sqlite3.connect(..., uri=True)`` that cannot create or write.

    Windows drive paths become ``file:///C:/...``; POSIX stays ``file:///...``.
    """
    posix = Path(path).resolve().as_posix()
    if posix.startswith("/"):
        return f"file://{posix}?mode=ro"
    return f"file:///{posix}?mode=ro"


class _AutoCloseConnection:
    """Close the SQLite handle on ``with`` exit (Python 3.11 does not)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, *exc: object) -> None:
        self._conn.close()

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

    def close(self) -> None:
        self._conn.close()


def connect_readonly(
    path: Path | None = None,
    *,
    timeout: float = 30.0,
    busy_timeout_ms: int = 5000,
) -> sqlite3.Connection:
    """Open ``jobs.db`` for read only — no WAL pragma, no mkdir, no write_serial.

    Poll feeds (Adzuna skip-urls) use this so a fetch worker never takes the
    in-process write lock or a write-capable SQLite handle while ATS merge
    owns the DB (Windows msvcrt Errno 36).

    List/health hot path should pass ``timeout=HOT_CONNECT_TIMEOUT_S`` and
    ``busy_timeout_ms=HOT_BUSY_TIMEOUT_MS`` so a writer never stalls OmniDex.
    """
    p = Path(path) if path is not None else _db_path
    conn = sqlite3.connect(
        sqlite_readonly_uri(p),
        uri=True,
        timeout=float(timeout),
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    return _AutoCloseConnection(conn)


def connect_readonly_hot(path: Path | None = None) -> sqlite3.Connection:
    """Readonly handle with ~150ms busy — list GET / health / get_revision."""
    return connect_readonly(
        path,
        timeout=HOT_CONNECT_TIMEOUT_S,
        busy_timeout_ms=HOT_BUSY_TIMEOUT_MS,
    )


def connect(
    path: Path | None = None,
    *,
    readonly: bool = False,
    fast: bool = False,
) -> sqlite3.Connection:
    """Open a connection with WAL + sensible defaults.

    ``readonly=True`` uses URI ``mode=ro`` (no mkdir / no WAL write).
    ``fast=True`` shortens busy timeout (~150ms) for list/health hot path.
    Write path keeps ``_AutoCloseConnection`` so ``with connect()`` closes on 3.11.
    """
    if readonly:
        if fast:
            return connect_readonly_hot(path)
        return connect_readonly(path)
    p = Path(path) if path is not None else _db_path
    p.parent.mkdir(parents=True, exist_ok=True)
    busy_ms = HOT_BUSY_TIMEOUT_MS if fast else 60000
    timeout = HOT_CONNECT_TIMEOUT_S if fast else 60.0
    conn = sqlite3.connect(
        str(p),
        timeout=float(timeout),
        isolation_level=None,  # autocommit; we BEGIN explicitly
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_ms)}")
    return _AutoCloseConnection(conn)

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
    fast: bool = True,
) -> int:
    """Store revision. Hot path uses ``connect_readonly_hot`` (~150ms busy).

    ``readonly`` is accepted for wedge callers (paired with ``fast``).
    ``fast=False`` keeps the writer-style handle for diagnostics.
    On a short-timeout lock, raises ``JobsDbBusy`` when ``fast=True``.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    if fast or readonly:
        opener = connect_readonly_hot if fast else connect_readonly
    else:
        opener = connect
    conn = None
    try:
        conn = opener(p)
        try:
            return int(get_meta(conn, "revision", "0") or 0)
        except (TypeError, ValueError):
            return 0
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("revision busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()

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


def _job_from_stamp_row(row: sqlite3.Row | tuple) -> dict | None:
    """Parse a list_stamps row and trust the indexed ``status`` column.

    Soft-delete updates the hot ``status`` column (queue counts and the
    list WHERE) but some blobs still say ``discovered`` with no
    ``deleted_reason``. Those 492 rows are the entire Deleted "No reason"
    category; filtering the blob status dropped them and the UI spinner
    never received a page.
    """
    hot = None
    if isinstance(row, sqlite3.Row):
        raw = row["payload_json"]
        keys = row.keys()
        if "status" in keys:
            hot = row["status"]
    else:
        raw = row[0] if row else None
        if row is not None and len(row) > 1:
            hot = row[1]
    try:
        job = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(job, dict):
        return None
    hot_s = str(hot or "").strip()
    if hot_s and str(job.get("status") or "") != hot_s:
        job["status"] = hot_s
    return job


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


def _url_keys_for_job(job: dict) -> list[str]:
    """Normalized skip keys for one job blob (no full-store hydrate)."""
    try:
        from known_job_urls import _keys_from_jobs
    except ImportError:
        return []
    return list(_keys_from_jobs([job]))


def _insert_url_keys_conn(conn: sqlite3.Connection, keys: Iterable[str]) -> int:
    rows = [(str(k),) for k in keys if k]
    if not rows:
        return 0
    conn.execute(
        "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
    )
    for i in range(0, len(rows), 400):
        chunk = rows[i : i + 400]
        conn.executemany(
            "INSERT OR IGNORE INTO url_keys(key) VALUES (?)",
            chunk,
        )
    return len(rows)


def _insert_url_keys_for_jobs_conn(conn: sqlite3.Connection, jobs: Iterable[dict]) -> int:
    """Index skip keys for upserted jobs in the same transaction. Never hydrates the store."""
    key_batch: list[str] = []
    written = 0
    for job in jobs:
        if not isinstance(job, dict):
            continue
        key_batch.extend(_url_keys_for_job(job))
        if len(key_batch) >= 400:
            written += _insert_url_keys_conn(conn, key_batch)
            key_batch.clear()
    if key_batch:
        written += _insert_url_keys_conn(conn, key_batch)
    return written


def upsert_jobs_batch(
    jobs: Iterable[dict],
    *,
    path: Path | None = None,
    bump: bool = True,
) -> int:
    """Upsert many jobs in one transaction. Returns count written."""
    job_list = [j for j in jobs if isinstance(j, dict)]
    rows = [_row_tuple(j) for j in job_list]
    if not rows:
        return 0
    with transaction(path) as conn:
        conn.executemany(_UPSERT_SQL, rows)
        _insert_url_keys_for_jobs_conn(conn, job_list)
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
        _insert_url_keys_conn(conn, _url_keys_for_job(job))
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


def delete_jobs_by_ids(
    job_ids: Iterable[str],
    *,
    path: Path | None = None,
) -> int:
    """Delete specific ids. Does not load payloads. Returns rows removed."""
    ids = []
    seen: set[str] = set()
    for raw in job_ids:
        jid = str(raw or "").strip()
        if not jid or jid in seen:
            continue
        seen.add(jid)
        ids.append(jid)
    if not ids:
        return 0
    with transaction(path) as conn:
        n = 0
        for i in range(0, len(ids), 400):
            chunk = ids[i : i + 400]
            placeholders = ",".join("?" * len(chunk))
            cur = conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                chunk,
            )
            n += int(cur.rowcount or 0)
        if n:
            bump_revision(conn)
        return n


def _coerce_json_field(raw: Any) -> Any:
    """Turn a SQLite ``json_extract`` cell into a Python value."""
    if raw is None:
        return None
    if isinstance(raw, (list, dict, int, float, bool)):
        return raw
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    if not text:
        return ""
    if text[0] in "[{":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return raw
    return raw


def _closed_posting_flag(raw: Any) -> bool:
    if raw in (1, True):
        return True
    if isinstance(raw, str) and raw.strip().lower() in ("1", "true"):
        return True
    return False


def list_deleted_slim_jobs(
    *,
    path: Path | None = None,
    readonly: bool = True,
) -> list[dict]:
    """Deleted-queue rows for Empty, without loading JD payloads.

    Trusts the hot ``status`` column (same as the list API). A Sep 2026
    quarantine left ~492 rows with column ``deleted`` and body
    ``discovered`` / blank ``deleted_reason``; a full ``payload_json``
    walk both missed them and froze the dashboard lock.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    wanted = sorted(_DELETED_STATUSES)
    placeholders = ",".join("?" * len(wanted))
    sql = (
        "SELECT id, company, title, status, apply_url, job_url, "
        "COALESCE(json_extract(payload_json, '$.deleted_reason'), '') "
        "AS deleted_reason, "
        "json_extract(payload_json, '$.deleted_reasons') AS deleted_reasons, "
        "COALESCE(json_extract(payload_json, '$.source_url'), '') AS source_url, "
        "json_extract(payload_json, '$.closed_posting') AS closed_posting, "
        "json_extract(payload_json, '$.alternate_urls') AS alternate_urls, "
        "json_extract(payload_json, '$.also_block_ids') AS also_block_ids "
        f"FROM jobs WHERE status IN ({placeholders})"
    )
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        rows = conn.execute(sql, wanted).fetchall()
    out: list[dict] = []
    for row in rows:
        status = str(row["status"] or "").strip()
        if not status:
            continue
        job: dict[str, Any] = {
            "id": row["id"],
            "company": row["company"],
            "title": row["title"],
            "status": status,
            "apply_url": row["apply_url"] or "",
            "job_url": row["job_url"] or "",
        }
        source_url = str(row["source_url"] or "").strip()
        if source_url:
            job["source_url"] = source_url
        reason = _coerce_json_field(row["deleted_reason"])
        reasons = _coerce_json_field(row["deleted_reasons"])
        if isinstance(reason, list):
            if reason:
                job["deleted_reason"] = reason
        elif isinstance(reason, str) and reason.strip():
            job["deleted_reason"] = reason.strip()
        elif reasons not in (None, "", []):
            job["deleted_reason"] = reasons
        if _closed_posting_flag(row["closed_posting"]):
            job["closed_posting"] = True
        alts = _coerce_json_field(row["alternate_urls"])
        if isinstance(alts, list) and alts:
            job["alternate_urls"] = alts
        also = _coerce_json_field(row["also_block_ids"])
        if isinstance(also, list) and also:
            job["also_block_ids"] = also
        out.append(job)
    return out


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


def list_stamps(
    *,
    path: Path | None = None,
    status: str | None = None,
    statuses: Iterable[str] | None = None,
    exclude_statuses: Iterable[str] | None = None,
    exclude_deleted_reasons: Iterable[str] | None = None,
    queue: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    readonly: bool = True,
    fast: bool = True,
    exclude_open_stubs: bool = False,
    live_first: bool = False,
) -> list[dict]:
    """Return full job payloads (stamp list consumers strip JD themselves).

    Optional status / statuses / exclude_statuses / queue for queue-scoped lists.
    Open uses ``exclude_statuses`` (unknown statuses map to Open) plus
    ``exclude_open_stubs``. ``exclude_deleted_reasons`` filters
    ``payload_json.deleted_reason`` for Deleted queue pages.
    ``live_first`` puts nest/deleted last (mixed first-page caseload).
    Hot path: ``readonly=True`` + ``fast=True`` → ~150ms busy timeout.
    """
    if (
        queue
        and status is None
        and statuses is None
        and exclude_statuses is None
    ):
        # Translate OmniDex queue name into SQL via _stamp_where.
        where, qparams = _stamp_where(
            status=None,
            statuses=None,
            queue=queue,
            exclude_open_stubs=exclude_open_stubs,
        )
        # Re-enter via statuses/exclude by parsing where is awkward; run a
        # dedicated queue path that still honors exclude_deleted_reasons.
        p = Path(path) if path is not None else _db_path
        if not db_file_exists(p):
            return []
        sql = "SELECT payload_json, status FROM jobs" + where
        params: list[Any] = list(qparams)
        hide_reasons = [
            str(s).strip().lower()
            for s in (exclude_deleted_reasons or ())
            if s is not None and str(s).strip()
        ]
        if hide_reasons:
            placeholders = ",".join("?" * len(hide_reasons))
            extra = (
                "lower(COALESCE(json_extract(payload_json, '$.deleted_reason'), '')) "
                f"NOT IN ({placeholders})"
            )
            if where:
                sql += " AND " + extra
            else:
                sql += " WHERE " + extra
            params.extend(hide_reasons)
        if live_first:
            nest = sorted(_DELETED_STATUSES)
            nest_ph = ",".join("?" * len(nest)) if nest else "NULL"
            sql += (
                f" ORDER BY CASE WHEN status IN ({nest_ph}) THEN 1 ELSE 0 END, "
                "created_at DESC, id ASC"
            )
            params.extend(nest)
        elif hide_reasons:
            dr = "lower(COALESCE(json_extract(payload_json, '$.deleted_reason'), ''))"
            sql += (
                " ORDER BY CASE"
                f" WHEN {dr} = 'excessive_yoe' THEN 0"
                f" WHEN {dr} = 'citizenship_or_greencard' THEN 1"
                f" WHEN {dr} IN ('clearance_or_intel', 'clearance') THEN 2"
                f" WHEN {dr} IN ('management_track', 'seniority') THEN 3"
                f" WHEN {dr} = 'not_relevant' THEN 4"
                f" WHEN {dr} = 'irrelevant_title' THEN 5"
                f" WHEN {dr} IN ('non_us_location', 'non_us') THEN 6"
                f" WHEN {dr} = 'staffing' THEN 7"
                f" WHEN {dr} = 'stale_listing' THEN 8"
                f" WHEN {dr} = 'contract' THEN 9"
                f" WHEN {dr} = 'easy_apply' THEN 10"
                f" WHEN {dr} IN ('unresolved_apply_url', 'apply_resolve_failed') THEN 11"
                f" WHEN {dr} = 'duplicate' THEN 12"
                f" WHEN {dr} IN ('closed_posting', 'dead_apply_url', 'dead_link')"
                f"   OR {dr} LIKE 'dead/%' OR {dr} LIKE 'closed/%' THEN 13"
                f" WHEN {dr} IN ('skipped_manual', 'user', 'manual') THEN 14"
                f" WHEN {dr} = '' THEN 100"
                " ELSE 50 END, created_at DESC, id ASC"
            )
        else:
            sql += " ORDER BY created_at DESC, id ASC"
        off = max(0, int(offset or 0))
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))
            if off:
                sql += " OFFSET ?"
                params.append(off)
        elif off:
            sql += " LIMIT -1 OFFSET ?"
            params.append(off)
        opener = connect_readonly_hot if (readonly and fast) else (
            connect_readonly if readonly else connect
        )
        conn = None
        try:
            conn = opener(p)
            if readonly and fast:
                rows = _hot_fetchall(conn, sql, params)
            else:
                rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError as e:
            if fast and is_sqlite_busy(e):
                raise JobsDbBusy("list_stamps busy") from e
            raise
        finally:
            if conn is not None:
                conn.close()
        out: list[dict] = []
        for row in rows:
            job = _job_from_stamp_row(row)
            if job is not None:
                out.append(job)
        return out

    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    sql = "SELECT payload_json, status FROM jobs"
    clauses: list[str] = []
    params: list[Any] = []
    status_list = [str(s) for s in (statuses or ()) if s is not None and str(s) != ""]
    exclude_list = [
        str(s) for s in (exclude_statuses or ()) if s is not None and str(s) != ""
    ]
    hide_reasons = [
        str(s).strip().lower()
        for s in (exclude_deleted_reasons or ())
        if s is not None and str(s).strip()
    ]
    if status_list:
        placeholders = ",".join("?" * len(status_list))
        clauses.append(f"status IN ({placeholders})")
        params.extend(status_list)
    elif status is not None:
        clauses.append("status = ?")
        params.append(status)
    elif exclude_list:
        placeholders = ",".join("?" * len(exclude_list))
        clauses.append(f"(status IS NULL OR status NOT IN ({placeholders}))")
        params.extend(exclude_list)
    if exclude_open_stubs:
        clauses.append(f"NOT {_OPEN_STUB_SQL}")
    if hide_reasons:
        placeholders = ",".join("?" * len(hide_reasons))
        clauses.append(
            "lower(COALESCE(json_extract(payload_json, '$.deleted_reason'), '')) "
            f"NOT IN ({placeholders})"
        )
        params.extend(hide_reasons)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    # Deleted queue (exclude_deleted_reasons set): order by OmniDex reason-group
    # priority so category headers fill densely on scroll (Excessive YOE first),
    # not sparse created_at interleave (~1 EY per page of mixed deletes).
    if hide_reasons:
        dr = "lower(COALESCE(json_extract(payload_json, '$.deleted_reason'), ''))"
        sql += (
            " ORDER BY CASE"
            f" WHEN {dr} = 'excessive_yoe' THEN 0"
            f" WHEN {dr} = 'citizenship_or_greencard' THEN 1"
            f" WHEN {dr} IN ('clearance_or_intel', 'clearance') THEN 2"
            f" WHEN {dr} IN ('management_track', 'seniority') THEN 3"
            f" WHEN {dr} = 'not_relevant' THEN 4"
            f" WHEN {dr} = 'irrelevant_title' THEN 5"
            f" WHEN {dr} IN ('non_us_location', 'non_us') THEN 6"
            f" WHEN {dr} = 'staffing' THEN 7"
            f" WHEN {dr} = 'stale_listing' THEN 8"
            f" WHEN {dr} = 'contract' THEN 9"
            f" WHEN {dr} = 'easy_apply' THEN 10"
            f" WHEN {dr} IN ('unresolved_apply_url', 'apply_resolve_failed') THEN 11"
            f" WHEN {dr} = 'duplicate' THEN 12"
            f" WHEN {dr} IN ('closed_posting', 'dead_apply_url', 'dead_link')"
            f"   OR {dr} LIKE 'dead/%' OR {dr} LIKE 'closed/%' THEN 13"
            f" WHEN {dr} IN ('skipped_manual', 'user', 'manual') THEN 14"
            f" WHEN {dr} = '' THEN 100"
            " ELSE 50 END, created_at DESC, id ASC"
        )
    elif live_first:
        nest = sorted(_DELETED_STATUSES)
        nest_ph = ",".join("?" * len(nest)) if nest else "NULL"
        sql += (
            f" ORDER BY CASE WHEN status IN ({nest_ph}) THEN 1 ELSE 0 END, "
            "created_at DESC, id ASC"
        )
        params.extend(nest)
    else:
        sql += " ORDER BY created_at DESC, id ASC"
    off = max(0, int(offset or 0))
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
        if off:
            sql += " OFFSET ?"
            params.append(off)
    elif off:
        sql += " LIMIT -1 OFFSET ?"
        params.append(off)
    opener = connect_readonly_hot if (readonly and fast) else (
        connect_readonly if readonly else connect
    )
    conn = None
    try:
        conn = opener(p)
        if readonly and fast:
            rows = _hot_fetchall(conn, sql, params)
        else:
            rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("list_stamps busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    out_rows: list[dict] = []
    for row in rows:
        job = _job_from_stamp_row(row)
        if job is not None:
            out_rows.append(job)
    return out_rows


def count_by_status(
    path: Path | None = None,
    *,
    readonly: bool = True,
    fast: bool = True,
) -> dict[str, int]:
    """``GROUP BY status`` histogram. No payload_json walk."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return {}
    opener = connect_readonly_hot if (readonly and fast) else (
        connect_readonly if readonly else connect
    )
    conn = None
    try:
        conn = opener(p)
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
        ).fetchall()
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("count_by_status busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    out: dict[str, int] = {}
    for row in rows:
        key = row["status"] if isinstance(row, sqlite3.Row) else row[0]
        n = row["n"] if isinstance(row, sqlite3.Row) else row[1]
        out[str(key or "")] = int(n or 0)
    return out


def count_deleted_reason_raw(
    path: Path | None = None,
    *,
    readonly: bool = True,
    fast: bool = True,
) -> list[tuple[str, bool, int]]:
    """Aggregate deleted rows by ``deleted_reason`` + closed_posting flag.

    Returns ``(deleted_reason, closed_posting, n)`` tuples for callers to
    roll up into sidebar group keys (closed/* → closed_posting, etc.).
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    opener = connect_readonly_hot if (readonly and fast) else (
        connect_readonly if readonly else connect
    )
    sql = (
        "SELECT COALESCE(json_extract(payload_json, '$.deleted_reason'), '') AS dr, "
        "CASE WHEN json_extract(payload_json, '$.closed_posting') IN (1, '1', 'true', 'True') "
        "THEN 1 ELSE 0 END AS cp, "
        "COUNT(*) AS n "
        "FROM jobs "
        "WHERE status = 'deleted' OR status LIKE 'skipped_%' "
        "GROUP BY 1, 2"
    )
    conn = None
    try:
        conn = opener(p)
        rows = conn.execute(sql).fetchall()
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("count_deleted_reason_raw busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    out: list[tuple[str, bool, int]] = []
    for row in rows:
        if isinstance(row, sqlite3.Row):
            dr = str(row["dr"] or "")
            cp = bool(int(row["cp"] or 0))
            n = int(row["n"] or 0)
        else:
            dr = str(row[0] or "")
            cp = bool(int(row[1] or 0))
            n = int(row[2] or 0)
        if n:
            out.append((dr, cp, n))
    return out


def count_open_stubs(
    path: Path | None = None,
    *,
    exclude_statuses: Iterable[str],
    readonly: bool = True,
    fast: bool = True,
) -> int:
    """needs_url / recovered stubs among Open-mapped statuses."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    exclude_list = [str(s) for s in exclude_statuses if s is not None and str(s) != ""]
    sql = f"SELECT COUNT(*) AS n FROM jobs WHERE {_OPEN_STUB_SQL}"
    params: list[Any] = []
    if exclude_list:
        placeholders = ",".join("?" * len(exclude_list))
        sql += f" AND (status IS NULL OR status NOT IN ({placeholders}))"
        params.extend(exclude_list)
    opener = connect_readonly_hot if (readonly and fast) else (
        connect_readonly if readonly else connect
    )
    conn = None
    try:
        conn = opener(p)
        row = conn.execute(sql, params).fetchone()
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("count_open_stubs busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    return int(row["n"] if row else 0)


def load_all_as_dict(*, path: Path | None = None, readonly: bool = False) -> dict:
    """Shape compatible with jobs.json: {\"jobs\": [...], \"revision\": N}.

    ``readonly=True`` uses ``connect_readonly`` (no write_serial, no WAL
    pragma). Callers that must not block ATS merge should pass that flag.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return {"jobs": [], "revision": 0}
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        revision = int(get_meta(conn, "revision", "0") or 0)
        rows = conn.execute(
            "SELECT payload_json FROM jobs ORDER BY created_at DESC, id ASC"
        ).fetchall()
    return {
        "jobs": [_payload_from_row(r) for r in rows],
        "revision": revision,
    }


_URL_KEYS_TTL_S = 900.0
_OPEN_DRAIN_STATUSES = ("", "discovered", "open", "new", "pending")
_UNRESOLVED_URL_SQL = (
    "("
    " json_extract(payload_json, '$.unresolved_apply_url') IN (1, '1', 'true', 'True')"
    " OR lower(COALESCE(apply_url, '')) LIKE '%linkedin.com%'"
    " OR lower(COALESCE(apply_url, '')) LIKE '%adzuna%'"
    " OR lower(COALESCE(apply_url, '')) LIKE '%builtin.com%'"
    " OR lower(COALESCE(apply_url, '')) LIKE '%indeed.com%'"
    " OR lower(COALESCE(job_url, '')) LIKE '%linkedin.com%'"
    ")"
)
_LINKEDIN_URL_SQL = (
    "("
    " lower(COALESCE(apply_url, '')) LIKE '%linkedin.com%'"
    " OR lower(COALESCE(job_url, '')) LIKE '%linkedin.com%'"
    ")"
)
_NOT_TERMINAL_RESOLVE_SQL = (
    "lower(COALESCE(json_extract(payload_json, '$.apply_resolve_status'), '')) "
    "NOT IN ('ok', 'easy_apply', 'no_external')"
)
_URL_COLUMN_SQL = (
    "SELECT job_url, apply_url, "
    "COALESCE(json_extract(payload_json, '$.source_url'), '') AS source_url, "
    "json_extract(payload_json, '$.alternate_urls') AS alternate_urls, "
    "COALESCE(json_extract(payload_json, '$.posting_key'), '') AS posting_key "
    "FROM jobs"
)


def ensure_url_keys_schema(*, path: Path | None = None) -> None:
    """Idempotent url_keys table for skip-URL membership without a full hydrate."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return
    with connect(p) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
        )


def iter_job_url_columns(
    *,
    path: Path | None = None,
    readonly: bool = True,
) -> Iterator[dict[str, Any]]:
    """Yield only URL/posting columns — never payload_json job dicts."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        for row in conn.execute(_URL_COLUMN_SQL):
            alts = _coerce_json_field(row["alternate_urls"])
            yield {
                "job_url": row["job_url"] or "",
                "apply_url": row["apply_url"] or "",
                "source_url": row["source_url"] or "",
                "alternate_urls": alts if isinstance(alts, list) else [],
                "posting_key": row["posting_key"] or "",
            }


def clear_url_keys(*, path: Path | None = None) -> None:
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return
    with connect(p) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
        )
        conn.execute("DELETE FROM url_keys")


def insert_url_keys(keys: Iterable[str], *, path: Path | None = None) -> int:
    rows = [(str(k),) for k in keys if k]
    if not rows:
        return 0
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    n = 0
    with connect(p) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
        )
        for i in range(0, len(rows), 400):
            chunk = rows[i : i + 400]
            conn.executemany(
                "INSERT OR IGNORE INTO url_keys(key) VALUES (?)",
                chunk,
            )
            n += len(chunk)
    return n


def url_keys_count(*, path: Path | None = None, readonly: bool = True) -> int:
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    opener = connect_readonly if readonly else connect
    try:
        with opener(p) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM sqlite_master "
                "WHERE type='table' AND name='url_keys'"
            ).fetchone()
            if not row or int(row["n"] or 0) == 0:
                return 0
            row = conn.execute("SELECT COUNT(*) AS n FROM url_keys").fetchone()
            return int(row["n"] or 0) if row else 0
    except sqlite3.Error:
        return 0


def url_keys_fresh(*, path: Path | None = None, ttl_s: float = _URL_KEYS_TTL_S) -> bool:
    """True when url_keys was rebuilt recently enough (not every jobs.db mtime)."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p) or url_keys_count(path=p, readonly=True) <= 0:
        return False
    opener = connect_readonly
    try:
        with opener(p) as conn:
            built = get_meta(conn, "url_keys_built_at", "")
    except sqlite3.Error:
        return False
    ts = None
    if built:
        try:
            ts = datetime.fromisoformat(built.replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = None
    if ts is None:
        return False
    return (time.time() - float(ts)) < float(ttl_s)


def mark_url_keys_built(*, path: Path | None = None) -> None:
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return
    with connect(p) as conn:
        set_meta(conn, "url_keys_built_at", now_iso())
        set_meta(conn, "url_keys_rev", str(get_meta(conn, "revision", "0")))


def has_any_url_key(
    keys: Iterable[str],
    *,
    path: Path | None = None,
    readonly: bool = True,
) -> bool:
    """SQLite membership for skip-URL keys. Never hydrates job payloads."""
    wanted = [str(k) for k in keys if k]
    if not wanted:
        return False
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return False
    opener = connect_readonly if readonly else connect
    try:
        with opener(p) as conn:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='url_keys'"
            ).fetchone()
            if row is None:
                return False
            for i in range(0, len(wanted), 400):
                chunk = wanted[i : i + 400]
                placeholders = ",".join("?" * len(chunk))
                hit = conn.execute(
                    f"SELECT 1 FROM url_keys WHERE key IN ({placeholders}) LIMIT 1",
                    chunk,
                ).fetchone()
                if hit is not None:
                    return True
    except sqlite3.Error:
        return False
    return False


def url_is_known(
    url: str | None,
    *,
    path: Path | None = None,
    readonly: bool = True,
    include_blocked: bool = True,
) -> bool:
    """Indexed skip-URL membership — never calls ``load_all_as_dict``."""
    try:
        from known_job_urls import store_url_is_known
    except ImportError:
        return False
    return store_url_is_known(
        url,
        path=path,
        readonly=readonly,
        include_blocked=include_blocked,
    )


def list_open_jobs_newest(
    *,
    path: Path | None = None,
    limit: int = 32,
    offset: int = 0,
    readonly: bool = True,
    unresolved_only: bool = False,
    exclude_linkedin: bool = False,
) -> list[dict]:
    """Newest-first open rows for the unresolved drip — paged, not the full store.

    ``unresolved_only`` uses the same URL predicates as
    ``count_open_unresolved_estimate`` so already-resolved discovered rows
    do not occupy the scan window (live: 8k open vs a 400-row cap).
    ``exclude_linkedin`` drops LinkedIn shells when the resolve session is down
    so Adzuna/Built In/Indeed still drain.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    lim = max(1, min(int(limit), 200))
    off = max(0, int(offset))
    placeholders = ",".join("?" * len(_OPEN_DRAIN_STATUSES))
    where = f"COALESCE(status, '') IN ({placeholders})"
    if unresolved_only:
        where += f" AND {_UNRESOLVED_URL_SQL} AND {_NOT_TERMINAL_RESOLVE_SQL}"
    if exclude_linkedin:
        where += f" AND NOT {_LINKEDIN_URL_SQL}"
    sql = (
        f"SELECT payload_json FROM jobs "
        f"WHERE {where} "
        f"ORDER BY created_at DESC, id ASC LIMIT ? OFFSET ?"
    )
    params: list[Any] = list(_OPEN_DRAIN_STATUSES) + [lim, off]
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        rows = conn.execute(sql, params).fetchall()
    out: list[dict] = []
    for row in rows:
        try:
            job = _payload_from_row(row)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(job, dict):
            out.append(job)
    return out


def count_open_unresolved_estimate(
    *,
    path: Path | None = None,
    readonly: bool = True,
    exclude_linkedin: bool = False,
) -> int:
    """Cheap pending estimate — open rows that still look unresolved."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    placeholders = ",".join("?" * len(_OPEN_DRAIN_STATUSES))
    where = (
        f"COALESCE(status, '') IN ({placeholders}) AND {_UNRESOLVED_URL_SQL}"
        f" AND {_NOT_TERMINAL_RESOLVE_SQL}"
    )
    if exclude_linkedin:
        where += f" AND NOT {_LINKEDIN_URL_SQL}"
    sql = f"SELECT COUNT(*) AS n FROM jobs WHERE {where}"
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        row = conn.execute(sql, list(_OPEN_DRAIN_STATUSES)).fetchone()
    return int(row["n"] or 0) if row else 0


def count_open_linkedin_estimate(
    *,
    path: Path | None = None,
    readonly: bool = True,
) -> int:
    """Open LinkedIn shells still waiting on the resolve session.

    Resolved (``apply_resolve_status`` ok / easy_apply / no_external) rows
    are not waiting, even if the listing URL is still LinkedIn.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return 0
    placeholders = ",".join("?" * len(_OPEN_DRAIN_STATUSES))
    sql = (
        f"SELECT COUNT(*) AS n FROM jobs "
        f"WHERE COALESCE(status, '') IN ({placeholders}) AND {_LINKEDIN_URL_SQL}"
        f" AND {_UNRESOLVED_URL_SQL} AND {_NOT_TERMINAL_RESOLVE_SQL}"
    )
    opener = connect_readonly if readonly else connect
    with opener(p) as conn:
        row = conn.execute(sql, list(_OPEN_DRAIN_STATUSES)).fetchone()
    return int(row["n"] or 0) if row else 0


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
        conn.execute(
            "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
        )
        conn.execute("DELETE FROM url_keys")
        if rows:
            conn.executemany(_UPSERT_SQL, rows)
            _insert_url_keys_for_jobs_conn(
                conn, [j for j in jobs if isinstance(j, dict) and j.get("id")]
            )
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
            # Poll merge uses this path — skip-URL must see new listing URLs
            # without a full url_keys rebuild / jobs hydrate.
            _insert_url_keys_for_jobs_conn(conn, to_upsert)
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
