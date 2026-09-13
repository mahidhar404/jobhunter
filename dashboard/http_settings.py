"""GET/POST discovery + prune settings HTTP wiring. No fcntl.

URL contracts:
GET  /api/discover/settings
POST /api/discover/settings
GET  /api/prune/settings
POST /api/prune/settings
"""

from __future__ import annotations

import json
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


def try_handle_cron_get(
    handler: Any,
    parts: list[str],
    *,
    find_job: Callable[[], dict | None],
    public_job: Callable[[dict], dict],
) -> bool:
    """GET /api/cron. True when handled."""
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


def try_handle_cron_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """POST /api/cron/toggle|schedule. True when handled."""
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


def try_handle_profile_get(
    handler: Any,
    parts: list[str],
    *,
    load_profile: Callable[[], dict],
) -> bool:
    """GET /api/profile. True when handled."""
    if parts != ["api", "profile"]:
        return False
    if handler._reject_if_unauthenticated() or handler._reject_if_guest():
        return True
    handler._send_json(load_profile())
    return True


def try_handle_profile_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """POST /api/profile. True when handled."""
    if parts != ["api", "profile"]:
        return False
    if handler._reject_if_not_owner():
        return True
    handler._handle_profile_update(payload)
    return True


# --- Handler bodies (bound onto Handler in server.py) ---
# First argument is the Handler instance (`self`).

def _handle_profile_update(self, payload):
    if not isinstance(payload, dict):
        self._send_json({"error": "expected a JSON object"}, 400)
        return
    PROFILE_FILE.write_text(json.dumps(payload, indent=2))
    self._send_json({"ok": True})

def _handle_discover_settings(self, payload=None):
    try:
        settings = save_discovery_settings(
            payload if isinstance(payload, dict) else {}
        )
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    self._send_json({"ok": True, **settings})

def _handle_prune_settings(self, payload=None):
    try:
        settings = save_prune_settings(payload if isinstance(payload, dict) else {})
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    self._send_json({"ok": True, **settings})

def _handle_cron_toggle(self, payload):
    enable = bool(payload.get("enable"))
    try:
        # OpenClaw-free: persist to local scheduler settings; the in-process
        # DiscoveryScheduler re-reads them each tick, so this takes effect
        # without a restart.
        scheduler_mod.write_settings(enabled=enable)
        updated = _find_cron_job()
        self._send_json({"ok": True, "enabled": enable, "job": _cron_job_public(updated)})
    except Exception as e:
        self._send_json({"error": str(e)}, 500)

def _handle_cron_schedule(self, payload):
    """Update job-hunter-daily cron wall-clock time (keeps daily * * *)."""
    payload = payload or {}
    hour = payload.get("hour")
    minute = payload.get("minute")
    time_raw = payload.get("time")
    if time_raw is not None and (hour is None or minute is None):
        try:
            parts = str(time_raw).strip().split(":")
            hour = int(parts[0])
            minute = int(parts[1]) if len(parts) > 1 else 0
        except (ValueError, IndexError):
            self._send_json({"error": "time must be HH:MM"}, 400)
            return
    try:
        hour = int(hour if hour is not None else 9)
        minute = int(minute if minute is not None else 0)
    except (TypeError, ValueError):
        self._send_json({"error": "hour/minute must be integers"}, 400)
        return
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        self._send_json({"error": "hour 0-23, minute 0-59"}, 400)
        return
    expr = f"{minute} {hour} * * *"
    try:
        # OpenClaw-free: persist the new wall-clock time to local scheduler
        # settings (keeps the daily cadence). The scheduler picks it up.
        scheduler_mod.write_settings(hour=hour, minute=minute)
        updated = _find_cron_job()
        self._send_json({
            "ok": True,
            "expr": expr,
            "hour": hour,
            "minute": minute,
            "time": f"{hour:02d}:{minute:02d}",
            "job": _cron_job_public(updated),
        })
    except Exception as e:
        self._send_json({"error": str(e)}, 500)

