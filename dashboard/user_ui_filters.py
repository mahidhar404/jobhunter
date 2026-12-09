"""Last-used /portal list filters, one small JSON blob per user in ``user_portal.db``.

Shipped inside ``/api/u/auth/me`` so the list restores before the first render
without another request. Sign-out keeps the row; only a new save replaces it.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from user_portal_db import connect_portal_db

MAX_FILTERS_CHARS = 4000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_ui_filters (
          user_id INTEGER PRIMARY KEY,
          filters_json TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )
        """
    )


def clean_filters(raw: Any) -> dict[str, Any]:
    """Validate a client blob: a JSON object no larger than ``MAX_FILTERS_CHARS``."""
    if not isinstance(raw, dict):
        raise ValueError("filters must be an object")
    text = json.dumps(raw, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    if len(text) > MAX_FILTERS_CHARS:
        raise ValueError("filters are too large")
    return json.loads(text)


def get_ui_filters(user_id: int, path: Path | None = None) -> dict[str, Any] | None:
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        row = conn.execute(
            "SELECT filters_json FROM user_ui_filters WHERE user_id = ?", (int(user_id),)
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    try:
        data = json.loads(row["filters_json"])
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def set_ui_filters(user_id: int, raw: Any, path: Path | None = None) -> dict[str, Any]:
    filters = clean_filters(raw)
    text = json.dumps(filters, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO user_ui_filters (user_id, filters_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
              filters_json = excluded.filters_json,
              updated_at = excluded.updated_at
            """,
            (int(user_id), text, _now()),
        )
        conn.commit()
    finally:
        conn.close()
    return filters


def filters_digest(filters: dict[str, Any] | None) -> str:
    """Short stable digest for the /me ETag; ``0`` when nothing is saved."""
    if not filters:
        return "0"
    text = json.dumps(filters, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    return hashlib.blake2b(text.encode("utf-8"), digest_size=4).hexdigest()
