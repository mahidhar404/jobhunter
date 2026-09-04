"""Ops HTTP wiring: session, stats, status, metrics, login, UI lifecycle.

No fcntl. Writes stay on Handler methods. URL contracts:
GET  /api/session
GET  /api/stats
GET  /api/status
GET  /api/metrics/timeline
POST /api/login
POST /api/logout
POST /api/fill-worker/report
POST /api/heartbeat
POST /api/open-url
POST /api/shutdown
POST /api/restart
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs


def try_handle_get(
    handler: Any,
    parts: list[str],
    *,
    lock: Any,
    read_jobs: Callable[[], dict],
    aggregate_stats: Callable[[list], dict],
    guest_status: Callable[[], dict],
    owner_status: Callable[[], dict],
    metrics_timeline: Callable[[], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts == ["api", "session"]:
        handler._handle_session_info()
        return True
    if parts == ["api", "stats"]:
        if handler._reject_if_unauthenticated():
            return True
        with lock:
            data = read_jobs()
        handler._send_json(aggregate_stats(data.get("jobs", [])))
        return True
    if parts == ["api", "status"]:
        if handler._reject_if_unauthenticated():
            return True
        if handler._request_is_guest():
            handler._send_json(guest_status())
            return True
        handler._send_json(owner_status())
        return True
    if parts == ["api", "metrics", "timeline"]:
        if handler._reject_if_unauthenticated() or handler._reject_if_guest():
            return True
        handler._send_json(metrics_timeline())
        return True
    return False


def try_handle_post_raw(handler: Any, parts: list[str], raw: bytes) -> bool:
    """Login / logout / fill-worker report — before generic JSON parse."""
    if parts == ["api", "login"]:
        ct = (handler.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ct == "application/x-www-form-urlencoded" and raw.strip():
            payload = {
                k: (v[0] if v else "")
                for k, v in parse_qs(raw.decode("utf-8", errors="replace")).items()
            }
        else:
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                payload = {}
        if not isinstance(payload, dict):
            payload = {}
        handler._handle_login(payload)
        return True
    if parts == ["api", "logout"]:
        handler._handle_logout()
        return True
    if parts == ["api", "fill-worker", "report"]:
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            handler._send_json({"error": "bad json"}, 400)
            return True
        if not isinstance(payload, dict):
            payload = {}
        handler._handle_fill_worker_report(payload)
        return True
    return False


def try_handle_post(
    handler: Any,
    parts: list[str],
    payload: dict | None,
    *,
    record_heartbeat: Callable[[str], tuple[dict, int]],
    request_shutdown: Callable[..., tuple[dict, int]],
    request_restart: Callable[..., tuple[dict, int]],
) -> bool:
    """Heartbeat / open-url / shutdown / restart after JSON parse."""
    payload = payload or {}
    if parts == ["api", "heartbeat"]:
        body, code = record_heartbeat(str(payload.get("client_id") or ""))
        handler._send_json(body, code)
        return True
    if parts == ["api", "open-url"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        handler._handle_open_url(payload)
        return True
    if parts == ["api", "shutdown"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        body, code = request_shutdown(
            str(payload.get("client_id") or "") or None,
            force=bool(payload.get("force")),
        )
        handler._send_json(body, code)
        return True
    if parts == ["api", "restart"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        body, code = request_restart(
            str(payload.get("client_id") or "") or None,
        )
        handler._send_json(body, code)
        return True
    return False
