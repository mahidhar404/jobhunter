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


# --- Handler bodies (bound onto Handler in server.py) ---
# First argument is the Handler instance (`self`).

def _handle_discover(self, payload=None):
    # Only block a duplicate discovery run - a job actively applying
    # no longer needs to block this (jobs.json writes are properly
    # file-locked across processes now, see scripts/jobs_lock.py).
    payload = payload if isinstance(payload, dict) else {}
    # Product lock: no independent Discover when merge is on — use CONTINUOUS.
    if not _poll_orchestrator.independent_discover_allowed():
        self._send_json(
            {
                "error": (
                    "Independent Discover is disabled — use the CONTINUOUS "
                    "coverage toggle (catch-up + lean poll)."
                ),
                "discovery": discovery_status(),
                "independent_discover_allowed": False,
            },
            409,
        )
        return
    parsed = _parse_enabled_sources(payload)
    enabled = enabled_sources_from_settings() if parsed is None else parsed
    # Persist any region toggles / Built In days / source toggles in POST.
    settings_patch = {
        k: payload[k]
        for k in (
            "builtin_days_since_updated", "discover_us", "discover_india",
            "source_days", "discover_sources", "ats_fetch_mode",
        )
        if k in payload
    }
    if settings_patch:
        try:
            save_discovery_settings(settings_patch)
        except ValueError as e:
            self._send_json(
                {"error": str(e), "discovery": discovery_status()},
                400,
            )
            return
    # Gate India-only sources: they never run unless the India region is on.
    regions = enabled_discovery_regions()
    if "india" not in regions:
        enabled = {sid for sid in enabled if sid not in INDIA_ONLY_SOURCE_IDS}
    if not enabled:
        self._send_json(
            {"error": "enable at least one discovery source", "discovery": discovery_status()},
            400,
        )
        return
    # Default: always continue from checkpoint. Explicit fresh=true
    # clears leftover progress and starts a new incremental pass.
    fresh = bool(payload.get("fresh") or payload.get("force_fresh"))
    with _discovery_lock:
        cleanup_only = bool(_discovery_state.get("cleanup_only"))
        resolve_only = bool(_discovery_state.get("resolve_only"))
        busy = bool(_discovery_state.get("running"))
    if busy and cleanup_only:
        if not _preempt_cleanup_for_discovery():
            self._send_json(
                {"error": "cleanup is already running", "discovery": discovery_status()},
                409,
            )
            return
    if busy and resolve_only:
        self._send_json(
            {"error": "resolve links is already running", "discovery": discovery_status()},
            409,
        )
        return
    if is_session_running(DISCOVERY_SESSION_KEY) or not _begin_discovery(enabled, fresh=fresh):
        self._send_json({"error": "discovery is already running", "discovery": discovery_status()}, 409)
        return
    threading.Thread(target=run_scout_scrape_then_dedup, daemon=True).start()
    self._send_json({
        "ok": True,
        "started": True,
        "resumed": bool(discovery_status().get("resumed")),
        "fresh": fresh,
        "discovery": discovery_status(),
    })

def _handle_discover_abort(self, payload=None):
    payload = payload if isinstance(payload, dict) else {}
    source_id = payload.get("source_id") or payload.get("source")
    if payload.get("all") or (isinstance(source_id, str) and source_id.strip().lower() == "all"):
        source_id = None
    elif source_id is not None:
        source_id = str(source_id).strip() or None
    force = bool(payload.get("force"))
    body, code = request_discovery_abort(source_id, force=force)
    self._send_json(body, code)

def _handle_discover_resolve_links(self, payload=None):
    payload = payload if isinstance(payload, dict) else {}
    with _discovery_lock:
        busy = bool(_discovery_state.get("running"))
        resolve_only = bool(_discovery_state.get("resolve_only"))
        cleanup_only = bool(_discovery_state.get("cleanup_only"))
    if busy:
        msg = (
            "resolve links is already running"
            if resolve_only
            else "cleanup is already running"
            if cleanup_only
            else "discovery is already running"
        )
        self._send_json({"error": msg, "discovery": discovery_status()}, 409)
        return
    limit_raw = payload.get("limit")
    limit: int | None = None
    if limit_raw is not None:
        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            self._send_json({"error": "limit must be an integer"}, 400)
            return
        if limit <= 0:
            limit = None
    if not _begin_resolve_links():
        self._send_json(
            {"error": "resolve links is already running", "discovery": discovery_status()},
            409,
        )
        return
    threading.Thread(
        target=_run_resolve_links_standalone,
        kwargs={"limit": limit},
        daemon=True,
        name="resolve-links",
    ).start()
    self._send_json({
        "ok": True,
        "started": True,
        "reliable_only": True,
        "discovery": discovery_status(),
    })

def _handle_discover_cleanup(self, payload=None):
    with _discovery_lock:
        busy = bool(_discovery_state.get("running"))
        resolve_only = bool(_discovery_state.get("resolve_only"))
        cleanup_only = bool(_discovery_state.get("cleanup_only"))
    if busy:
        if cleanup_only:
            self._send_json(
                {"error": "cleanup is already running", "discovery": discovery_status()},
                409,
            )
            return
        # Queue behind resolve/discovery — Discover must not wait on Cleanup.
        _queue_cleanup_pending()
        self._send_json({
            "ok": True,
            "queued": True,
            "discovery": discovery_status(),
        })
        return
    if not _begin_cleanup():
        self._send_json(
            {"error": "cleanup is already running", "discovery": discovery_status()},
            409,
        )
        return
    threading.Thread(
        target=_run_cleanup_manual,
        daemon=True,
        name="discovery-cleanup",
    ).start()
    self._send_json({
        "ok": True,
        "started": True,
        "discovery": discovery_status(),
    })

