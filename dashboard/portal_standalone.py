"""Optional isolated-process runner for the User Portal.

Serves exactly the routes ``server.py`` mounts from ``http_portal`` (``/portal``,
``/app``, ``/api/u/*``) plus the portal's static assets. There are no OmniDex
admin routes in this process at all, so default-deny is structural: anything
else is ``404``.

``jobs.db`` is opened only through ``portal_catalog.connect_jobs_db_ro``
(``mode=ro`` + ``query_only`` + ``mmap_size=0``). User accounts, sessions and
statuses live in ``data/user_portal.db``.

    .venv/bin/python dashboard/portal_standalone.py --port 8789
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_DASH = Path(__file__).resolve().parent
_ROOT = _DASH.parent
for _p in (_DASH, _ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
from portal_raw_jd import try_handle_raw_description  # noqa: E402
from portal_catalog import PortalCatalogCache, connect_jobs_db_ro  # noqa: E402
from portal_resume import MAX_RESUME_REQUEST_BYTES  # noqa: E402
from user_portal_db import DEFAULT_PORTAL_DB_PATH, init_portal_db  # noqa: E402

STATIC_DIR = _DASH / "static"
DEFAULT_JOBS_DB_PATH = _ROOT / "data" / "jobs.db"
MAX_BODY_BYTES = 65536

# Keep in sync with http_portal._PORTAL_ALLOWED_STATIC (top-level files). Nested
# vendor/icons paths use is_portal_allowed_path + http_static.resolve_static.
_STATIC_ASSETS = {
    "theme.css": "text/css",
    "theme.js": "application/javascript",
    "portal.css": "text/css",
    "portal.js": "application/javascript",
    "jd_format.js": "application/javascript",
    "skills_extract.js": "application/javascript",
    "list_search.js": "application/javascript",
    "list_search.css": "text/css",
    "filter_drawer.js": "application/javascript",
    "filter_drawer.css": "text/css",
    "jobs_map.js": "application/javascript",
    "jobs_map.css": "text/css",
    "jobs_geo.js": "application/javascript",
    "portal_extras.js": "application/javascript",
    "portal_extras.css": "text/css",
    "omnidex-shell.css": "text/css",
    "portal_onboarding.css": "text/css",
    "portal_onboarding.js": "application/javascript",
    "catalog_tags.js": "application/javascript",
    "filters_snapshot.js": "application/javascript",
    "fit_filters.js": "application/javascript",
    "ops_filter_presets.js": "application/javascript",
    "manifest.webmanifest": "application/manifest+json",
    "service-worker.js": "application/javascript",
}


def _same_origin(origin: str | None, host: str | None) -> bool:
    if not origin:
        return True
    netloc = urlparse(origin).netloc.lower()
    return bool(host) and netloc == str(host).strip().lower()


def make_description_reader(jobs_db_path: Path):
    def fetch(job_id: str) -> tuple[str | None, str]:
        if not jobs_db_path.is_file():
            return None, "missing"
        conn = connect_jobs_db_ro(jobs_db_path, busy_timeout_ms=1000)
        try:
            row = conn.execute(
                "SELECT json_extract(payload_json, '$.job_description') AS jd FROM jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
        except sqlite3.Error:
            return None, "error"
        finally:
            conn.close()
        if row is None or not row["jd"]:
            return None, "missing"
        return str(row["jd"]), "jobs_db"

    return fetch


def make_handler(
    *,
    catalog_cache: PortalCatalogCache,
    portal_db_path: Path,
    jobs_db_path: Path,
    static_dir: Path = STATIC_DIR,
) -> type[BaseHTTPRequestHandler]:
    fetch_description = make_description_reader(jobs_db_path)

    class PortalHandler(BaseHTTPRequestHandler):
        server_version = "JobHunterPortal/1"
        protocol_version = "HTTP/1.1"

        def handle_one_request(self):
            from http_portal import clear_portal_user_request_cache

            clear_portal_user_request_cache(self)
            return super().handle_one_request()

        def log_message(self, fmt: str, *args: Any) -> None:
            if os.environ.get("JOBHUNTER_PORTAL_ACCESS_LOG"):
                super().log_message(fmt, *args)

        def _parts(self) -> tuple[Any, list[str]]:
            parsed = urlparse(self.path)
            return parsed, [p for p in parsed.path.split("/") if p]

        def _send_json(self, obj: dict[str, Any], status: int = 200) -> None:
            body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type: str, *, head_only: bool = False) -> None:
            body = path.read_bytes()
            if path.name == "portal.html":
                from portal_onboarding import inject_onboarding_assets

                body = inject_onboarding_assets(body)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _redirect_root(self) -> None:
            self.send_response(302)
            self.send_header("Location", "/portal")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _try_static(self, parts: list[str], *, head_only: bool = False) -> bool:
            """Serve portal shell + allowlisted static (never OmniDex app.js)."""
            if not parts:
                return False
            if len(parts) == 1:
                name = parts[0]
                if name in ("portal", "app") and (static_dir / "portal.html").is_file():
                    self._send_file(static_dir / "portal.html", "text/html", head_only=head_only)
                    return True
                if name in _STATIC_ASSETS and (static_dir / name).is_file():
                    self._send_file(static_dir / name, _STATIC_ASSETS[name], head_only=head_only)
                    return True
                return False
            # Nested vendor/icons — same RBAC gate as server.py.
            if not http_portal.is_portal_allowed_path(parts, "GET"):
                return False
            from http_static import resolve_static

            resolved = resolve_static(parts, static_dir)
            if resolved is None:
                return False
            path, ctype = resolved
            if not path.is_file():
                return False
            self._send_file(path, ctype, head_only=head_only)
            return True

        def do_HEAD(self) -> None:
            parsed, parts = self._parts()
            if not parts:
                self._redirect_root()
                return
            if http_portal.try_handle_head(
                self,
                parts,
                parsed,
                catalog_cache=catalog_cache,
                db_path=portal_db_path,
                origin_allowed=_same_origin,
            ):
                return
            if self._try_static(parts, head_only=True):
                return
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            parsed, parts = self._parts()
            if not parts:
                self._redirect_root()
                return
            if try_handle_raw_description(
                self,
                parts,
                db_path=portal_db_path,
                fetch_description=fetch_description,
                origin_allowed=_same_origin,
                catalog_cache=catalog_cache,
            ):
                return
            if http_portal.try_handle_get(
                self,
                parts,
                parsed,
                static_dir=static_dir,
                catalog_cache=catalog_cache,
                db_path=portal_db_path,
                fetch_description=fetch_description,
                origin_allowed=_same_origin,
            ):
                return
            if self._try_static(parts):
                return
            self._send_json({"error": "not found"}, 404)

        def do_POST(self) -> None:
            _parsed, parts = self._parts()
            if parts[:2] != ["api", "u"]:
                self._send_json({"error": "not found"}, 404)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length < 0:
                length = 0
            if parts == ["api", "u", "resume"]:
                if length > MAX_RESUME_REQUEST_BYTES:
                    self._send_json({"error": "payload too large"}, 413)
                    return
                raw_resume = self.rfile.read(length) if length else b""
                http_portal.try_handle_resume_post(
                    self,
                    parts,
                    raw_resume,
                    self.headers.get("Content-Type") or "",
                    catalog_cache=catalog_cache,
                    db_path=portal_db_path,
                    origin_allowed=_same_origin,
                )
                return
            if parts == ["api", "u", "extras", "files"]:
                if length > MAX_RESUME_REQUEST_BYTES:
                    self._send_json({"error": "payload too large"}, 413)
                    return
                raw_file = self.rfile.read(length) if length else b""
                from http_user_extras import try_handle_job_file_post

                try_handle_job_file_post(
                    self,
                    parts,
                    raw_file,
                    self.headers.get("Content-Type") or "",
                    db_path=portal_db_path,
                    origin_allowed=_same_origin,
                )
                return
            if length > MAX_BODY_BYTES:
                self._send_json({"error": "payload too large"}, 413)
                return
            raw = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json({"error": "bad json"}, 400)
                return
            if http_portal.try_handle_post(
                self,
                parts,
                payload if isinstance(payload, dict) else {},
                catalog_cache=catalog_cache,
                db_path=portal_db_path,
                origin_allowed=_same_origin,
            ):
                return
            self._send_json({"error": "not found"}, 404)

        do_PUT = do_POST
        do_PATCH = do_POST

        def do_DELETE(self) -> None:
            parsed, parts = self._parts()
            if http_portal.try_handle_delete(
                self,
                parts,
                parsed,
                db_path=portal_db_path,
                origin_allowed=_same_origin,
            ):
                return
            self._send_json({"error": "not found"}, 404)

    return PortalHandler


def build_server(
    host: str,
    port: int,
    *,
    portal_db_path: Path = DEFAULT_PORTAL_DB_PATH,
    jobs_db_path: Path = DEFAULT_JOBS_DB_PATH,
    static_dir: Path = STATIC_DIR,
) -> ThreadingHTTPServer:
    init_portal_db(portal_db_path)
    cache = PortalCatalogCache(jobs_db_path=jobs_db_path)
    handler = make_handler(
        catalog_cache=cache,
        portal_db_path=portal_db_path,
        jobs_db_path=jobs_db_path,
        static_dir=static_dir,
    )
    server = ThreadingHTTPServer((host, int(port)), handler)
    server.daemon_threads = True
    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Standalone Job Hunter User Portal")
    ap.add_argument("--host", default=os.environ.get("JOBHUNTER_PORTAL_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("JOBHUNTER_PORTAL_PORT", "8789")))
    ap.add_argument("--portal-db", default=str(DEFAULT_PORTAL_DB_PATH))
    ap.add_argument("--jobs-db", default=str(DEFAULT_JOBS_DB_PATH))
    args = ap.parse_args(argv)
    server = build_server(
        args.host,
        args.port,
        portal_db_path=Path(args.portal_db),
        jobs_db_path=Path(args.jobs_db),
    )
    print(
        f"User Portal listening on http://{args.host}:{args.port}/portal (jobs.db mode=ro)",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
