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


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db(path: Path | None = None) -> None:
    db = path or DEFAULT_DB_PATH
    with _connect(db) as conn:
        conn.executescript(
            """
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
            """
        )
        conn.commit()


@contextmanager
def _db(path: Path | None = None):
    init_db(path or DEFAULT_DB_PATH)
    with _lock:
        conn = _connect(path or DEFAULT_DB_PATH)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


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
