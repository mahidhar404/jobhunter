"""HTTP router & strict RBAC for the multi-user Job Hunter Portal (/portal, /app, /api/u/*).

Mounted by ``server.py`` and by ``portal_standalone.py`` (isolated process).

Design:
- Default-deny RBAC: portal-only users may GET the portal shell + ``/api/u/*``
  and may mutate ``/api/u/*`` only (``is_portal_allowed_path``).
- Auth endpoints use a dual sliding window keyed by client IP and by email
  (``429`` + ``Retry-After``).
- ``/api/u/jobs`` is server-paginated with a per-query ``ETag`` (catalog
  revision + user state revision + query signature) and ``304`` revalidation.
- Serves pre-gzipped, revision-keyed shared catalog bytes directly on cache hit
  with ``ETag`` / ``304 Not Modified`` (zero per-request JSON re-serialization
  or gzip CPU on the Orange Pi).
- Serves per-user compact ``{job_id: status}`` maps from ``data/user_portal.db``
  with per-user ``ETag`` / ``304 Not Modified``.
- ``GET /api/u/stamp`` coalesces catalog revision + user ``state_rev`` into one
  tiny ETag probe so the live poll never downloads the full catalog on idle.
- ``GET /api/u/auth/me`` supports ``If-None-Match`` → ``304`` (still refreshes
  the session cookie) so boot/settings rechecks stay cheap.
- Enforces hard RBAC: regular portal users (``jh_portal_session`` without
  explicit owner auth) receive ``403 Forbidden`` on every personal/admin
  OmniDex endpoint and can NEVER mutate Yogesh's ``jobs.status``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

import portal_resume
from portal_catalog import (
    CatalogSnapshot,
    PortalCatalogCache,
    filter_and_merge_user_jobs,
    get_portal_catalog_cache,
)
from user_portal_db import (
    PORTAL_COOKIE_NAME,
    SESSION_TTL_S,
    VALID_USER_STATUSES,
    AuthError,
    PortalUser,
    authenticate_user,
    change_password,
    get_rate_limiter,
    get_user_state,
    register_user,
    resolve_session,
    revoke_session,
    revoke_user_sessions,
    set_user_job_status,
    update_display_name,
    verify_email_token,
)

# Paths a regular portal user (without owner credentials) is permitted to hit.
_PORTAL_ALLOWED_STATIC = frozenset(
    {
        "portal",
        "app",
        "portal.css",
        "portal.js",
        "jd_format.js",
        "skills_extract.js",
        "fit_filters.js",
        "ops_filter_presets.js",
        "filters_snapshot.js",
        "list_search.js",
        "list_search.css",
        "filter_drawer.js",
        "filter_drawer.css",
        "catalog_tags.js",
        "portal_onboarding.js",
        "portal_onboarding.css",
        "portal_extras.js",
        "portal_extras.css",
        "jobs_map.js",
        "jobs_map.css",
        "jobs_geo.js",
        "vendor",
        "omnidex-shell.css",
        "theme.css",
        "theme.js",
        "login",
        "manifest.webmanifest",
        "service-worker.js",
        "icons",
    }
)


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _client_ip(handler: Any) -> str:
    addr = getattr(handler, "client_address", None)
    peer = str(addr[0])[:64] if isinstance(addr, (tuple, list)) and addr else "unknown"
    # X-Forwarded-For is client-controlled; honor it only from a loopback proxy
    # (Tailscale serve) so the per-IP limiter cannot be dodged by header spoofing.
    if peer in ("127.0.0.1", "::1"):
        hdrs = getattr(handler, "headers", None)
        if hdrs is not None:
            xff = str(hdrs.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
            if xff:
                return xff[:64]
    return peer


def _reject_if_rate_limited(
    handler: Any,
    action: str,
    *,
    ip: str,
    email: str = "",
    ip_limit: int,
    email_limit: int,
    window_s: int,
    message: str,
) -> bool:
    allowed, retry_after, scope = get_rate_limiter().check_dual(
        action,
        ip=ip,
        email=email,
        ip_limit=ip_limit,
        email_limit=email_limit,
        window_s=window_s,
    )
    if allowed:
        return False
    _send_portal_json(
        handler,
        {"error": message, "code": "rate_limited", "scope": scope, "retry_after": retry_after},
        429,
        headers={"Retry-After": str(retry_after)},
    )
    return True


def _parse_cookies_from_handler(handler: Any) -> dict[str, str]:
    fn = getattr(handler, "_parse_cookies", None)
    if callable(fn):
        return fn()
    hdrs = getattr(handler, "headers", None)
    raw = (hdrs.get("Cookie") if hdrs is not None else "") or ""
    out: dict[str, str] = {}
    for part in raw.split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _is_https_request(handler: Any) -> bool:
    fn = getattr(handler, "_request_is_https", None)
    if callable(fn):
        return bool(fn())
    hdrs = getattr(handler, "headers", None)
    if hdrs is None:
        return False
    proto = str(hdrs.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
    return proto == "https" or str(hdrs.get("X-Forwarded-Ssl") or "").lower() == "on"


def _portal_cookie_header(handler: Any, token: str | None, *, clear: bool = False) -> str:
    if clear or not token:
        parts = [
            f"{PORTAL_COOKIE_NAME}=",
            "HttpOnly",
            "Path=/",
            "SameSite=Lax",
            "Max-Age=0",
        ]
    else:
        parts = [
            f"{PORTAL_COOKIE_NAME}={token}",
            "HttpOnly",
            "Path=/",
            "SameSite=Lax",
            f"Max-Age={SESSION_TTL_S}",
        ]
    if _is_https_request(handler):
        parts.append("Secure")
    return "; ".join(parts)


def get_portal_user(handler: Any, *, db_path: Path | None = None) -> PortalUser | None:
    """Resolve and memoize the PortalUser for this request's session cookie.

    Memo is keyed by the raw cookie value so HTTP/1.1 keep-alive reuse of the
    same handler instance cannot leak the previous request's user when the
    Cookie header changes or is absent (Tailscale Serve multiplexes clients
    onto one origin connection).
    """
    cookies = _parse_cookies_from_handler(handler)
    raw_token = cookies.get(PORTAL_COOKIE_NAME)
    cached = getattr(handler, "_cached_portal_user", _UNSET)
    cached_tok = getattr(handler, "_cached_portal_token", _UNSET)
    if cached is not _UNSET and cached_tok == raw_token:
        return cached
    user = resolve_session(raw_token, path=db_path) if raw_token else None
    handler._cached_portal_user = user
    handler._cached_portal_token = raw_token
    return user


def clear_portal_user_request_cache(handler: Any) -> None:
    """Drop per-handler portal auth memo at the start of each HTTP request."""
    for attr in ("_cached_portal_user", "_cached_portal_token"):
        if hasattr(handler, attr):
            delattr(handler, attr)


_UNSET = object()


def has_portal_session_cookie(handler: Any) -> bool:
    return bool(_parse_cookies_from_handler(handler).get(PORTAL_COOKIE_NAME))


def _etag_matches(handler: Any, etag: str) -> bool:
    hdrs = getattr(handler, "headers", None)
    if hdrs is None or not etag:
        return False
    inm = str(hdrs.get("If-None-Match") or "").strip()
    if not inm:
        return False
    if inm == "*":
        return True
    target = etag.strip()
    target_weak = target[2:] if target.startswith("W/") else target
    for part in inm.split(","):
        p = part.strip()
        if not p:
            continue
        p_weak = p[2:] if p.startswith("W/") else p
        if p == target or p_weak == target_weak:
            return True
    return False


def _client_accepts_gzip(handler: Any) -> bool:
    hdrs = getattr(handler, "headers", None)
    if hdrs is None:
        return False
    accept = str(hdrs.get("Accept-Encoding") or "").lower()
    host = str(hdrs.get("Host") or "").lower()
    return "gzip" in accept or host.endswith(".ts.net")


def _send_portal_json(
    handler: Any,
    obj: dict[str, Any],
    status: int = 200,
    *,
    headers: dict[str, str] | None = None,
    set_cookie: str | None = None,
    prefer_gzip: bool = False,
) -> None:
    body = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    extra = headers or {}
    supplied = {str(k).lower() for k in extra}
    # List APIs (prefer_gzip): gzip any non-empty body when the client accepts it.
    # Other JSON keeps the 2 KiB gate so tiny auth errors stay plaintext.
    min_gzip = 1 if prefer_gzip else 2048
    use_gzip = (
        status != 304
        and len(body) >= min_gzip
        and _client_accepts_gzip(handler)
        and "content-encoding" not in supplied
    )
    out = gzip.compress(body, compresslevel=6) if use_gzip else body
    handler.send_response(status)
    if status != 304:
        handler.send_header("Content-Type", "application/json; charset=utf-8")
    if use_gzip:
        handler.send_header("Content-Encoding", "gzip")
        if "vary" not in supplied:
            handler.send_header("Vary", "Accept-Encoding, Cookie")
    handler.send_header("Content-Length", str(len(out)))
    if "cache-control" not in supplied:
        handler.send_header("Cache-Control", "no-store")
    if set_cookie:
        handler.send_header("Set-Cookie", set_cookie)
    for k, v in extra.items():
        handler.send_header(k, v)
    handler.end_headers()
    if out:
        try:
            handler.wfile.write(out)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            return


def _send_not_modified(
    handler: Any,
    etag: str,
    *,
    vary: str,
    extra: dict[str, str] | None = None,
) -> None:
    """Correct 304: ETag + revalidate Cache-Control + Vary + Content-Length 0."""
    handler.send_response(304)
    handler.send_header("ETag", etag)
    handler.send_header("Cache-Control", "private, max-age=0, must-revalidate")
    handler.send_header("Vary", vary)
    handler.send_header("Content-Length", "0")
    for k, v in (extra or {}).items():
        handler.send_header(k, v)
    handler.end_headers()


def _send_preencoded_catalog(
    handler: Any,
    snapshot: CatalogSnapshot,
    *,
    cache_hit: bool,
    cache: PortalCatalogCache,
    head_only: bool = False,
) -> None:
    """Write pre-gzipped (or pre-serialized) catalog bytes with ETag / 304 support."""
    cache_hdr = "hit" if cache_hit else "miss"
    if _etag_matches(handler, snapshot.etag):
        cache.record_not_modified()
        _send_not_modified(
            handler,
            snapshot.etag,
            vary="Accept-Encoding",
            extra={
                "X-Portal-Catalog-Cache": cache_hdr,
                "X-Portal-Revision": str(snapshot.revision),
            },
        )
        return

    use_gzip = _client_accepts_gzip(handler)
    payload = snapshot.gzip_bytes if use_gzip else snapshot.json_bytes
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    if use_gzip:
        handler.send_header("Content-Encoding", "gzip")
    handler.send_header("Vary", "Accept-Encoding")
    handler.send_header("ETag", snapshot.etag)
    handler.send_header("Cache-Control", "private, max-age=0, must-revalidate")
    handler.send_header("X-Portal-Catalog-Cache", cache_hdr)
    handler.send_header("X-Portal-Revision", str(snapshot.revision))
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    if not head_only:
        try:
            handler.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            return


def _reject_if_origin_blocked(handler: Any, origin_allowed: Callable[[str | None, str | None], bool] | None) -> bool:
    if origin_allowed is None:
        return False
    hdrs = getattr(handler, "headers", None)
    if hdrs is None:
        return False
    if not origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
        _send_portal_json(handler, {"error": "origin not allowed"}, 403)
        return True
    return False


_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _user_ui_filters(user_id: int, db_path: Path | None) -> dict[str, Any] | None:
    from user_ui_filters import get_ui_filters

    try:
        return get_ui_filters(user_id, path=db_path)
    except sqlite3.Error:
        return None


def _user_seen(user_id: int, db_path: Path | None) -> list[str] | None:
    from user_job_notes import seen_ids

    try:
        return seen_ids(user_id, path=db_path)
    except sqlite3.Error:
        return None


def _user_payload(
    user: Any,
    ui_filters: dict[str, Any] | None,
    seen: list[str] | None = None,
) -> dict[str, Any]:
    """Public user dict plus saved list filters (``null`` when never saved) and opened job ids."""
    out = user.to_public_dict()
    out["ui_filters"] = ui_filters
    if seen is not None:
        out["seen"] = seen
    return out


def is_portal_allowed_path(parts: list[str], method: str = "GET") -> bool:
    """Default-deny allowlist for a regular portal user (no owner credentials).

    Mutations are allowed on ``/api/u/*`` only, even on loopback.
    """
    if str(method or "GET").upper() in _MUTATING_METHODS:
        return len(parts) >= 2 and parts[0] == "api" and parts[1] == "u"
    if not parts:
        # Root "/" redirects portal-only users to /portal (handled separately).
        return True
    if parts[0] in _PORTAL_ALLOWED_STATIC:
        return True
    if len(parts) >= 2 and parts[0] == "api" and parts[1] == "u":
        return True
    if parts in (["api", "build"], ["api", "health"], ["api", "login"], ["api", "logout"]):
        return True
    return False


def reject_if_portal_user_on_admin(
    handler: Any,
    parts: list[str],
    *,
    has_explicit_owner_auth: bool,
    db_path: Path | None = None,
    method: str = "GET",
) -> bool:
    """Hard RBAC gate: return True (and send 403) when a portal user hits admin/personal routes."""
    if has_explicit_owner_auth:
        return False
    if is_portal_allowed_path(parts, method):
        return False
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        return False
    _send_portal_json(
        handler,
        {
            "error": "forbidden",
            "role": "user",
            "message": "Regular portal accounts can only access /portal and /api/u/*.",
        },
        403,
    )
    return True


def try_handle_head(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    catalog_cache: PortalCatalogCache | None = None,
    db_path: Path | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
) -> bool:
    if parts != ["api", "u", "catalog"]:
        return False
    if _reject_if_origin_blocked(handler, origin_allowed):
        return True
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True
    qs = parse_qs(getattr(parsed, "query", None) or "")
    region = (qs.get("region") or ["all"])[0]
    cache = catalog_cache or get_portal_catalog_cache()
    snap, hit = cache.get_snapshot(region=region)
    _send_preencoded_catalog(handler, snap, cache_hit=hit, cache=cache, head_only=True)
    return True


def _resume_forbidden_other(handler: Any, user: PortalUser, parts: list[str], parsed: Any) -> bool:
    """True when the response is already sent. Other users get 403."""
    qs = parse_qs(getattr(parsed, "query", None) or "")
    requested = str((qs.get("user_id") or [""])[0] or "").strip()
    if requested and requested != str(user.id):
        _send_portal_json(handler, {"error": "forbidden", "code": "not_owner"}, 403)
        return True
    if len(parts) > 4 or parts[:3] != ["api", "u", "resume"]:
        _send_portal_json(handler, {"error": "not found"}, 404)
        return True
    if len(parts) == 4 and parts[3] not in {"file", str(user.id)}:
        code = 403 if parts[3].isdigit() else 404
        err = "forbidden" if code == 403 else "not found"
        body = {"error": err, "code": "not_owner"} if code == 403 else {"error": err}
        _send_portal_json(handler, body, code)
        return True
    return False


def _resume_kind(parts: list[str]) -> str:
    if len(parts) == 4 and parts[3] == "file":
        return "file"
    return "meta"


def _attachment_disposition(filename: str) -> str:
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120] or "resume"
    utf_name = quote(filename, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{utf_name}"


def _send_resume_file(handler: Any, meta: dict[str, Any], data: bytes) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", str(meta.get("content_type") or "application/octet-stream"))
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Content-Disposition", _attachment_disposition(str(meta.get("filename") or "resume")))
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Vary", "Cookie")
    handler.end_headers()
    try:
        handler.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
        return


def _handle_resume_get(
    handler: Any,
    user: PortalUser,
    parts: list[str],
    parsed: Any,
    *,
    db_path: Path | None,
) -> None:
    if _resume_forbidden_other(handler, user, parts, parsed):
        return
    if _resume_kind(parts) == "file":
        loaded = portal_resume.read_resume_file(user.id, path=db_path)
        if loaded is None:
            _send_portal_json(handler, {"error": "resume not found"}, 404)
            return
        meta, data = loaded
        _send_resume_file(handler, meta, data)
        return
    _send_portal_json(
        handler,
        {"ok": True, "resume": portal_resume.get_resume(user.id, path=db_path)},
        200,
        headers={"Cache-Control": "private, no-store", "Vary": "Cookie"},
    )


def try_handle_resume_post(
    handler: Any,
    parts: list[str],
    body: bytes,
    content_type: str,
    *,
    db_path: Path | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
    catalog_cache: PortalCatalogCache | None = None,
) -> bool:
    """POST /api/u/resume multipart. Caller enforces the byte cap before read."""
    del catalog_cache
    if parts != ["api", "u", "resume"]:
        return False
    if _reject_if_origin_blocked(handler, origin_allowed):
        return True
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True
    if _resume_forbidden_other(handler, user, parts, urlparse(str(getattr(handler, "path", "") or ""))):
        return True
    try:
        filename, part_type, data = portal_resume.parse_resume_upload(content_type, body)
        meta = portal_resume.save_resume(user.id, filename, part_type, data, path=db_path)
    except portal_resume.ResumeRejected as exc:
        _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
        return True
    _send_portal_json(handler, {"ok": True, "resume": meta}, 201)
    return True


def try_handle_delete(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    db_path: Path | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
) -> bool:
    """DELETE /api/u/resume for the signed-in user."""
    if parts[:3] != ["api", "u", "resume"]:
        return False
    if _reject_if_origin_blocked(handler, origin_allowed):
        return True
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True
    if _resume_forbidden_other(handler, user, parts, parsed):
        return True
    removed = portal_resume.delete_resume(user.id, path=db_path)
    _send_portal_json(handler, {"ok": True, "removed": removed}, 200)
    return True


def _read_portal_filters(qs: dict[str, list[str]]) -> dict[str, str]:
    """Read-only list filters. Unknown keys are ignored. ``all`` matches everything."""
    aliases = (
        ("work_mode", ("work_mode", "mode")),
        ("source", ("source",)),
        ("yoe", ("yoe",)),
        ("salary", ("salary",)),
        ("posted", ("posted", "date")),
        ("posted_accuracy", ("posted_accuracy",)),
        ("apply", ("apply",)),
        ("flags", ("flags",)),
        ("hide_clearance", ("hide_clearance",)),
        ("hide_yoe6", ("hide_yoe6",)),
        ("hide_citizenship", ("hide_citizenship",)),
        ("hide_management", ("hide_management",)),
        ("hide_non_us", ("hide_non_us",)),
        ("hide_non_ft", ("hide_non_ft",)),
        ("hide_applied_co", ("hide_applied_co",)),
    )
    out: dict[str, str] = {}
    for canon, keys in aliases:
        for key in keys:
            raw = qs.get(key)
            if not raw:
                continue
            val = str(raw[0] or "").strip()
            if val and val.lower() != "all":
                out[canon] = val
                break
    return out


def _onboarding_catalog_jobs(catalog_cache: PortalCatalogCache | None) -> list[dict[str, Any]] | None:
    """Shared Open rows for setup counts. None when the catalog cannot be read."""
    try:
        cache = catalog_cache or get_portal_catalog_cache()
        snap, _hit = cache.get_snapshot(region="all")
        return list(snap.jobs)
    except Exception:
        return None


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path | None = None,
    catalog_cache: PortalCatalogCache | None = None,
    db_path: Path | None = None,
    fetch_description: Callable[[str], tuple[str | None, str]] | None = None,
    sanitize_description: Callable[[str], str] | None = None,
    fetch_description_html: Callable[[str], str] | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
) -> bool:
    """Handle GET /portal, /app, and /api/u/*."""
    # Portal SPA entrypoints — same static writer as /app.js (gzip + Cache-Control).
    if parts in (["portal"], ["app"]):
        if static_dir is not None:
            portal_html = static_dir / "portal.html"
            if portal_html.is_file():
                from http_static import _write_static

                _write_static(
                    handler,
                    portal_html,
                    "text/html",
                    static_dir=static_dir,
                    build_id="",
                    head=False,
                    extra_headers=None,
                    allow_build_lookup=True,
                )
                return True
        _send_portal_json(handler, {"error": "portal ui not found"}, 404)
        return True

    if len(parts) < 2 or parts[0:2] != ["api", "u"]:
        return False

    if _reject_if_origin_blocked(handler, origin_allowed):
        return True

    # GET /api/u/auth/me
    if parts == ["api", "u", "auth", "me"]:
        user = get_portal_user(handler, db_path=db_path)
        if user is None:
            _send_portal_json(handler, {"authenticated": False, "error": "authentication required"}, 401)
            return True
        # Re-issue Max-Age on every successful me so browser cookie stays aligned
        # with the DB sliding TTL (14d). Login alone only stamps Max-Age once.
        raw_tok = _parse_cookies_from_handler(handler).get(PORTAL_COOKIE_NAME)
        cookie_hdr = _portal_cookie_header(handler, raw_tok) if raw_tok else None
        name_dig = hashlib.blake2b(
            (user.display_name or "").encode("utf-8"), digest_size=4
        ).hexdigest()
        ui_filters = _user_ui_filters(user.id, db_path)
        seen = _user_seen(user.id, db_path)
        from user_job_notes import seen_digest
        from user_ui_filters import filters_digest

        me_etag = (
            f'"ume-{user.id}-r{int(user.state_rev or 1)}'
            f"-d{name_dig}-v{int(bool(user.email_verified))}"
            f'-s{seen_digest(seen) if seen is not None else "x"}'
            f'-f{filters_digest(ui_filters)}"'
        )
        if _etag_matches(handler, me_etag):
            _send_not_modified(
                handler,
                me_etag,
                vary="Cookie",
                extra={"Set-Cookie": cookie_hdr} if cookie_hdr else None,
            )
            return True
        _send_portal_json(
            handler,
            {"ok": True, "authenticated": True, "user": _user_payload(user, ui_filters, seen)},
            set_cookie=cookie_hdr,
            headers={
                "ETag": me_etag,
                "Cache-Control": "private, max-age=0, must-revalidate",
                "Vary": "Cookie",
            },
        )
        return True

    # GET /api/u/auth/verify?token=...
    if parts == ["api", "u", "auth", "verify"]:
        qs = parse_qs(getattr(parsed, "query", None) or "")
        token = (qs.get("token") or [""])[0]
        if _reject_if_rate_limited(
            handler,
            "verify",
            ip=_client_ip(handler),
            ip_limit=_env_int("JOBHUNTER_PORTAL_RATE_VERIFY", 20),
            email_limit=1,
            window_s=60,
            message="Too many verification attempts. Please wait a moment.",
        ):
            return True
        try:
            user = verify_email_token(token, path=db_path)
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True
        _send_portal_json(handler, {"ok": True, "verified": True, "user": user.to_public_dict()})
        return True

    # All remaining /api/u/* endpoints require a valid portal user session.
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True

    if parts[:3] == ["api", "u", "onboarding"]:
        from portal_onboarding import get_state, options_payload

        if parts == ["api", "u", "onboarding"]:
            _send_portal_json(handler, get_state(user.id, path=db_path))
            return True
        if parts == ["api", "u", "onboarding", "options"]:
            _send_portal_json(handler, options_payload(_onboarding_catalog_jobs(catalog_cache)))
            return True

    if parts == ["api", "u", "filter-presets"]:
        from filter_presets import list_store

        _send_portal_json(handler, list_store(f"user:{user.id}", path=db_path))
        return True

    if len(parts) >= 3 and parts[2] == "extras":
        from http_user_extras import try_user_extras_get

        return try_user_extras_get(handler, user, parts, db_path=db_path)

    if parts[:3] == ["api", "u", "resume"]:
        _handle_resume_get(handler, user, parts, parsed, db_path=db_path)
        return True

    cache = catalog_cache or get_portal_catalog_cache()
    qs = parse_qs(getattr(parsed, "query", None) or "")

    # GET /api/u/stamp — coalesced catalog + user-state revision probe (live poll)
    if parts == ["api", "u", "stamp"]:
        snap, hit = cache.get_snapshot(region="all")
        state_rev = int(user.state_rev or 1)
        catalog_etag = snap.etag
        state_etag = f'"ustate-{user.id}-r{state_rev}"'
        combined = f'"ustamp-c{snap.revision}-u{user.id}-r{state_rev}"'
        if _etag_matches(handler, combined):
            _send_not_modified(
                handler,
                combined,
                vary="Cookie",
                extra={
                    "X-Portal-Catalog-Cache": "hit" if hit else "miss",
                    "X-Portal-Revision": str(snap.revision),
                },
            )
            return True
        _send_portal_json(
            handler,
            {
                "ok": True,
                "catalog_rev": snap.revision,
                "catalog_etag": catalog_etag,
                "user_rev": state_rev,
                "state_etag": state_etag,
            },
            200,
            headers={
                "ETag": combined,
                "Cache-Control": "private, max-age=0, must-revalidate",
                "Vary": "Cookie",
                "X-Portal-Catalog-Cache": "hit" if hit else "miss",
                "X-Portal-Revision": str(snap.revision),
            },
        )
        return True

    # GET /api/u/catalog — pre-gzipped revision-keyed shared Open catalog
    if parts == ["api", "u", "catalog"]:
        region = (qs.get("region") or ["all"])[0]
        snap, hit = cache.get_snapshot(region=region)
        _send_preencoded_catalog(handler, snap, cache_hit=hit, cache=cache, head_only=False)
        return True

    # GET /api/u/state — compact per-user {job_id: {status, updated_at}} map
    if parts == ["api", "u", "state"]:
        state_rev, statuses = get_user_state(user.id, path=db_path)
        etag = f'"ustate-{user.id}-r{state_rev}"'
        if _etag_matches(handler, etag):
            cache.record_not_modified()
            _send_not_modified(
                handler,
                etag,
                vary="Accept-Encoding, Cookie",
            )
            return True
        counts = {"in_progress": 0, "stuck": 0, "applied": 0}
        for info in statuses.values():
            st = info.get("status")
            if st in counts:
                counts[st] += 1
        _send_portal_json(
            handler,
            {
                "ok": True,
                "user_rev": state_rev,
                "counts": counts,
                "statuses": statuses,
            },
            200,
            headers={
                "ETag": etag,
                "Cache-Control": "private, max-age=0, must-revalidate",
                "Vary": "Accept-Encoding, Cookie",
            },
            prefer_gzip=True,
        )
        return True

    # GET /api/u/jobs/delta?since=<rev> — shared-catalog changes since a revision (live add)
    if parts == ["api", "u", "jobs", "delta"]:
        try:
            since = int((qs.get("since") or [""])[0])
        except ValueError:
            _send_portal_json(handler, {"error": "since must be an integer revision"}, 400)
            return True
        snap, hit = cache.get_snapshot(region="all")
        etag = f'"udelta-{user.id}-s{since}-c{snap.revision}"'
        if _etag_matches(handler, etag):
            cache.record_not_modified()
            _send_not_modified(handler, etag, vary="Accept-Encoding, Cookie")
            return True
        _send_portal_json(
            handler,
            cache.delta_since(since, snap=snap),
            200,
            headers={
                "ETag": etag,
                "Cache-Control": "private, max-age=0, must-revalidate",
                "Vary": "Accept-Encoding, Cookie",
                "X-Portal-Catalog-Cache": "hit" if hit else "miss",
            },
            prefer_gzip=True,
        )
        return True

    # GET /api/u/jobs — merged queue view (open, in_progress, stuck, applied, all)
    if parts == ["api", "u", "jobs"]:
        queue = (qs.get("queue") or ["open"])[0]
        region = (qs.get("region") or ["all"])[0]
        q_str = (qs.get("q") or [""])[0]
        filters = _read_portal_filters(qs)
        try:
            limit = int((qs.get("limit") or ["80"])[0])
        except ValueError:
            limit = 80
        try:
            offset = int((qs.get("offset") or ["0"])[0])
        except ValueError:
            offset = 0

        snap, hit = cache.get_snapshot(region="all")
        state_rev, statuses = get_user_state(user.id, path=db_path)
        filt_sig = "|".join(f"{key}={filters[key]}" for key in sorted(filters))
        q_sig = hashlib.blake2b(
            f"{queue}|{region}|{q_str}|{limit}|{offset}|{filt_sig}".encode("utf-8"),
            digest_size=6,
        ).hexdigest()
        etag = f'"ujobs-{user.id}-c{snap.revision}-u{state_rev}-{q_sig}"'
        if _etag_matches(handler, etag):
            cache.record_not_modified()
            _send_not_modified(
                handler,
                etag,
                vary="Accept-Encoding, Cookie",
                extra={"X-Portal-Catalog-Cache": "hit" if hit else "miss"},
            )
            return True

        merged = filter_and_merge_user_jobs(
            snap,
            statuses,
            queue=queue,
            region=region,
            q=q_str,
            limit=limit,
            offset=offset,
            filters=filters or None,
        )
        merged["user_rev"] = state_rev
        _send_portal_json(
            handler,
            merged,
            200,
            headers={
                "ETag": etag,
                "Cache-Control": "private, max-age=0, must-revalidate",
                "Vary": "Accept-Encoding, Cookie",
                "X-Portal-Catalog-Cache": "hit" if hit else "miss",
            },
            prefer_gzip=True,
        )
        return True

    # GET /api/u/jobs/<id>/description — read-only sanitized JD for shared catalog jobs
    if len(parts) == 5 and parts[0:3] == ["api", "u", "jobs"] and parts[4] == "description":
        job_id = unquote(parts[3])
        snap, _hit = cache.get_snapshot(region="all")
        if job_id not in snap.job_ids:
            _send_portal_json(handler, {"error": "job not found in shared catalog"}, 404)
            return True
        if fetch_description is None:
            _send_portal_json(handler, {"id": job_id, "job_description": "", "chars": 0})
            return True
        raw, source = fetch_description(job_id)
        if raw is None:
            _send_portal_json(handler, {"error": "description not found"}, 404)
            return True
        cleaned = sanitize_description(raw) if sanitize_description else str(raw)
        payload = {
            "ok": True,
            "id": job_id,
            "job_description": cleaned,
            "source": source,
            "chars": len(cleaned),
        }
        if fetch_description_html is not None:
            try:
                html_side = fetch_description_html(job_id) or ""
            except Exception:
                html_side = ""
            if html_side:
                payload["description_html"] = html_side
        _send_portal_json(
            handler,
            payload,
            prefer_gzip=True,
            headers={"Vary": "Accept-Encoding, Cookie"},
        )
        return True

    _send_portal_json(handler, {"error": "not found"}, 404)
    return True


def try_handle_post(
    handler: Any,
    parts: list[str],
    payload: dict[str, Any] | None,
    *,
    catalog_cache: PortalCatalogCache | None = None,
    db_path: Path | None = None,
    origin_allowed: Callable[[str | None, str | None], bool] | None = None,
) -> bool:
    """Handle POST / PUT / PATCH /api/u/*."""
    if len(parts) < 2 or parts[0:2] != ["api", "u"]:
        return False

    if _reject_if_origin_blocked(handler, origin_allowed):
        return True

    data = payload if isinstance(payload, dict) else {}
    ip = _client_ip(handler)
    hdrs = getattr(handler, "headers", None)
    ua = str(hdrs.get("User-Agent") or "") if hdrs is not None else ""

    # POST /api/u/auth/register
    if parts == ["api", "u", "auth", "register"]:
        if _reject_if_rate_limited(
            handler,
            "register",
            ip=ip,
            email=str(data.get("email") or ""),
            ip_limit=_env_int("JOBHUNTER_PORTAL_RATE_REGISTER", 10),
            email_limit=_env_int("JOBHUNTER_PORTAL_RATE_REGISTER_EMAIL", 3),
            window_s=_env_int("JOBHUNTER_PORTAL_RATE_REGISTER_WINDOW", 600),
            message="Too many registration attempts. Please try again later.",
        ):
            return True
        try:
            res = register_user(
                str(data.get("email") or ""),
                str(data.get("password") or ""),
                display_name=str(data.get("display_name") or data.get("name") or ""),
                ip=ip,
                user_agent=ua,
                path=db_path,
            )
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True

        cookie = (
            _portal_cookie_header(handler, res["session_token"])
            if res.get("session_token")
            else None
        )
        body: dict[str, Any] = {
            "ok": True,
            "user": res["user"].to_public_dict(),
            "verification_required": bool(res["verification_required"]),
            "verification_status": res["verification_status"],
        }
        if res.get("dev_verify_token"):
            body["dev_verify_token"] = res["dev_verify_token"]
        _send_portal_json(handler, body, 201, set_cookie=cookie)
        return True

    # POST /api/u/auth/login
    if parts == ["api", "u", "auth", "login"]:
        email_raw = str(data.get("email") or "")
        if _reject_if_rate_limited(
            handler,
            "login",
            ip=ip,
            email=email_raw,
            ip_limit=_env_int("JOBHUNTER_PORTAL_RATE_LOGIN", 20),
            email_limit=_env_int("JOBHUNTER_PORTAL_RATE_LOGIN_EMAIL", 8),
            window_s=_env_int("JOBHUNTER_PORTAL_RATE_LOGIN_WINDOW", 60),
            message="Too many sign-in attempts. Please wait a moment.",
        ):
            return True
        try:
            user, token, _exp = authenticate_user(
                email_raw,
                str(data.get("password") or ""),
                ip=ip,
                user_agent=ua,
                path=db_path,
            )
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True

        _send_portal_json(
            handler,
            {
                "ok": True,
                "user": _user_payload(user, _user_ui_filters(user.id, db_path), _user_seen(user.id, db_path)),
            },
            200,
            set_cookie=_portal_cookie_header(handler, token),
        )
        return True

    # POST /api/u/auth/logout
    if parts == ["api", "u", "auth", "logout"]:
        cookies = _parse_cookies_from_handler(handler)
        raw_tok = cookies.get(PORTAL_COOKIE_NAME)
        if raw_tok:
            revoke_session(raw_tok, path=db_path)
        clear_portal_user_request_cache(handler)
        _send_portal_json(
            handler,
            {"ok": True},
            200,
            set_cookie=_portal_cookie_header(handler, None, clear=True),
        )
        return True

    # POST /api/u/auth/verify
    if parts == ["api", "u", "auth", "verify"]:
        if _reject_if_rate_limited(
            handler,
            "verify",
            ip=ip,
            ip_limit=_env_int("JOBHUNTER_PORTAL_RATE_VERIFY", 20),
            email_limit=1,
            window_s=60,
            message="Too many verification attempts. Please wait a moment.",
        ):
            return True
        try:
            user = verify_email_token(str(data.get("token") or ""), path=db_path)
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True
        _send_portal_json(handler, {"ok": True, "verified": True, "user": user.to_public_dict()})
        return True

    # Authenticated portal write endpoints
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send_portal_json(handler, {"error": "authentication required"}, 401)
        return True

    if parts[:3] == ["api", "u", "onboarding"]:
        from portal_onboarding import count_matches, save_onboarding

        if parts == ["api", "u", "onboarding", "preview"]:
            jobs = _onboarding_catalog_jobs(catalog_cache)
            if jobs is None:
                _send_portal_json(
                    handler,
                    {"ok": False, "error": "catalog unavailable", "matched": None, "total": None},
                    503,
                )
                return True
            counted = count_matches(jobs, (data or {}).get("prefs"))
            _send_portal_json(handler, {"ok": True, "matched": counted["matched"], "total": counted["total"]})
            return True
        if parts == ["api", "u", "onboarding"]:
            try:
                saved = save_onboarding(user.id, data or {}, path=db_path)
            except ValueError as exc:
                _send_portal_json(handler, {"error": str(exc)}, 400)
                return True
            _send_portal_json(handler, saved)
            return True

    if parts == ["api", "u", "filter-presets"]:
        from filter_presets import replace_store

        try:
            store = replace_store(f"user:{user.id}", data or {}, path=db_path)
        except ValueError as exc:
            _send_portal_json(handler, {"error": str(exc)}, 400)
            return True
        _send_portal_json(handler, store)
        return True

    # POST /api/u/ui-filters — last-used list filters (debounced by the client).
    if parts == ["api", "u", "ui-filters"]:
        from user_ui_filters import set_ui_filters

        try:
            saved = set_ui_filters(user.id, (data or {}).get("filters"), path=db_path)
        except ValueError as exc:
            _send_portal_json(handler, {"error": str(exc)}, 400)
            return True
        _send_portal_json(handler, {"ok": True, "ui_filters": saved})
        return True

    if len(parts) >= 3 and parts[2] == "extras":
        from http_user_extras import try_user_extras_post

        return try_user_extras_post(handler, user, parts, data, db_path=db_path)

    # PATCH /api/u/auth/me — display name only. Email stays read-only.
    if parts == ["api", "u", "auth", "me"]:
        verb = str(getattr(handler, "command", "") or "").upper()
        if verb not in {"PATCH", "PUT"}:
            _send_portal_json(handler, {"error": "method not allowed"}, 405)
            return True
        raw_name = data.get("display_name", data.get("name", ""))
        try:
            updated = update_display_name(user.id, str(raw_name or ""), path=db_path)
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True
        _send_portal_json(handler, {"ok": True, "user": updated.to_public_dict()})
        return True

    # POST /api/u/auth/password — current password required, scrypt via hash_password.
    if parts == ["api", "u", "auth", "password"]:
        if _reject_if_rate_limited(
            handler,
            "password",
            ip=ip,
            ip_limit=_env_int("JOBHUNTER_PORTAL_RATE_PASSWORD", 10),
            email_limit=1,
            window_s=_env_int("JOBHUNTER_PORTAL_RATE_PASSWORD_WINDOW", 600),
            message="Too many password changes. Please wait a moment.",
        ):
            return True
        keep = _parse_cookies_from_handler(handler).get(PORTAL_COOKIE_NAME)
        try:
            changed = change_password(
                user.id,
                str(data.get("current_password") or ""),
                str(data.get("new_password") or ""),
                keep_raw_token=keep,
                path=db_path,
            )
        except AuthError as exc:
            _send_portal_json(handler, {"error": exc.message, "code": exc.code}, exc.status)
            return True
        _send_portal_json(
            handler,
            {"ok": True, "sessions_revoked": int(changed.get("sessions_revoked") or 0)},
        )
        return True

    # POST /api/u/auth/logout-all — invalidate every portal session, including this one.
    if parts == ["api", "u", "auth", "logout-all"]:
        revoke_user_sessions(user.id, path=db_path)
        clear_portal_user_request_cache(handler)
        _send_portal_json(
            handler,
            {"ok": True},
            200,
            set_cookie=_portal_cookie_header(handler, None, clear=True),
        )
        return True

    if parts == ["api", "u", "resume"]:
        _send_portal_json(
            handler,
            {"error": "multipart form is required", "code": "bad_content_type"},
            415,
        )
        return True

    # POST|PUT|PATCH /api/u/jobs/<id>/status
    if len(parts) == 5 and parts[0:3] == ["api", "u", "jobs"] and parts[4] == "status":
        job_id = unquote(parts[3]).strip()
        status_raw = str(data.get("status") or "").strip().lower()
        if status_raw not in VALID_USER_STATUSES:
            _send_portal_json(
                handler,
                {
                    "error": "status must be one of: open, in_progress, stuck, applied",
                    "valid_statuses": sorted(VALID_USER_STATUSES),
                },
                400,
            )
            return True
        cache = catalog_cache or get_portal_catalog_cache()
        snap, _hit = cache.get_snapshot(region="all")
        if job_id not in snap.job_ids:
            _send_portal_json(handler, {"error": "job not found in shared catalog"}, 404)
            return True

        t0 = time.perf_counter()
        new_rev, clean_status, updated_at = set_user_job_status(
            user.id, job_id, status_raw, path=db_path
        )
        write_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        _send_portal_json(
            handler,
            {
                "ok": True,
                "job_id": job_id,
                "status": clean_status,
                "user_rev": new_rev,
                "updated_at": updated_at,
                "write_ms": write_ms,
            },
            200,
        )
        return True

    _send_portal_json(handler, {"error": "not found"}, 404)
    return True
