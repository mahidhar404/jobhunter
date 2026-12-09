"""Named list-filter favorites.

Portal scopes are ``user:<id>`` in ``user_portal.db``. The personal OmniDex
dashboard uses scope ``omnidex`` in the same database (one operator, not a
shared browser cookie).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from user_portal_db import connect_portal_db

MAX_PRESETS = 40
MAX_NAME = 64
MAX_SPEC_CHARS = 8000
OMNIDEX_SCOPE = "omnidex"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS filter_presets (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          scope TEXT NOT NULL,
          name TEXT NOT NULL,
          spec_json TEXT NOT NULL,
          is_default INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          UNIQUE(scope, name)
        )
        """
    )


def _scope(raw: str) -> str:
    text = str(raw or "").strip()
    if not text or len(text) > 80 or any(c in text for c in "\n\r\t"):
        raise ValueError("bad scope")
    return text


def list_store(scope: str, path: Path | None = None) -> dict[str, Any]:
    scope = _scope(scope)
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        rows = conn.execute(
            """
            SELECT name, spec_json, is_default, updated_at
            FROM filter_presets
            WHERE scope = ?
            ORDER BY id
            """,
            (scope,),
        ).fetchall()
    finally:
        conn.close()
    presets: list[dict[str, Any]] = []
    default_id = ""
    for row in rows:
        try:
            spec = json.loads(row["spec_json"])
        except (TypeError, ValueError):
            spec = {}
        if not isinstance(spec, dict):
            spec = {}
        client_id = str(spec.get("client_id") or "").strip() or row["name"]
        filters = spec.get("filters")
        if not isinstance(filters, dict):
            filters = {}
        presets.append(
            {
                "id": client_id,
                "name": row["name"],
                "filters": filters,
                "family": str(spec.get("family") or "open"),
                "builtin": False,
                "updated_at": row["updated_at"],
            }
        )
        if row["is_default"]:
            default_id = client_id
    return {
        "ok": True,
        "version": 1,
        "presets": presets,
        "default_id": default_id,
        "active_id": default_id,
        "restore": None,
    }


def replace_store(scope: str, store: dict | None, path: Path | None = None) -> dict[str, Any]:
    """Replace one scope's favorites. ``default_id`` empty means no filter is the default."""
    scope = _scope(scope)
    if not isinstance(store, dict):
        raise ValueError("expected an object")
    incoming = store.get("presets") or []
    if not isinstance(incoming, list):
        raise ValueError("presets must be a list")
    if len(incoming) > MAX_PRESETS:
        raise ValueError("too many presets")
    default_id = str(store.get("default_id") or "").strip()
    cleaned: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for item in incoming:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:MAX_NAME]
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        filters = item.get("filters") if isinstance(item.get("filters"), dict) else {}
        client_id = str(item.get("id") or "").strip()[:80] or name
        blob = {
            "client_id": client_id,
            "family": str(item.get("family") or "open")[:32],
            "filters": filters,
        }
        raw = json.dumps(blob, separators=(",", ":"), ensure_ascii=False)
        if len(raw) > MAX_SPEC_CHARS:
            raise ValueError("preset is too large")
        cleaned.append((name, raw, client_id))
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        conn.execute("BEGIN")
        conn.execute("DELETE FROM filter_presets WHERE scope = ?", (scope,))
        now = _now()
        default_row = None
        for name, raw, client_id in cleaned:
            is_def = 1 if default_id and client_id == default_id else 0
            if is_def:
                default_row = client_id
            conn.execute(
                """
                INSERT INTO filter_presets
                  (scope, name, spec_json, is_default, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (scope, name, raw, is_def, now, now),
            )
        if default_id and default_row is None:
            # Unknown default id means "no filter", not a bad request.
            pass
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()
    return list_store(scope, path)
