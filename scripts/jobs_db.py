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

try:
    import orjson
except ImportError:  # stdlib fallback keeps fingerprints correct without the wheel
    orjson = None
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
# Modest page cache; mmap disabled by default (multi-process WAL on SBC/SD
# storage risks SIGBUS/corruption with mmap_size > 0). Opt out of tuning via
# JOBHUNTER_SQLITE_TUNING=0; opt into mmap via JOBHUNTER_SQLITE_MMAP_BYTES.
_SQLITE_CACHE_KIB = 16384  # 16 MiB
_SQLITE_MMAP_BYTES = 0
_SQLITE_SYNCHRONOUS_ALLOWED = frozenset({"NORMAL", "FULL", "EXTRA"})
_SQLITE_SYNCHRONOUS_DEFAULT = "FULL"
# WAL high-water cap. A transaction may grow past this; the next checkpoint
# that resets the WAL truncates the file back down. PASSIVE alone does not.
_WAL_JOURNAL_SIZE_LIMIT_DEFAULT = 32 * 1024 * 1024


def sqlite_synchronous_mode() -> str:
    """SQLite ``PRAGMA synchronous`` mode for write connections.

    Defaults to ``FULL`` for power-loss durability in WAL mode.
    ``JOBHUNTER_SQLITE_SYNCHRONOUS`` accepts ``NORMAL``, ``FULL``, or ``EXTRA``;
    ``OFF`` and invalid values fall back to ``FULL``.
    """
    raw = (os.environ.get("JOBHUNTER_SQLITE_SYNCHRONOUS") or "").strip().upper()
    if raw in _SQLITE_SYNCHRONOUS_ALLOWED:
        return raw
    return _SQLITE_SYNCHRONOUS_DEFAULT


def sqlite_mmap_bytes() -> int:
    """Bytes for ``PRAGMA mmap_size``. Defaults to 0 (disabled) for WAL safety."""
    raw = (os.environ.get("JOBHUNTER_SQLITE_MMAP_BYTES") or "").strip()
    if raw:
        try:
            n = int(raw)
        except ValueError:
            n = -1
        if n >= 0:
            return n
    return _SQLITE_MMAP_BYTES


def wal_journal_size_limit() -> int:
    """Bytes to leave in the WAL after a resetting checkpoint.

    ``JOBHUNTER_WAL_SIZE_LIMIT`` overrides the 32 MiB default (tests use a
    small value). ``0`` or a bad value keeps the default.
    """
    raw = (os.environ.get("JOBHUNTER_WAL_SIZE_LIMIT") or "").strip()
    if raw:
        try:
            n = int(raw)
        except ValueError:
            n = 0
        if n >= 4096:
            return n
    return _WAL_JOURNAL_SIZE_LIMIT_DEFAULT


def _apply_io_pragmas(conn: sqlite3.Connection) -> None:
    """Best-effort cache/mmap and WAL size cap. A rejected pragma must not fail the connect."""
    if (os.environ.get("JOBHUNTER_SQLITE_TUNING") or "1").strip().lower() in (
        "0",
        "false",
        "no",
        "off",
    ):
        return
    for stmt in (
        f"PRAGMA cache_size=-{_SQLITE_CACHE_KIB}",
        f"PRAGMA mmap_size={sqlite_mmap_bytes()}",
        "PRAGMA temp_store=MEMORY",
        f"PRAGMA journal_size_limit={wal_journal_size_limit()}",
    ):
        try:
            conn.execute(stmt)
        except sqlite3.Error:
            pass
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

CREATE TABLE IF NOT EXISTS url_gen_events (
    generation INTEGER PRIMARY KEY NOT NULL,
    added_json TEXT NOT NULL DEFAULT '[]',
    removed_json TEXT NOT NULL DEFAULT '[]',
    invalidate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS slim_rev_events (
    revision INTEGER PRIMARY KEY NOT NULL,
    added_json TEXT NOT NULL DEFAULT '[]',
    replaced_json TEXT NOT NULL DEFAULT '[]',
    deleted_json TEXT NOT NULL DEFAULT '[]',
    invalidate INTEGER NOT NULL DEFAULT 0
);
"""

_URL_GEN_EVENTS_RETAIN = 512
_SLIM_REV_EVENTS_RETAIN = 512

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

def _initial_db_path() -> Path:
    """Honor JOBHUNTER_JOBS_DB so a local dashboard never opens prod jobs.db."""
    raw = (os.environ.get("JOBHUNTER_JOBS_DB") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return DEFAULT_DB_PATH


# Module-level path override (tests / dashboard can re-point).
_db_path: Path = _initial_db_path()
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
    _apply_io_pragmas(conn)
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
    conn.execute(f"PRAGMA synchronous={sqlite_synchronous_mode()}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_ms)}")
    _apply_io_pragmas(conn)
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

def _ensure_slim_rev_events(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS slim_rev_events ("
        "revision INTEGER PRIMARY KEY NOT NULL, "
        "added_json TEXT NOT NULL DEFAULT '[]', "
        "replaced_json TEXT NOT NULL DEFAULT '[]', "
        "deleted_json TEXT NOT NULL DEFAULT '[]', "
        "invalidate INTEGER NOT NULL DEFAULT 0)"
    )


def bump_revision(
    conn: sqlite3.Connection,
    *,
    slim_added: Iterable[dict] | None = None,
    slim_replaced: Iterable[dict] | None = None,
    slim_deleted: Iterable[str] | None = None,
    slim_invalidate: bool = False,
) -> int:
    """Bump meta.revision and optionally record cross-process slim merge delta."""
    cur = int(get_meta(conn, "revision", "0") or 0) + 1
    set_meta(conn, "revision", str(cur))
    has_slim = slim_invalidate or slim_added or slim_replaced or slim_deleted
    if has_slim:
        _ensure_slim_rev_events(conn)
        if slim_invalidate:
            conn.execute(
                "INSERT OR REPLACE INTO slim_rev_events "
                "(revision, added_json, replaced_json, deleted_json, invalidate) "
                "VALUES (?, '[]', '[]', '[]', 1)",
                (cur,),
            )
        else:
            add_list = [
                merge_slim_row_from_job(j)
                for j in (slim_added or [])
                if isinstance(j, dict) and j.get("id")
            ]
            rep_list = [
                merge_slim_row_from_job(j)
                for j in (slim_replaced or [])
                if isinstance(j, dict) and j.get("id")
            ]
            del_list = sorted({str(i) for i in (slim_deleted or []) if i})
            conn.execute(
                "INSERT OR REPLACE INTO slim_rev_events "
                "(revision, added_json, replaced_json, deleted_json, invalidate) "
                "VALUES (?, ?, ?, ?, 0)",
                (
                    cur,
                    _json_dumps(add_list),
                    _json_dumps(rep_list),
                    _json_dumps(del_list),
                ),
            )
        floor = max(0, cur - _SLIM_REV_EVENTS_RETAIN)
        conn.execute("DELETE FROM slim_rev_events WHERE revision < ?", (floor,))
    return cur


def fetch_slim_rev_events(
    from_rev: int,
    to_rev: int,
    *,
    path: Path | None = None,
    fast: bool = True,
) -> list[dict] | None:
    """Slim merge events for each revision in [from_rev, to_rev], or None if any gap."""
    if from_rev > to_rev:
        return []
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    opener = connect_readonly_hot if fast else connect_readonly
    with opener(p) as conn:
        _ensure_slim_rev_events(conn)
        rows = conn.execute(
            "SELECT revision, added_json, replaced_json, deleted_json, invalidate "
            "FROM slim_rev_events WHERE revision >= ? AND revision <= ? "
            "ORDER BY revision",
            (int(from_rev), int(to_rev)),
        ).fetchall()
    by_rev: dict[int, tuple] = {}
    for row in rows:
        by_rev[int(row[0])] = row
    out: list[dict] = []
    for r in range(int(from_rev), int(to_rev) + 1):
        if r not in by_rev:
            return None
        row = by_rev[r]
        if int(row[4] or 0):
            return None
        try:
            added = json.loads(row[1] or "[]")
            replaced = json.loads(row[2] or "[]")
            deleted = json.loads(row[3] or "[]")
        except json.JSONDecodeError:
            return None
        if not isinstance(added, list) or not isinstance(replaced, list):
            return None
        if not isinstance(deleted, list):
            return None
        out.append(
            {
                "revision": r,
                "added": [a for a in added if isinstance(a, dict)],
                "replaced": [a for a in replaced if isinstance(a, dict)],
                "deleted": [str(d) for d in deleted if d],
            }
        )
    return out


def _slim_rev_delta_for_batch(
    conn: sqlite3.Connection,
    job_list: list[dict],
) -> tuple[list[dict], list[dict]]:
    added: list[dict] = []
    replaced: list[dict] = []
    for job in job_list:
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        row = conn.execute(
            "SELECT id FROM jobs WHERE id = ?", (jid,)
        ).fetchone()
        slim = merge_slim_row_from_job(job)
        if row is None:
            added.append(slim)
        else:
            replaced.append(slim)
    return added, replaced


def get_url_generation(
    path: Path | None = None,
    *,
    readonly: bool = False,
    fast: bool = True,
) -> int | None:
    """URL-column generation stamp. Missing meta keeps legacy hash reuse in dedup."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    if fast or readonly:
        opener = connect_readonly_hot if fast else connect_readonly
    else:
        opener = connect
    conn = None
    try:
        conn = opener(p)
        raw = get_meta(conn, "url_generation", "")
        if raw == "":
            return None
        return int(raw or 0)
    except (TypeError, ValueError):
        return None
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("url_generation busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()


def _ensure_url_gen_events(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS url_gen_events ("
        "generation INTEGER PRIMARY KEY NOT NULL, "
        "added_json TEXT NOT NULL DEFAULT '[]', "
        "removed_json TEXT NOT NULL DEFAULT '[]', "
        "invalidate INTEGER NOT NULL DEFAULT 0)"
    )


def bump_url_generation(
    conn: sqlite3.Connection,
    *,
    added: Iterable[str] | None = None,
    removed: Iterable[str] | None = None,
    url_invalidate: bool = False,
) -> int:
    """Bump URL-column generation and record cross-process replay delta."""
    _ensure_url_gen_events(conn)
    cur = int(get_meta(conn, "url_generation", "0") or 0) + 1
    set_meta(conn, "url_generation", str(cur))
    if url_invalidate:
        conn.execute(
            "INSERT OR REPLACE INTO url_gen_events "
            "(generation, added_json, removed_json, invalidate) "
            "VALUES (?, '[]', '[]', 1)",
            (cur,),
        )
    else:
        add_list = sorted({str(k) for k in (added or []) if k})
        rem_list = sorted({str(k) for k in (removed or []) if k})
        conn.execute(
            "INSERT OR REPLACE INTO url_gen_events "
            "(generation, added_json, removed_json, invalidate) "
            "VALUES (?, ?, ?, 0)",
            (cur, _json_dumps(add_list), _json_dumps(rem_list)),
        )
    floor = max(0, cur - _URL_GEN_EVENTS_RETAIN)
    conn.execute("DELETE FROM url_gen_events WHERE generation < ?", (floor,))
    return cur


def fetch_url_gen_events(
    from_gen: int,
    to_gen: int,
    *,
    path: Path | None = None,
    fast: bool = True,
) -> list[dict] | None:
    """Events for each generation in [from_gen, to_gen], or None if any gap."""
    if from_gen > to_gen:
        return []
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    opener = connect_readonly_hot if fast else connect_readonly
    with opener(p) as conn:
        _ensure_url_gen_events(conn)
        rows = conn.execute(
            "SELECT generation, added_json, removed_json, invalidate "
            "FROM url_gen_events WHERE generation >= ? AND generation <= ? "
            "ORDER BY generation",
            (int(from_gen), int(to_gen)),
        ).fetchall()
    by_gen: dict[int, tuple] = {}
    for row in rows:
        by_gen[int(row[0])] = row
    out: list[dict] = []
    for g in range(int(from_gen), int(to_gen) + 1):
        if g not in by_gen:
            return None
        row = by_gen[g]
        if int(row[3] or 0):
            return None
        try:
            added = set(json.loads(row[1] or "[]"))
            removed = set(json.loads(row[2] or "[]"))
        except json.JSONDecodeError:
            return None
        out.append({"generation": g, "added": added, "removed": removed})
    return out


def _url_gen_delta_for_batch(
    conn: sqlite3.Connection,
    job_list: list[dict],
) -> tuple[set[str], set[str], bool]:
    inserted: list[dict] = []
    removed_jobs: list[dict] = []
    updated: list[dict] = []
    url_bump = False
    for job in job_list:
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        row = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (jid,)
        ).fetchone()
        if row is None:
            url_bump = True
            inserted.append(job)
            continue
        old = _payload_from_row(row)
        if not isinstance(old, dict):
            url_bump = True
            inserted.append(job)
            continue
        if _url_column_fingerprint(job) != _url_column_fingerprint(old):
            url_bump = True
            removed_jobs.append(old)
            updated.append(job)
    if not url_bump:
        return set(), set(), False
    try:
        from dedup_listings import compute_url_gen_delta

        added, removed = compute_url_gen_delta(
            inserted=inserted,
            removed_jobs=removed_jobs,
            updated_url_jobs=updated,
            deleted_ids=set(),
        )
        return added, removed, True
    except Exception:
        return set(), set(), True


def ensure_url_generation_initialized(*, path: Path | None = None) -> int | None:
    """Set ``meta.url_generation`` to 0 when absent (legacy DBs)."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    with transaction(p) as conn:
        if get_meta(conn, "url_generation", "") == "":
            set_meta(conn, "url_generation", "0")
        try:
            return int(get_meta(conn, "url_generation", "0") or 0)
        except (TypeError, ValueError):
            return None


def _url_column_fingerprint(job: dict) -> str:
    try:
        from dedup_listings import url_columns_fingerprint

        return url_columns_fingerprint(job)
    except Exception:
        return ""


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


_SEARCH_PREVIEW_CHARS = 2500

_JOB_SEARCH_DDL = (
    "CREATE TABLE IF NOT EXISTS job_search ("
    "id TEXT PRIMARY KEY NOT NULL, "
    "title TEXT NOT NULL DEFAULT '', "
    "company TEXT NOT NULL DEFAULT '', "
    "preview TEXT NOT NULL DEFAULT '')"
)
_JOB_SEARCH_FTS_DDL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS job_search_fts USING fts5("
    "id UNINDEXED, title, company, preview, tokenize = 'unicode61')"
)


def _search_preview_text(job: dict) -> str:
    raw = job.get("job_description") or ""
    if not isinstance(raw, str):
        return ""
    return raw[:_SEARCH_PREVIEW_CHARS]


def _rollback_savepoint(conn: sqlite3.Connection, name: str) -> None:
    try:
        conn.execute(f"ROLLBACK TO {name}")
        conn.execute(f"RELEASE {name}")
    except sqlite3.Error:
        pass


def _job_search_ready(conn: sqlite3.Connection) -> bool:
    """Create the title/company/preview index if this SQLite has FTS5.

    Failures roll back to a savepoint so a missing FTS build cannot abort
    the surrounding jobs write.
    """
    try:
        conn.execute("SAVEPOINT job_search_schema")
        conn.execute(_JOB_SEARCH_DDL)
        conn.execute(_JOB_SEARCH_FTS_DDL)
        conn.execute("RELEASE job_search_schema")
        return True
    except sqlite3.Error:
        _rollback_savepoint(conn, "job_search_schema")
        return False


def _upsert_search_rows(conn: sqlite3.Connection, rows: list[tuple]) -> None:
    for jid, title, company, preview in rows:
        conn.execute("DELETE FROM job_search WHERE id = ?", (jid,))
        conn.execute(
            "INSERT INTO job_search(id, title, company, preview) VALUES (?,?,?,?)",
            (jid, title, company, preview),
        )
        conn.execute("DELETE FROM job_search_fts WHERE id = ?", (jid,))
        conn.execute(
            "INSERT INTO job_search_fts(id, title, company, preview) VALUES (?,?,?,?)",
            (jid, title, company, preview),
        )


def _sync_job_search_conn(conn: sqlite3.Connection, jobs: Iterable[dict]) -> None:
    """Refresh index rows for jobs just written. No-op if FTS5 is unavailable."""
    if not _job_search_ready(conn):
        return
    rows: list[tuple] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        rows.append(
            (
                jid,
                str(job.get("title") or ""),
                str(job.get("company") or ""),
                _search_preview_text(job),
            )
        )
    if not rows:
        return
    try:
        conn.execute("SAVEPOINT job_search_sync")
        _upsert_search_rows(conn, rows)
        conn.execute("RELEASE job_search_sync")
    except sqlite3.Error:
        _rollback_savepoint(conn, "job_search_sync")


def _delete_job_search_ids(conn: sqlite3.Connection, ids: Iterable[str]) -> None:
    if not _job_search_ready(conn):
        return
    chunk = [str(i) for i in ids if i]
    if not chunk:
        return
    try:
        conn.execute("SAVEPOINT job_search_del")
        placeholders = ",".join("?" * len(chunk))
        conn.execute(
            f"DELETE FROM job_search WHERE id IN ({placeholders})",
            chunk,
        )
        conn.execute(
            f"DELETE FROM job_search_fts WHERE id IN ({placeholders})",
            chunk,
        )
        conn.execute("RELEASE job_search_del")
    except sqlite3.Error:
        _rollback_savepoint(conn, "job_search_del")


def _clear_job_search(conn: sqlite3.Connection) -> None:
    if not _job_search_ready(conn):
        return
    try:
        conn.execute("SAVEPOINT job_search_clear")
        conn.execute("DELETE FROM job_search")
        conn.execute("DELETE FROM job_search_fts")
        conn.execute("RELEASE job_search_clear")
    except sqlite3.Error:
        _rollback_savepoint(conn, "job_search_clear")


def _fts_match_token(tok: str) -> str | None:
    if not tok or not tok[0].isalnum():
        return None
    if any(c in tok for c in "\"'*():^"):
        return None
    return '"' + tok + '"'


def search_preview_tokens(
    tokens: list[str],
    *,
    timeout_s: float = 2.5,
    limit: int = 8000,
    path: Path | None = None,
) -> dict[str, list[str]] | None:
    """Substring search over the side index.

    Returns ``None`` when ``job_search`` is missing or its row count does not
    match ``jobs`` (caller keeps the payload scan until the index is warm).
    A finished side-table scan is complete for title/company/preview. If the
    deadline hits first, FTS5 token hits fill rows the scan did not reach.
    """
    cleaned: list[str] = []
    for raw in tokens or []:
        tok = str(raw or "").strip().lower()
        if tok and tok not in cleaned:
            cleaned.append(tok)
    hits: dict[str, list[str]] = {t: [] for t in cleaned}
    if not cleaned:
        return hits
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return None
    try:
        timeout = float(timeout_s)
    except (TypeError, ValueError):
        timeout = 2.5
    if timeout <= 0:
        timeout = 2.5
    try:
        max_scan = max(1, int(limit))
    except (TypeError, ValueError):
        max_scan = 8000
    conn = None
    try:
        conn = connect_readonly_hot(p)
        jobs_n = int(conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"])
        try:
            idx_n = int(
                conn.execute("SELECT COUNT(*) AS n FROM job_search").fetchone()["n"]
            )
        except sqlite3.OperationalError:
            return None
        if jobs_n != idx_n:
            return None
        deadline = time.monotonic() + timeout
        scanned = 0
        complete = True
        cur = conn.execute("SELECT id, title, company, preview FROM job_search")
        for row in cur:
            if scanned >= max_scan or time.monotonic() >= deadline:
                complete = False
                break
            scanned += 1
            jid = str(row["id"] or "").strip()
            if not jid:
                continue
            text = (
                f"{row['title'] or ''} {row['company'] or ''} {row['preview'] or ''}"
            ).lower()
            for tok in cleaned:
                if len(hits[tok]) >= max_scan:
                    continue
                if tok in text:
                    hits[tok].append(jid)
            if all(len(hits[tok]) >= max_scan for tok in cleaned):
                break
        if not complete:
            for tok in cleaned:
                if len(hits[tok]) >= max_scan:
                    continue
                match = _fts_match_token(tok)
                if not match:
                    continue
                try:
                    # LIMIT keeps a common token from returning every id.
                    # The index still holds every row; this is the response cap.
                    found = conn.execute(
                        "SELECT id FROM job_search_fts WHERE job_search_fts MATCH ? LIMIT ?",
                        (match, int(max_scan)),
                    ).fetchall()
                except sqlite3.OperationalError:
                    continue
                have = set(hits[tok])
                for frow in found:
                    if len(hits[tok]) >= max_scan:
                        break
                    fid = str(frow["id"] or "").strip()
                    if fid and fid not in have:
                        hits[tok].append(fid)
                        have.add(fid)
        return hits
    except Exception:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


_search_backfill_lock = threading.Lock()
_search_backfill_running = False


def _backfill_job_search_batch(limit: int = 300, *, path: Path | None = None) -> int:
    """Index jobs missing from job_search. Returns rows written (0 = caught up)."""
    with transaction(path) as conn:
        if not _job_search_ready(conn):
            return 0
        try:
            conn.execute("SAVEPOINT job_search_backfill")
            conn.execute(
                "DELETE FROM job_search WHERE id NOT IN (SELECT id FROM jobs)"
            )
            conn.execute(
                "DELETE FROM job_search_fts WHERE id NOT IN (SELECT id FROM jobs)"
            )
            missing = conn.execute(
                "SELECT id, COALESCE(title, ''), COALESCE(company, ''), "
                "substr(COALESCE(json_extract(payload_json, '$.job_description'), ''), 1, ?) "
                "FROM jobs WHERE id NOT IN (SELECT id FROM job_search) LIMIT ?",
                (_SEARCH_PREVIEW_CHARS, int(limit)),
            ).fetchall()
            _upsert_search_rows(conn, [(r[0], r[1], r[2], r[3] or "") for r in missing])
            conn.execute("RELEASE job_search_backfill")
            return len(missing)
        except sqlite3.Error:
            _rollback_savepoint(conn, "job_search_backfill")
            return 0


def _job_search_index_lag(path: Path | None = None) -> int:
    """Rows in ``jobs`` not yet mirrored in ``job_search`` (0 when caught up)."""
    try:
        with connect_readonly_hot(path) as conn:
            jobs_n = int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
            try:
                idx_n = int(
                    conn.execute("SELECT COUNT(*) FROM job_search").fetchone()[0]
                )
            except sqlite3.OperationalError:
                return jobs_n
            return max(0, jobs_n - idx_n)
    except Exception:
        return 0


def _backfill_job_search_loop() -> None:
    """Background warm until counts match or repeated write lock contention."""
    global _search_backfill_running
    try:
        zero_streak = 0
        batches = 0
        max_batches = 500
        while batches < max_batches:
            n = _backfill_job_search_batch(300)
            batches += 1
            if n > 0:
                zero_streak = 0
                time.sleep(0.02)
                continue
            zero_streak += 1
            if _job_search_index_lag() <= 0:
                break
            if zero_streak >= 25:
                break
            time.sleep(min(1.0, 0.1 * zero_streak))
    except Exception:
        pass
    finally:
        with _search_backfill_lock:
            _search_backfill_running = False


def kick_search_index_backfill() -> None:
    """Warm job_search in the background. Search keeps the scan until counts match."""
    global _search_backfill_running
    with _search_backfill_lock:
        if _search_backfill_running:
            return
        _search_backfill_running = True
    threading.Thread(
        target=_backfill_job_search_loop,
        name="job-search-index",
        daemon=True,
    ).start()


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
        added: set[str] = set()
        removed: set[str] = set()
        url_bump = False
        slim_added: list[dict] = []
        slim_replaced: list[dict] = []
        if bump:
            added, removed, url_bump = _url_gen_delta_for_batch(conn, job_list)
            slim_added, slim_replaced = _slim_rev_delta_for_batch(conn, job_list)
        conn.executemany(_UPSERT_SQL, rows)
        _insert_url_keys_for_jobs_conn(conn, job_list)
        _sync_job_search_conn(conn, job_list)
        if bump:
            bump_revision(
                conn,
                slim_added=slim_added,
                slim_replaced=slim_replaced,
            )
            if url_bump:
                bump_url_generation(conn, added=added, removed=removed)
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
        old_job = dict(job) if isinstance(job, dict) else {}
        url_fp_before = _url_column_fingerprint(job)
        for key, value in fields.items():
            if value is _UNSET:
                continue
            job[key] = value
        if set_updated_at and "updated_at" not in fields:
            job["updated_at"] = now_iso()
        conn.execute(_UPSERT_SQL, _row_tuple(job))
        _insert_url_keys_conn(conn, _url_keys_for_job(job))
        _sync_job_search_conn(conn, [job])
        bump_revision(conn, slim_replaced=[job])
        if _url_column_fingerprint(job) != url_fp_before:
            try:
                from dedup_listings import compute_url_gen_delta

                added, removed = compute_url_gen_delta(
                    updated_url_jobs=[job],
                    removed_jobs=[old_job],
                    deleted_ids=set(),
                )
                bump_url_generation(conn, added=added, removed=removed)
            except Exception:
                bump_url_generation(conn, url_invalidate=True)
        return job


# Sentinel so callers can clear a field to None explicitly vs skip.
_UNSET = object()


def delete_job(job_id: str, *, path: Path | None = None) -> bool:
    jid = str(job_id).strip()
    if not jid:
        return False
    with transaction(path) as conn:
        row = conn.execute(
            "SELECT payload_json FROM jobs WHERE id = ?", (jid,)
        ).fetchone()
        old = _payload_from_row(row) if row is not None else None
        cur = conn.execute("DELETE FROM jobs WHERE id = ?", (jid,))
        if cur.rowcount:
            _delete_job_search_ids(conn, [jid])
            bump_revision(conn, slim_deleted=[jid])
            try:
                from dedup_listings import compute_url_gen_delta

                removed_jobs = [old] if isinstance(old, dict) else []
                added, removed = compute_url_gen_delta(
                    removed_jobs=removed_jobs,
                    deleted_ids={jid},
                )
                bump_url_generation(conn, added=added, removed=removed)
            except Exception:
                bump_url_generation(conn, url_invalidate=True)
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
        removed_jobs: list[dict] = []
        for i in range(0, len(ids), 400):
            chunk = ids[i : i + 400]
            placeholders = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT payload_json FROM jobs WHERE id IN ({placeholders})",
                chunk,
            ).fetchall()
            for row in rows:
                old = _payload_from_row(row)
                if isinstance(old, dict):
                    removed_jobs.append(old)
        n = 0
        for i in range(0, len(ids), 400):
            chunk = ids[i : i + 400]
            placeholders = ",".join("?" * len(chunk))
            cur = conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                chunk,
            )
            n += int(cur.rowcount or 0)
            _delete_job_search_ids(conn, chunk)
        if n:
            bump_revision(conn, slim_deleted=ids)
            try:
                from dedup_listings import compute_url_gen_delta

                added, removed = compute_url_gen_delta(
                    removed_jobs=removed_jobs,
                    deleted_ids=set(ids),
                )
                bump_url_generation(conn, added=added, removed=removed)
            except Exception:
                bump_url_generation(conn, url_invalidate=True)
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
            _clear_job_search(conn)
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
                _delete_job_search_ids(conn, chunk)
        if n:
            bump_revision(conn, slim_invalidate=True)
            bump_url_generation(conn, url_invalidate=True)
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


def _stamp_payload_select(omit_job_description: bool = False) -> str:
    """Stamp SELECT. Page path drops the JD body before Python parses JSON."""
    if omit_job_description:
        return (
            "SELECT json_remove(payload_json, '$.job_description') "
            "AS payload_json, status FROM jobs"
        )
    return "SELECT payload_json, status FROM jobs"


# List/API chips: hot columns + the JSON fields the sidebar, filters, and
# slim_job_for_list read. Does not json_remove or parse the full payload.
# Dossier GET keeps ``get_job`` (full payload_json).
_CHIP_LIST_SELECT = """
SELECT
  id, company, title, status, location, source,
  date_posted, date_posted_fallback, date_posted_source,
  created_at, updated_at, apply_url, job_url, company_key,
  salary_min, salary_max, salary_min_fallback, salary_max_fallback,
  source_names_json,
  json_extract(payload_json, '$.region') AS region,
  json_extract(payload_json, '$.work_mode') AS work_mode,
  json_extract(payload_json, '$.work_mode_fallback') AS work_mode_fallback,
  json_extract(payload_json, '$.min_yoe') AS min_yoe,
  json_extract(payload_json, '$.min_yoe_fallback') AS min_yoe_fallback,
  json_extract(payload_json, '$.source_url') AS source_url,
  json_extract(payload_json, '$.needs_url') AS needs_url,
  json_extract(payload_json, '$.unresolved_apply_url') AS unresolved_apply_url,
  json_extract(payload_json, '$.easy_apply') AS easy_apply,
  json_extract(payload_json, '$.apply_kind') AS apply_kind,
  json_extract(payload_json, '$.jd_incomplete') AS jd_incomplete,
  json_extract(payload_json, '$.has_description') AS has_description,
  json_extract(payload_json, '$.multi_opening') AS multi_opening,
  json_extract(payload_json, '$.clearance') AS clearance,
  json_extract(payload_json, '$.us_person') AS us_person,
  json_extract(payload_json, '$.staffing_agency') AS staffing_agency,
  json_extract(payload_json, '$.c2c') AS c2c,
  json_extract(payload_json, '$.visa_sponsorship') AS visa_sponsorship,
  json_extract(payload_json, '$.closed_posting') AS closed_posting,
  json_extract(payload_json, '$.closed_posting_label') AS closed_posting_label,
  json_extract(payload_json, '$.deleted_reason') AS deleted_reason,
  json_extract(payload_json, '$.deleted_at') AS deleted_at,
  json_extract(payload_json, '$.deleted_reasons') AS deleted_reasons,
  json_extract(payload_json, '$.status_detail') AS status_detail,
  json_extract(payload_json, '$.resume_on_disk') AS resume_on_disk,
  json_extract(payload_json, '$.resume_path') AS resume_path,
  json_extract(payload_json, '$.skill_tags') AS skill_tags,
  json_extract(payload_json, '$.sources') AS sources,
  json_extract(payload_json, '$.alternate_urls') AS alternate_urls,
  json_extract(payload_json, '$.session_key') AS session_key,
  substr(COALESCE(json_extract(payload_json, '$.job_description'), ''), 1, 2000)
    AS job_description_head
FROM jobs
""".strip()

_CHIP_BOOL_KEYS = (
    "needs_url",
    "unresolved_apply_url",
    "easy_apply",
    "multi_opening",
    "clearance",
    "us_person",
    "staffing_agency",
    "c2c",
    "closed_posting",
    "jd_incomplete",
    "has_description",
    "resume_on_disk",
)
_CHIP_TEXT_KEYS = (
    "region",
    "work_mode",
    "work_mode_fallback",
    "source_url",
    "apply_kind",
    "visa_sponsorship",
    "closed_posting_label",
    "deleted_reason",
    "deleted_at",
    "status_detail",
    "resume_path",
    "session_key",
)
_CHIP_JSON_KEYS = (
    "deleted_reasons",
    "skill_tags",
    "sources",
    "alternate_urls",
)
_CHIP_NUM_KEYS = (
    "min_yoe",
    "min_yoe_fallback",
)


def _chip_flag(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("1", "true", "yes"):
            return True
        if low in ("0", "false", "no"):
            return False
        return None
    return bool(value)


def _chip_job_from_row(row: sqlite3.Row) -> dict | None:
    """List chip dict. No full payload parse. Preview head feeds JD stamps only."""
    try:
        jid = row["id"]
    except (KeyError, IndexError, TypeError):
        return None
    if not jid:
        return None
    job: dict[str, Any] = {
        "id": jid,
        "company": row["company"],
        "title": row["title"],
        "status": row["status"],
        "location": row["location"],
        "source": row["source"],
        "date_posted": row["date_posted"],
        "date_posted_fallback": row["date_posted_fallback"],
        "date_posted_source": row["date_posted_source"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "apply_url": row["apply_url"],
        "job_url": row["job_url"],
        "company_key": row["company_key"],
        "salary_min": row["salary_min"],
        "salary_max": row["salary_max"],
        "salary_min_fallback": row["salary_min_fallback"],
        "salary_max_fallback": row["salary_max_fallback"],
    }
    raw_names = row["source_names_json"]
    parsed_names = _coerce_json_field(raw_names)
    if isinstance(parsed_names, list):
        job["source_names"] = parsed_names
    for key in _CHIP_TEXT_KEYS:
        val = row[key]
        if isinstance(val, str) and val.strip():
            job[key] = val
        elif val not in (None, ""):
            job[key] = val
    for key in _CHIP_BOOL_KEYS:
        flag = _chip_flag(row[key])
        if flag is not None:
            job[key] = flag
    for key in _CHIP_NUM_KEYS:
        val = row[key]
        if val is None or val == "":
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            job[key] = val
            continue
        job[key] = int(num) if num.is_integer() else num
    for key in _CHIP_JSON_KEYS:
        parsed = _coerce_json_field(row[key])
        if parsed not in (None, "", [], {}):
            job[key] = parsed
    head = row["job_description_head"]
    if isinstance(head, str) and head.strip():
        job["job_description"] = head
    return job


def _json_include(job: dict, key: str, type_name: Any, value: Any) -> None:
    """Copy a JSON field onto ``job`` when the key exists in the payload."""
    if type_name is None:
        return
    kind = str(type_name)
    if kind == "null":
        job[key] = None
        return
    if kind == "true":
        job[key] = True
        return
    if kind == "false":
        job[key] = False
        return
    if kind in ("array", "object"):
        if isinstance(value, str):
            try:
                job[key] = json.loads(value)
            except json.JSONDecodeError:
                job[key] = value
        else:
            job[key] = value
        return
    if kind == "integer":
        try:
            job[key] = int(value)
        except (TypeError, ValueError):
            job[key] = value
        return
    if kind == "real":
        try:
            job[key] = float(value)
        except (TypeError, ValueError):
            job[key] = value
        return
    job[key] = value


_FILTER_JSON_FIELDS = (
    "region",
    "work_mode",
    "work_mode_fallback",
    "min_yoe",
    "min_yoe_fallback",
    "source_url",
    "needs_url",
    "unresolved_apply_url",
    "easy_apply",
    "apply_kind",
    "jd_incomplete",
    "has_description",
    "multi_opening",
    "clearance",
    "us_person",
    "staffing_agency",
    "c2c",
    "visa_sponsorship",
    "closed_posting",
    "deleted_reason",
    "status_detail",
)


def _filter_candidate_from_row(row: sqlite3.Row) -> dict:
    """Stamp fields for list-filter matching. No JD body."""
    job: dict[str, Any] = {
        "id": row["id"],
        "company": row["company"],
        "title": row["title"],
        "status": row["status"],
        "location": row["location"],
        "source": row["source"],
        "date_posted": row["date_posted"],
        "date_posted_fallback": row["date_posted_fallback"],
        "date_posted_source": row["date_posted_source"],
        "salary_min": row["salary_min"],
        "salary_max": row["salary_max"],
        "salary_min_fallback": row["salary_min_fallback"],
        "salary_max_fallback": row["salary_max_fallback"],
        "apply_url": row["apply_url"],
        "job_url": row["job_url"],
    }
    raw_names = row["source_names_json"]
    if isinstance(raw_names, str) and raw_names.strip():
        try:
            parsed = json.loads(raw_names)
        except json.JSONDecodeError:
            parsed = None
        if parsed is not None:
            job["source_names"] = parsed
    for key in _FILTER_JSON_FIELDS:
        _json_include(job, key, row[f"{key}_type"], row[key])
    _json_include(job, "sources", row["sources_type"], row["sources_json"])
    _json_include(
        job,
        "apply_url_resolution",
        row["apply_url_resolution_type"],
        row["apply_url_resolution_json"],
    )
    _json_include(
        job,
        "deleted_reasons",
        row["deleted_reasons_type"],
        row["deleted_reasons_json"],
    )
    state = row["job_description_state"]
    try:
        state_i = int(state)
    except (TypeError, ValueError):
        state_i = 0
    if state_i == 1:
        job["job_description"] = " "
    elif state_i == 2:
        job["job_description"] = ""
    return job


_FILTER_CANDIDATE_SQL = """
SELECT
  id, company, title, status, location, source,
  date_posted, date_posted_fallback, date_posted_source,
  salary_min, salary_max, salary_min_fallback, salary_max_fallback,
  apply_url, job_url, source_names_json,
  json_type(payload_json, '$.region') AS region_type,
  json_extract(payload_json, '$.region') AS region,
  json_type(payload_json, '$.work_mode') AS work_mode_type,
  json_extract(payload_json, '$.work_mode') AS work_mode,
  json_type(payload_json, '$.work_mode_fallback') AS work_mode_fallback_type,
  json_extract(payload_json, '$.work_mode_fallback') AS work_mode_fallback,
  json_type(payload_json, '$.min_yoe') AS min_yoe_type,
  json_extract(payload_json, '$.min_yoe') AS min_yoe,
  json_type(payload_json, '$.min_yoe_fallback') AS min_yoe_fallback_type,
  json_extract(payload_json, '$.min_yoe_fallback') AS min_yoe_fallback,
  json_type(payload_json, '$.source_url') AS source_url_type,
  json_extract(payload_json, '$.source_url') AS source_url,
  json_type(payload_json, '$.sources') AS sources_type,
  json_extract(payload_json, '$.sources') AS sources_json,
  json_type(payload_json, '$.needs_url') AS needs_url_type,
  json_extract(payload_json, '$.needs_url') AS needs_url,
  json_type(payload_json, '$.unresolved_apply_url') AS unresolved_apply_url_type,
  json_extract(payload_json, '$.unresolved_apply_url') AS unresolved_apply_url,
  json_type(payload_json, '$.easy_apply') AS easy_apply_type,
  json_extract(payload_json, '$.easy_apply') AS easy_apply,
  json_type(payload_json, '$.apply_kind') AS apply_kind_type,
  json_extract(payload_json, '$.apply_kind') AS apply_kind,
  json_type(payload_json, '$.apply_url_resolution') AS apply_url_resolution_type,
  json_extract(payload_json, '$.apply_url_resolution') AS apply_url_resolution_json,
  json_type(payload_json, '$.jd_incomplete') AS jd_incomplete_type,
  json_extract(payload_json, '$.jd_incomplete') AS jd_incomplete,
  json_type(payload_json, '$.has_description') AS has_description_type,
  json_extract(payload_json, '$.has_description') AS has_description,
  CASE
    WHEN json_type(payload_json, '$.job_description') IS NULL THEN 0
    WHEN length(trim(COALESCE(json_extract(payload_json, '$.job_description'), ''))) > 0 THEN 1
    ELSE 2
  END AS job_description_state,
  json_type(payload_json, '$.multi_opening') AS multi_opening_type,
  json_extract(payload_json, '$.multi_opening') AS multi_opening,
  json_type(payload_json, '$.clearance') AS clearance_type,
  json_extract(payload_json, '$.clearance') AS clearance,
  json_type(payload_json, '$.us_person') AS us_person_type,
  json_extract(payload_json, '$.us_person') AS us_person,
  json_type(payload_json, '$.staffing_agency') AS staffing_agency_type,
  json_extract(payload_json, '$.staffing_agency') AS staffing_agency,
  json_type(payload_json, '$.c2c') AS c2c_type,
  json_extract(payload_json, '$.c2c') AS c2c,
  json_type(payload_json, '$.visa_sponsorship') AS visa_sponsorship_type,
  json_extract(payload_json, '$.visa_sponsorship') AS visa_sponsorship,
  json_type(payload_json, '$.closed_posting') AS closed_posting_type,
  json_extract(payload_json, '$.closed_posting') AS closed_posting,
  json_type(payload_json, '$.deleted_reason') AS deleted_reason_type,
  json_extract(payload_json, '$.deleted_reason') AS deleted_reason,
  json_type(payload_json, '$.deleted_reasons') AS deleted_reasons_type,
  json_extract(payload_json, '$.deleted_reasons') AS deleted_reasons_json,
  json_type(payload_json, '$.status_detail') AS status_detail_type,
  json_extract(payload_json, '$.status_detail') AS status_detail
FROM jobs
"""


def list_filter_candidates(
    *,
    path: Path | None = None,
    queue: str | None = None,
    readonly: bool = True,
    fast: bool = True,
) -> list[dict]:
    """Queue rows as stamp dicts for list filters. No ``job_description`` body."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    where, params = _stamp_where(
        status=None,
        statuses=None,
        queue=queue,
        exclude_open_stubs=False,
    )
    sql = _FILTER_CANDIDATE_SQL + where + " ORDER BY created_at DESC, id ASC"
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
            raise JobsDbBusy("list_filter_candidates busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    return [_filter_candidate_from_row(row) for row in rows]


def list_open_near_dup_keys(
    *,
    path: Path | None = None,
    readonly: bool = True,
    fast: bool = True,
) -> list[dict]:
    """Open-queue identity columns for near-duplicate grouping. No JD body."""
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    where, params = _stamp_where(
        status=None,
        statuses=None,
        queue="open",
        exclude_open_stubs=False,
    )
    sql = (
        "SELECT id, company, title, status, company_key, apply_url, job_url, "
        "source, json_extract(payload_json, '$.needs_url') AS needs_url FROM jobs"
        + where
    )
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
            raise JobsDbBusy("list_open_near_dup_keys busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    out: list[dict] = []
    for row in rows:
        raw = row["needs_url"]
        if isinstance(raw, str):
            needs_flag = raw.strip().lower() in ("1", "true", "yes", "on")
        else:
            needs_flag = bool(raw) if raw is not None else False
        out.append(
            {
                "id": row["id"],
                "company": row["company"] or "",
                "title": row["title"] or "",
                "status": row["status"] or "",
                "company_key": row["company_key"] or "",
                "apply_url": row["apply_url"] or "",
                "job_url": row["job_url"] or "",
                "source": row["source"] or "",
                "needs_url": needs_flag,
            }
        )
    return out


def get_jobs_by_ids(
    ids: Iterable[str],
    *,
    path: Path | None = None,
    readonly: bool = True,
    fast: bool = True,
    omit_job_description: bool = False,
) -> list[dict]:
    """Hydrate payloads for ``ids``, in the given order."""
    wanted = [str(i) for i in ids if i]
    if not wanted:
        return []
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    opener = connect_readonly_hot if (readonly and fast) else (
        connect_readonly if readonly else connect
    )
    by_id: dict[str, dict] = {}
    conn = None
    try:
        conn = opener(p)
        base = _stamp_payload_select(omit_job_description)
        for start in range(0, len(wanted), 400):
            chunk = wanted[start : start + 400]
            placeholders = ",".join("?" * len(chunk))
            sql = base + f" WHERE id IN ({placeholders})"
            if readonly and fast:
                rows = _hot_fetchall(conn, sql, chunk)
            else:
                rows = conn.execute(sql, chunk).fetchall()
            for row in rows:
                job = _job_from_stamp_row(row)
                if not isinstance(job, dict):
                    continue
                jid = str(job.get("id") or "")
                if jid:
                    by_id[jid] = job
    except sqlite3.OperationalError as e:
        if fast and is_sqlite_busy(e):
            raise JobsDbBusy("get_jobs_by_ids busy") from e
        raise
    finally:
        if conn is not None:
            conn.close()
    return [by_id[i] for i in wanted if i in by_id]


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
    omit_job_description: bool = False,
    chips_only: bool = False,
) -> list[dict]:
    """Return job payloads for stamp lists.

    ``chips_only=True`` (GET /api/jobs page) selects hot columns and chip
    JSON fields. It does not ``json_remove`` or parse ``payload_json``.
    Dossier reads stay on ``get_job`` (full blob).

    ``omit_job_description=True`` drops ``job_description`` inside a full
    payload parse for callers that still need the rest of the blob.

    Optional status / statuses / exclude_statuses / queue for queue-scoped lists.
    Open uses ``exclude_statuses`` (unknown statuses map to Open) plus
    ``exclude_open_stubs``. ``exclude_deleted_reasons`` filters
    ``payload_json.deleted_reason`` for Deleted queue pages.
    ``live_first`` puts nest/deleted last (mixed first-page caseload).
    Hot path: ``readonly=True`` + ``fast=True`` → ~150ms busy timeout.
    """
    parse_row = _chip_job_from_row if chips_only else _job_from_stamp_row
    select_sql = (
        _CHIP_LIST_SELECT if chips_only else _stamp_payload_select(omit_job_description)
    )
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
        sql = select_sql + where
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
            job = parse_row(row)
            if job is not None:
                out.append(job)
        return out

    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    sql = select_sql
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
        job = parse_row(row)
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


def load_all_as_dict(
    *,
    path: Path | None = None,
    readonly: bool = False,
    omit_job_description: bool = False,
) -> dict:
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
        payload_expr = (
            "json_remove(payload_json, '$.job_description')"
            if omit_job_description
            else "payload_json"
        )
        rows = conn.execute(
            f"SELECT {payload_expr} AS payload_json FROM jobs "
            "ORDER BY created_at DESC, id ASC"
        ).fetchall()
    return {
        "jobs": [_payload_from_row(r) for r in rows],
        "revision": revision,
    }


_MERGE_SLIM_SELECT = """
    id, source, status, company, title, location,
    apply_url, job_url, date_posted, created_at, company_key,
    json_extract(payload_json, '$.source_url') AS source_url,
    json_extract(payload_json, '$.alternate_urls') AS alternate_urls,
    json_extract(payload_json, '$.posting_key') AS posting_key,
    json_extract(payload_json, '$.deleted_reason') AS deleted_reason,
    json_extract(payload_json, '$.related_listing_ids') AS related_listing_ids,
    json_extract(payload_json, '$.job_url_direct') AS job_url_direct,
    json_extract(payload_json, '$.discovery_url') AS discovery_url,
    json_extract(payload_json, '$.application_url') AS application_url,
    json_extract(payload_json, '$.needs_url') AS needs_url
"""


def _merge_slim_from_sql_row(row: sqlite3.Row | Any) -> dict:
    """One identity row for discovery merge (no job_description)."""
    alt = row["alternate_urls"]
    rel = row["related_listing_ids"]
    if isinstance(alt, str) and alt.strip():
        try:
            alt = json.loads(alt)
        except json.JSONDecodeError:
            alt = []
    if not isinstance(alt, list):
        alt = []
    if isinstance(rel, str) and rel.strip():
        try:
            rel = json.loads(rel)
        except json.JSONDecodeError:
            rel = None
    if not isinstance(rel, list):
        rel = None
    job = {
        "id": row["id"],
        "source": row["source"],
        "status": row["status"],
        "company": row["company"],
        "title": row["title"],
        "location": row["location"],
        "apply_url": row["apply_url"],
        "job_url": row["job_url"],
        "date_posted": row["date_posted"],
        "created_at": row["created_at"],
        "company_key": row["company_key"],
        "source_url": row["source_url"],
        "alternate_urls": alt,
        "posting_key": row["posting_key"],
        "deleted_reason": row["deleted_reason"],
        "job_url_direct": row["job_url_direct"],
        "discovery_url": row["discovery_url"],
        "application_url": row["application_url"],
        "_merge_slim": True,
        "_rel_before": list(rel) if rel else None,
    }
    if rel:
        job["related_listing_ids"] = list(rel)
    needs = row["needs_url"]
    if needs in (1, "1", "true", "True"):
        job["needs_url"] = True
    return job


def merge_slim_row_from_job(job: dict) -> dict:
    """Slim merge identity from a full or slim job dict (for revision deltas)."""
    alt = job.get("alternate_urls")
    if isinstance(alt, str) and alt.strip():
        try:
            alt = json.loads(alt)
        except json.JSONDecodeError:
            alt = []
    if not isinstance(alt, list):
        alt = list(alt) if alt else []
    rel = job.get("related_listing_ids")
    if rel is None and job.get("_rel_before"):
        rel = job.get("_rel_before")
    if isinstance(rel, str) and rel.strip():
        try:
            rel = json.loads(rel)
        except json.JSONDecodeError:
            rel = None
    if not isinstance(rel, list):
        rel = None
    slim = {
        "id": job.get("id"),
        "source": job.get("source"),
        "status": job.get("status"),
        "company": job.get("company"),
        "title": job.get("title"),
        "location": job.get("location"),
        "apply_url": job.get("apply_url"),
        "job_url": job.get("job_url"),
        "date_posted": job.get("date_posted"),
        "created_at": job.get("created_at"),
        "company_key": job.get("company_key"),
        "source_url": job.get("source_url"),
        "alternate_urls": list(alt),
        "posting_key": job.get("posting_key"),
        "deleted_reason": job.get("deleted_reason"),
        "job_url_direct": job.get("job_url_direct"),
        "discovery_url": job.get("discovery_url"),
        "application_url": job.get("application_url"),
        "_merge_slim": True,
        "_rel_before": list(rel) if rel else None,
    }
    if rel:
        slim["related_listing_ids"] = list(rel)
    if job.get("needs_url") in (1, True, "1", "true", "True"):
        slim["needs_url"] = True
    return slim


def load_merge_slim_jobs(*, path: Path | None = None) -> list[dict]:
    """Identity rows for discovery merge. No job_description payloads.

    Order matches ``load_all_as_dict`` (created_at DESC, id ASC) so first-wins
    identity matches stay the same. Each dict is marked ``_merge_slim``.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return []
    sql = f"SELECT {_MERGE_SLIM_SELECT} FROM jobs ORDER BY created_at DESC, id ASC"
    with connect_readonly(p) as conn:
        rows = conn.execute(sql).fetchall()
    return [_merge_slim_from_sql_row(row) for row in rows]


def apply_merge_writes(
    upserts: list[dict],
    deletes: list[str],
    before_fp: dict[str, str] | None = None,
    *,
    path: Path | None = None,
) -> dict:
    """Upsert touched jobs and delete dropped ids in one transaction.

    ``before_fp`` is the fingerprint from when an existing row was hydrated.
    A mismatch means another writer changed it and this merge must not clobber.
    """
    clean: list[dict] = []
    for job in upserts:
        if not isinstance(job, dict):
            continue
        payload = {k: v for k, v in job.items() if not str(k).startswith("_")}
        if payload.get("id"):
            clean.append(payload)
    drop = []
    seen: set[str] = set()
    for raw in deletes:
        jid = str(raw or "").strip()
        if jid and jid not in seen:
            seen.add(jid)
            drop.append(jid)
    fps = before_fp or {}
    inserted: list[dict] = []
    url_edited: list[tuple[dict, dict]] = []
    deleted_jobs: list[dict] = []
    with transaction(path) as conn:
        check_ids = [jid for jid in fps if jid]
        if check_ids:
            for start in range(0, len(check_ids), 400):
                chunk = check_ids[start : start + 400]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT id, payload_json FROM jobs WHERE id IN ({placeholders})",
                    chunk,
                ).fetchall()
                current: dict[str, str] = {}
                for row in rows:
                    try:
                        payload = json.loads(row[1])
                    except (TypeError, json.JSONDecodeError):
                        payload = None
                    if isinstance(payload, dict):
                        current[str(row[0])] = _fingerprint(payload)
                for jid in chunk:
                    if fps.get(jid) != current.get(jid):
                        raise RuntimeError(
                            f"jobs merge conflict on id={jid!r}: "
                            "row changed since hydrate"
                        )
        if clean:
            try:
                from dedup_listings import url_columns_fingerprint
            except Exception:
                url_columns_fingerprint = None  # type: ignore[assignment,misc]
            if url_columns_fingerprint is not None:
                for j in clean:
                    jid = str(j.get("id") or "").strip()
                    if not jid:
                        continue
                    row = conn.execute(
                        "SELECT payload_json FROM jobs WHERE id = ?",
                        (jid,),
                    ).fetchone()
                    if row is None:
                        inserted.append(j)
                        continue
                    try:
                        old = json.loads(row[0])
                    except (TypeError, json.JSONDecodeError):
                        inserted.append(j)
                        continue
                    if not isinstance(old, dict):
                        inserted.append(j)
                        continue
                    if url_columns_fingerprint(j) != url_columns_fingerprint(old):
                        url_edited.append((old, j))
                        inserted.clear()
                        break
        if drop:
            for start in range(0, len(drop), 400):
                chunk = drop[start : start + 400]
                placeholders = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT payload_json FROM jobs WHERE id IN ({placeholders})",
                    chunk,
                ).fetchall()
                for row in rows:
                    try:
                        payload = json.loads(row[0])
                    except (TypeError, json.JSONDecodeError):
                        payload = None
                    if isinstance(payload, dict):
                        deleted_jobs.append(payload)
        if clean:
            conn.executemany(_UPSERT_SQL, [_row_tuple(j) for j in clean])
            _insert_url_keys_for_jobs_conn(conn, clean)
            _sync_job_search_conn(conn, clean)
        for start in range(0, len(drop), 400):
            chunk = drop[start : start + 400]
            placeholders = ",".join("?" * len(chunk))
            conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                chunk,
            )
            _delete_job_search_ids(conn, chunk)
        if clean or drop:
            ins_ids = {str(j.get("id") or "").strip() for j in inserted}
            slim_rep = [j for j in clean if str(j.get("id") or "").strip() not in ins_ids]
            rev = bump_revision(
                conn,
                slim_added=inserted,
                slim_replaced=slim_rep,
                slim_deleted=drop,
            )
            if drop or url_edited or inserted:
                try:
                    from dedup_listings import compute_url_gen_delta

                    removed_merge = list(deleted_jobs)
                    updated_url: list[dict] = []
                    for old, new in url_edited:
                        removed_merge.append(old)
                        updated_url.append(new)
                    added, removed = compute_url_gen_delta(
                        inserted=inserted,
                        removed_jobs=removed_merge,
                        updated_url_jobs=updated_url,
                        deleted_ids=set(drop),
                    )
                    bump_url_generation(conn, added=added, removed=removed)
                except Exception:
                    bump_url_generation(conn, url_invalidate=True)
        else:
            rev = int(get_meta(conn, "revision", "0") or 0)
    if clean or drop:
        try:
            from dedup_listings import punch_existing_url_cache_after_merge

            removed: list[dict] = list(deleted_jobs)
            updated_url: list[dict] = []
            for old, new in url_edited:
                removed.append(old)
                updated_url.append(new)
            punch_existing_url_cache_after_merge(
                rev,
                inserted,
                invalidate=False,
                removed_jobs=removed or None,
                updated_url_jobs=updated_url or None,
                deleted_ids=set(drop),
            )
        except Exception:
            pass
    return {"upserted": len(clean), "deleted": len(drop), "revision": rev}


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
    "NOT IN ('ok', 'easy_apply', 'no_external', 'closed_posting')"
)
_URL_COLUMN_SQL = (
    "SELECT job_url, apply_url, "
    "COALESCE(json_extract(payload_json, '$.source_url'), '') AS source_url, "
    "json_extract(payload_json, '$.alternate_urls') AS alternate_urls, "
    "COALESCE(json_extract(payload_json, '$.posting_key'), '') AS posting_key "
    "FROM jobs"
)
_URL_COLUMN_ID_SQL = (
    "SELECT id, job_url, apply_url, "
    "COALESCE(json_extract(payload_json, '$.source_url'), '') AS source_url, "
    "json_extract(payload_json, '$.alternate_urls') AS alternate_urls, "
    "COALESCE(json_extract(payload_json, '$.posting_key'), '') AS posting_key "
    "FROM jobs"
)


def _yield_url_column_row(row) -> dict[str, Any]:
    alts = _coerce_json_field(row["alternate_urls"])
    return {
        "job_url": row["job_url"] or "",
        "apply_url": row["apply_url"] or "",
        "source_url": row["source_url"] or "",
        "alternate_urls": alts if isinstance(alts, list) else [],
        "posting_key": row["posting_key"] or "",
    }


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
            yield _yield_url_column_row(row)


def iter_jobs_sharing_raw_urls(
    urls: list[str],
    *,
    exclude_ids: set[str] | frozenset[str] | None = None,
    path: Path | None = None,
    readonly: bool = True,
) -> Iterator[dict[str, Any]]:
    """URL-column dicts for live rows that may still own keys from ``urls``."""
    raw = [str(u or "").strip() for u in urls if str(u or "").strip()]
    if not raw:
        return
    excl = {str(i) for i in (exclude_ids or ()) if i}
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return
    opener = connect_readonly if readonly else connect
    placeholders = ",".join("?" * len(raw))
    clauses = [
        f"job_url IN ({placeholders})",
        f"apply_url IN ({placeholders})",
        f"COALESCE(json_extract(payload_json, '$.source_url'), '') IN ({placeholders})",
    ]
    sql = (
        f"SELECT id, job_url, apply_url, "
        f"COALESCE(json_extract(payload_json, '$.source_url'), '') AS source_url, "
        f"json_extract(payload_json, '$.alternate_urls') AS alternate_urls, "
        f"COALESCE(json_extract(payload_json, '$.posting_key'), '') AS posting_key "
        f"FROM jobs WHERE ({' OR '.join(clauses)})"
    )
    params: list[str] = list(raw) * len(clauses)
    with opener(p) as conn:
        for row in conn.execute(sql, params):
            jid = str(row["id"] or "")
            if jid and jid in excl:
                continue
            yield _yield_url_column_row(row)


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
        # connect() is autocommit: without BEGIN every key is its own fsync'd commit.
        conn.execute("BEGIN IMMEDIATE")
        try:
            for i in range(0, len(rows), 400):
                chunk = rows[i : i + 400]
                conn.executemany(
                    "INSERT OR IGNORE INTO url_keys(key) VALUES (?)",
                    chunk,
                )
                n += len(chunk)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return n


def replace_url_keys(keys: Iterable[str], *, path: Path | None = None) -> tuple[int, int]:
    """Make ``url_keys`` equal ``keys``, writing only the diff in one transaction.

    Keys are staged in a TEMP table (``temp_store=MEMORY``), so readers keep the
    full old set until COMMIT. Returns ``(added, removed)``.
    """
    p = Path(path) if path is not None else _db_path
    if not db_file_exists(p):
        return (0, 0)
    with connect(p) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS url_keys (key TEXT PRIMARY KEY NOT NULL)"
        )
        conn.execute(
            "CREATE TEMP TABLE IF NOT EXISTS url_keys_next "
            "(key TEXT PRIMARY KEY NOT NULL)"
        )
        try:
            conn.execute("DELETE FROM temp.url_keys_next")
            conn.execute("BEGIN")
            try:
                batch: list[tuple[str]] = []
                for k in keys:
                    if not k:
                        continue
                    batch.append((str(k),))
                    if len(batch) >= 2000:
                        conn.executemany(
                            "INSERT OR IGNORE INTO temp.url_keys_next(key) VALUES (?)",
                            batch,
                        )
                        batch.clear()
                if batch:
                    conn.executemany(
                        "INSERT OR IGNORE INTO temp.url_keys_next(key) VALUES (?)",
                        batch,
                    )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("BEGIN IMMEDIATE")
            try:
                removed = conn.execute(
                    "DELETE FROM url_keys WHERE key NOT IN "
                    "(SELECT key FROM temp.url_keys_next)"
                ).rowcount
                added = conn.execute(
                    "INSERT OR IGNORE INTO url_keys(key) "
                    "SELECT key FROM temp.url_keys_next"
                ).rowcount
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.execute("DROP TABLE IF EXISTS temp.url_keys_next")
    return (int(added or 0), int(removed or 0))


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
        _clear_job_search(conn)
        kept = [j for j in jobs if isinstance(j, dict) and j.get("id")]
        if rows:
            conn.executemany(_UPSERT_SQL, rows)
            _insert_url_keys_for_jobs_conn(conn, kept)
            _sync_job_search_conn(conn, kept)
        if revision is None:
            bump_revision(conn, slim_invalidate=True)
        else:
            set_meta(conn, "revision", str(int(revision)))
        if rows:
            bump_url_generation(conn, url_invalidate=True)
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
        rows: list = []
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
        payload_by_id: dict[str, dict] = {}
        if touched:
            for row in rows:
                payload = _payload_from_row(row)
                if isinstance(payload, dict):
                    payload_by_id[str(row[0])] = payload
        url_bump = bool(to_delete)
        inserted: list[dict] = []
        removed_jobs: list[dict] = []
        updated_url: list[dict] = []
        if to_delete:
            for jid in to_delete:
                old = payload_by_id.get(jid)
                if isinstance(old, dict):
                    removed_jobs.append(old)
        if to_upsert and not url_bump:
            for job in to_upsert:
                jid = str(job.get("id") or "").strip()
                if not jid:
                    continue
                if jid not in before_by_id:
                    url_bump = True
                    inserted.append(job)
                    continue
                old = payload_by_id.get(jid)
                if not isinstance(old, dict):
                    url_bump = True
                    inserted.append(job)
                    continue
                if _url_column_fingerprint(job) != _url_column_fingerprint(old):
                    url_bump = True
                    removed_jobs.append(old)
                    updated_url.append(job)
        elif to_upsert:
            for job in to_upsert:
                jid = str(job.get("id") or "").strip()
                if not jid:
                    continue
                if jid not in before_by_id:
                    inserted.append(job)
                else:
                    old = payload_by_id.get(jid)
                    if isinstance(old, dict) and _url_column_fingerprint(job) != _url_column_fingerprint(
                        old
                    ):
                        removed_jobs.append(old)
                        updated_url.append(job)
        if to_upsert:
            conn.executemany(_UPSERT_SQL, [_row_tuple(j) for j in to_upsert])
            # Poll merge uses this path — skip-URL must see new listing URLs
            # without a full url_keys rebuild / jobs hydrate.
            _insert_url_keys_for_jobs_conn(conn, to_upsert)
            _sync_job_search_conn(conn, to_upsert)
        for i in range(0, len(to_delete), 400):
            chunk = to_delete[i : i + 400]
            if not chunk:
                continue
            placeholders = ",".join("?" * len(chunk))
            conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})",
                chunk,
            )
            _delete_job_search_ids(conn, chunk)
        if to_upsert or to_delete:
            ins_ids = {str(j.get("id") or "").strip() for j in inserted}
            slim_rep = [
                j
                for j in to_upsert
                if str(j.get("id") or "").strip() not in ins_ids
            ]
            rev = bump_revision(
                conn,
                slim_added=inserted,
                slim_replaced=slim_rep,
                slim_deleted=to_delete,
            )
            if url_bump:
                try:
                    from dedup_listings import compute_url_gen_delta

                    added, removed = compute_url_gen_delta(
                        inserted=inserted,
                        removed_jobs=removed_jobs,
                        updated_url_jobs=updated_url,
                        deleted_ids=set(to_delete),
                    )
                    bump_url_generation(conn, added=added, removed=removed)
                except Exception:
                    bump_url_generation(conn, url_invalidate=True)
        else:
            rev = int(get_meta(conn, "revision", "0") or 0)
    return {
        "upserted": len(to_upsert),
        "deleted": len(to_delete),
        "revision": rev,
        "total": new_n,
    }


def _fingerprint(job: dict) -> str:
    """Canonical JSON for RMW equality. orjson sort-keys matches stdlib dumps."""
    if orjson is not None:
        try:
            return orjson.dumps(
                job,
                option=orjson.OPT_SORT_KEYS | orjson.OPT_NON_STR_KEYS,
            ).decode()
        except (TypeError, ValueError):
            pass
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
