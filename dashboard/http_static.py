"""Static files, login page, and bookmark redirects. No fcntl.

HEAD serves Content-Length with an empty body (probes). GET uses Handler
``_send_file`` when the client does not accept gzip (cache-bust, login-or-index).
``Accept-Encoding: gzip`` gets precomputed gzip for ``.js`` ``.css`` ``.html``
``.svg`` ``.json``, cached by ``(path, mtime_ns, size)``. Every static response
sends ``Vary: Accept-Encoding``. Cache: JS/CSS with ``?v=`` → immutable year;
HTML and unversioned JS/CSS → must-revalidate + ETag; login/sw/satellite →
no-store. Brotli is not required (gzip only). URL contracts:
GET  /  /login  /app.js  /job_sort.js  /filters_snapshot.js  /pipeline-demo*  /discovery-pipeline.js
GET  /manifest.webmanifest  /service-worker.js  /icons/*
GET  /satellite.css  /satellite_nav.js
GET  /<any other safe file that exists under static/>, including /omnidex-beta.js
GET  /classic*  /ops-preview*  → 302 /
HEAD matches the static files above (empty path = index.html, no login gate).
"""

from __future__ import annotations

import gzip
import sys
import threading
from pathlib import Path
from typing import Any

_PIPELINE_HTML = {
    "pipeline-demo",
    "pipeline-demo.html",
}
_PIPELINE_PARTICLES_HTML = {
    "pipeline-demo-particles",
    "pipeline-demo-particles.html",
}
_ICONS = {
    "icon-192.png",
    "icon-512.png",
    "apple-touch-icon.png",
}
_CLASSIC = {"classic", "classic.html", "classic.js"}
_OPS_PREVIEW = {"ops-preview", "ops-preview.html"}
# Shell + scripts stamped with ?v=<build>. Same URL is immutable for that build.
_BUILD_STATIC = {
    "index.html",
    "app.js",
    "portal.html",
    "portal.js",
    "portal.css",
    "omnidex-shell.css",
    "theme.css",
    "theme.js",
    "job_sort.js",
    "filters_snapshot.js",
    "discovery-pipeline.js",
    "pipeline-demo.js",
    "pipeline-demo-particles.js",
    "ops_filter_presets.js",
    "fit_filters.js",
}
_NO_STORE = "no-cache, no-store, must-revalidate"
_REVALIDATE = "public, max-age=0, must-revalidate"
_IMMUTABLE = "public, max-age=31536000, immutable"
# Historical no-store names. Other .js/.css use the shell build cache.
_NO_STORE_NAMES = frozenset({
    "login.html",
    "service-worker.js",
    "satellite.css",
    "satellite_nav.js",
})
_STATIC_TYPES = {
    ".css": "text/css",
    ".gif": "image/gif",
    ".htm": "text/html",
    ".html": "text/html",
    ".ico": "image/x-icon",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".js": "application/javascript",
    ".json": "application/json",
    ".map": "application/json",
    ".mjs": "application/javascript",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".webp": "image/webp",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
_GZIP_SUFFIXES = frozenset({".js", ".css", ".html", ".svg", ".json"})
_GZIP_CACHE: dict[tuple, bytes] = {}
_GZIP_LOCK = threading.Lock()
_GZIP_CACHE_MAX = 64
_SHELL_HTML = frozenset({"index.html", "portal.html"})
# Login-gated documents stay on their existing routes. Do not publish them
# at /index.html or /portal.html via the generic static fallback.
_GATED_DOCUMENTS = _SHELL_HTML
_SHELL_ASSETS = (
    b"/theme.css",
    b"/theme.js",
    b"/portal.css",
    b"/omnidex-shell.css",
    b"/portal_onboarding.css",
    b"/portal_onboarding.js",
    b"/portal.js",
    b"/job_sort.js",
    b"/discovery-pipeline.js",
    b"/filters_snapshot.js",
    b"/ops_filter_presets.js",
    b"/fit_filters.js",
    b"/app.js",
)


def request_query_v(handler: Any) -> str:
    """``v`` query on the static request. Empty when the handler has no path."""
    raw = getattr(handler, "path", "") or ""
    try:
        from urllib.parse import parse_qs, urlparse

        vals = parse_qs(urlparse(str(raw)).query).get("v") or []
    except Exception:
        return ""
    return str(vals[0]).strip() if vals else ""


def static_cache_control(
    *,
    content_type: str,
    filename: str,
    query_v: str = "",
    build_id: str = "",
) -> str:
    """Cache policy for one static response.

    Any non-empty ``?v=`` on JS/CSS is immutable: HTML (or the loader) bumps
    the query when content changes, so the browser fetches a new URL and
    never serves a stale wrong bundle from a long-lived cache. Unversioned
    JS/CSS and all HTML revalidate with an ETag (``max-age=0, must-revalidate``)
    so a reload of the same build is a 304 and a new build is not stuck
    behind ``no-store``.
    """
    if content_type not in ("text/html", "application/javascript", "text/css"):
        return ""
    if filename in _NO_STORE_NAMES:
        return _NO_STORE
    version = (query_v or "").strip()
    is_js_css = content_type in ("application/javascript", "text/css")
    build_cached = filename in _BUILD_STATIC or is_js_css
    # Fingerprint contract: bump ?v= when bytes change. build_id is unused for
    # the immutable decision so portal custom stamps (blaze-1, jd-links-1, …)
    # long-cache the same way as ?v=<DASHBOARD_BUILD_ID>.
    if is_js_css and version and build_cached:
        return _IMMUTABLE
    if build_cached or content_type == "text/html":
        return _REVALIDATE
    return _NO_STORE


def _safe_static_segment(part: str) -> bool:
    if not part or part in (".", "..") or part.startswith("."):
        return False
    return "/" not in part and "\\" not in part and "\x00" not in part


def _resolve_existing_static(parts: list[str], static_dir: Path) -> tuple[Path, str] | None:
    """Serve one existing file under ``static_dir``. None when unsafe or absent."""
    if not parts or any(not _safe_static_segment(part) for part in parts):
        return None
    if len(parts) == 1 and parts[0] in _GATED_DOCUMENTS:
        return None
    root = static_dir.resolve()
    try:
        resolved = root.joinpath(*parts).resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    ctype = _STATIC_TYPES.get(resolved.suffix.lower())
    if not ctype:
        return None
    return resolved, ctype


def resolve_static(parts: list[str], static_dir: Path) -> tuple[Path, str] | None:
    """Map URL parts to (path, content-type). Empty parts → index.html."""
    if not parts:
        return static_dir / "index.html", "text/html"
    name = parts[0]
    if name == "app.js":
        return static_dir / "app.js", "application/javascript"
    if name == "job_sort.js":
        return static_dir / "job_sort.js", "application/javascript"
    if name == "filters_snapshot.js":
        return static_dir / "filters_snapshot.js", "application/javascript"
    if name in _PIPELINE_HTML:
        return static_dir / "pipeline-demo.html", "text/html"
    if name == "pipeline-demo.js":
        return static_dir / "pipeline-demo.js", "application/javascript"
    if name in _PIPELINE_PARTICLES_HTML:
        return static_dir / "pipeline-demo-particles.html", "text/html"
    if name == "pipeline-demo-particles.js":
        return static_dir / "pipeline-demo-particles.js", "application/javascript"
    if name == "discovery-pipeline.js":
        return static_dir / "discovery-pipeline.js", "application/javascript"
    if name == "satellite.css":
        return static_dir / "satellite.css", "text/css"
    if name == "satellite_nav.js":
        return static_dir / "satellite_nav.js", "application/javascript"
    if name == "theme.css":
        return static_dir / "theme.css", "text/css"
    if name == "theme.js":
        return static_dir / "theme.js", "application/javascript"
    if name == "portal.css":
        return static_dir / "portal.css", "text/css"
    if name == "portal.js":
        return static_dir / "portal.js", "application/javascript"
    if name in ("portal", "app"):
        return static_dir / "portal.html", "text/html"
    if name == "manifest.webmanifest":
        return static_dir / "manifest.webmanifest", "application/manifest+json"
    if name == "service-worker.js":
        return static_dir / "service-worker.js", "application/javascript"
    if len(parts) == 2 and parts[0] == "icons" and parts[1] in _ICONS:
        return static_dir / "icons" / parts[1], "image/png"
    return _resolve_existing_static(parts, static_dir)


def _header_get(handler: Any, name: str) -> str:
    hdrs = getattr(handler, "headers", None)
    if hdrs is None:
        return ""
    try:
        return str(hdrs.get(name) or "")
    except Exception:
        return ""


def client_accepts_gzip(handler: Any) -> bool:
    """True when ``Accept-Encoding`` lists gzip with a non-zero q value."""
    for part in _header_get(handler, "Accept-Encoding").split(","):
        bits = [b.strip() for b in part.strip().lower().split(";") if b.strip()]
        if not bits or bits[0] != "gzip":
            continue
        q = 1.0
        for bit in bits[1:]:
            if bit.startswith("q="):
                try:
                    q = float(bit[2:])
                except ValueError:
                    q = 0.0
        return q > 0
    return False


def static_gzip_cache_key(path: Path) -> tuple[str, int, int] | None:
    """``(path, mtime_ns, size)`` for the on-disk file. None when stat fails."""
    try:
        st = path.stat()
    except OSError:
        return None
    return (str(path), int(st.st_mtime_ns), int(st.st_size))


def reset_static_gzip_cache() -> None:
    with _GZIP_LOCK:
        _GZIP_CACHE.clear()


def static_gzip_cached(key: tuple) -> bytes | None:
    with _GZIP_LOCK:
        return _GZIP_CACHE.get(key)


def _gzip_bytes(raw: bytes) -> bytes:
    try:
        return gzip.compress(raw, compresslevel=9, mtime=0)
    except TypeError:
        return gzip.compress(raw, compresslevel=9)


def _cache_store(key: tuple, payload: bytes) -> bytes:
    with _GZIP_LOCK:
        existing = _GZIP_CACHE.get(key)
        if existing is not None:
            return existing
        if len(_GZIP_CACHE) >= _GZIP_CACHE_MAX:
            _GZIP_CACHE.clear()
        _GZIP_CACHE[key] = payload
        return payload


def cached_static_gzip(path: Path) -> bytes | None:
    """Gzip of the file bytes, cached by ``(path, mtime_ns, size)``.

    Returns None when the suffix is not compressible or the file is missing.
    """
    if path.suffix.lower() not in _GZIP_SUFFIXES:
        return None
    key = static_gzip_cache_key(path)
    if key is None or not path.is_file():
        return None
    hit = static_gzip_cached(key)
    if hit is not None:
        return hit
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    return _cache_store(key, _gzip_bytes(raw))


def _lookup_build_id(static_dir: Path) -> str:
    """Build id already computed by the running server, else a one-time digest."""
    want = ""
    try:
        want = str(static_dir.resolve())
    except OSError:
        want = str(static_dir)
    for mod in list(sys.modules.values()):
        if mod is None:
            continue
        bid = getattr(mod, "DASHBOARD_BUILD_ID", None)
        static = getattr(mod, "STATIC_DIR", None)
        if not isinstance(bid, str) or not bid.strip() or static is None:
            continue
        try:
            same = str(Path(static).resolve()) == want
        except OSError:
            same = False
        if same:
            return bid.strip()
    try:
        from dashboard_auth import compute_dashboard_build_id

        root = static_dir.parent.parent if static_dir.name == "static" else static_dir.parent
        return compute_dashboard_build_id(root, static_dir).strip()
    except Exception:
        return ""


def _bound_port() -> int:
    try:
        import dashboard_auth

        return int(dashboard_auth._dashboard_bound_port)
    except Exception:
        return 0


def _html_nonce() -> str:
    try:
        from dashboard_auth import csp_nonce

        return str(csp_nonce() or "")
    except Exception:
        return ""


def _stamp_shell(path: Path, body: bytes, build_id: str, port: int) -> bytes:
    if path.name == "portal.html":
        from portal_onboarding import inject_onboarding_assets

        body = inject_onboarding_assets(body)
    if path.name not in _SHELL_HTML or not build_id:
        return body
    stamp = build_id.encode("ascii", "ignore")
    for asset in _SHELL_ASSETS:
        body = body.replace(b'src="' + asset + b'"', b'src="' + asset + b'?v=' + stamp + b'"')
        body = body.replace(b'href="' + asset + b'"', b'href="' + asset + b'?v=' + stamp + b'"')
    if path.name == "index.html" and b'name="jh-build"' not in body:
        meta = (
            b'<meta name="jh-build" content="'
            + stamp
            + b'">\n<meta name="jh-port" content="'
            + str(port).encode("ascii", "ignore")
            + b'">\n'
        )
        body = body.replace(b"</head>", meta + b"</head>", 1)
    return body


def _etag_for(content_type: str, build_id: str, path: Path | None = None) -> str:
    build = (build_id or "").strip()
    if content_type == "text/html":
        nonce = _html_nonce()
        if build and nonce:
            return f'"{build}.{nonce}"'
        if nonce:
            return f'"{nonce}"'
        if build:
            return f'"{build}"'
        return ""
    # jd_format.js is referenced with a fixed ?v= query in the locked shell
    # HTML. Fold mtime and size into the ETag so a formatter deploy is not
    # stuck behind a 304 for that same URL.
    stamp = ""
    if path is not None and path.name == "jd_format.js":
        try:
            st = path.stat()
        except OSError:
            st = None
        if st is not None:
            stamp = f".{st.st_mtime_ns:x}.{st.st_size:x}"
    if build or stamp:
        return f'"{build}{stamp}"'
    return ""


def _etag_matches(handler: Any, etag: str) -> bool:
    if not etag:
        return False
    inm = _header_get(handler, "If-None-Match")
    return etag in {part.strip() for part in inm.split(",") if part.strip()}


def _mark_vary(handler: Any) -> None:
    handler.send_header("Vary", "Accept-Encoding")
    try:
        setattr(handler, "_jh_static_vary", True)
    except Exception:
        return


def _encoded_payload(
    path: Path,
    content_type: str,
    *,
    build_id: str,
    accept_gzip: bool,
) -> tuple[bytes, bool]:
    """Return ``(body, gzipped)``. HTML is shell-stamped and nonce-stamped first.

    Unchanged files use the ``(path, mtime_ns, size)`` cache. Stamped HTML adds
    build, port, and the CSP nonce so those bytes are not reused for another stamp.
    """
    suffix = path.suffix.lower()
    compressible = accept_gzip and suffix in _GZIP_SUFFIXES
    if content_type != "text/html":
        if compressible:
            cached = cached_static_gzip(path)
            if cached is not None:
                return cached, True
        return path.read_bytes(), False
    raw = path.read_bytes()
    prepared = _stamp_shell(path, raw, build_id, _bound_port())
    try:
        from dashboard_auth import stamp_html_script_nonces

        prepared = stamp_html_script_nonces(prepared)
    except Exception:
        pass
    if not compressible:
        return prepared, False
    key = static_gzip_cache_key(path)
    if key is None:
        return _gzip_bytes(prepared), True
    variant: tuple = key
    if prepared != raw:
        variant = (key[0], key[1], key[2], build_id, str(_bound_port()), _html_nonce())
    hit = static_gzip_cached(variant)
    if hit is not None:
        return hit, True
    return _cache_store(variant, _gzip_bytes(prepared)), True


def _write_static(
    handler: Any,
    path: Path,
    content_type: str,
    *,
    static_dir: Path,
    build_id: str,
    head: bool,
    extra_headers: dict[str, str] | None,
    allow_build_lookup: bool,
) -> None:
    bid = (build_id or "").strip()
    if not bid and allow_build_lookup:
        bid = _lookup_build_id(static_dir)
    cache = static_cache_control(
        content_type=content_type,
        filename=path.name,
        query_v=request_query_v(handler),
        build_id=bid,
    )
    etag = _etag_for(content_type, bid, path)
    if cache == _REVALIDATE and bid and _etag_matches(handler, etag):
        handler.send_response(304)
        flush = getattr(handler, "_flush_session_cookie_header", None)
        if callable(flush):
            flush()
        handler.send_header("ETag", etag)
        handler.send_header("Cache-Control", cache)
        _mark_vary(handler)
        if not head and bid:
            handler.send_header("X-JH-Build", bid)
        handler.end_headers()
        return
    try:
        payload, gzipped = _encoded_payload(
            path,
            content_type,
            build_id=bid,
            accept_gzip=client_accepts_gzip(handler),
        )
    except OSError:
        handler.send_response(404)
        _mark_vary(handler)
        handler.end_headers()
        return
    handler.send_response(200)
    flush = getattr(handler, "_flush_session_cookie_header", None)
    if callable(flush):
        flush()
    handler.send_header("Content-Type", content_type)
    if gzipped:
        handler.send_header("Content-Encoding", "gzip")
    _mark_vary(handler)
    handler.send_header("Content-Length", str(len(payload)))
    if cache:
        handler.send_header("Cache-Control", cache)
        if cache == _NO_STORE:
            handler.send_header("Pragma", "no-cache")
            handler.send_header("Expires", "0")
        elif cache == _REVALIDATE and etag:
            handler.send_header("ETag", etag)
        if not head and bid:
            handler.send_header("X-JH-Build", bid)
    for name, value in (extra_headers or {}).items():
        handler.send_header(name, value)
    handler.end_headers()
    if head:
        return
    try:
        handler.wfile.write(payload)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
        return


def try_handle_head(
    handler: Any,
    parts: list[str],
    *,
    static_dir: Path,
    build_id: str = "",
) -> bool:
    """HEAD static files. True when handled (including missing-file 404)."""
    resolved = resolve_static(parts, static_dir)
    if resolved is None:
        return False
    path, ctype = resolved
    if not path.is_file():
        handler.send_response(404)
        _mark_vary(handler)
        handler.end_headers()
        return True
    _write_static(
        handler,
        path,
        ctype,
        static_dir=static_dir,
        build_id=build_id,
        head=True,
        extra_headers=None,
        allow_build_lookup=False,
    )
    return True


def _delegate_send_file(
    original: Any,
    path: Any,
    content_type: str,
    inline_filename: str | None,
    attachment: bool,
    extra_headers: dict[str, str] | None,
) -> Any:
    try:
        return original(
            path,
            content_type,
            inline_filename,
            attachment=attachment,
            extra_headers=extra_headers,
        )
    except TypeError:
        if extra_headers:
            try:
                return original(path, content_type, extra_headers=extra_headers)
            except TypeError:
                return original(path, content_type)
        return original(path, content_type)


def try_handle_get(handler: Any, parts: list[str], *, static_dir: Path, build_id: str = "") -> bool:
    """GET pages, JS, icons, and bookmark redirects. True when handled."""
    original_send = getattr(handler, "_send_file", None)
    original_end = getattr(handler, "end_headers", None)
    patched_send = False
    patched_end = False

    def _end_with_vary(*args: Any, **kwargs: Any) -> Any:
        if not getattr(handler, "_jh_static_vary", False):
            _mark_vary(handler)
        return original_end(*args, **kwargs)

    def _gzip_send_file(
        path: Any,
        content_type: str,
        inline_filename: str | None = None,
        *,
        attachment: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        file_path = Path(path)
        if (
            attachment
            or inline_filename
            or not file_path.is_file()
            or file_path.suffix.lower() not in _GZIP_SUFFIXES
        ):
            return _delegate_send_file(
                original_send,
                path,
                content_type,
                inline_filename,
                attachment,
                extra_headers,
            )
        _write_static(
            handler,
            file_path,
            content_type,
            static_dir=static_dir,
            build_id=build_id,
            head=False,
            extra_headers=extra_headers,
            allow_build_lookup=True,
        )
        return None

    if client_accepts_gzip(handler) and callable(original_send):
        handler._send_file = _gzip_send_file
        patched_send = True
    if callable(original_end):
        handler.end_headers = _end_with_vary
        patched_end = True
    try:
        if not parts:
            handler._serve_login_or_index()
            return True
        if parts == ["login"]:
            login_path = static_dir / "login.html"
            if login_path.is_file():
                handler._send_file(login_path, "text/html")
            else:
                handler._send_json({"error": "not found"}, 404)
            return True
        if parts[0] in _CLASSIC:
            handler.send_response(302)
            handler.send_header("Location", "/")
            handler.end_headers()
            return True
        if parts[0] in _OPS_PREVIEW:
            handler.send_response(302)
            handler.send_header("Location", "/")
            handler.end_headers()
            return True
        if parts[0] == "service-worker.js":
            handler._send_file(
                static_dir / "service-worker.js",
                "application/javascript",
                extra_headers={"Service-Worker-Allowed": "/"},
            )
            return True
        resolved = resolve_static(parts, static_dir)
        if resolved is None:
            return False
        path, ctype = resolved
        handler._send_file(path, ctype)
        return True
    finally:
        if patched_send:
            handler._send_file = original_send
        if patched_end:
            handler.end_headers = original_end
        try:
            delattr(handler, "_jh_static_vary")
        except Exception:
            pass
