"""Guest/owner route matrix + stamp-only jobs list vs JD search."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _load_server():
    import importlib.util

    spec = importlib.util.spec_from_file_location("jh_route_auth_srv", HERE / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_route_auth_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeHandler:
    def __init__(
        self,
        srv,
        method: str,
        path: str,
        *,
        headers: dict | None = None,
        body: bytes = b"",
        client_address: tuple[str, int] = ("100.64.1.9", 40000),
    ):
        self.srv = srv
        self.command = method
        self.path = path
        self.headers = headers or {}
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self._status = None
        self._resp_headers: list[tuple[str, str]] = []
        self.client_address = client_address
        for name in (
            "_send_json",
            "_parse_cookies",
            "_request_host_header",
            "_request_host_is_loopback",
            "_request_client_is_loopback",
            "_request_is_local_owner_bypass",
            "_request_role",
            "_resolve_request_role",
            "_request_authenticated",
            "_request_is_guest",
            "_reject_if_unauthenticated",
            "_reject_if_guest",
            "_reject_if_not_owner",
            "_set_session_cookie",
            "_clear_session_cookie",
            "_flush_session_cookie_header",
            "_request_is_https",
            "_handle_login",
            "_handle_session_info",
            "_login_wants_html_redirect",
        ):
            setattr(self, name, getattr(srv.Handler, name).__get__(self, FakeHandler))

    def send_response(self, code, message=None):
        self._status = code

    def send_header(self, keyword, value):
        self._resp_headers.append((keyword, value))

    def end_headers(self):
        pass

    def json_body(self):
        raw = self.wfile.getvalue()
        return json.loads(raw.decode()) if raw else None


GUEST_WRITE_PATHS = (
    "/api/continuous_poll/start",
    "/api/continuous_poll/stop",
    "/api/discover",
    "/api/discover/cleanup",
    "/api/discover/abort",
    "/api/prune",
    "/api/jobs/dummy-id/status",
    "/api/jobs/dummy-id/delete",
)

GUEST_READ_OK_VIA_AUTH = (
    "/api/session",
    "/api/jobs",
    "/api/runtime",
)


def test_guest_write_matrix_forbidden():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        token = srv._issue_session_token("guest")
        for path in GUEST_WRITE_PATHS:
            h = FakeHandler(
                srv,
                "POST",
                path,
                headers={
                    "Cookie": f"jh_session={token}",
                    "Host": "100.64.1.2:8787",
                },
            )
            assert h._reject_if_not_owner(action=f"write {path}") is True, path
            assert h._status == 403, path
            body = h.json_body()
            assert body.get("error") == "forbidden", path
            assert body.get("role") == "guest", path


def test_guest_can_read_session_role():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        token = srv._issue_session_token("guest")
        h = FakeHandler(
            srv,
            "GET",
            "/api/session",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
        )
        assert h._request_role() == "guest"
        assert h._reject_if_unauthenticated() is False


def test_owner_write_not_rejected():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        token = srv._issue_session_token("owner")
        h = FakeHandler(
            srv,
            "POST",
            "/api/discover",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
        )
        assert h._reject_if_not_owner(action="discover") is False


def test_jobs_list_stamp_only_vs_search_routes_exist():
    """Stamp-only /api/jobs must not be the JD search endpoint."""
    src = (HERE / "server.py").read_text(encoding="utf-8")
    assert 'parts == ["api", "jobs"]' in src
    assert 'parts == ["api", "jobs", "search"]' in src or "/api/jobs/search" in src
    # Guard: list path must stay stamp/slim oriented in comments or helpers.
    assert "slim_job_for_list" in src
    assert "search_jobs_jd" in src or "jd_search" in src


def test_discover_gate_rejects_guest_before_begin():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        token = srv._issue_session_token("guest")
        h = FakeHandler(
            srv,
            "POST",
            "/api/discover",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "spiderman.tail393012.ts.net",
            },
            body=b'{"sources":["linkedin"]}',
        )
        # Route table uses owner gate; unit-check the helper used by POST writes.
        assert h._reject_if_not_owner(action="start discovery") is True
        assert h._status == 403


def test_login_owner_and_guest_roles():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "owner-pass",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-pass",
        },
        clear=False,
    ):
        h = FakeHandler(
            srv,
            "POST",
            "/api/login",
            headers={"Host": "100.64.1.2:8787", "Content-Type": "application/json"},
            body=b'{"password":"owner-pass"}',
        )
        srv.Handler._handle_login(h, {"password": "owner-pass"})
        assert h._status == 200
        assert h.json_body().get("role") == "owner"

        h2 = FakeHandler(
            srv,
            "POST",
            "/api/login",
            headers={"Host": "100.64.1.2:8787", "Content-Type": "application/json"},
            body=b'{"password":"guest-pass"}',
        )
        srv.Handler._handle_login(h2, {"password": "guest-pass"})
        assert h2._status == 200
        assert h2.json_body().get("role") == "guest"


if __name__ == "__main__":
    test_guest_write_matrix_forbidden()
    test_guest_can_read_session_role()
    test_owner_write_not_rejected()
    test_jobs_list_stamp_only_vs_search_routes_exist()
    test_discover_gate_rejects_guest_before_begin()
    test_login_owner_and_guest_roles()
    print("ok")
