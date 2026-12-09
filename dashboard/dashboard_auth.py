"""Dashboard password auth, session cookies, CSRF origin allowlist, bind guard."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

# Match portal durability: Tailscale / phone reloads must not force login every
# half hour. Sliding refresh still re-issues the cookie on authenticated traffic.
SESSION_IDLE_TIMEOUT_S = 14 * 24 * 3600
SESSION_COOKIE_NAME = "jh_session"
# Soft guidance for *new* passwords written via helpers — does not reject the
# existing short owner password (user-chosen). Login still accepts any configured
# value via hmac.compare_digest.
PASSWORD_MIN_LENGTH_RECOMMENDED = 8

_TS_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_TS_MAGICDNS = re.compile(r"^https://[^/]+\.ts\.net$", re.IGNORECASE)

# Bound at runtime by server._remember_bound_port
_dashboard_bound_port: int = 8787

DASHBOARD_ALLOWED_ORIGINS = (
    "http://127.0.0.1:8787",
    "http://localhost:8787",
)


def remember_bound_port(port: int) -> None:
    global _dashboard_bound_port
    _dashboard_bound_port = int(port)


def _read_password_file(path: Path) -> str | None:
    try:
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            return text or None
    except OSError:
        pass
    return None


def warn_short_password(label: str, password: str | None) -> None:
    """Log a one-line warning when a configured password is shorter than recommended.

    Does not change auth behavior — existing short passwords (e.g. owner ``1718``)
    remain valid. Prefer longer secrets when rotating.
    """
    if not password:
        return
    if len(password) < PASSWORD_MIN_LENGTH_RECOMMENDED:
        print(
            f"warn: {label} password length {len(password)} < "
            f"{PASSWORD_MIN_LENGTH_RECOMMENDED} (recommended for new passwords; "
            f"existing value still accepted)",
            flush=True,
        )


def validate_new_password(password: str) -> str:
    """Validate a *new* password candidate before writing password files.

    Raises ValueError when too short. Does not affect login of existing values.
    """
    pw = (password or "").strip()
    if len(pw) < PASSWORD_MIN_LENGTH_RECOMMENDED:
        raise ValueError(
            f"new password must be at least {PASSWORD_MIN_LENGTH_RECOMMENDED} characters "
            f"(existing short passwords remain valid for login)"
        )
    return pw


def dashboard_password(root: Path) -> str | None:
    env = (os.environ.get("JOBHUNTER_DASHBOARD_PASSWORD") or "").strip()
    if env:
        return env
    pf = (os.environ.get("JOBHUNTER_DASHBOARD_PASSWORD_FILE") or "").strip()
    path = Path(pf) if pf else root / "logs" / "dashboard_password"
    return _read_password_file(path)


def dashboard_guest_password(root: Path) -> str | None:
    env = (os.environ.get("JOBHUNTER_DASHBOARD_GUEST_PASSWORD") or "").strip()
    if env:
        return env
    pf = (os.environ.get("JOBHUNTER_DASHBOARD_GUEST_PASSWORD_FILE") or "").strip()
    path = Path(pf) if pf else root / "logs" / "dashboard_guest_password"
    return _read_password_file(path)


def auth_required(root: Path) -> bool:
    return dashboard_password(root) is not None


def _loopback_hosts() -> frozenset[str]:
    return frozenset({"127.0.0.1", "localhost", "::1"})


def open_bind_needs_auth(host: str, root: Path) -> bool:
    """True when binding off-loopback without a dashboard password configured."""
    h = (host or "").strip()
    if h in _loopback_hosts():
        return False
    return not auth_required(root)


def assert_bind_allowed(host: str, root: Path) -> None:
    if open_bind_needs_auth(host, root):
        raise SystemExit(
            "Refusing to bind dashboard to "
            f"{host!r} without JOBHUNTER_DASHBOARD_PASSWORD or "
            f"logs/dashboard_password — set auth before LAN/Tailscale bind."
        )


def dashboard_loopback_origins() -> frozenset[str]:
    port = int(_dashboard_bound_port)
    origins = {
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
    }
    origins.update(DASHBOARD_ALLOWED_ORIGINS)
    host = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip()
    if host and host not in ("0.0.0.0", "::"):
        origins.add(f"http://{host}:{port}")
    return frozenset(origins)


def _origin_host(origin: str) -> str | None:
    try:
        return urlparse(origin).hostname
    except Exception:
        return None


def _origin_in_tailscale_cgnat(origin: str) -> bool:
    host = _origin_host(origin)
    if not host:
        return False
    try:
        return ipaddress.ip_address(host) in _TS_CGNAT
    except ValueError:
        return False


_RFC1918 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)


def _origin_port(origin: str) -> int | None:
    try:
        parsed = urlparse(origin)
    except Exception:
        return None
    if parsed.port is not None:
        return int(parsed.port)
    scheme = (parsed.scheme or "").lower()
    if scheme == "https":
        return 443
    if scheme == "http":
        return 80
    return None


def _origin_in_rfc1918_lan(origin: str) -> bool:
    """True for RFC1918 IPv4 origins on the bound dashboard port.

    Browser login from Windows LAN (e.g. http://10.0.0.110:8787) sends that
    Origin; without this, same-origin fetch is 403 and the login UI shows
    "Invalid password". Port must match to avoid CSRF from other LAN services.
    """
    host = _origin_host(origin)
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if not any(ip in net for net in _RFC1918):
        return False
    port = _origin_port(origin)
    return port == int(_dashboard_bound_port)


def _origin_matches_request_host(origin: str, request_host: str | None) -> bool:
    """Same-origin: Origin netloc equals the request Host header."""
    if not request_host:
        return False
    try:
        netloc = (urlparse(origin).netloc or "").strip().lower()
    except Exception:
        return False
    host = request_host.strip().lower()
    return bool(netloc) and netloc == host


def origin_allowed(origin: str | None, request_host: str | None = None) -> bool:
    if not origin:
        return True
    o = origin.strip().rstrip("/")
    if o in dashboard_loopback_origins():
        return True
    if _TS_MAGICDNS.match(o):
        return True
    if _origin_in_tailscale_cgnat(o):
        return True
    if _origin_in_rfc1918_lan(o):
        return True
    if _origin_matches_request_host(o, request_host):
        return True
    extra = (os.environ.get("JOBHUNTER_DASHBOARD_EXTRA_ORIGINS") or "").strip()
    if extra:
        for part in extra.split(","):
            if part.strip().rstrip("/") == o:
                return True
    return False


def session_signing_key(root: Path) -> bytes:
    pw = dashboard_password(root) or ""
    return f"{pw}:jh-session-v1".encode()


def issue_session_token(root: Path, role: str) -> str:
    idle_exp = int(time.time()) + SESSION_IDLE_TIMEOUT_S
    nonce = secrets.token_hex(16)
    payload = f"{idle_exp}.{role}.{nonce}"
    sig = hmac.new(
        session_signing_key(root), payload.encode(), hashlib.sha256
    ).hexdigest()
    return f"{payload}.{sig}"


def parse_session_token(root: Path, token: str) -> tuple[bool, str | None]:
    if not token or not isinstance(token, str):
        return False, None
    parts = token.split(".")
    if len(parts) == 3:
        idle_exp_s, nonce, sig = parts
        payload = f"{idle_exp_s}.{nonce}"
        expected = hmac.new(
            session_signing_key(root), payload.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False, None
        try:
            if int(idle_exp_s) < int(time.time()):
                return False, None
        except (TypeError, ValueError):
            return False, None
        return True, "owner"
    if len(parts) == 4:
        idle_exp_s, role, nonce, sig = parts
        if role not in ("owner", "guest"):
            return False, None
        payload = f"{idle_exp_s}.{role}.{nonce}"
        expected = hmac.new(
            session_signing_key(root), payload.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False, None
        try:
            if int(idle_exp_s) < int(time.time()):
                return False, None
        except (TypeError, ValueError):
            return False, None
        return True, role
    return False, None


def session_token_valid(root: Path, token: str) -> bool:
    ok, _role = parse_session_token(root, token)
    return ok


def session_token_role(root: Path, token: str) -> str | None:
    ok, role = parse_session_token(root, token)
    return role if ok else None


def session_token_idle_exp(token: str) -> int | None:
    if not token:
        return None
    parts = token.split(".")
    if len(parts) not in (3, 4):
        return None
    try:
        return int(parts[0])
    except (TypeError, ValueError):
        return None


# Stable for the process so a 304 of nonced HTML still matches Content-Security-Policy.
_CSP_NONCE = secrets.token_urlsafe(16)

# Inline <script> blocks (theme boot, login, service-worker register) get this nonce.
# script-src-attr 'unsafe-inline' is required: OmniDex renders onclick handlers, and a
# nonce on script-src makes CSP3 ignore script-src 'unsafe-inline'.
# style-src keeps 'unsafe-inline' for <style> blocks and style="" attributes.
_SCRIPT_OPEN = re.compile(br"<script\b([^>]*)>", re.IGNORECASE)


def csp_nonce() -> str:
    return _CSP_NONCE


def content_security_policy(nonce: str | None = None) -> str:
    token = nonce or _CSP_NONCE
    return "; ".join(
        (
            "default-src 'self'",
            f"script-src 'self' 'nonce-{token}' https://cdn.jsdelivr.net",
            "script-src-attr 'unsafe-inline'",
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com data:",
            "img-src 'self' data: blob: https://*.tile.openstreetmap.org https://tile.openstreetmap.org",
            "connect-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com https://fonts.gstatic.com",
            "worker-src 'self' blob: https://cdn.jsdelivr.net",
            "frame-ancestors 'none'",
            "base-uri 'self'",
            "object-src 'none'",
            "form-action 'self'",
        )
    )


def security_headers(nonce: str | None = None) -> list[tuple[str, str]]:
    """Headers applied to every dashboard response."""
    return [
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),
        ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", content_security_policy(nonce)),
    ]


def stamp_html_script_nonces(body: bytes, nonce: str | None = None) -> bytes:
    """Add the CSP nonce to inline scripts. External src scripts stay unchanged."""
    token = (nonce or _CSP_NONCE).encode("ascii")

    def repl(match: re.Match[bytes]) -> bytes:
        attrs = match.group(1)
        if re.search(br"\b(?:src|nonce)\s*=", attrs, re.IGNORECASE):
            return match.group(0)
        return b'<script nonce="' + token + b'"' + attrs + b">"

    return _SCRIPT_OPEN.sub(repl, body)


def format_session_cookie(token: str, *, max_age: int, secure: bool) -> str:
    """HttpOnly SameSite=Lax session cookie. Secure only for HTTPS (Tailscale)."""
    parts = [
        f"{SESSION_COOKIE_NAME}={token}",
        "HttpOnly",
        "Path=/",
        "SameSite=Lax",
        f"Max-Age={int(max_age)}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def static_files_digest(static_dir: Path) -> str:
    parts: list[str] = []
    for name in (
        "index.html",
        "app.js",
        "job_sort.js",
        "discovery-pipeline.js",
        "filters_snapshot.js",
        "ops_filter_presets.js",
        "theme.css",
        "theme.js",
        "portal.html",
        "portal.css",
        "omnidex-shell.css",
        "portal.js",
    ):
        path = static_dir / name
        if path.is_file():
            parts.append(hashlib.sha256(path.read_bytes()).hexdigest()[:8])
    return "-".join(parts) if parts else "0"


def compute_dashboard_build_id(
    root: Path, static_dir: Path, *, env_key: str = "JOBHUNTER_BUILD_ID"
) -> str:
    env = (os.environ.get(env_key) or "").strip()
    if env:
        return env
    base = ""
    try:
        import subprocess

        out = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        ).strip()
        base = out
    except Exception:
        pass
    if not base:
        base = f"t{int(time.time())}"
    digest = static_files_digest(static_dir)
    if digest and digest != "0":
        return f"{base}-{digest}"
    return base


def guest_runtime_status() -> dict:
    return {
        "role": "guest",
        "running_jobs": [],
        "active_job": None,
        "discovery_running": False,
        "discovery": {
            "discover_sources": None,
            "discover_sources_set": False,
        },
    }


def guest_discovery_status() -> dict:
    return {
        "role": "guest",
        "discover_sources": None,
        "ats_fetch_mode": None,
    }


def password_role(root: Path, password: str) -> str | None:
    """Map a plaintext password to owner/guest role."""
    # File/env values are stripped; strip submitted too so trailing newline/space
    # does not fail hmac.compare_digest (length-sensitive).
    password = str(password or "").strip()
    owner = dashboard_password(root)
    if owner and hmac.compare_digest(password, owner):
        return "owner"
    guest = dashboard_guest_password(root)
    if guest and hmac.compare_digest(password, guest):
        return "guest"
    return None


def bearer_role(root: Path, auth_header: str | None) -> str | None:
    if not auth_header:
        return None
    hdr = auth_header.strip()
    if not hdr.lower().startswith("bearer "):
        return None
    token = hdr[7:].strip()
    if not token:
        return None
    return password_role(root, token)
