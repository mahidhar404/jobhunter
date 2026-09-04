"""GET/POST /api/discover* HTTP wiring. No fcntl.

Status GET is guest-safe; writes stay on Handler methods. URL contracts:
GET  /api/discover
POST /api/discover
POST /api/discover/abort
POST /api/discover/resolve-links
POST /api/discover/cleanup
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def try_handle_get(
    handler: Any,
    parts: list[str],
    *,
    guest_status: Callable[[], dict],
    owner_status: Callable[[], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts != ["api", "discover"]:
        return False
    if handler._reject_if_unauthenticated():
        return True
    if handler._request_is_guest():
        handler._send_json(guest_status())
        return True
    handler._send_json(owner_status())
    return True


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """True when this path was handled. Payload may be empty."""
    if parts == ["api", "discover"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_discover(payload)
        return True
    if parts == ["api", "discover", "abort"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_discover_abort(payload)
        return True
    if parts == ["api", "discover", "resolve-links"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        handler._handle_discover_resolve_links(payload)
        return True
    if parts == ["api", "discover", "cleanup"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        handler._handle_discover_cleanup(payload)
        return True
    return False
