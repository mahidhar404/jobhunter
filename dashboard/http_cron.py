"""GET/POST /api/cron* HTTP wiring. No fcntl.

URL contracts:
GET  /api/cron
POST /api/cron/toggle
POST /api/cron/schedule
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def try_handle_get(
    handler: Any,
    parts: list[str],
    *,
    find_job: Callable[[], dict | None],
    public_job: Callable[[dict], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts != ["api", "cron"]:
        return False
    if handler._reject_if_unauthenticated() or handler._reject_if_guest():
        return True
    try:
        job = find_job()
        if not job:
            handler._send_json({"error": "not found"}, 404)
        else:
            handler._send_json(public_job(job))
    except Exception as e:
        handler._send_json({"error": str(e)}, 500)
    return True


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """True when this path was handled. Owner-only writes."""
    if parts == ["api", "cron", "toggle"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_cron_toggle(payload)
        return True
    if parts == ["api", "cron", "schedule"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_cron_schedule(payload)
        return True
    return False
