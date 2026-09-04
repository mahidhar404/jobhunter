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


# --- Handler bodies (bound onto Handler in server.py) ---
# First argument is the Handler instance (`self`).

def _handle_continuous_poll_start(self):
    body, code = _start_coverage_with_catchup()
    self._send_json(body, code)

def _handle_continuous_poll_stop(self):
    # Abort catch-up Discover if owning the pipeline.
    global _catchup_lookback_override_days, _catchup_active
    was_catchup = _catchup_active or (
        _poll_orchestrator.read_orchestrator(CONTINUOUS_POLL_ORCHESTRATOR_FILE).get("state")
        == "catchup"
    )
    if was_catchup and _discovery_running_blocks_poll():
        try:
            with _discovery_lock:
                _discovery_state["abort_requested"] = True
        except Exception:
            pass
    body, code = _stop_continuous_poll_supervised()
    _poll_orchestrator.mark_off(CONTINUOUS_POLL_ORCHESTRATOR_FILE)
    _catchup_lookback_override_days = None
    _catchup_active = False
    try:
        heal = _heal_stranded_discovery_checkpoint(reason="poll_off")
        body = {**body, "checkpoint_heal": heal}
    except Exception as e:
        body = {**body, "checkpoint_heal": {"ok": False, "error": str(e)}}
    # Clear pause so we don't auto-restore after abort.
    try:
        _write_continuous_poll_discovery_pause(active=False, restore=False)
    except Exception:
        pass
    self._send_json(body, code)

def _handle_continuous_poll_sources(self, payload=None):
    try:
        body = save_continuous_poll_sources(payload if isinstance(payload, dict) else {})
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    except Exception as e:
        self._send_json({"error": str(e)}, 500)
        return
    self._send_json(body)

