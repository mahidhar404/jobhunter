"""Dashboard password auth, Tailscale origin allowlist, and open-bind guard."""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import io
import json
import os
import secrets
import sys
import tempfile
import time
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
    spec = importlib.util.spec_from_file_location("jh_dashboard_auth_srv", HERE / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_dashboard_auth_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def _clear_auth_env(monkey_keys: list[str] | None = None) -> None:
    for key in monkey_keys or [
        "JOBHUNTER_DASHBOARD_PASSWORD",
        "JOBHUNTER_DASHBOARD_PASSWORD_FILE",
        "JOBHUNTER_DASHBOARD_GUEST_PASSWORD",
        "JOBHUNTER_DASHBOARD_GUEST_PASSWORD_FILE",
        "JOBHUNTER_DASHBOARD_HOST",
    ]:
        os.environ.pop(key, None)


class FakeAuthHandler:
    """Minimal BaseHTTPRequestHandler stand-in for auth/origin unit tests."""

    def __init__(
        self,
        srv,
        method: str,
        path: str,
        *,
        headers: dict | None = None,
        body: bytes = b"",
        client_address: tuple[str, int] = ("127.0.0.1", 54321),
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
        # Bind Handler auth helpers onto this fake so unit tests stay light.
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
            "_emit_clear_session_cookie",
            "_flush_session_cookie_header",
            "_request_is_https",
            "_login_wants_html_redirect",
            "_handle_login",
            "_handle_logout",
            "_handle_session_info",
        ):
            setattr(self, name, getattr(srv.Handler, name).__get__(self, FakeAuthHandler))
        self._call_order: list[str] = []

    def send_response(self, code, message=None):
        self._status = code
        self._call_order.append(f"send_response:{code}")

    def send_header(self, keyword, value):
        self._resp_headers.append((keyword, value))
        self._call_order.append(f"send_header:{keyword}")

    def end_headers(self):
        self._call_order.append("end_headers")
        pass

    def header_map(self) -> dict[str, str]:
        return {k.lower(): v for k, v in self._resp_headers}

    def json_body(self):
        raw = self.wfile.getvalue()
        if not raw:
            return None
        return json.loads(raw.decode())


def test_no_password_means_auth_not_required():
    _clear_auth_env()
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        missing = Path(td) / "nope"
        with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD_FILE": str(missing)}):
            assert srv._dashboard_password() is None
            assert srv._auth_required() is False


def test_password_from_env():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "s3cret"}, clear=False):
        assert srv._dashboard_password() == "s3cret"
        assert srv._auth_required() is True


def test_password_from_file():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        pw_path = Path(td) / "dashboard_password"
        pw_path.write_text("file-pass\n", encoding="utf-8")
        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_DASHBOARD_PASSWORD_FILE": str(pw_path),
            },
            clear=False,
        ):
            os.environ.pop("JOBHUNTER_DASHBOARD_PASSWORD", None)
            assert srv._dashboard_password() == "file-pass"
            assert srv._auth_required() is True


def test_guest_password_from_file():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        pw_path = Path(td) / "dashboard_guest_password"
        pw_path.write_text("guest-pass\n", encoding="utf-8")
        with mock.patch.dict(
            os.environ,
            {"JOBHUNTER_DASHBOARD_GUEST_PASSWORD_FILE": str(pw_path)},
            clear=False,
        ):
            os.environ.pop("JOBHUNTER_DASHBOARD_GUEST_PASSWORD", None)
            assert srv._dashboard_guest_password() == "guest-pass"


def test_origin_allows_tailscale_cgnat():
    srv = _load_server()
    srv._remember_bound_port(8787)
    assert srv._origin_allowed("http://100.64.1.2:8787")
    assert srv._origin_allowed("http://100.127.255.1:8787")
    # Outside CGNAT 100.64.0.0/10
    assert not srv._origin_allowed("http://100.63.255.255:8787")
    assert not srv._origin_allowed("http://100.128.0.1:8787")
    assert not srv._origin_allowed("http://evil.test:8787")
    assert srv._origin_allowed("https://mac.tail12345.ts.net")


def test_origin_allows_configured_bind_host():
    srv = _load_server()
    srv._remember_bound_port(8787)
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_HOST": "100.101.2.3"}, clear=False):
        assert srv._origin_allowed("http://100.101.2.3:8787")
    with mock.patch.dict(
        os.environ,
        {"JOBHUNTER_DASHBOARD_EXTRA_ORIGINS": "https://custom.example:8443"},
        clear=False,
    ):
        assert srv._origin_allowed("https://custom.example:8443")


def test_origin_allows_rfc1918_lan_on_bound_port():
    """Windows LAN http://10.0.0.110:8787 must pass CSRF so browser login works."""
    srv = _load_server()
    srv._remember_bound_port(8787)
    assert srv._origin_allowed("http://10.0.0.110:8787")
    assert srv._origin_allowed("http://192.168.1.20:8787")
    assert srv._origin_allowed("http://172.16.0.2:8787")
    assert not srv._origin_allowed("http://10.0.0.110:80")
    assert not srv._origin_allowed("http://8.8.8.8:8787")


def test_origin_allows_matching_request_host():
    srv = _load_server()
    srv._remember_bound_port(8787)
    assert srv._origin_allowed("http://omnidex.local:8787", "omnidex.local:8787")
    assert not srv._origin_allowed("http://evil.test:8787", "10.0.0.110:8787")


def test_password_role_strips_submitted_whitespace():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "1718",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guestaccess@555",
        },
        clear=False,
    ):
        auth = srv._dashboard_auth_mod
        assert auth.password_role(srv.ROOT, "guestaccess@555\n") == "guest"
        assert auth.password_role(srv.ROOT, "  1718  ") == "owner"


def test_open_bind_refused_without_password():
    srv = _load_server()
    _clear_auth_env()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD_FILE": "/no/such/file"}, clear=False):
        os.environ.pop("JOBHUNTER_DASHBOARD_PASSWORD", None)
        assert srv._auth_required() is False
        assert srv._open_bind_needs_auth("0.0.0.0") is True
        assert srv._open_bind_needs_auth("100.64.1.2") is True
        assert srv._open_bind_needs_auth("127.0.0.1") is False
        try:
            srv._assert_bind_allowed("0.0.0.0")
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert "password" in str(e).lower() or "auth" in str(e).lower()


def test_open_bind_ok_with_password():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "ok"}, clear=False):
        assert srv._open_bind_needs_auth("0.0.0.0") is False
        srv._assert_bind_allowed("0.0.0.0")  # no raise


def test_api_requires_auth_when_password_set():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        # Remote client + remote Host → unauthenticated
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={"Host": "100.64.1.2:8787"},
            client_address=("100.64.1.9", 40000),
        )
        assert h._reject_if_unauthenticated() is True
        assert h._status == 401


def test_localhost_bypass_as_owner():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={"Host": "127.0.0.1:8787"},
            client_address=("127.0.0.1", 40000),
        )
        assert h._request_is_local_owner_bypass() is True
        assert h._request_role() == "owner"
        assert h._request_authenticated() is True
        assert h._reject_if_unauthenticated() is False


def test_localhost_host_spoof_from_remote_rejected():
    """Host: localhost from a non-loopback peer must not bypass auth."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={"Host": "localhost:8787"},
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_is_local_owner_bypass() is False
        assert h._request_role() is None
        assert h._reject_if_unauthenticated() is True
        assert h._status == 401


def test_tailscale_serve_host_requires_login():
    """Serve proxies from loopback peer but Host is MagicDNS — still need login."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={"Host": "mac.tail12345.ts.net"},
            client_address=("127.0.0.1", 40000),
        )
        assert h._request_is_local_owner_bypass() is False
        assert h._request_role() is None


def test_login_issues_httponly_cookie():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        body = json.dumps({"password": "gate"}).encode()
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/login",
            headers={"Content-Type": "application/json", "Content-Length": str(len(body))},
            body=body,
        )
        srv.Handler._handle_login(h, {"password": "gate"})
        assert h._status == 200
        assert h.json_body().get("role") == "owner"
        set_cookie = h.header_map().get("set-cookie", "")
        assert "jh_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "Path=/" in set_cookie
        assert "SameSite=Lax" in set_cookie
        assert f"Max-Age={srv.SESSION_IDLE_TIMEOUT_S}" in set_cookie
        assert srv.SESSION_IDLE_TIMEOUT_S == 14 * 24 * 3600
        # Plain HTTP login must not force Secure (breaks http://100.x phone access).
        assert "Secure" not in set_cookie


def test_guest_login_issues_guest_role_cookie():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "owner-gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        h = FakeAuthHandler(srv, "POST", "/api/login")
        srv.Handler._handle_login(h, {"password": "guest-gate"})
        assert h._status == 200
        assert h.json_body().get("role") == "guest"
        set_cookie = h.header_map().get("set-cookie", "")
        assert "jh_session=" in set_cookie
        token = set_cookie.split("jh_session=", 1)[1].split(";", 1)[0]
        assert srv._session_token_role(token) == "guest"


def test_login_cookie_secure_behind_https_proxy():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        body = json.dumps({"password": "gate"}).encode()
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/login",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
                "X-Forwarded-Proto": "https",
            },
            body=body,
        )
        srv.Handler._handle_login(h, {"password": "gate"})
        set_cookie = h.header_map().get("set-cookie", "")
        assert "Secure" in set_cookie
        assert "SameSite=Lax" in set_cookie


def test_session_cookie_authenticates():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        token = srv._issue_session_token("owner")
        assert srv._session_token_valid(token) is True
        assert srv._session_token_valid("bogus") is False
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_authenticated() is True
        assert h._request_role() == "owner"


def test_guest_session_cookie_role():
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
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_role() == "guest"
        assert h._request_is_guest() is True


def test_guest_mutating_post_forbidden():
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
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/discover",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._reject_if_guest(action="modify dashboard state") is True
        assert h._status == 403
        body = h.json_body()
        assert body.get("role") == "guest"
        assert body.get("error") == "forbidden"


def test_guest_write_routes_forbidden_via_not_owner():
    """Regression: guest must 403 on owner write helpers (poll start, settings, etc.)."""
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
        for path in (
            "/api/continuous_poll/start",
            "/api/discover",
            "/api/jobs/dummy-id/status",
        ):
            h = FakeAuthHandler(
                srv,
                "POST",
                path,
                headers={
                    "Cookie": f"jh_session={token}",
                    "Host": "100.64.1.2:8787",
                },
                client_address=("100.64.1.9", 40000),
            )
            assert h._reject_if_not_owner(action=f"write {path}") is True
            assert h._status == 403
            body = h.json_body()
            assert body.get("error") == "forbidden"
            assert body.get("role") == "guest"


def test_owner_not_rejected_as_guest():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        token = srv._issue_session_token("owner")
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/discover",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._reject_if_guest() is False


def test_bearer_password_authenticates_machine_clients():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/discover",
            headers={
                "Authorization": "Bearer gate",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_authenticated() is True
        assert h._request_role() == "owner"


def test_bearer_guest_password_is_guest_role():
    srv = _load_server()
    with mock.patch.dict(
        os.environ,
        {
            "JOBHUNTER_DASHBOARD_PASSWORD": "gate",
            "JOBHUNTER_DASHBOARD_GUEST_PASSWORD": "guest-gate",
        },
        clear=False,
    ):
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={
                "Authorization": "Bearer guest-gate",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_role() == "guest"


def test_wrong_password_login_rejected():
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        h = FakeAuthHandler(srv, "POST", "/api/login")
        srv.Handler._handle_login(h, {"password": "nope"})
        assert h._status == 401


def test_legacy_three_part_token_is_owner():
    """Pre-role tokens (idle_exp.nonce.sig) still authenticate as owner."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        exp = int(time.time()) + 3600
        nonce = secrets.token_hex(16)
        payload = f"{exp}.{nonce}"
        sig = hmac.new(srv._session_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
        token = f"{payload}.{sig}"
        ok, role = srv._parse_session_token(token)
        assert ok is True
        assert role == "owner"


def test_session_idle_timeout_rejects_expired_token():
    """After the idle window with no activity, cookie token is invalid."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        # Craft a token whose idle_exp is already in the past.
        role_n = "owner"
        idle_exp = int(time.time()) - 5
        nonce = secrets.token_hex(16)
        payload = f"{idle_exp}.{role_n}.{nonce}"
        sig = hmac.new(srv._session_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
        token = f"{payload}.{sig}"
        assert srv._session_token_valid(token) is False
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_role() is None
        assert h._reject_if_unauthenticated() is True
        assert h._status == 401
        # Stale cookie cleared so the phone browser drops it.
        set_cookie = h.header_map().get("set-cookie", "")
        assert "jh_session=" in set_cookie
        assert "Max-Age=0" in set_cookie
        # Critical: status line before Set-Cookie (portproxy/Serve protocol).
        assert h._call_order[0].startswith("send_response:")
        cookie_idxs = [i for i, c in enumerate(h._call_order) if c == "send_header:Set-Cookie"]
        assert cookie_idxs and cookie_idxs[0] > 0


def test_unauth_401_queues_clear_cookie_after_status():
    """Remote 401 must not emit Set-Cookie before HTTP status (Serve 502 root cause)."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/status",
            headers={"Host": "100.105.181.12:8787"},
            client_address=("100.105.181.9", 40000),
        )
        assert h._reject_if_unauthenticated() is True
        assert h._status == 401
        assert h._call_order[0] == "send_response:401"
        assert "send_header:Set-Cookie" in h._call_order
        assert h._call_order.index("send_response:401") < h._call_order.index(
            "send_header:Set-Cookie"
        )
        assert h.json_body().get("error") == "authentication required"


def test_session_activity_extends_idle_window():
    """Authenticated polls mint a refreshed idle cookie (sliding 14d window)."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        token = srv._issue_session_token("guest")
        old_exp = srv._session_token_idle_exp(token)
        assert old_exp is not None
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/session",
            headers={
                "Cookie": f"jh_session={token}",
                "Host": "100.64.1.2:8787",
            },
            client_address=("100.64.1.9", 40000),
        )
        assert h._request_role() == "guest"
        pending = getattr(h, "_pending_session_token", None)
        assert pending
        new_exp = srv._session_token_idle_exp(pending)
        assert new_exp is not None
        assert new_exp >= old_exp
        # Flush onto a JSON response like real polls do.
        h._send_json({"ok": True})
        set_cookie = h.header_map().get("set-cookie", "")
        assert "jh_session=" in set_cookie
        assert f"Max-Age={srv.SESSION_IDLE_TIMEOUT_S}" in set_cookie
        assert "Secure" not in set_cookie


def test_localhost_bypass_unaffected_by_idle_cookie():
    """Loopback owner bypass never depends on the session cookie."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        idle_exp = int(time.time()) - 10
        nonce = secrets.token_hex(16)
        payload = f"{idle_exp}.owner.{nonce}"
        sig = hmac.new(srv._session_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
        dead = f"{payload}.{sig}"
        h = FakeAuthHandler(
            srv,
            "GET",
            "/api/jobs",
            headers={
                "Cookie": f"jh_session={dead}",
                "Host": "127.0.0.1:8787",
            },
            client_address=("127.0.0.1", 40000),
        )
        assert h._request_is_local_owner_bypass() is True
        assert h._request_role() == "owner"
        assert getattr(h, "_pending_session_token", None) is None


def test_form_login_redirects_with_cookie():
    """urlencode form POST → 302 / + Set-Cookie (JS/JSON login stays 200 JSON)."""
    srv = _load_server()
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False):
        body = b"password=gate"
        h = FakeAuthHandler(
            srv,
            "POST",
            "/api/login",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Content-Length": str(len(body)),
                "Host": "100.64.1.2:8787",
            },
            body=body,
            client_address=("100.64.1.9", 40000),
        )
        srv.Handler._handle_login(h, {"password": "gate"})
        assert h._status == 302
        assert h.header_map().get("location") == "/"
        set_cookie = h.header_map().get("set-cookie", "")
        assert "jh_session=" in set_cookie
        assert "Secure" not in set_cookie


def test_guest_status_and_discover_strip_owner_secrets():
    """Guests must not see fill activity or discovery settings via status/discover."""
    srv = _load_server()
    status = srv._guest_runtime_status()
    assert status.get("role") == "guest"
    assert status.get("running_jobs") == []
    assert status.get("active_job") is None
    assert status.get("discovery_running") is False
    disc = status.get("discovery") or {}
    assert disc.get("discover_sources") is None
    assert disc.get("discover_sources_set") is False

    discover = srv._guest_discovery_status()
    assert discover.get("role") == "guest"
    assert discover.get("discover_sources") is None
    assert "ats_fetch_mode" in discover
    assert discover.get("ats_fetch_mode") is None


def test_build_id_includes_static_digest():
    """Uncommitted static edits must change BUILD (not git-hash-only)."""
    srv = _load_server()
    bid = srv._compute_dashboard_build_id()
    assert bid
    assert "-" in bid  # git-or-epoch + static digest
    # Explicit env still wins.
    with mock.patch.dict(os.environ, {"JOBHUNTER_BUILD_ID": "custom-build"}, clear=False):
        assert srv._compute_dashboard_build_id() == "custom-build"


if __name__ == "__main__":
    test_no_password_means_auth_not_required()
    test_password_from_env()
    test_password_from_file()
    test_guest_password_from_file()
    test_origin_allows_tailscale_cgnat()
    test_origin_allows_configured_bind_host()
    test_origin_allows_rfc1918_lan_on_bound_port()
    test_origin_allows_matching_request_host()
    test_password_role_strips_submitted_whitespace()
    test_open_bind_refused_without_password()
    test_open_bind_ok_with_password()
    test_api_requires_auth_when_password_set()
    test_localhost_bypass_as_owner()
    test_localhost_host_spoof_from_remote_rejected()
    test_tailscale_serve_host_requires_login()
    test_login_issues_httponly_cookie()
    test_guest_login_issues_guest_role_cookie()
    test_login_cookie_secure_behind_https_proxy()
    test_session_cookie_authenticates()
    test_guest_session_cookie_role()
    test_guest_mutating_post_forbidden()
    test_guest_write_routes_forbidden_via_not_owner()
    test_owner_not_rejected_as_guest()
    test_bearer_password_authenticates_machine_clients()
    test_bearer_guest_password_is_guest_role()
    test_wrong_password_login_rejected()
    test_legacy_three_part_token_is_owner()
    test_session_idle_timeout_rejects_expired_token()
    test_session_activity_extends_idle_window()
    test_localhost_bypass_unaffected_by_idle_cookie()
    test_form_login_redirects_with_cookie()
    test_guest_status_and_discover_strip_owner_secrets()
    test_build_id_includes_static_digest()
    print("ok")
