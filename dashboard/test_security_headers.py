"""Security headers on every Handler response, and HTTPS-aware session cookies."""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dashboard_auth  # noqa: E402


def _load_server():
    spec = importlib.util.spec_from_file_location(
        "jh_security_headers_srv", HERE / "server.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_security_headers_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def _handler(srv):
    h = srv.Handler.__new__(srv.Handler)
    h.request_version = "HTTP/1.1"
    h.command = "GET"
    h.path = "/api/health"
    h.requestline = "GET /api/health HTTP/1.1"
    h.headers = {}
    h.wfile = io.BytesIO()
    h.close_connection = False
    h._headers_buffer = []
    return h


def _header_block(raw: bytes) -> str:
    return raw.split(b"\r\n\r\n", 1)[0].decode()


def test_security_header_values():
    headers = dict(dashboard_auth.security_headers())
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert headers["X-Frame-Options"] == "DENY"
    csp = headers["Content-Security-Policy"]
    nonce = dashboard_auth.csp_nonce()
    assert f"'nonce-{nonce}'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "script-src-attr 'unsafe-inline'" in csp
    # style-src is the only directive that needs element/attribute unsafe-inline.
    assert "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com" in csp
    script = csp.split(";", 2)[1]
    assert "script-src" in script
    assert "unsafe-inline" not in script
    assert "https://fonts.gstatic.com" in csp
    assert "https://cdn.jsdelivr.net" in csp
    assert "https://tile.openstreetmap.org" in csp
    assert "basemaps.cartocdn.com" not in csp


def test_stamp_nonces_inline_scripts_only():
    nonce = dashboard_auth.csp_nonce()
    raw = b'<script>\nboot();\n</script><script src="/theme.js"></script>'
    stamped = dashboard_auth.stamp_html_script_nonces(raw)
    assert f'<script nonce="{nonce}">'.encode() in stamped
    assert b'<script src="/theme.js">' in stamped
    assert stamped.count(b"nonce=") == 1


def test_session_cookie_secure_only_when_https():
    plain = dashboard_auth.format_session_cookie("tok", max_age=60, secure=False)
    secure = dashboard_auth.format_session_cookie("tok", max_age=60, secure=True)
    cleared = dashboard_auth.format_session_cookie("", max_age=0, secure=True)
    for cookie in (plain, secure, cleared):
        assert "jh_session=" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=Lax" in cookie
        assert "Path=/" in cookie
    assert "Secure" not in plain
    assert "Secure" in secure
    assert "Max-Age=0" in cleared
    assert "Secure" in cleared


def test_end_headers_emits_security_headers_on_bare_response():
    srv = _load_server()
    h = _handler(srv)
    h.send_response(404)
    h.end_headers()
    text = _header_block(h.wfile.getvalue())
    assert "X-Content-Type-Options: nosniff" in text
    assert "Referrer-Policy: strict-origin-when-cross-origin" in text
    assert "X-Frame-Options: DENY" in text
    assert "Content-Security-Policy:" in text
    assert "frame-ancestors 'none'" in text


def test_send_json_includes_security_headers():
    srv = _load_server()
    h = _handler(srv)
    h._send_json({"ok": True})
    text = _header_block(h.wfile.getvalue())
    assert "X-Content-Type-Options: nosniff" in text
    assert text.count("Content-Security-Policy:") == 1


def test_html_response_stamps_nonce_matching_csp(tmp_path: Path):
    srv = _load_server()
    h = _handler(srv)
    h.path = "/login"
    page = tmp_path / "login.html"
    page.write_text(
        '<html><script>boot()</script><script src="/theme.js"></script></html>',
        encoding="utf-8",
    )
    h._send_file(page, "text/html")
    raw = h.wfile.getvalue()
    head, body = raw.split(b"\r\n\r\n", 1)
    nonce = dashboard_auth.csp_nonce().encode()
    assert b"Content-Security-Policy:" in head
    assert b"'nonce-" + nonce + b"'" in head
    assert b'<script nonce="' + nonce + b'">' in body
    assert b'<script src="/theme.js">' in body
