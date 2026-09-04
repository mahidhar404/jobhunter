"""Discover↔continuous-poll pause file schema (extracted from server.py).

Pure helpers for the on-disk pause intent. Start/stop of the supervised poll
process stays in ``server`` (needs process + discovery state).
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Callable

_pause_lock = threading.Lock()


def default_pause() -> dict:
    return {"active": False, "restore": False}


def read_pause_file(path: Path) -> dict:
    """Load Discover↔poll pause intent from disk (survives dashboard restart)."""
    with _pause_lock:
        if not path.is_file():
            return default_pause()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return default_pause()
        if not isinstance(raw, dict):
            return default_pause()
        return {
            "active": bool(raw.get("active")),
            "restore": bool(raw.get("restore")),
            "paused_at": raw.get("paused_at"),
        }


def write_pause_file(
    path: Path,
    *,
    active: bool,
    restore: bool,
    now_iso: Callable[[], str],
    warn: Callable[[str], None] | None = None,
) -> dict:
    payload = {
        "active": bool(active),
        "restore": bool(restore),
        "paused_at": now_iso() if active else None,
    }
    with _pause_lock:
        try:
            if not active:
                path.unlink(missing_ok=True)
                return default_pause()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        except OSError as e:
            if warn:
                warn(f"warn: continuous poll discovery pause file: {e}")
    return {
        "active": bool(active),
        "restore": bool(restore),
        "paused_at": payload.get("paused_at"),
    }
