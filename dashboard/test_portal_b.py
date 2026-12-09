"""Comprehensive tests for Competitor B multi-user Portal, RBAC, pre-gzipped ETag cache, and Dark/Light theme."""

from __future__ import annotations

import gzip
import importlib.util
import io
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock
from urllib.parse import urlparse

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
for _p in (HERE, ROOT, SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import portal_catalog  # noqa: E402
import user_portal_db  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_portal_catalog_snap(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(
        portal_catalog,
        "_DISK_SNAP_DIR",
        tmp_path_factory.mktemp("portal_catalog_snap_b"),
    )


class _FakePortalHandler:
    """Lightweight HTTP handler stand-in for testing http_portal directly."""

    def __init__(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        client_address: tuple[str, int] = ("100.64.2.10", 51234),
    ):
        self.command = method
        self.path = path
        self.headers = headers or {}
        self.wfile = io.BytesIO()
        self.client_address = client_address
        self._status: int | None = None
        self._resp_headers: list[tuple[str, str]] = []

    def send_response(self, code: int, message: str | None = None) -> None:
        self._status = int(code)

    def send_header(self, key: str, value: str) -> None:
        self._resp_headers.append((key, value))

    def end_headers(self) -> None:
        pass

    def header_map(self) -> dict[str, str]:
        return {k.lower(): v for k, v in self._resp_headers}

    def raw_body(self) -> bytes:
        return self.wfile.getvalue()

    def json_body(self) -> dict:
        raw = self.raw_body()
        if self.header_map().get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")) if raw else {}


def _extract_cookie(handler: _FakePortalHandler, name: str = user_portal_db.PORTAL_COOKIE_NAME) -> str:
    sc = handler.header_map().get("set-cookie", "")
    assert f"{name}=" in sc, f"Missing cookie {name} in {sc!r}"
    return sc.split(f"{name}=", 1)[1].split(";", 1)[0]


def _make_catalog(jobs: list[dict], rev_box: dict[str, int] | None = None) -> portal_catalog.PortalCatalogCache:
    box = rev_box if rev_box is not None else {"rev": 1}
    return portal_catalog.PortalCatalogCache(
        revision_reader=lambda: box["rev"],
        jobs_reader=lambda: list(jobs),
    )


def _sample_jobs(count: int = 5) -> list[dict]:
    out = []
    for i in range(count):
        out.append(
            {
                "id": f"job-{i}",
                "company": f"Acme AI {i % 25}",
                "title": f"Senior ML Engineer {i}",
                "location": "San Francisco, CA" if i % 3 else "Bengaluru, India",
                "region": "us" if i % 3 else "india",
                "work_mode": ("remote", "hybrid", "onsite")[i % 3],
                "source": "greenhouse",
                "date_posted": "2026-11-28T10:00:00+00:00",
                "created_at": "2026-11-29T10:00:00+00:00",
                "apply_url": f"https://boards.greenhouse.io/acme/jobs/{i}",
                "job_url": f"https://boards.greenhouse.io/acme/jobs/{i}",
                "salary_min": 160000 + (i % 5) * 10000,
                "salary_max": 220000 + (i % 5) * 10000,
                "min_yoe": 3,
                "skill_tags": ["python", "pytorch", "sql"],
                "status": "discovered",
                # Personal Yogesh fields that MUST be stripped from shared catalog:
                "status_detail": "Yogesh private note",
                "resume_path": f"resumes/job-{i}/resume.pdf",
                "resume_on_disk": True,
                "session_key": f"agent:job-hunter:job-{i}",
                "qa_log": [{"q": "secret", "a": "private"}],
                "applied_email": "private-owner@example.com",
            }
        )
    return out


# ---------------------------------------------------------------------------
# 1. Auth, DB WAL safety, validation, duplicates, logout, rate limit, verify
# ---------------------------------------------------------------------------


def test_portal_db_microsd_wal_pragmas(tmp_path):
    db_path = tmp_path / "user_portal.db"
    user_portal_db.init_portal_db(db_path)
    conn = user_portal_db.connect_portal_db(db_path)
    try:
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
        sync = int(conn.execute("PRAGMA synchronous").fetchone()[0])
        mmap = int(conn.execute("PRAGMA mmap_size").fetchone()[0])
        fk = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
        assert jm == "wal"
        assert sync == 2  # FULL
        assert mmap == 0
        assert fk == 1
    finally:
        conn.close()


def test_email_registration_login_logout_validation_and_duplicates(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    user_portal_db.get_rate_limiter().reset()
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)
    monkeypatch.delenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", raising=False)

    # Invalid email rejected (400)
    h_bad_email = _FakePortalHandler("POST", "/api/u/auth/register")
    http_portal.try_handle_post(
        h_bad_email,
        ["api", "u", "auth", "register"],
        {"email": "not-an-email", "password": "strongpassword123"},
        db_path=db_path,
    )
    assert h_bad_email._status == 400

    # Short password rejected (400)
    h_bad_pw = _FakePortalHandler("POST", "/api/u/auth/register")
    http_portal.try_handle_post(
        h_bad_pw,
        ["api", "u", "auth", "register"],
        {"email": "alice@example.com", "password": "short"},
        db_path=db_path,
    )
    assert h_bad_pw._status == 400

    # Valid registration with mixed-case email -> normalized, 201 + HttpOnly SameSite=Lax cookie
    h_reg = _FakePortalHandler(
        "POST",
        "/api/u/auth/register",
        headers={"X-Forwarded-Proto": "https"},
    )
    http_portal.try_handle_post(
        h_reg,
        ["api", "u", "auth", "register"],
        {"email": "  Alice@Example.COM ", "password": "StrongPassword!1", "display_name": "Alice"},
        db_path=db_path,
    )
    assert h_reg._status == 201
    body = h_reg.json_body()
    assert body["ok"] is True
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["role"] == "user"
    sc = h_reg.header_map()["set-cookie"]
    assert "HttpOnly" in sc
    assert "SameSite=Lax" in sc
    assert "Secure" in sc
    reg_token = _extract_cookie(h_reg)

    # Password is hashed (not plaintext) and raw session token is NOT stored in DB
    conn = sqlite3.connect(str(db_path))
    pw_hash = conn.execute("SELECT password_hash FROM users WHERE email='alice@example.com'").fetchone()[0]
    assert "StrongPassword!1" not in pw_hash
    assert pw_hash.startswith(("scrypt$", "pbkdf2_sha256$"))
    sess_hash = conn.execute("SELECT token_hash FROM user_sessions").fetchone()[0]
    assert sess_hash != reg_token
    conn.close()

    # Duplicate email (case-insensitive) -> 409
    h_dup = _FakePortalHandler("POST", "/api/u/auth/register")
    http_portal.try_handle_post(
        h_dup,
        ["api", "u", "auth", "register"],
        {"email": "alice@example.com", "password": "AnotherPassword!2"},
        db_path=db_path,
    )
    assert h_dup._status == 409
    assert h_dup.json_body()["code"] == "email_exists"

    # /api/u/auth/me works with cookie
    h_me = _FakePortalHandler(
        "GET",
        "/api/u/auth/me",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={reg_token}"},
    )
    http_portal.try_handle_get(h_me, ["api", "u", "auth", "me"], urlparse(h_me.path), db_path=db_path)
    assert h_me._status == 200
    assert h_me.json_body()["user"]["email"] == "alice@example.com"
    me_cookie = h_me.header_map().get("set-cookie", "")
    assert f"{user_portal_db.PORTAL_COOKIE_NAME}=" in me_cookie
    assert f"Max-Age={user_portal_db.SESSION_TTL_S}" in me_cookie

    # Logout revokes DB session and clears cookie
    h_out = _FakePortalHandler(
        "POST",
        "/api/u/auth/logout",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={reg_token}"},
    )
    http_portal.try_handle_post(h_out, ["api", "u", "auth", "logout"], {}, db_path=db_path)
    assert h_out._status == 200
    assert "Max-Age=0" in h_out.header_map()["set-cookie"]

    # Revoked token rejected (401)
    h_me2 = _FakePortalHandler(
        "GET",
        "/api/u/auth/me",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={reg_token}"},
    )
    http_portal.try_handle_get(h_me2, ["api", "u", "auth", "me"], urlparse(h_me2.path), db_path=db_path)
    assert h_me2._status == 401

    # Wrong password -> 401
    h_bad_login = _FakePortalHandler("POST", "/api/u/auth/login")
    http_portal.try_handle_post(
        h_bad_login,
        ["api", "u", "auth", "login"],
        {"email": "alice@example.com", "password": "WrongPassword!9"},
        db_path=db_path,
    )
    assert h_bad_login._status == 401

    # Correct password -> 200 + fresh session cookie
    h_login = _FakePortalHandler("POST", "/api/u/auth/login")
    http_portal.try_handle_post(
        h_login,
        ["api", "u", "auth", "login"],
        {"email": "ALICE@example.com", "password": "StrongPassword!1"},
        db_path=db_path,
    )
    assert h_login._status == 200
    login_token = _extract_cookie(h_login)
    assert login_token != reg_token


def test_auth_rate_limiter_enforces_429(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    user_portal_db.get_rate_limiter().reset()
    monkeypatch.setenv("JOBHUNTER_PORTAL_RATE_LOGIN", "3")
    monkeypatch.setenv("JOBHUNTER_PORTAL_RATE_LOGIN_WINDOW", "60")

    for _ in range(3):
        h = _FakePortalHandler("POST", "/api/u/auth/login", client_address=("100.64.9.9", 1234))
        http_portal.try_handle_post(
            h,
            ["api", "u", "auth", "login"],
            {"email": "nobody@example.com", "password": "wrongpassword"},
            db_path=db_path,
        )
        assert h._status == 401

    h4 = _FakePortalHandler("POST", "/api/u/auth/login", client_address=("100.64.9.9", 1234))
    http_portal.try_handle_post(
        h4,
        ["api", "u", "auth", "login"],
        {"email": "nobody@example.com", "password": "wrongpassword"},
        db_path=db_path,
    )
    assert h4._status == 429
    assert int(h4.header_map()["retry-after"]) >= 1
    assert h4.json_body()["code"] == "rate_limited"


def test_optional_email_verification_flow(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    user_portal_db.get_rate_limiter().reset()
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "1")
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)

    h_reg = _FakePortalHandler("POST", "/api/u/auth/register")
    http_portal.try_handle_post(
        h_reg,
        ["api", "u", "auth", "register"],
        {"email": "verifyme@example.com", "password": "VerifyPassword!1"},
        db_path=db_path,
    )
    assert h_reg._status == 201
    reg_body = h_reg.json_body()
    assert reg_body["verification_required"] is True
    vtok = reg_body["dev_verify_token"]
    assert vtok

    # Unverified login blocked (403)
    h_pre = _FakePortalHandler("POST", "/api/u/auth/login")
    http_portal.try_handle_post(
        h_pre,
        ["api", "u", "auth", "login"],
        {"email": "verifyme@example.com", "password": "VerifyPassword!1"},
        db_path=db_path,
    )
    assert h_pre._status == 403
    assert h_pre.json_body()["code"] == "email_unverified"

    # Verify via GET /api/u/auth/verify?token=...
    h_ver = _FakePortalHandler("GET", f"/api/u/auth/verify?token={vtok}")
    http_portal.try_handle_get(
        h_ver,
        ["api", "u", "auth", "verify"],
        urlparse(h_ver.path),
        db_path=db_path,
    )
    assert h_ver._status == 200
    assert h_ver.json_body()["verified"] is True

    # Now login succeeds (200)
    h_post = _FakePortalHandler("POST", "/api/u/auth/login")
    http_portal.try_handle_post(
        h_post,
        ["api", "u", "auth", "login"],
        {"email": "verifyme@example.com", "password": "VerifyPassword!1"},
        db_path=db_path,
    )
    assert h_post._status == 200


# ---------------------------------------------------------------------------
# 2. Strict Tenant Isolation (User A vs User B vs Yogesh personal jobs.status)
# ---------------------------------------------------------------------------


def test_strict_tenant_isolation_and_owner_status_protection(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    user_portal_db.get_rate_limiter().reset()
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)
    monkeypatch.delenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", raising=False)

    # Yogesh already applied to job-0, is stuck on job-1, and deleted job-del.
    raw_jobs = _sample_jobs(4)
    raw_jobs[0]["status"] = "applied"
    raw_jobs[1]["status"] = "stuck"
    raw_jobs[3]["status"] = "deleted"
    original_statuses = {j["id"]: j["status"] for j in raw_jobs}
    cache = _make_catalog(raw_jobs)

    # Register User A and User B
    res_a = user_portal_db.register_user("usera@example.com", "PasswordA!1", path=db_path)
    res_b = user_portal_db.register_user("userb@example.com", "PasswordB!1", path=db_path)
    tok_a = res_a["session_token"]
    tok_b = res_b["session_token"]

    # Shared catalog excludes deleted job-3, includes job-0/1/2, strips Yogesh's personal fields
    h_cat = _FakePortalHandler(
        "GET",
        "/api/u/catalog",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_a}", "Accept-Encoding": "gzip"},
    )
    http_portal.try_handle_get(h_cat, ["api", "u", "catalog"], urlparse(h_cat.path), catalog_cache=cache, db_path=db_path)
    assert h_cat._status == 200
    cat_jobs = h_cat.json_body()["jobs"]
    cat_ids = {j["id"] for j in cat_jobs}
    assert cat_ids == {"job-0", "job-1", "job-2"}
    for j in cat_jobs:
        assert "status" not in j
        assert "resume_path" not in j
        assert "session_key" not in j
        assert "qa_log" not in j
        assert "applied_email" not in j
        assert j["apply_url"].startswith("https://boards.greenhouse.io/")
        assert j["apply_resolved"] is True

    # User A sets job-0 -> in_progress, job-1 -> applied, job-2 -> stuck
    for jid, st in (("job-0", "in_progress"), ("job-1", "applied"), ("job-2", "stuck")):
        h = _FakePortalHandler(
            "POST",
            f"/api/u/jobs/{jid}/status",
            headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_a}"},
        )
        http_portal.try_handle_post(
            h, ["api", "u", "jobs", jid, "status"], {"status": st}, catalog_cache=cache, db_path=db_path
        )
        assert h._status == 200
        assert h.json_body()["status"] == st

    # User B sets ONLY job-0 -> applied
    h_b = _FakePortalHandler(
        "POST",
        "/api/u/jobs/job-0/status",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_b}"},
    )
    http_portal.try_handle_post(
        h_b, ["api", "u", "jobs", "job-0", "status"], {"status": "applied"}, catalog_cache=cache, db_path=db_path
    )
    assert h_b._status == 200

    # Verify User A's queues
    for q_name, expected_ids in (
        ("open", set()),
        ("in_progress", {"job-0"}),
        ("applied", {"job-1"}),
        ("stuck", {"job-2"}),
    ):
        hq = _FakePortalHandler(
            "GET",
            f"/api/u/jobs?queue={q_name}",
            headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_a}"},
        )
        http_portal.try_handle_get(hq, ["api", "u", "jobs"], urlparse(hq.path), catalog_cache=cache, db_path=db_path)
        assert hq._status == 200
        got = {j["id"] for j in hq.json_body()["jobs"]}
        assert got == expected_ids, f"User A queue={q_name}: {got} != {expected_ids}"

    # Verify User B's queues (completely isolated from User A and from Yogesh!)
    for q_name, expected_ids in (
        ("open", {"job-1", "job-2"}),
        ("in_progress", set()),
        ("applied", {"job-0"}),
        ("stuck", set()),
    ):
        hq = _FakePortalHandler(
            "GET",
            f"/api/u/jobs?queue={q_name}",
            headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_b}"},
        )
        http_portal.try_handle_get(hq, ["api", "u", "jobs"], urlparse(hq.path), catalog_cache=cache, db_path=db_path)
        assert hq._status == 200
        got = {j["id"] for j in hq.json_body()["jobs"]}
        assert got == expected_ids, f"User B queue={q_name}: {got} != {expected_ids}"

    # User A moves job-1 back to 'open' -> removes override row cleanly
    h_reopen = _FakePortalHandler(
        "POST",
        "/api/u/jobs/job-1/status",
        headers={"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={tok_a}"},
    )
    http_portal.try_handle_post(
        h_reopen, ["api", "u", "jobs", "job-1", "status"], {"status": "open"}, catalog_cache=cache, db_path=db_path
    )
    assert h_reopen._status == 200
    _rev, a_states = user_portal_db.get_user_state(res_a["user"].id, path=db_path)
    assert "job-1" not in a_states

    # Yogesh's underlying jobs.status is 100% untouched
    assert {j["id"]: j["status"] for j in raw_jobs} == original_statuses


# ---------------------------------------------------------------------------
# 3. Strict RBAC: Regular User Blocked with 403 on Personal/Admin Endpoints
# ---------------------------------------------------------------------------


def _load_server_module():
    mod_name = "jh_portal_b_server_test"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, HERE / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


class _ServerHandlerHarness:
    """Runs real server.Handler do_GET/do_POST/do_DELETE against in-memory buffers."""

    def __init__(
        self,
        srv,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        client_address: tuple[str, int] = ("100.64.1.50", 42000),
    ):
        self.command = method
        self.path = path
        self.headers = dict(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.client_address = client_address
        self._status: int | None = None
        self._resp_headers: list[tuple[str, str]] = []
        # Bind real Handler methods so do_GET / do_POST / do_DELETE execute unmodified
        import inspect

        for name in dir(srv.Handler):
            if name.startswith("__") or name in ("send_response", "send_header", "end_headers"):
                continue
            attr = getattr(srv.Handler, name)
            if inspect.isfunction(attr):
                setattr(self, name, attr.__get__(self, _ServerHandlerHarness))

    def send_response(self, code: int, message: str | None = None) -> None:
        self._status = int(code)

    def send_header(self, key: str, value: str) -> None:
        self._resp_headers.append((key, value))

    def end_headers(self) -> None:
        pass

    def header_map(self) -> dict[str, str]:
        return {k.lower(): v for k, v in self._resp_headers}

    def json_body(self) -> dict:
        raw = self.wfile.getvalue()
        if self.header_map().get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")) if raw else {}


def test_rbac_portal_user_gets_403_on_personal_and_admin_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    monkeypatch.setenv("JOBHUNTER_PORTAL_DB", str(db_path))
    monkeypatch.setenv("JOBHUNTER_DASHBOARD_PASSWORD", "owner-secret-pw")
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)
    monkeypatch.delenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", raising=False)
    user_portal_db.get_rate_limiter().reset()

    srv = _load_server_module()
    res = user_portal_db.register_user("regular@example.com", "RegularPass!1", path=db_path)
    cookie = f"{user_portal_db.PORTAL_COOKIE_NAME}={res['session_token']}"

    # Blocked personal/admin GET routes (tested both remote AND loopback!)
    admin_get_paths = (
        "/api/system-health",
        "/api/jobs",
        "/api/profile",
        "/api/continuous-poll",
        "/api/discover/settings",
        "/api/prune/settings",
        "/api/stats",
        "/api/status",
        "/api/metrics/timeline",
        "/resume/job-0",
    )
    for client_addr, host in (
        (("100.64.1.50", 42000), "orangepizero3w.tail393012.ts.net"),
        (("127.0.0.1", 42000), "127.0.0.1:8787"),
    ):
        for path in admin_get_paths:
            h = _ServerHandlerHarness(
                srv,
                "GET",
                path,
                headers={"Cookie": cookie, "Host": host},
                client_address=client_addr,
            )
            h.do_GET()
            assert h._status == 403, f"Expected 403 for portal user GET {path} from {client_addr}, got {h._status}"
            assert h.json_body()["role"] == "user"

    # Blocked personal/admin POST and DELETE routes
    for path in ("/api/discover", "/api/prune", "/api/jobs/job-0/submitted", "/api/continuous-poll/start"):
        h = _ServerHandlerHarness(
            srv,
            "POST",
            path,
            headers={"Cookie": cookie, "Host": "orangepizero3w.tail393012.ts.net", "Content-Type": "application/json"},
            body=b"{}",
        )
        h.do_POST()
        assert h._status == 403, f"Expected 403 for portal user POST {path}, got {h._status}"

    h_del = _ServerHandlerHarness(
        srv,
        "DELETE",
        "/api/jobs/job-0",
        headers={"Cookie": cookie, "Host": "127.0.0.1:8787"},
        client_address=("127.0.0.1", 42000),
    )
    h_del.do_DELETE()
    assert h_del._status == 403

    # Portal-only user hitting "/" is redirected cleanly to /portal
    h_root = _ServerHandlerHarness(
        srv,
        "GET",
        "/",
        headers={"Cookie": cookie, "Host": "orangepizero3w.tail393012.ts.net"},
    )
    h_root.do_GET()
    assert h_root._status == 302
    assert h_root.header_map()["location"] == "/portal"

    # Owner with valid jh_session cookie still gets 200 on /api/system-health
    owner_tok = srv._issue_session_token("owner")
    h_owner = _ServerHandlerHarness(
        srv,
        "GET",
        "/api/system-health",
        headers={"Cookie": f"jh_session={owner_tok}", "Host": "orangepizero3w.tail393012.ts.net"},
    )
    with mock.patch("system_health.collect_system_health", return_value={"ok": True, "status": "green", "sections": {}}):
        h_owner.do_GET()
    assert h_owner._status == 200
    assert h_owner.json_body()["status"] == "green"


# ---------------------------------------------------------------------------
# 4. Pre-Gzipped Revision Snapshot + ETag/304 & Fast Single-Row Write Timings
# ---------------------------------------------------------------------------


def test_pregzipped_catalog_etag_304_and_single_row_write_perf(tmp_path, monkeypatch):
    db_path = tmp_path / "user_portal.db"
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)
    monkeypatch.delenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", raising=False)
    user_portal_db.get_rate_limiter().reset()

    jobs = _sample_jobs(1500)
    rev_box = {"rev": 42}
    cache = _make_catalog(jobs, rev_box=rev_box)
    res = user_portal_db.register_user("perf@example.com", "PerfPassword!1", path=db_path)
    cookie = f"{user_portal_db.PORTAL_COOKIE_NAME}={res['session_token']}"

    # Cold build (1st request gzips once)
    t_cold0 = time.perf_counter()
    h_cold = _FakePortalHandler(
        "GET",
        "/api/u/catalog?region=all",
        headers={"Cookie": cookie, "Accept-Encoding": "gzip"},
    )
    http_portal.try_handle_get(h_cold, ["api", "u", "catalog"], urlparse(h_cold.path), catalog_cache=cache, db_path=db_path)
    cold_ms = (time.perf_counter() - t_cold0) * 1000.0
    assert h_cold._status == 200
    assert h_cold.header_map()["content-encoding"] == "gzip"
    assert h_cold.header_map()["x-portal-catalog-cache"] == "miss"
    etag = h_cold.header_map()["etag"]
    assert etag.startswith('"pcat-r42-all-')
    cold_payload = h_cold.json_body()
    assert cold_payload["count"] == 1500
    snap_stats = cache.stats()
    assert snap_stats["builds"] == 1
    assert snap_stats["gzip_bytes"] < snap_stats["json_bytes"] * 0.35

    # Warm hits: ZERO gzip.compress and ZERO json.dumps calls!
    hit_latencies_ms: list[float] = []
    with mock.patch("gzip.compress", side_effect=AssertionError("must not re-gzip on cache hit")), mock.patch(
        "json.dumps", side_effect=AssertionError("must not re-serialize JSON on cache hit")
    ):
        for _ in range(200):
            t0 = time.perf_counter()
            h_hit = _FakePortalHandler(
                "GET",
                "/api/u/catalog?region=all",
                headers={"Cookie": cookie, "Accept-Encoding": "gzip"},
            )
            http_portal.try_handle_get(
                h_hit, ["api", "u", "catalog"], urlparse(h_hit.path), catalog_cache=cache, db_path=db_path
            )
            hit_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert h_hit._status == 200
            assert h_hit.header_map()["content-encoding"] == "gzip"
            assert h_hit.header_map()["x-portal-catalog-cache"] == "hit"
            assert h_hit.header_map()["etag"] == etag

    # ETag / 304 Not Modified: ZERO body bytes, near-zero CPU!
    not_mod_ms: list[float] = []
    for _ in range(200):
        t0 = time.perf_counter()
        h_304 = _FakePortalHandler(
            "GET",
            "/api/u/catalog?region=all",
            headers={"Cookie": cookie, "Accept-Encoding": "gzip", "If-None-Match": etag},
        )
        http_portal.try_handle_get(
            h_304, ["api", "u", "catalog"], urlparse(h_304.path), catalog_cache=cache, db_path=db_path
        )
        not_mod_ms.append((time.perf_counter() - t0) * 1000.0)
        assert h_304._status == 304
        assert h_304.raw_body() == b""

    assert cache.stats()["builds"] == 1
    assert cache.stats()["not_modified_304"] == 200
    assert statistics.median(hit_latencies_ms) < 5.0
    assert statistics.median(not_mod_ms) < 2.0

    # Revision bump: SWR may serve stale briefly; background coalesce lands rev 43.
    rev_box["rev"] = 43
    cache._rev_memo = None
    h_stale = _FakePortalHandler(
        "GET",
        "/api/u/catalog?region=all",
        headers={"Cookie": cookie, "Accept-Encoding": "gzip", "If-None-Match": etag},
    )
    http_portal.try_handle_get(
        h_stale, ["api", "u", "catalog"], urlparse(h_stale.path), catalog_cache=cache, db_path=db_path
    )
    # Still body-identical to rev 42 → 304 is correct until rebuild finishes.
    assert h_stale._status in (200, 304)
    deadline = time.time() + 2.0
    while time.time() < deadline and cache.stats().get("revision") != 43:
        time.sleep(0.01)
    assert cache.stats()["revision"] == 43
    assert cache.stats()["builds"] == 2
    h_new = _FakePortalHandler(
        "GET",
        "/api/u/catalog?region=all",
        headers={"Cookie": cookie, "Accept-Encoding": "gzip", "If-None-Match": etag},
    )
    http_portal.try_handle_get(h_new, ["api", "u", "catalog"], urlparse(h_new.path), catalog_cache=cache, db_path=db_path)
    assert h_new._status == 200
    assert h_new.header_map()["etag"] != etag

    # Per-user /api/u/state ETag + 304 + fast single-row status writes
    h_st1 = _FakePortalHandler("GET", "/api/u/state", headers={"Cookie": cookie})
    http_portal.try_handle_get(h_st1, ["api", "u", "state"], urlparse(h_st1.path), catalog_cache=cache, db_path=db_path)
    assert h_st1._status == 200
    st_etag = h_st1.header_map()["etag"]

    h_st_304 = _FakePortalHandler("GET", "/api/u/state", headers={"Cookie": cookie, "If-None-Match": st_etag})
    http_portal.try_handle_get(h_st_304, ["api", "u", "state"], urlparse(h_st_304.path), catalog_cache=cache, db_path=db_path)
    assert h_st_304._status == 304

    write_latencies_ms: list[float] = []
    statuses_cycle = ("in_progress", "stuck", "applied", "open")
    for i in range(40):
        jid = f"job-{i}"
        st = statuses_cycle[i % len(statuses_cycle)]
        t0 = time.perf_counter()
        hw = _FakePortalHandler("POST", f"/api/u/jobs/{jid}/status", headers={"Cookie": cookie})
        http_portal.try_handle_post(
            hw, ["api", "u", "jobs", jid, "status"], {"status": st}, catalog_cache=cache, db_path=db_path
        )
        write_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert hw._status == 200

    # State ETag advanced after writes
    h_st2 = _FakePortalHandler("GET", "/api/u/state", headers={"Cookie": cookie, "If-None-Match": st_etag})
    http_portal.try_handle_get(h_st2, ["api", "u", "state"], urlparse(h_st2.path), catalog_cache=cache, db_path=db_path)
    assert h_st2._status == 200
    assert h_st2.header_map()["etag"] != st_etag

    print(
        f"\n[Competitor B Perf — 1,500 jobs] "
        f"cold_build={cold_ms:.2f}ms "
        f"json={snap_stats['json_bytes']/1024:.1f}KB -> gzip={snap_stats['gzip_bytes']/1024:.1f}KB "
        f"({snap_stats['gzip_bytes']/snap_stats['json_bytes']*100:.1f}%) | "
        f"gzip_hit_p50={statistics.median(hit_latencies_ms):.3f}ms | "
        f"etag_304_p50={statistics.median(not_mod_ms):.3f}ms | "
        f"status_write_p50={statistics.median(write_latencies_ms):.2f}ms"
    )


# ---------------------------------------------------------------------------
# 5. Dark / Light Theme Support in BOTH UIs + JS Syntax Check
# ---------------------------------------------------------------------------


def test_dark_light_theme_in_both_uis_and_portal_scope():
    static = HERE / "static"
    theme_css = (static / "theme.css").read_text(encoding="utf-8")
    theme_js = (static / "theme.js").read_text(encoding="utf-8")
    index_html = (static / "index.html").read_text(encoding="utf-8")
    portal_html = (static / "portal.html").read_text(encoding="utf-8")
    portal_js = (static / "portal.js").read_text(encoding="utf-8")

    # Shared Dark + Light design tokens
    assert 'html[data-theme="dark"]' in theme_css
    assert 'html[data-theme="light"]' in theme_css
    for theme_id in ("classic", "dim", "light", "contrast", "midnight", "offwhite", "umber"):
        assert f'html[data-theme="{theme_id}"]' in theme_css
        assert f'value="{theme_id}"' in portal_html
    for theme_id in ("paper", "slate", "forest", "ink"):
        assert f'html[data-theme="{theme_id}"]' in theme_css
        assert f'{theme_id}:' in theme_js
    assert 'jh_portal_theme' in theme_js
    assert 'jh_omnidex_theme' in theme_js
    assert 'return "classic"' in theme_js
    assert "--bg:" in theme_css and "--text:" in theme_css and "--blue:" in theme_css

    # Portal controller stores a choice. It does not follow the OS light scheme.
    assert "jh_theme" in theme_js
    assert "prefers-color-scheme: light" in theme_js
    assert "is not applied" in theme_js
    assert "data-theme" in theme_js

    # Personal OmniDex loads the same theme assets and keeps classic black as the default.
    assert "<title>OmniDex</title>" in index_html
    assert "--bg: #000000;" in index_html
    assert "/theme.css" in index_html
    assert "/theme.js" in index_html
    assert "defer" not in index_html.split("/theme.js", 1)[0].split("<script", 1)[-1]
    assert 'id="theme-toggle-btn"' not in index_html

    # User Portal loads shared theme assets, has toggle buttons, and Open / In Progress / Applied only.
    assert 'href="/theme.css' in portal_html
    assert 'src="/theme.js' in portal_html
    assert 'id="portal-theme-toggle"' in portal_html
    assert 'id="auth-theme-toggle"' in portal_html
    for q in ('data-queue="open"', 'data-queue="in_progress"', 'data-queue="applied"'):
        assert q in portal_html
    assert 'data-queue="stuck"' not in portal_html
    assert ">Stuck<" not in portal_html
    assert 'data-queue="stuck"' in index_html
    # No admin/personal OmniDex controls in User Portal
    for forbidden in ("system-health", "beta-brand-menu", "continuous-poll", "empty-deleted", "profile-editor", "partyrock"):
        assert forbidden not in portal_html.lower()
        assert forbidden not in portal_js.lower()

    # Syntax-check all JS files with node -c
    for js_file in ("theme.js", "portal.js", "app.js"):
        proc = subprocess.run(
            ["node", "-c", str(static / js_file)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"node -c failed on {js_file}: {proc.stderr}"
