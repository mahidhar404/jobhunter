"""Static files, login page, and bookmark redirects. No fcntl.

HEAD serves Content-Length with an empty body (probes). GET uses Handler
``_send_file`` (cache-bust, login-or-index). URL contracts:
GET  /  /login  /app.js  /job_sort.js  /filters_snapshot.js  /pipeline-demo*  /discovery-pipeline.js
GET  /manifest.webmanifest  /service-worker.js  /icons/*
GET  /classic*  /ops-preview*  → 302 /
HEAD matches the static files above (empty path = index.html, no login gate).
"""

from __future__ import annotations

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
    if name == "manifest.webmanifest":
        return static_dir / "manifest.webmanifest", "application/manifest+json"
    if name == "service-worker.js":
        return static_dir / "service-worker.js", "application/javascript"
    if len(parts) == 2 and parts[0] == "icons" and parts[1] in _ICONS:
        return static_dir / "icons" / parts[1], "image/png"
    return None


def try_handle_head(handler: Any, parts: list[str], *, static_dir: Path) -> bool:
    """HEAD static files. True when handled (including missing-file 404)."""
    resolved = resolve_static(parts, static_dir)
    if resolved is None:
        return False
    path, ctype = resolved
    if not path.exists():
        handler.send_response(404)
        handler.end_headers()
        return True
    body = path.read_bytes()
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(body)))
    if ctype in ("text/html", "application/javascript"):
        handler.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        handler.send_header("Pragma", "no-cache")
        handler.send_header("Expires", "0")
    handler.end_headers()
    return True


def try_handle_get(handler: Any, parts: list[str], *, static_dir: Path) -> bool:
    """GET pages, JS, icons, and bookmark redirects. True when handled."""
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
