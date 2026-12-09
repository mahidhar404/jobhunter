"""Ops HTTP wiring: session, stats, status, metrics, login, UI lifecycle.

No fcntl. Writes stay on Handler methods. URL contracts:
GET  /api/session
GET  /api/stats
GET  /api/open-employers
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
    read_jobs_for_stats: Callable[[], dict] | None = None,
    aggregate_stats: Callable[[list], dict],
    guest_status: Callable[[], dict],
    owner_status: Callable[[], dict],
    metrics_timeline: Callable[[], dict],
) -> bool:
    """True when this path was handled (including auth rejects)."""
    if parts == ["api", "session"]:
        handler._handle_session_info()
        return True
    stats_read = read_jobs_for_stats or read_jobs
    if parts == ["api", "stats"]:
        if handler._reject_if_unauthenticated():
            return True
        with lock:
            data = stats_read()
        handler._send_json(aggregate_stats(data.get("jobs", [])))
        return True
    if parts == ["api", "open-employers"]:
        if handler._reject_if_unauthenticated():
            return True
        from open_employer_concentration import compute_open_employer_concentration

        with lock:
            data = stats_read()
        handler._send_json(compute_open_employer_concentration(data.get("jobs", [])))
        return True
    if parts == ["api", "status"]:
        if handler._reject_if_unauthenticated():
            return True
        from http_system_health import send_revalidated_json

        payload = guest_status() if handler._request_is_guest() else owner_status()
        send_revalidated_json(handler, payload)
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
        if handler._reject_if_unauthenticated():
            return True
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


# --- Handler bodies (bound onto Handler in server.py) ---
# First argument is the Handler instance (`self`).

def _handle_login(self, payload: dict) -> None:
    password = str(payload.get("password") or "").strip()
    role = _dashboard_auth_mod.password_role(ROOT, password)
    if role is None:
        self._send_json({"error": "invalid password"}, 401)
        return
    token = _issue_session_token(role)
    if self._login_wants_html_redirect():
        self.send_response(302)
        self._set_session_cookie(token)
        self.send_header("Location", "/")
        self.end_headers()
        return
    self._pending_clear_session_cookie = False
    self._pending_session_token = token
    self._send_json({"ok": True, "role": role})

def _handle_logout(self) -> None:
    self._clear_session_cookie()
    self._send_json({"ok": True})

def _handle_session_info(self) -> None:
    role = self._request_role()
    if role is None and _auth_required() and not self._request_is_local_owner_bypass():
        self._reject_if_unauthenticated()
        return
    if role is None and not _auth_required():
        role = "owner"
    self._send_json({"ok": True, "role": role or "owner", "auth_required": _auth_required()})

def _handle_fill_worker_report(self, payload: dict) -> None:
    token = (self.headers.get("Authorization") or "").strip()
    expected = f"Bearer {_fill_worker_token()}"
    if not _fill_worker_token() or token != expected:
        self._send_json({"error": "forbidden"}, 403)
        return
    job_id = str(payload.get("job_id") or "").strip()
    if not job_id:
        self._send_json({"error": "job_id required"}, 400)
        return
    event = str(payload.get("event") or "fill").strip() or "fill"
    detail = str(payload.get("detail") or "").strip()
    if detail:
        append_fill_activity(job_id, event=event, detail=detail[:500])
    if event == "run_end":
        try:
            exit_code = int(payload.get("exit_code", 0))
        except (TypeError, ValueError):
            exit_code = 0
        timed_out = bool(payload.get("timed_out"))
        _complete_fill_worker_wait(job_id, exit_code, timed_out)
    self._send_json({"ok": True})

def _handle_open_url(self, payload):
    """POST /api/open-url — open apply/application URL in Brave (macOS)."""
    url = str((payload or {}).get("url") or "").strip()
    result = open_url_in_brave(url)
    self._send_json(result, 200 if result.get("ok") else 400)

