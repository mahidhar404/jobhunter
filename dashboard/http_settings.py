"""GET/POST discovery + prune settings HTTP wiring. No fcntl.

URL contracts:
GET  /api/discover/settings
POST /api/discover/settings
GET  /api/prune/settings
POST /api/prune/settings
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def try_handle_get(
    handler: Any,
    parts: list[str],
    *,
    load_discovery: Callable[[], dict],
    load_prune: Callable[[], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts == ["api", "discover", "settings"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        handler._send_json(load_discovery())
        return True
    if parts == ["api", "prune", "settings"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        handler._send_json(load_prune())
        return True
    return False


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """True when this path was handled. Owner-only writes."""
    if parts == ["api", "discover", "settings"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_discover_settings(payload)
        return True
    if parts == ["api", "prune", "settings"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_prune_settings(payload)
        return True
    return False
