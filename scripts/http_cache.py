#!/usr/bin/env python3
"""SQLite store for HTTP validators and listing fingerprints (WAL)."""
from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "http_cache.db"

TTL_SECONDS = 14 * 86400
MAX_ROWS = 200_000

_lock = threading.Lock()
_CONN_BY_KEY: dict[str, sqlite3.Connection] = {}
_INIT_DONE: set[str] = set()

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS http_cache (
    url TEXT PRIMARY KEY NOT NULL,
    etag TEXT,
    last_modified TEXT,
    body_hash TEXT,
    fingerprint TEXT,
    pending_fingerprint TEXT,
    etag_useless_streak INTEGER DEFAULT 0,
    disable_etag INTEGER DEFAULT 0,
    updated_at REAL NOT NULL,
    accessed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_http_cache_accessed ON http_cache(accessed_at);
CREATE TABLE IF NOT EXISTS detail_404 (
    url TEXT PRIMARY KEY NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0,
    first_at REAL NOT NULL,
    last_at REAL NOT NULL,
    cooldown_until REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_detail_404_cooldown ON detail_404(cooldown_until);
"""


def _db_key(path: Path) -> str:
    return str(path.resolve())


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _ensure_conn_unlocked(path: Path) -> sqlite3.Connection:
    key = _db_key(path)
    conn = _CONN_BY_KEY.get(key)
    if conn is None:
        conn = _connect(path)
        _CONN_BY_KEY[key] = conn
    if key not in _INIT_DONE:
        conn.executescript(_SCHEMA_SQL)
        conn.commit()
        _INIT_DONE.add(key)
    return conn


def init_db(path: Path | None = None) -> None:
    db = path or DEFAULT_DB_PATH
    with _lock:
        _ensure_conn_unlocked(db)


@contextmanager
def _db(path: Path | None = None):
    db = path or DEFAULT_DB_PATH
    with _lock:
        conn = _ensure_conn_unlocked(db)
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def normalize_url(url: str) -> str:
    return url.strip().split("#", 1)[0]


def body_hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()[:32]


def get_entry(url: str, *, path: Path | None = None) -> dict[str, Any] | None:
    key = normalize_url(url)
    with _db(path) as conn:
        row = conn.execute(
            "SELECT * FROM http_cache WHERE url = ?", (key,),
        ).fetchone()
    if row is None:
        return None
    return dict(row)


def set_pending_fingerprint(url: str, fp: str, *, path: Path | None = None) -> None:
    now = time.time()
    key = normalize_url(url)
    with _db(path) as conn:
        conn.execute(
            """
            INSERT INTO http_cache (url, pending_fingerprint, updated_at, accessed_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                pending_fingerprint=excluded.pending_fingerprint,
                updated_at=excluded.updated_at,
                accessed_at=excluded.accessed_at
            """,
            (key, fp, now, now),
        )
        _evict_if_needed(conn)


def promote_fingerprint(url: str, *, path: Path | None = None) -> None:
    """Move pending_fingerprint to fingerprint after successful ingest."""
    now = time.time()
    key = normalize_url(url)
    with _db(path) as conn:
        conn.execute(
            """
            UPDATE http_cache SET
                fingerprint = COALESCE(pending_fingerprint, fingerprint),
                pending_fingerprint = NULL,
                updated_at = ?,
                accessed_at = ?
            WHERE url = ?
            """,
            (now, now, key),
        )


def update_validators(
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
    body_hash_val: str | None = None,
    etag_useless_streak: int | None = None,
    disable_etag: bool | None = None,
    path: Path | None = None,
) -> None:
    now = time.time()
    key = normalize_url(url)
    with _db(path) as conn:
        row = conn.execute("SELECT * FROM http_cache WHERE url = ?", (key,)).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO http_cache
                (url, etag, last_modified, body_hash, etag_useless_streak, disable_etag, updated_at, accessed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key, etag, last_modified, body_hash_val,
                    etag_useless_streak or 0,
                    1 if disable_etag else 0,
                    now, now,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE http_cache SET
                    etag = COALESCE(?, etag),
                    last_modified = COALESCE(?, last_modified),
                    body_hash = COALESCE(?, body_hash),
                    etag_useless_streak = COALESCE(?, etag_useless_streak),
                    disable_etag = COALESCE(?, disable_etag),
                    updated_at = ?,
                    accessed_at = ?
                WHERE url = ?
                """,
                (
                    etag, last_modified, body_hash_val,
                    etag_useless_streak,
                    1 if disable_etag is True else (0 if disable_etag is False else None),
                    now, now, key,
                ),
            )
        _evict_if_needed(conn)


def _evict_if_needed(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM http_cache").fetchone()[0]
    if count <= MAX_ROWS:
        return
    cutoff = time.time() - TTL_SECONDS
    conn.execute("DELETE FROM http_cache WHERE accessed_at < ?", (cutoff,))
    count = conn.execute("SELECT COUNT(*) FROM http_cache").fetchone()[0]
    if count <= MAX_ROWS:
        return
    excess = count - MAX_ROWS
    conn.execute(
        """
        DELETE FROM http_cache WHERE url IN (
            SELECT url FROM http_cache ORDER BY accessed_at ASC LIMIT ?
        )
        """,
        (excess,),
    )


def clear_pending(url: str, *, path: Path | None = None) -> None:
    key = normalize_url(url)
    with _db(path) as conn:
        conn.execute(
            "UPDATE http_cache SET pending_fingerprint = NULL WHERE url = ?",
            (key,),
        )


# Detail-URL 404/400 circuit breaker (dead ATS posting probes).
DETAIL_404_THRESHOLD = 2
DETAIL_400_THRESHOLD = 1  # bad id / REF / SEO slug — deterministic
DETAIL_404_COOLDOWN_S = 7 * 86400


def should_skip_detail_404(url: str, *, path: Path | None = None, now: float | None = None) -> bool:
    """True when ``url`` is in an active detail-404 cooldown."""
    key = normalize_url(url)
    if not key:
        return False
    ts = time.time() if now is None else float(now)
    with _db(path) as conn:
        row = conn.execute(
            "SELECT cooldown_until FROM detail_404 WHERE url = ?", (key,),
        ).fetchone()
    if row is None:
        return False
    return float(row["cooldown_until"] or 0) > ts


def record_detail_404(
    url: str,
    *,
    path: Path | None = None,
    now: float | None = None,
    threshold: int = DETAIL_404_THRESHOLD,
    cooldown_s: int = DETAIL_404_COOLDOWN_S,
    status: int | None = None,
) -> dict[str, Any]:
    """Record a detail miss; open cooldown after ``threshold`` hits.

    Status 400 (bad posting id / REF / SEO slug) is deterministic — open the
    circuit on the first hit unless ``threshold`` is overridden.
    """
    key = normalize_url(url)
    ts = time.time() if now is None else float(now)
    if not key:
        return {"hits": 0, "cooldown_until": 0.0, "skipped": False}
    if status == 400 and threshold == DETAIL_404_THRESHOLD:
        threshold = DETAIL_400_THRESHOLD
    with _db(path) as conn:
        row = conn.execute("SELECT * FROM detail_404 WHERE url = ?", (key,)).fetchone()
        if row is None:
            hits = 1
            first_at = ts
            cooldown_until = ts + cooldown_s if hits >= threshold else 0.0
            conn.execute(
                """
                INSERT INTO detail_404 (url, hits, first_at, last_at, cooldown_until)
                VALUES (?, ?, ?, ?, ?)
                """,
                (key, hits, first_at, ts, cooldown_until),
            )
        else:
            hits = int(row["hits"] or 0) + 1
            first_at = float(row["first_at"] or ts)
            prev_cd = float(row["cooldown_until"] or 0)
            if prev_cd > ts:
                cooldown_until = prev_cd
            elif hits >= threshold:
                cooldown_until = ts + cooldown_s
            else:
                cooldown_until = 0.0
            conn.execute(
                """
                UPDATE detail_404 SET hits=?, last_at=?, cooldown_until=? WHERE url=?
                """,
                (hits, ts, cooldown_until, key),
            )
    return {
        "hits": hits,
        "cooldown_until": cooldown_until,
        "skipped": cooldown_until > ts,
    }


def clear_detail_404(url: str, *, path: Path | None = None) -> None:
    key = normalize_url(url)
    with _db(path) as conn:
        conn.execute("DELETE FROM detail_404 WHERE url = ?", (key,))
