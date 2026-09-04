"""GET/POST /api/profile HTTP wiring. No fcntl.

Reads inject ``load_profile`` so server.py owns PROFILE_FILE. Writes stay on
Handler._handle_profile_update. URL contracts:
GET  /api/profile
POST /api/profile
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def try_handle_get(
    handler: Any,
    parts: list[str],
    *,
    load_profile: Callable[[], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts != ["api", "profile"]:
        return False
    if handler._reject_if_unauthenticated() or handler._reject_if_guest():
        return True
    handler._send_json(load_profile())
    return True


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """True when this path was handled. Owner-only write."""
    if parts != ["api", "profile"]:
        return False
    if handler._reject_if_not_owner():
        return True
    handler._handle_profile_update(payload)
    return True
