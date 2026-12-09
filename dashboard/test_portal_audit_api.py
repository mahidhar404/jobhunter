"""Portal API/auth edge matrix locks (keep-alive, allowlist, 304, raw, gzip, boot)."""

from __future__ import annotations

import gzip
import http.client
import io
import json
import os
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import portal_catalog  # noqa: E402
import portal_raw_jd  # noqa: E402
import portal_standalone  # noqa: E402
import user_portal_db  # noqa: E402

PW = "DummyPass!Audit47"
COOKIE = user_portal_db.PORTAL_COOKIE_NAME
STATIC = HERE / "static"

PORTAL_NEED_ASSETS = (
    "list_search.js",
    "list_search.css",
    "filter_drawer.js",
    "filter_drawer.css",
    "jd_format.js",
    "skills_extract.js",
    "jobs_map.js",
    "jobs_map.css",
    "portal_extras.js",
    "portal_extras.css",
)


@pytest.fixture(autouse=True)
def _reset_portal_limiter():
    user_portal_db.get_rate_limiter().reset()
    yield
    user_portal_db.get_rate_limiter().reset()


@pytest.fixture
def tiny_jobs_db(tmp_path):
    # Reuse unified fixture writers for schema parity with portal_catalog.
    from test_portal_unified import _fixture_job, _write_fixture_jobs_db

    db = tmp_path / "jobs.db"
    jobs = [_fixture_job(i) for i in range(12)]
    _write_fixture_jobs_db(db, jobs, revision=42)
    os.chmod(db, 0o444)
    yield db
    os.chmod(db, 0o644)


class _H:
    def __init__(self, method: str, path: str, *, headers=None):
        self.command = method
        self.path = path
        self.headers = dict(headers or {})
        self.wfile = io.BytesIO()
        self.client_address = ("100.64.2.10", 51234)
        self._status = None
        self._resp_headers: list[tuple[str, str]] = []

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        self._resp_headers.append((key, value))

    def end_headers(self):
        pass

    def header_map(self):
        return {k.lower(): v for k, v in self._resp_headers}


def test_allowlist_covers_portal_needed_assets_and_denies_app_js():
    for name in PORTAL_NEED_ASSETS:
        assert http_portal.is_portal_allowed_path([name], "GET"), name
    assert http_portal.is_portal_allowed_path(["vendor", "leaflet", "leaflet.js"], "GET")
    assert not http_portal.is_portal_allowed_path(["app.js"], "GET")


def test_standalone_static_map_includes_portal_needed_assets():
    for name in PORTAL_NEED_ASSETS:
        assert name in portal_standalone._STATIC_ASSETS, name
        assert (STATIC / name).is_file(), name
    # Every top-level standalone asset must stay inside the RBAC allowlist.
    for name in portal_standalone._STATIC_ASSETS:
        assert http_portal.is_portal_allowed_path([name], "GET"), name


def test_portal_js_boot_treats_only_401_as_signout():
    src = (STATIC / "portal.js").read_text(encoding="utf-8")
    me = src.split("function fetchPortalAuthMe", 1)[1].split("function boot()", 1)[0]
    assert 'r.status === 401' in me
    assert 'kind: "unauth"' in me
    assert 'kind: "transient"' in me
    boot = src.split("function boot()", 1)[1].split("// Event bindings", 1)[0]
    assert 'res.kind === "transient"' in boot
    assert "showAuthView()" in boot
    # Transient path must not clear snapshots / show auth.
    transient_block = boot.split('res.kind === "transient"', 1)[1].split("clearPortalSnapshots", 1)[0]
    assert "showAuthView" not in transient_block
    assert "clearPortalSnapshots" not in transient_block


def test_keepalive_memo_clears_across_cookie_changes(tmp_path):
    db = tmp_path / "ka.db"
    created = user_portal_db.register_user("ka-audit@example.test", PW, path=db)
    token = created["session_token"]

    class H:
        def __init__(self):
            self.headers: dict[str, str] = {}

    h = H()
    h.headers = {"Cookie": f"{COOKIE}={token}"}
    assert http_portal.get_portal_user(h, db_path=db) is not None
    h.headers = {}
    assert http_portal.get_portal_user(h, db_path=db) is None
    h.headers = {"Cookie": f"{COOKIE}=bogus"}
    assert http_portal.get_portal_user(h, db_path=db) is None
    http_portal.clear_portal_user_request_cache(h)
    h.headers = {"Cookie": f"{COOKIE}={token}"}
    assert http_portal.get_portal_user(h, db_path=db) is not None


def test_raw_description_prefers_gzip(tmp_path, monkeypatch):
    monkeypatch.setattr(user_portal_db, "require_email_verification", lambda: False)
    db = tmp_path / "raw.db"
    token = user_portal_db.register_user(
        "raw-gz@example.test", PW, path=db, send_email=False
    )["session_token"]
    raw = ("x" * 3000) + "<script>alert(1)</script>"

    class Snap:
        job_ids = frozenset({"job-gz"})

    class Cache:
        def get_snapshot(self, region="all"):
            return Snap(), True

    class Handler:
        def __init__(self):
            self.headers = {
                "Cookie": f"{COOKIE}={token}",
                "Accept-Encoding": "gzip",
            }
            self.wfile = io.BytesIO()
            self._status = None
            self._hdrs: dict[str, str] = {}

        def send_response(self, code, message=None):
            self._status = int(code)

        def send_header(self, key, value):
            self._hdrs[str(key).lower()] = str(value)

        def end_headers(self):
            pass

    h = Handler()
    assert portal_raw_jd.try_handle_raw_description(
        h,
        ["api", "u", "jobs", "job-gz", "description", "raw"],
        db_path=db,
        fetch_description=lambda _jid: (raw, "fixture"),
        catalog_cache=Cache(),
    )
    assert h._status == 200
    assert h._hdrs.get("content-encoding") == "gzip"
    body = gzip.decompress(h.wfile.getvalue())
    data = json.loads(body.decode("utf-8"))
    assert data["raw"] == raw
    assert "<script>" in data["raw"]


def test_standalone_serves_portal_assets_and_404s_app_js(tmp_path, tiny_jobs_db):
    db = tmp_path / "standalone_audit.db"
    server = portal_standalone.build_server(
        "127.0.0.1", 0, portal_db_path=db, jobs_db_path=tiny_jobs_db
    )
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def req(path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        hdrs = {"Host": f"127.0.0.1:{port}", **(headers or {})}
        conn.request("GET", path, headers=hdrs)
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body

    try:
        for name in (
            "list_search.js",
            "filter_drawer.js",
            "jd_format.js",
            "skills_extract.js",
            "list_search.css",
            "filter_drawer.css",
        ):
            st, _hd, body = req(f"/{name}", {"Accept-Encoding": "identity"})
            assert st == 200, name
            assert len(body) > 100
        st, _, body = req("/app.js")
        assert st == 404
        assert b"not found" in body
        leaflet = STATIC / "vendor" / "leaflet" / "leaflet.js"
        if leaflet.is_file():
            st, _, body = req("/vendor/leaflet/leaflet.js")
            assert st == 200 and len(body) > 100
    finally:
        server.shutdown()
        server.server_close()


def test_stamp_catalog_state_304_contracts(tmp_path, tiny_jobs_db):
    db = tmp_path / "etag.db"
    cache = portal_catalog.PortalCatalogCache(jobs_db_path=tiny_jobs_db)
    token = user_portal_db.register_user("etag-audit@example.test", PW, path=db)[
        "session_token"
    ]
    gz = {"Accept-Encoding": "gzip"}

    def get(path: str, headers: dict | None = None):
        hdrs = {**(headers or {})}
        hdrs["Cookie"] = f"{COOKIE}={token}"
        h = _H("GET", path, headers=hdrs)
        parsed = urlparse(path)
        parts = [p for p in parsed.path.split("/") if p]
        assert http_portal.try_handle_get(
            h, parts, parsed, catalog_cache=cache, db_path=db
        )
        return h

    for path in (
        "/api/u/stamp",
        "/api/u/state",
        "/api/u/catalog",
        "/api/u/jobs?queue=open&limit=5&offset=0",
        "/api/u/auth/me",
    ):
        first = get(path, gz)
        assert first._status == 200, path
        etag = first.header_map().get("etag")
        assert etag, path
        second = get(path, {**gz, "If-None-Match": etag})
        assert second._status == 304, path
        assert second.header_map().get("content-length") == "0"
        assert second.wfile.getvalue() == b""
