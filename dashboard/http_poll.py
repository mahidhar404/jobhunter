"""GET/POST /api/continuous-poll* HTTP wiring. No fcntl.

Status/activity GET is owner-or-loopback (guest rejected). Writes stay on
Handler methods. URL contracts:
GET  /api/continuous-poll
GET  /api/continuous-poll/sources
GET  /api/continuous-poll/activity?limit=
POST /api/continuous-poll/start
POST /api/continuous-poll/stop
POST /api/continuous-poll/sources
PATCH uses the same POST body as sources.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    status: Callable[[], dict],
    sources: Callable[[], dict],
    activity: Callable[..., dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts == ["api", "continuous-poll"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        try:
            handler._send_json(status())
        except Exception as e:
            handler._send_json({"error": str(e)}, 500)
        return True
    if parts == ["api", "continuous-poll", "sources"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        try:
            handler._send_json(sources())
        except Exception as e:
            handler._send_json({"error": str(e)}, 500)
        return True
    if parts == ["api", "continuous-poll", "activity"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        try:
            qs = parse_qs(getattr(parsed, "query", None) or "")
            limit_raw = (qs.get("limit") or ["80"])[0]
            try:
                limit = int(limit_raw)
            except (TypeError, ValueError):
                limit = 80
            handler._send_json(activity(limit=limit))
        except Exception as e:
            handler._send_json({"error": str(e)}, 500)
        return True
    return False


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """True when this path was handled. Owner-only writes."""
    if parts == ["api", "continuous-poll", "start"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_continuous_poll_start()
        return True
    if parts == ["api", "continuous-poll", "stop"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_continuous_poll_stop()
        return True
    if parts == ["api", "continuous-poll", "sources"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_continuous_poll_sources(payload)
        return True
    return False
