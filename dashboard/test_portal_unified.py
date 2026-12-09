"""Unified User Portal: B base + C read-only jobs.db / standalone runner + A RBAC / dual rate limit / paginated ETag.

Benchmarks print straight to the terminal (``capsys.disabled``) so they show
under ``pytest -q`` too.
"""

from __future__ import annotations

import gzip
import hashlib
import http.client
import importlib.util
import inspect
import io
import json
import os
import sqlite3
import statistics
import stat
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
STATIC = HERE / "static"
for _p in (HERE, ROOT, SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import portal_catalog  # noqa: E402
import portal_standalone  # noqa: E402
import user_portal_db  # noqa: E402

COOKIE = user_portal_db.PORTAL_COOKIE_NAME
PRIVATE_MARKERS = (
    "resume_path",
    "session_key",
    "status_detail",
    "qa_log",
    "applied_email",
    "owner-private-note",
    "private-owner@example.com",
)


def _bench(capsys, label: str, value: str) -> None:
    with capsys.disabled():
        print(f"\n[portal-bench] {label}: {value}", flush=True)


@pytest.fixture(autouse=True)
def _isolated_portal_env(monkeypatch, tmp_path_factory):
    monkeypatch.delenv("JOBHUNTER_SMTP_HOST", raising=False)
    monkeypatch.delenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", raising=False)
    for name in (
        "JOBHUNTER_PORTAL_RATE_LOGIN",
        "JOBHUNTER_PORTAL_RATE_LOGIN_EMAIL",
        "JOBHUNTER_PORTAL_RATE_REGISTER",
        "JOBHUNTER_PORTAL_RATE_REGISTER_EMAIL",
    ):
        monkeypatch.delenv(name, raising=False)
    # Keep durable catalog snaps out of the real data/ tree and off sibling tests.
    snap_dir = tmp_path_factory.mktemp("portal_catalog_snap")
    monkeypatch.setattr(portal_catalog, "_DISK_SNAP_DIR", snap_dir)
    user_portal_db.get_rate_limiter().reset()
    yield
    user_portal_db.get_rate_limiter().reset()


class _FakeHandler:
    def __init__(self, method: str, path: str, *, headers=None, client_address=("100.64.2.10", 51234)):
        self.command = method
        self.path = path
        self.headers = dict(headers or {})
        self.wfile = io.BytesIO()
        self.client_address = client_address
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

    def json_body(self):
        raw = self.wfile.getvalue()
        if self.header_map().get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")) if raw else {}


def _post(path_parts, payload, *, db_path, ip="100.64.2.10", headers=None, cache=None):
    h = _FakeHandler("POST", "/" + "/".join(path_parts), headers=headers, client_address=(ip, 40000))
    http_portal.try_handle_post(h, path_parts, payload, db_path=db_path, catalog_cache=cache)
    return h


def _get(path, *, db_path, cookie=None, headers=None, cache=None):
    from urllib.parse import urlparse

    hdrs = dict(headers or {})
    if cookie:
        hdrs["Cookie"] = f"{COOKIE}={cookie}"
    parsed = urlparse(path)
    parts = [p for p in parsed.path.split("/") if p]
    h = _FakeHandler("GET", path, headers=hdrs)
    http_portal.try_handle_get(h, parts, parsed, db_path=db_path, catalog_cache=cache)
    return h


def _cookie_from(h) -> str:
    sc = h.header_map().get("set-cookie", "")
    assert f"{COOKIE}=" in sc, sc
    return sc.split(f"{COOKIE}=", 1)[1].split(";", 1)[0]


# ---------------------------------------------------------------------------
# Fixture jobs.db (dummy data only) written by the test, then chmod 444.
# ---------------------------------------------------------------------------


def _fixture_job(i: int, status: str = "discovered") -> dict:
    return {
        "id": f"job-{i}",
        "company": f"Fixture AI {i % 40}",
        "title": f"ML Engineer {i}",
        "status": status,
        "location": "Remote, US" if i % 4 else "Bengaluru, India",
        "region": "us" if i % 4 else "india",
        "work_mode": ("remote", "hybrid", "onsite")[i % 3],
        "source": "greenhouse",
        "date_posted": "2026-11-28",
        "created_at": f"2026-11-{(i % 28) + 1:02d}T10:00:00+00:00",
        "updated_at": "2026-11-30T10:00:00+00:00",
        "apply_url": f"https://boards.example.test/fixture/{i}",
        "job_url": f"https://boards.example.test/fixture/{i}",
        "salary_min": 150000,
        "salary_max": 210000,
        "skill_tags": ["python", "sql"],
        "easy_apply": False,
        "job_description": f"Fixture JD {i}",
        "resume_path": f"resumes/job-{i}/r.pdf",
        "session_key": f"agent:job-{i}",
        "status_detail": "owner-private-note",
        "qa_log": [{"q": "x", "a": "y"}],
        "applied_email": "private-owner@example.com",
    }


def _write_fixture_jobs_db(path: Path, jobs: list[dict], *, revision: int = 11) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY NOT NULL, company TEXT, title TEXT, status TEXT,
          location TEXT, source TEXT, date_posted TEXT, date_posted_fallback TEXT,
          date_posted_source TEXT, created_at TEXT, updated_at TEXT, apply_url TEXT,
          job_url TEXT, company_key TEXT, salary_min REAL, salary_max REAL,
          salary_min_fallback REAL, salary_max_fallback REAL, source_names_json TEXT,
          payload_json TEXT NOT NULL
        );
        CREATE TABLE meta (key TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL);
        """
    )
    conn.executemany(
        "INSERT INTO jobs (id, company, title, status, location, source, date_posted,"
        " created_at, updated_at, apply_url, job_url, salary_min, salary_max,"
        " source_names_json, payload_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                j["id"], j["company"], j["title"], j["status"], j["location"], j["source"],
                j["date_posted"], j["created_at"], j["updated_at"], j.get("apply_url"),
                j.get("job_url"), j["salary_min"], j["salary_max"], '["greenhouse"]',
                json.dumps(j),
            )
            for j in jobs
        ],
    )
    conn.execute("INSERT INTO meta (key, value) VALUES ('revision', ?)", (str(revision),))
    conn.commit()
    conn.close()


@pytest.fixture
def ro_jobs_db(tmp_path):
    db = tmp_path / "jobs.db"
    jobs = [_fixture_job(i) for i in range(2000)]
    jobs[1]["status"] = "applied"
    jobs[2]["status"] = "in_progress"
    jobs[3]["status"] = "deleted"
    jobs[5]["status"] = "skipped_manual"
    stub = _fixture_job(7)
    stub.update({"needs_url": True, "apply_url": None, "job_url": None})
    jobs[7] = stub
    _write_fixture_jobs_db(db, jobs)
    os.chmod(db, 0o444)
    yield db
    os.chmod(db, 0o644)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# 1. user_portal.db: WAL safety, hashing, sessions, sparse statuses
# ---------------------------------------------------------------------------


def test_user_portal_db_pragmas_hashing_sessions_and_sparse_rows(tmp_path):
    db = tmp_path / "user_portal.db"
    user_portal_db.init_portal_db(db)
    conn = user_portal_db.connect_portal_db(db)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert int(conn.execute("PRAGMA synchronous").fetchone()[0]) == 2
        assert int(conn.execute("PRAGMA mmap_size").fetchone()[0]) == 0
        assert int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) == 1
        assert int(conn.execute("PRAGMA journal_size_limit").fetchone()[0]) == 16 * 1024 * 1024
    finally:
        conn.close()

    h = _post(["api", "u", "auth", "register"], {"email": " Dummy@Example.TEST ", "password": "DummyPass!123"},
              db_path=db, headers={"X-Forwarded-Proto": "https"}, ip="127.0.0.1")
    assert h._status == 201
    sc = h.header_map()["set-cookie"]
    assert "HttpOnly" in sc and "SameSite=Lax" in sc and "Secure" in sc
    token = _cookie_from(h)
    raw = sqlite3.connect(str(db))
    pw_hash, rev0 = raw.execute("SELECT password_hash, state_rev FROM users").fetchone()
    stored_tok = raw.execute("SELECT token_hash FROM user_sessions").fetchone()[0]
    raw.close()
    assert pw_hash.startswith("scrypt$") and "DummyPass" not in pw_hash
    assert stored_tok == hashlib.sha256(token.encode()).hexdigest() and stored_tok != token

    # last_seen_at throttled: a second resolve inside 5 min performs no write.
    user = user_portal_db.resolve_session(token, path=db)
    raw = sqlite3.connect(str(db))
    seen1 = raw.execute("SELECT last_seen_at FROM user_sessions").fetchone()[0]
    raw.close()
    user_portal_db.resolve_session(token, path=db)
    raw = sqlite3.connect(str(db))
    assert raw.execute("SELECT last_seen_at FROM user_sessions").fetchone()[0] == seen1
    raw.execute("UPDATE user_sessions SET last_seen_at = last_seen_at - 301")
    raw.commit()
    raw.close()
    user_portal_db.resolve_session(token, path=db)
    raw = sqlite3.connect(str(db))
    assert raw.execute("SELECT last_seen_at FROM user_sessions").fetchone()[0] >= seen1
    raw.close()

    rev_a, _, _ = user_portal_db.set_user_job_status(user.id, "job-0", "applied", path=db)
    rev_b, _, _ = user_portal_db.set_user_job_status(user.id, "job-0", "open", path=db)
    assert rev_b == rev_a + 1 > rev0
    raw = sqlite3.connect(str(db))
    assert raw.execute("SELECT COUNT(*) FROM user_applications").fetchone()[0] == 0
    assert raw.execute("SELECT state_rev FROM users").fetchone()[0] == rev_b
    raw.close()

    # Wrong password + unknown email are both 401 with the same message.
    bad = _post(["api", "u", "auth", "login"], {"email": "dummy@example.test", "password": "wrong-pass-1"}, db_path=db)
    unknown = _post(["api", "u", "auth", "login"], {"email": "nobody@example.test", "password": "wrong-pass-1"}, db_path=db)
    assert bad._status == unknown._status == 401
    assert bad.json_body()["error"] == unknown.json_body()["error"]

    out = _post(["api", "u", "auth", "logout"], {}, db_path=db, headers={"Cookie": f"{COOKIE}={token}"})
    assert out._status == 200 and "Max-Age=0" in out.header_map()["set-cookie"]
    assert user_portal_db.resolve_session(token, path=db) is None


def test_email_verification_with_smtp_and_instant_active_without(tmp_path, monkeypatch):
    db = tmp_path / "user_portal.db"
    instant = _post(["api", "u", "auth", "register"], {"email": "instant@example.test", "password": "DummyPass!123"}, db_path=db)
    assert instant._status == 201
    assert instant.json_body()["user"]["email_verified"] is True
    assert instant.json_body()["verification_required"] is False
    _cookie_from(instant)

    sent: list = []

    class _FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setenv("JOBHUNTER_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("JOBHUNTER_PUBLIC_BASE_URL", "https://portal.example.test")
    with mock.patch.object(user_portal_db.smtplib, "SMTP", _FakeSMTP):
        reg = _post(["api", "u", "auth", "register"], {"email": "verify@example.test", "password": "DummyPass!123"}, db_path=db)
    assert reg._status == 201
    assert reg.json_body()["verification_required"] is True
    assert "set-cookie" not in reg.header_map()
    assert "dev_verify_token" not in reg.json_body()
    assert len(sent) == 1
    link = [ln for ln in sent[0].get_content().splitlines() if "/api/u/auth/verify?token=" in ln][0]
    token = link.split("token=", 1)[1].strip()

    blocked = _post(["api", "u", "auth", "login"], {"email": "verify@example.test", "password": "DummyPass!123"}, db_path=db)
    assert blocked._status == 403 and blocked.json_body()["code"] == "email_unverified"
    ok = _get(f"/api/u/auth/verify?token={token}", db_path=db)
    assert ok._status == 200 and ok.json_body()["verified"] is True
    login = _post(["api", "u", "auth", "login"], {"email": "verify@example.test", "password": "DummyPass!123"}, db_path=db)
    assert login._status == 200
    _cookie_from(login)


# ---------------------------------------------------------------------------
# 2. A: dual IP + email sliding-window rate limit
# ---------------------------------------------------------------------------


def test_dual_ip_and_email_rate_limit_returns_429(tmp_path, monkeypatch):
    db = tmp_path / "user_portal.db"
    monkeypatch.setenv("JOBHUNTER_PORTAL_RATE_LOGIN", "5")
    monkeypatch.setenv("JOBHUNTER_PORTAL_RATE_LOGIN_EMAIL", "3")
    user_portal_db.register_user("victim@example.test", "DummyPass!123", path=db)

    # Email bucket: rotating IPs cannot brute-force one account.
    codes = [
        _post(["api", "u", "auth", "login"], {"email": "Victim@Example.test", "password": "bad-guess-1"},
              db_path=db, ip=f"100.64.9.{i}")._status
        for i in range(4)
    ]
    assert codes == [401, 401, 401, 429]
    last = _post(["api", "u", "auth", "login"], {"email": "victim@example.test", "password": "DummyPass!123"},
                 db_path=db, ip="100.64.9.99")
    assert last._status == 429 and last.json_body()["scope"] == "email"
    assert int(last.header_map()["retry-after"]) >= 1

    # IP bucket: one IP spraying many emails; spoofed X-Forwarded-For from a
    # non-loopback peer does not mint new buckets.
    user_portal_db.get_rate_limiter().reset()
    ip_codes = []
    for i in range(6):
        h = _post(["api", "u", "auth", "login"], {"email": f"spray{i}@example.test", "password": "bad-guess-1"},
                  db_path=db, ip="100.64.7.7", headers={"X-Forwarded-For": f"10.0.0.{i}"})
        ip_codes.append(h._status)
    assert ip_codes == [401] * 5 + [429]
    assert h.json_body()["scope"] == "ip"

    # Behind the loopback proxy (Tailscale serve) X-Forwarded-For is the client.
    fwd = _post(["api", "u", "auth", "login"], {"email": "spray9@example.test", "password": "bad-guess-1"},
                db_path=db, ip="127.0.0.1", headers={"X-Forwarded-For": "100.64.3.3"})
    assert fwd._status == 401

    # Register: email bucket (default 3 / 10 min) across IPs.
    user_portal_db.get_rate_limiter().reset()
    reg_codes = [
        _post(["api", "u", "auth", "register"], {"email": "dupe@example.test", "password": "DummyPass!123"},
              db_path=db, ip=f"100.64.8.{i}")._status
        for i in range(4)
    ]
    assert reg_codes == [201, 409, 409, 429]


# ---------------------------------------------------------------------------
# 3. C: strict read-only jobs.db (chmod 444) + public-field allowlist
# ---------------------------------------------------------------------------


def test_catalog_reads_chmod_444_jobs_db_read_only_without_leaks(ro_jobs_db, capsys):
    assert stat.S_IMODE(ro_jobs_db.stat().st_mode) == 0o444
    before = _sha(ro_jobs_db)

    conn = portal_catalog.connect_jobs_db_ro(ro_jobs_db)
    try:
        assert int(conn.execute("PRAGMA query_only").fetchone()[0]) == 1
        assert int(conn.execute("PRAGMA mmap_size").fetchone()[0]) == 0
        with pytest.raises(sqlite3.OperationalError, match="readonly|read-only|query_only"):
            conn.execute("UPDATE jobs SET status = 'applied' WHERE id = 'job-0'")
    finally:
        conn.close()

    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    t0 = time.perf_counter()
    snap, hit = cache.get_snapshot("all")
    cold_ms = (time.perf_counter() - t0) * 1000.0
    assert hit is False and snap.revision == 11

    ids = snap.job_ids
    assert {"job-0", "job-1", "job-2"} <= ids  # owner applied / in-progress stay in shared pool
    assert "job-3" not in ids and "job-5" not in ids and "job-7" not in ids
    assert snap.count == 2000 - 3
    body = snap.json_bytes.decode("utf-8")
    for marker in PRIVATE_MARKERS:
        assert marker not in body, marker
    assert all("status" not in j for j in snap.jobs)
    assert snap.jobs[0]["skill_tags"] == ["python", "sql"]
    assert snap.jobs[0]["source_names"] == ["greenhouse"]

    wal = ro_jobs_db.with_name("jobs.db-wal")
    assert _sha(ro_jobs_db) == before
    assert (not wal.exists()) or wal.stat().st_size == 0
    assert stat.S_IMODE(ro_jobs_db.stat().st_mode) == 0o444
    _bench(capsys, "chmod 444 jobs.db proof", f"sha256 unchanged, query_only=1, mmap_size=0, UPDATE rejected, wal_bytes={wal.stat().st_size if wal.exists() else 0}")
    _bench(capsys, "cold catalog build (2000 rows, RO SQL + project + json + gzip)", f"{cold_ms:.2f} ms ({len(snap.json_bytes)} B json -> {len(snap.gzip_bytes)} B gzip)")


def test_portal_modules_never_open_jobs_db_read_write():
    for name in ("portal_catalog.py", "http_portal.py", "portal_standalone.py"):
        src = (HERE / name).read_text(encoding="utf-8")
        assert "jobs_db.connect(" not in src, name
        assert "list_stamps(" not in src, name
        assert "locked_jobs_for_write" not in src, name
    pc = (HERE / "portal_catalog.py").read_text(encoding="utf-8")
    assert "?mode=ro" in pc and "PRAGMA query_only=ON" in pc and "PRAGMA mmap_size=0" in pc


# ---------------------------------------------------------------------------
# 4. B: pre-gzipped snapshot hits + ETag 304, A: paginated per-query ETag
# ---------------------------------------------------------------------------


def test_pregzipped_hits_etag_304_pagination_and_wal_full_write(tmp_path, ro_jobs_db, capsys):
    db = tmp_path / "user_portal.db"
    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    token = user_portal_db.register_user("bench@example.test", "DummyPass!123", path=db)["session_token"]
    cache.get_snapshot("all")

    gz = {"Accept-Encoding": "gzip"}
    with mock.patch.object(portal_catalog.json, "dumps", side_effect=AssertionError("json.dumps on hit")), \
         mock.patch.object(portal_catalog.gzip, "compress", side_effect=AssertionError("gzip on hit")):
        hits = []
        for _ in range(200):
            t0 = time.perf_counter()
            h = _get("/api/u/catalog", db_path=db, cookie=token, headers=gz, cache=cache)
            hits.append((time.perf_counter() - t0) * 1000.0)
        assert h._status == 200
        assert h.header_map()["content-encoding"] == "gzip"
        assert h.header_map()["x-portal-catalog-cache"] == "hit"
        etag = h.header_map()["etag"]
        assert gzip.decompress(h.wfile.getvalue()) == cache.get_snapshot("all")[0].json_bytes

        nm = []
        for _ in range(200):
            t0 = time.perf_counter()
            h304 = _get("/api/u/catalog", db_path=db, cookie=token, headers={**gz, "If-None-Match": etag}, cache=cache)
            nm.append((time.perf_counter() - t0) * 1000.0)
        assert h304._status == 304 and h304.wfile.getvalue() == b""

        snap_only = []
        for _ in range(2000):
            t0 = time.perf_counter()
            cache.get_snapshot("all")
            snap_only.append((time.perf_counter() - t0) * 1000.0)

    # Paginated per-query ETag.
    p1 = _get("/api/u/jobs?queue=open&limit=25&offset=0", db_path=db, cookie=token, cache=cache)
    p2 = _get("/api/u/jobs?queue=open&limit=25&offset=25", db_path=db, cookie=token, cache=cache)
    b1, b2 = p1.json_body(), p2.json_body()
    assert p1._status == p2._status == 200
    assert len(b1["jobs"]) == 25 and b1["has_more"] is True and b1["next_offset"] == 25
    assert b1["total"] == 1997 and b1["jobs"][0]["id"] != b2["jobs"][0]["id"]
    e1, e2 = p1.header_map()["etag"], p2.header_map()["etag"]
    assert e1 != e2
    t0 = time.perf_counter()
    r304 = _get("/api/u/jobs?queue=open&limit=25&offset=0", db_path=db, cookie=token, headers={"If-None-Match": e1}, cache=cache)
    jobs_304_ms = (time.perf_counter() - t0) * 1000.0
    assert r304._status == 304
    last = _get("/api/u/jobs?queue=open&limit=25&offset=1975", db_path=db, cookie=token, cache=cache).json_body()
    assert last["has_more"] is False and last["next_offset"] is None and len(last["jobs"]) == 22

    # Single-row WAL FULL status writes through the HTTP route.
    writes = []
    for i in range(10, 70):
        h = _FakeHandler("PUT", f"/api/u/jobs/job-{i}/status", headers={"Cookie": f"{COOKIE}={token}"})
        t0 = time.perf_counter()
        http_portal.try_handle_post(h, ["api", "u", "jobs", f"job-{i}", "status"],
                                    {"status": ("in_progress", "stuck", "applied")[i % 3]},
                                    db_path=db, catalog_cache=cache)
        writes.append((time.perf_counter() - t0) * 1000.0)
        assert h._status == 200
    raw_write_ms = [h.json_body()["write_ms"]]
    after = _get("/api/u/jobs?queue=open&limit=25&offset=0", db_path=db, cookie=token, headers={"If-None-Match": e1}, cache=cache)
    assert after._status == 200 and after.header_map()["etag"] != e1
    assert after.json_body()["counts"] == {"open": 1937, "in_progress": 20, "stuck": 20, "applied": 20}

    st = _get("/api/u/applied", db_path=db, cookie=token, cache=cache)
    assert st._status == 404  # unknown /api/u route stays inside the portal namespace

    bad = _FakeHandler("POST", "/api/u/jobs/not-a-job/status", headers={"Cookie": f"{COOKIE}={token}"})
    http_portal.try_handle_post(bad, ["api", "u", "jobs", "not-a-job", "status"], {"status": "applied"},
                                db_path=db, catalog_cache=cache)
    assert bad._status == 404

    med = statistics.median
    assert med(hits) < 50 and med(nm) < 50 and med(writes) < 150
    _bench(capsys, "warm pre-gzipped catalog hit (HTTP route, session resolve incl.)", f"median {med(hits):.3f} ms, p95 {sorted(hits)[189]:.3f} ms; snapshot lookup incl. RO revision probe median {med(snap_only) * 1000:.1f} us; 0 json.dumps / 0 gzip.compress")
    _bench(capsys, "catalog ETag 304", f"median {med(nm):.3f} ms, 0 body bytes")
    _bench(capsys, "/api/u/jobs paginated ETag 304", f"{jobs_304_ms:.3f} ms")
    _bench(capsys, "single-row WAL synchronous=FULL status write (HTTP route)", f"median {med(writes):.3f} ms, p95 {sorted(writes)[56]:.3f} ms, last db write_ms {raw_write_ms[0]}")


# ---------------------------------------------------------------------------
# 5. A: default-deny RBAC in the mounted server; B fix: portal writes allowed
# ---------------------------------------------------------------------------


def _load_server_module():
    mod_name = "jh_portal_unified_server_test"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, HERE / "server.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


class _ServerHarness:
    def __init__(self, srv, method, path, *, headers=None, body=b"", client_address=("100.64.1.50", 42000)):
        self.command = method
        self.path = path
        self.headers = dict(headers or {})
        if body:
            self.headers.setdefault("Content-Length", str(len(body)))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.client_address = client_address
        self._status = None
        self._resp_headers: list[tuple[str, str]] = []
        for name in dir(srv.Handler):
            if name.startswith("__") or name in ("send_response", "send_header", "end_headers"):
                continue
            attr = getattr(srv.Handler, name)
            if inspect.isfunction(attr):
                setattr(self, name, attr.__get__(self, _ServerHarness))

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        self._resp_headers.append((key, value))

    def end_headers(self):
        pass

    def header_map(self):
        return {k.lower(): v for k, v in self._resp_headers}

    def json_body(self):
        raw = self.wfile.getvalue()
        if self.header_map().get("content-encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8")) if raw else {}


def test_mounted_server_default_deny_rbac_and_portal_writes(tmp_path, monkeypatch, ro_jobs_db):
    db = tmp_path / "user_portal.db"
    monkeypatch.setenv("JOBHUNTER_PORTAL_DB", str(db))
    monkeypatch.setenv("JOBHUNTER_DASHBOARD_PASSWORD", "owner-secret-pw")
    srv = _load_server_module()
    src = (HERE / "server.py").read_text(encoding="utf-8")
    assert "from portal_app import" not in src and "users_portal_http" not in src

    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    monkeypatch.setattr(http_portal, "get_portal_catalog_cache", lambda: cache)
    token = user_portal_db.register_user("rbac@example.test", "DummyPass!123", path=db)["session_token"]
    cookie = f"{COOKIE}={token}"
    remote = (("100.64.1.50", 42000), "orangepizero3w.tail393012.ts.net")
    loop = (("127.0.0.1", 42000), "127.0.0.1:8787")

    for addr, host in (remote, loop):
        for path in ("/api/system-health", "/api/jobs", "/api/jobs/search?q=ml", "/api/profile",
                     "/api/settings/discovery", "/api/continuous-poll", "/api/continuous-poll/status",
                     "/index.html", "/app.js", "/resume/job-0"):
            h = _ServerHarness(srv, "GET", path, headers={"Cookie": cookie, "Host": host}, client_address=addr)
            h.do_GET()
            assert h._status == 403, (path, addr, h._status)
        for method, path in (("POST", "/api/jobs/job-0/status"), ("POST", "/api/continuous-poll/start"),
                             ("PUT", "/api/settings/discovery"), ("PATCH", "/api/continuous-poll/sources"),
                             ("POST", "/api/login"), ("POST", "/api/discover"), ("PUT", "/api/jobs/job-0")):
            h = _ServerHarness(srv, method, path, headers={"Cookie": cookie, "Host": host,
                               "Content-Type": "application/json"}, body=b'{"status":"applied"}', client_address=addr)
            getattr(h, f"do_{method}")()
            assert h._status == 403, (method, path, addr, h._status)
        h = _ServerHarness(srv, "DELETE", "/api/jobs/job-0", headers={"Cookie": cookie, "Host": host}, client_address=addr)
        h.do_DELETE()
        assert h._status == 403
        h = _ServerHarness(srv, "HEAD", "/api/jobs", headers={"Cookie": cookie, "Host": host}, client_address=addr)
        h.do_HEAD()
        assert h._status == 403

    root = _ServerHarness(srv, "GET", "/", headers={"Cookie": cookie, "Host": remote[1]})
    root.do_GET()
    assert root._status == 302 and root.header_map()["location"] == "/portal"

    page = _ServerHarness(srv, "GET", "/portal", headers={"Cookie": cookie, "Host": remote[1]})
    page.do_GET()
    assert page._status == 200

    # Portal status write through the real server (PUT and POST) succeeds; jobs.db untouched.
    before = _sha(ro_jobs_db)
    for method in ("PUT", "POST", "PATCH"):
        h = _ServerHarness(srv, method, "/api/u/jobs/job-1/status",
                           headers={"Cookie": cookie, "Host": remote[1], "Content-Type": "application/json"},
                           body=b'{"status":"applied"}')
        getattr(h, f"do_{method}")()
        assert h._status == 200, (method, h._status, h.wfile.getvalue()[:200])
        assert h.json_body()["status"] == "applied"
    assert _sha(ro_jobs_db) == before

    big = _ServerHarness(srv, "POST", "/api/u/auth/login", headers={"Host": remote[1], "Content-Length": "70000"}, body=b"")
    big.do_POST()
    assert big._status == 413

    owner_tok = srv._issue_session_token("owner")
    owner = _ServerHarness(srv, "GET", "/api/system-health",
                           headers={"Cookie": f"jh_session={owner_tok}; {cookie}", "Host": remote[1]})
    with mock.patch("system_health.collect_system_health", return_value={"ok": True, "status": "green", "sections": {}}):
        owner.do_GET()
    assert owner._status == 200


# ---------------------------------------------------------------------------
# 6. C: standalone runner in its own server, real sockets
# ---------------------------------------------------------------------------


def test_standalone_runner_serves_portal_only(tmp_path, ro_jobs_db):
    db = tmp_path / "standalone_portal.db"
    server = portal_standalone.build_server("127.0.0.1", 0, portal_db_path=db, jobs_db_path=ro_jobs_db)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    before = _sha(ro_jobs_db)

    def req(method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {"Host": f"127.0.0.1:{port}", **(headers or {})}
        if data is not None:
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, payload

    try:
        st, hd, _ = req("GET", "/")
        assert st == 302 and hd["location"] == "/portal"
        st, _, html = req("GET", "/portal")
        assert st == 200 and b"/theme.js" in html
        assert req("GET", "/theme.js")[0] == 200

        st, hd, _ = req("POST", "/api/u/auth/register", {"email": "solo@example.test", "password": "DummyPass!123"})
        assert st == 201
        cookie = hd["set-cookie"].split(";", 1)[0]
        st, hd, body = req("GET", "/api/u/catalog", headers={"Cookie": cookie, "Accept-Encoding": "gzip"})
        assert st == 200 and hd["content-encoding"] == "gzip"
        assert json.loads(gzip.decompress(body))["count"] == 1997
        st, _, body = req("GET", "/api/u/catalog", headers={"Cookie": cookie, "If-None-Match": hd["etag"]})
        assert st == 304 and body == b""

        st, _, body = req("PUT", "/api/u/jobs/job-4/status", {"status": "stuck"}, headers={"Cookie": cookie})
        assert st == 200 and json.loads(body)["status"] == "stuck"
        st, _, body = req("GET", "/api/u/jobs/job-4/description", headers={"Cookie": cookie})
        assert st == 200 and json.loads(body)["job_description"] == "Fixture JD 4"

        st, _, body = req("PUT", "/api/u/jobs/job-4/status", {"status": "stuck"},
                          headers={"Cookie": cookie, "Origin": "https://evil.example"})
        assert st == 403

        for method, path in (("GET", "/api/jobs"), ("GET", "/api/system-health"), ("GET", "/index.html"),
                             ("POST", "/api/jobs/job-0/status"), ("DELETE", "/api/jobs/job-0")):
            assert req(method, path, {} if method == "POST" else None, headers={"Cookie": cookie})[0] == 404, path
        assert req("GET", "/api/u/state")[0] == 401
    finally:
        server.shutdown()
        server.server_close()
    assert _sha(ro_jobs_db) == before


# ---------------------------------------------------------------------------
# 7. Shared Dark / Light theme: zero-FOWT + cross-tab sync in both UIs
# ---------------------------------------------------------------------------


def test_shared_theme_zero_fowt_and_cross_tab_sync():
    """Both shells load theme.js in the head. Classic black stays the default."""
    theme_js = (STATIC / "theme.js").read_text(encoding="utf-8")
    assert 'STORAGE_KEY = "jh_theme"' in theme_js
    assert 'addEventListener("storage"' in theme_js
    assert "prefers-color-scheme: light" in theme_js
    assert "is not applied" in theme_js
    assert "jh-theme-change" in theme_js
    assert "applyTheme(resolveTheme());" in theme_js
    assert "matchMedia" not in theme_js

    portal_head = (STATIC / "portal.html").read_text(encoding="utf-8").split("</head>", 1)[0]
    assert 'src="/theme.js' in portal_head
    assert 'href="/theme.css' in portal_head
    assert "defer" not in portal_head.split('src="/theme.js', 1)[1].split(">", 1)[0]
    assert "data-jh-theme-toggle" in (STATIC / "portal.html").read_text(encoding="utf-8")

    index_html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "<title>OmniDex</title>" in index_html
    assert "--bg: #000000;" in index_html
    assert "--panel: #000000;" in index_html
    assert "/theme.css" in index_html
    assert "/theme.js" in index_html
    index_head = index_html.split("</head>", 1)[0]
    assert "defer" not in index_head.split('src="/theme.js', 1)[1].split(">", 1)[0]
    assert "jh_omnidex_theme" in theme_js
    assert 'data-theme="light"' not in index_html

    login_html = (STATIC / "login.html").read_text(encoding="utf-8")
    assert "/theme.css" not in login_html
    assert "/theme.js" not in login_html
    assert "Orbitron" in login_html
    assert "login-brand" in login_html

    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "jh_theme" not in app_js
    assert "JHTheme" not in app_js
    theme_css = (STATIC / "theme.css").read_text(encoding="utf-8")
    assert '[data-theme="light"]' in theme_css


def _assert_revalidators(handler, *, vary: str) -> None:
    hm = handler.header_map()
    assert hm.get("etag")
    cache_control = hm.get("cache-control") or ""
    assert cache_control == "private, max-age=0, must-revalidate"
    assert "no-store" not in cache_control
    assert hm.get("vary") == vary


def test_portal_list_state_validators_and_snapshot_isolation(tmp_path, ro_jobs_db):
    """Catalog, state, and jobs stay private and revalidated. The client snapshot is per user."""
    db = tmp_path / "snap.db"
    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    token = user_portal_db.register_user("snap@example.test", "DummyPass!123", path=db)["session_token"]

    catalog = _get("/api/u/catalog", db_path=db, cookie=token, cache=cache)
    assert catalog._status == 200
    _assert_revalidators(catalog, vary="Accept-Encoding")
    catalog_304 = _get(
        "/api/u/catalog",
        db_path=db,
        cookie=token,
        headers={"If-None-Match": catalog.header_map()["etag"]},
        cache=cache,
    )
    assert catalog_304._status == 304 and catalog_304.wfile.getvalue() == b""
    assert catalog_304.header_map().get("content-length") == "0"
    _assert_revalidators(catalog_304, vary="Accept-Encoding")

    state = _get("/api/u/state", db_path=db, cookie=token, cache=cache)
    assert state._status == 200
    _assert_revalidators(state, vary="Accept-Encoding, Cookie")
    state_304 = _get(
        "/api/u/state",
        db_path=db,
        cookie=token,
        headers={"If-None-Match": state.header_map()["etag"]},
        cache=cache,
    )
    assert state_304._status == 304 and state_304.wfile.getvalue() == b""
    assert state_304.header_map().get("content-length") == "0"
    _assert_revalidators(state_304, vary="Accept-Encoding, Cookie")

    jobs = _get("/api/u/jobs?queue=open&limit=5&offset=0", db_path=db, cookie=token, cache=cache)
    assert jobs._status == 200
    _assert_revalidators(jobs, vary="Accept-Encoding, Cookie")
    jobs_304 = _get(
        "/api/u/jobs?queue=open&limit=5&offset=0",
        db_path=db,
        cookie=token,
        headers={"If-None-Match": jobs.header_map()["etag"]},
        cache=cache,
    )
    assert jobs_304._status == 304 and jobs_304.wfile.getvalue() == b""
    assert jobs_304.header_map().get("content-length") == "0"
    _assert_revalidators(jobs_304, vary="Accept-Encoding, Cookie")

    denied = _FakeHandler("GET", "/api/profile", headers={"Cookie": f"{COOKIE}={token}"})
    assert http_portal.reject_if_portal_user_on_admin(
        denied,
        ["api", "profile"],
        has_explicit_owner_auth=False,
        db_path=db,
        method="GET",
    )
    assert denied._status == 403
    assert denied.json_body()["error"] == "forbidden"

    anon = _get("/api/u/state", db_path=db, cache=cache)
    assert anon._status == 401
    assert anon.header_map().get("cache-control") == "no-store"

    src = (STATIC / "portal.js").read_text(encoding="utf-8")
    assert 'PORTAL_SNAPSHOT_PREFIX = "jh-portal-snap:v1:"' in src
    assert "PORTAL_SNAPSHOT_MAX_CHARS = 480000" in src
    assert "return PORTAL_SNAPSHOT_PREFIX + String(userId);" in src
    assert "String(data.userId) !== String(userId)" in src
    assert "text.length > PORTAL_SNAPSHOT_MAX_CHARS" in src
    assert "payload.catalogEtag = null" in src
    set_fn = src.split("function sessionSet", 1)[1].split("function sessionRemove", 1)[0]
    assert "sessionStorage.setItem(key, value);" in set_fn
    assert "try {" in set_fn and "catch (err)" in set_fn
    assert src.count("clearPortalSnapshots()") >= 4
    adopt = src.split("function adoptSignedInUser", 1)[1].split("function persistPortalSnapshot", 1)[0]
    assert "prevId !== nextId" in adopt
    assert "clearPortalSnapshots()" in adopt
    assert "dropOtherPortalSnapshots(nextId)" in adopt
    boot = src.split("function boot()", 1)[1]
    assert "restorePortalSnapshot" in boot
    assert "fetchOpenPageFirstPaint" in boot
    assert "scheduleCatalogIdlePrefetch" in boot
    assert "scheduleExtrasIdle" in boot or "scheduleExtrasIdle" in src
    extras_idle = src.split("function scheduleExtrasIdle", 1)[1].split("function finishBootChrome", 1)[0]
    assert "PortalExtras.start" in extras_idle
    assert "uxBridge()" in extras_idle
    assert "refreshStateAfterPaint" in boot or "refreshStateAfterPaint" in src
    assert "render({ firstPaint: true })" in boot
    assert "ensureExtras().catch" not in boot.split("fetchOpenPageFirstPaint")[0]
    assert "ensureFullCatalog" in src
    assert 'headers["If-None-Match"] = state.catalogEtag' in src
    assert 'headers["If-None-Match"] = state.stateEtag' in src
    assert "function fetchOpenPageFirstPaint()" in src
    assert '"/api/u/jobs?queue=open&limit=" + PAGE_SIZE + "&offset=0"' in src
    assert "state.catalogPartial = true" in src
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    assert "speed=blaze-4" in html
    assert "blaze-2" in html  # retained blaze-2 guard
    assert "blaze-1" in html  # retained marker; blaze-4 extends page-first chain
    assert "eff-1" in html
    assert "catalogFlight" in src
    assert "regionFilterKey" in src
    assert '"posted-filter"' not in src
    load_desc = src.split("function loadDescription", 1)[1].split("function snapshotKey", 1)[0]
    assert "renderDetail(" in load_desc
    assert "render({ preserveDetail: false })" not in load_desc
    assert "ensureJdTools" in src
    assert "portal-list-spacer" in src
    assert "baseFilterSignature" in src
    assert "baseFilterCacheKey" in src
    assert "rowHtmlCache" in src
    assert "first_open_rows_ms" in src
    assert "setTimeout(flushSearch, 180)" in src
    assert "requestAnimationFrame" in src
    assert "scheduleFilterRender" in src
    signout = src.split('"portal-signout"')[1].split("document.querySelectorAll")[0]
    assert "clearPortalSnapshots()" in signout
    sync = src.split("function syncAll", 1)[1].split("function boot", 1)[0]
    assert 'err.message === "unauthorized"' in sync
    assert "clearPortalSnapshots()" in sync


def test_portal_live_open_poll():
    """Visible-tab stamp poll refreshes Open without touching filter favorites."""
    src = (STATIC / "portal.js").read_text(encoding="utf-8")
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    assert "var LIVE_SYNC_MS = 60000;" in src
    assert "var LIVE_SYNC_MAX_MS = 300000;" in src
    assert "LIVE_SYNC_HIDDEN_MS" not in src
    assert "var AGE_TICK_MS = 30000;" in src
    assert "function portalTabVisible()" in src
    assert 'return document.visibilityState !== "hidden";' in src
    assert "document.addEventListener(\"visibilitychange\"" in src
    assert "function fetchLiveStamp()" in src
    assert 'fetch("/api/u/stamp"' in src
    assert "function idleLiveSyncDelay(" in src
    live = src.split("function runLiveSync()", 1)[1].split("function armLiveSync()", 1)[0]
    assert "fetchLiveStamp()" in live
    assert "syncAll(false)" not in live
    assert "scheduleLiveSync(liveSyncDelay)" in live
    assert "fetchCatalog()" in live
    assert "fetchUserState()" in live
    for forbidden in ("applyPortalFilterBlob", "clearPortalFilters", "initPortalFavorites"):
        assert forbidden not in live
    sched = src.split("function scheduleLiveSync(", 1)[1].split("function fetchLiveStamp", 1)[0]
    assert "portalTabVisible()" in sched
    assert "LIVE_SYNC_HIDDEN" not in sched
    hidden = src.split("document.addEventListener(\"visibilitychange\"", 1)[1].split("boot();", 1)[0]
    assert "stopLiveSync();" in hidden
    assert "stopAgeTick();" in hidden
    assert "runLiveSync();" in hidden
    assert "paintRelativeAges();" in hidden
    ages = src.split("function paintRelativeAges()", 1)[1].split("function stopAgeTick()", 1)[0]
    assert "listAge(" in ages
    assert "fetch(" not in ages
    assert "syncAll" not in ages
    assert 'querySelector("#dossier .job-age-rel")' in ages
    sync = src.split("function syncAll", 1)[1].split("function boot", 1)[0]
    assert "if (changed || manual)" in sync
    assert "preserveDetail:" in sync
    assert "catalogFullWanted" in sync or "wantCatalog" in sync
    assert "If-None-Match" in src
    assert src.count("initPortalFavorites();") == 1
    assert "live=portal-live-4" in html
    assert "portalFavoritesReady" in src
    me = src.split("function fetchPortalAuthMe", 1)[1].split("function boot()", 1)[0]
    assert "If-None-Match" in me
    assert "state.meEtag" in me


def test_portal_stamp_and_auth_me_304(tmp_path, ro_jobs_db):
    """Coalesced /api/u/stamp and cheap /api/u/auth/me 304 keep idle poll tiny."""
    db = tmp_path / "stamp.db"
    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    token = user_portal_db.register_user("stamp@example.test", "DummyPass!123", path=db)["session_token"]

    me = _get("/api/u/auth/me", db_path=db, cookie=token, cache=cache)
    assert me._status == 200
    me_etag = me.header_map()["etag"]
    assert me_etag.startswith('"ume-')
    assert "set-cookie" in me.header_map()
    me_304 = _get(
        "/api/u/auth/me",
        db_path=db,
        cookie=token,
        headers={"If-None-Match": me_etag},
        cache=cache,
    )
    assert me_304._status == 304 and me_304.wfile.getvalue() == b""
    assert me_304.header_map().get("etag") == me_etag
    assert "set-cookie" in me_304.header_map()
    assert f"Max-Age={user_portal_db.SESSION_TTL_S}" in me_304.header_map()["set-cookie"]

    stamp = _get("/api/u/stamp", db_path=db, cookie=token, cache=cache)
    assert stamp._status == 200
    body = stamp.json_body()
    assert body["ok"] is True
    assert body["catalog_rev"] is not None
    assert body["catalog_etag"]
    assert body["state_etag"].startswith('"ustate-')
    stamp_etag = stamp.header_map()["etag"]
    assert stamp_etag.startswith('"ustamp-')
    _assert_revalidators(stamp, vary="Cookie")
    assert len(stamp.wfile.getvalue()) < 512

    stamp_304 = _get(
        "/api/u/stamp",
        db_path=db,
        cookie=token,
        headers={"If-None-Match": stamp_etag},
        cache=cache,
    )
    assert stamp_304._status == 304 and stamp_304.wfile.getvalue() == b""
    assert stamp_304.header_map().get("content-length") == "0"
    _assert_revalidators(stamp_304, vary="Cookie")

    anon = _get("/api/u/stamp", db_path=db, cache=cache)
    assert anon._status == 401


def test_portal_filter_parity_markers_and_company_mode(tmp_path):
    """Catalog-backed Filters chrome, and /api/u/jobs keeps remote company:Acme only."""
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    for marker in (
        "filters-today",
        "source-filter",
        "yoe-filter",
        "date-filter",
        "salary-filter",
        "posted-accuracy-filter",
        "apply-filter",
        "flags-filter",
        "filters-popover-clear",
        "profile-menu",
        "profile-popover",
        "profile-symbol",
        "portal-themes-1",
        "blaze-1",
        "ensureJdTools",  # deferred via portal.js string; html may omit script tag
    ):
        if marker == "ensureJdTools":
            assert marker in (STATIC / "portal.js").read_text(encoding="utf-8")
            continue
        assert marker in html, marker
    assert "jd_format.js" in (STATIC / "portal.js").read_text(encoding="utf-8")
    assert "skills_extract.js" in (STATIC / "portal.js").read_text(encoding="utf-8")
    for absent in (
        "ops-preset",
        "empty-deleted",
        "group-by",
        "deleted-reason-filter",
        "multi_opening",
        "needs_url",
        "stat-discovery",
        'data-queue="stuck"',
        ">Stuck<",
        'value="stuck"',
    ):
        assert absent not in html, absent
    index_html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'data-queue="stuck"' in index_html
    portal_js = (STATIC / "portal.js").read_text(encoding="utf-8")
    assert '["open", "in_progress", "applied"]' in portal_js
    assert 'stuck: "Stuck"' not in portal_js
    assert "function displayQueue" in portal_js

    jobs = (
        {
            "id": "a",
            "company": "Acme",
            "title": "ML Engineer",
            "region": "us",
            "work_mode": "remote",
            "source": "greenhouse",
        },
        {
            "id": "b",
            "company": "Acme",
            "title": "ML Engineer",
            "region": "us",
            "work_mode": "hybrid",
            "source": "greenhouse",
        },
        {
            "id": "c",
            "company": "Other",
            "title": "ML Engineer",
            "region": "us",
            "work_mode": "remote",
            "source": "lever",
        },
    )
    snap = portal_catalog.CatalogSnapshot(
        revision=1,
        region="all",
        etag='"fixture"',
        count=3,
        regions={"us": 3},
        jobs=jobs,
        job_ids=frozenset({"a", "b", "c"}),
        json_bytes=b"{}",
        gzip_bytes=b"",
        built_ms=0.0,
        built_at=0.0,
    )
    merged = portal_catalog.filter_and_merge_user_jobs(
        snap,
        {},
        queue="open",
        region="all",
        q="company:Acme",
        filters={"work_mode": "remote"},
    )
    assert [job["id"] for job in merged["jobs"]] == ["a"]
    assert merged["total"] == 1

    db = tmp_path / "user_portal.db"
    token = user_portal_db.register_user("filters@example.test", "DummyPass!123", path=db)["session_token"]
    cache = portal_catalog.PortalCatalogCache(revision_reader=lambda: 1, jobs_reader=lambda: [])
    cache.get_snapshot = lambda region="all": (snap, True)
    kept = _get(
        "/api/u/jobs?queue=open&work_mode=remote&q=company:Acme",
        db_path=db,
        cookie=token,
        cache=cache,
    )
    assert kept._status == 200
    assert [job["id"] for job in kept.json_body()["jobs"]] == ["a"]
    dropped = _get(
        "/api/u/jobs?queue=open&mode=hybrid&q=company:Acme",
        db_path=db,
        cookie=token,
        cache=cache,
    )
    assert dropped._status == 200
    assert [job["id"] for job in dropped.json_body()["jobs"]] == ["b"]
    assert dropped.header_map()["etag"] != kept.header_map()["etag"]


def test_portal_user_allowlist_includes_jd_formatter():
    assert http_portal.is_portal_allowed_path(["jd_format.js"], "GET")
    assert http_portal.is_portal_allowed_path(["skills_extract.js"], "GET")
    assert http_portal.is_portal_allowed_path(["list_search.js"], "GET")
    assert http_portal.is_portal_allowed_path(["list_search.css"], "GET")
    assert http_portal.is_portal_allowed_path(["filter_drawer.js"], "GET")
    assert http_portal.is_portal_allowed_path(["filter_drawer.css"], "GET")
    assert not http_portal.is_portal_allowed_path(["app.js"], "GET")


def test_portal_shell_static_allowed_for_signed_in_user(tmp_path, monkeypatch):
    """Every same-origin asset portal.html requests is 200 for a portal session."""
    import re

    db = tmp_path / "user_portal.db"
    monkeypatch.setenv("JOBHUNTER_PORTAL_DB", str(db))
    token = user_portal_db.register_user(
        "shell-assets@example.test", "DummyPass!123", path=db
    )["session_token"]
    cookie = f"{COOKIE}={token}"
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    paths = sorted(set(re.findall(r'(?:src|href)="(/[^"?#]+)', html)))
    static_paths = [p for p in paths if not p.startswith("/api/")]
    # Critical-path shell only; heavy JD/map/extras scripts are lazy-loaded.
    assert "/portal.js" in static_paths
    assert "/theme.js" in static_paths
    deferred = [
        "/jd_format.js",
        "/skills_extract.js",
        "/jobs_map.js",
        "/portal_extras.js",
        "/list_search.js",
        "/list_search.css",
        "/filter_drawer.js",
        "/filter_drawer.css",
    ]
    for path in deferred:
        assert http_portal.is_portal_allowed_path(path.lstrip("/").split("/"), "GET")
    srv = _load_server_module()
    host = "orangepizero3w.tail393012.ts.net"
    addr = ("100.64.1.50", 42021)
    for path in static_paths + deferred:
        h = _ServerHarness(
            srv, "GET", path, headers={"Cookie": cookie, "Host": host}, client_address=addr
        )
        h.do_GET()
        body = h.wfile.getvalue()
        assert h._status == 200, (path, h._status, body[:160])
        assert b'"error"' not in body[:80]
    blocked = _ServerHarness(
        srv, "GET", "/app.js", headers={"Cookie": cookie, "Host": host}, client_address=addr
    )
    blocked.do_GET()
    assert blocked._status == 403
    admin = _ServerHarness(
        srv, "GET", "/api/profile", headers={"Cookie": cookie, "Host": host}, client_address=addr
    )
    admin.do_GET()
    assert admin._status == 403

# ---------------------------------------------------------------------------
# Server hyper-opt: SWR, rev memo, durable disk, HTTP/1.1 keep-alive
# ---------------------------------------------------------------------------


def test_catalog_swr_rev_memo_and_http11(tmp_path, ro_jobs_db):
    """Revision churn serves stale immediately; memo avoids reopen; Handler is HTTP/1.1."""
    rev_box = {"n": 11}
    builds = {"n": 0}

    def reader():
        return [dict(j) for j in [
            {"id": "a1", "company": "Acme", "title": "ML Eng", "status": "discovered", "region": "us"},
            {"id": "a2", "company": "Beta", "title": "DE", "status": "discovered", "region": "india"},
        ]]

    def revision():
        return rev_box["n"]

    real_project = portal_catalog.PortalCatalogCache._project_all_jobs

    def counting_project(self, rev):
        builds["n"] += 1
        # Slow enough that SWR would matter under concurrency, but keep unit-test fast.
        return real_project(self, rev)

    cache = portal_catalog.PortalCatalogCache(
        revision_reader=revision,
        jobs_reader=reader,
        rev_memo_ttl_s=1.0,
    )
    with mock.patch.object(portal_catalog.PortalCatalogCache, "_project_all_jobs", counting_project):
        snap1, hit1 = cache.get_snapshot("all")
        assert hit1 is False and snap1.revision == 11 and builds["n"] == 1, (
            hit1,
            snap1.revision,
            builds["n"],
            cache.stats(),
        )
        # Warm exact hit + rev memo
        calls = {"n": 0}
        orig = cache._revision_reader

        def counting_rev():
            calls["n"] += 1
            return orig()

        cache._revision_reader = counting_rev
        cache._rev_memo = None
        cache._rev_memo_at = 0.0
        s, h = cache.get_snapshot("all")
        assert h is True and s.revision == 11 and calls["n"] == 1
        for _ in range(5):
            s, h = cache.get_snapshot("all")
            assert h is True and s.revision == 11
        assert calls["n"] == 1  # further hits stay inside TTL memo

        # Churn: serve stale, do not sync-build on request thread.
        rev_box["n"] = 12
        cache._rev_memo = None  # force seeing new rev
        t0 = time.perf_counter()
        stale, hit = cache.get_snapshot("all")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert hit is True and stale.revision == 11
        assert elapsed_ms < 50.0
        assert cache.stats()["stale_serves"] >= 1
        # Background rebuild coalesces to latest.
        deadline = time.time() + 2.0
        while time.time() < deadline and cache.stats().get("revision") != 12:
            time.sleep(0.02)
        assert cache.stats()["revision"] == 12
        assert builds["n"] == 2

    srv_src = (HERE / "server.py").read_text(encoding="utf-8")
    assert 'protocol_version = "HTTP/1.1"' in srv_src
    assert "prewarm_portal_catalog" in srv_src
    assert "portal-catalog-prewarm" in srv_src
    assert "def prewarm_portal_catalog" in (HERE / "portal_catalog.py").read_text(encoding="utf-8")


def test_catalog_swr_build_lock_waiter(tmp_path, ro_jobs_db):
    """Lock waiters must SWR after a sync build, not chain another sync rebuild."""
    rev_box = {"n": 20}
    builds = {"n": 0}
    entered = threading.Event()
    release = threading.Event()
    results: list[tuple[int, bool, float]] = []

    def reader():
        return [
            {
                "id": "w1",
                "company": "Acme",
                "title": "ML Eng",
                "status": "discovered",
                "region": "us",
            }
        ]

    real_project = portal_catalog.PortalCatalogCache._project_all_jobs

    def blocking_project(self, rev):
        builds["n"] += 1
        entered.set()
        assert release.wait(2.0), "release timed out"
        return real_project(self, rev)

    cache = portal_catalog.PortalCatalogCache(
        revision_reader=lambda: rev_box["n"],
        jobs_reader=reader,
        rev_memo_ttl_s=0.0,  # always observe latest rev
    )

    def waiter():
        assert entered.wait(2.0)
        # DB moved ahead while the first builder is still projecting rev 20.
        rev_box["n"] = 21
        t0 = time.perf_counter()
        snap, hit = cache.get_snapshot("all")
        results.append((snap.revision, hit, (time.perf_counter() - t0) * 1000.0))

    with mock.patch.object(
        portal_catalog.PortalCatalogCache, "_project_all_jobs", blocking_project
    ), mock.patch.object(
        # Isolate request-path builds; bg coalesce is covered by the sibling SWR test.
        portal_catalog.PortalCatalogCache,
        "_ensure_background_rebuild",
        lambda self, target_rev: None,
    ):
        w = threading.Thread(target=waiter, daemon=True)
        w.start()
        builder_snap = None
        builder_hit = None

        def build():
            nonlocal builder_snap, builder_hit
            builder_snap, builder_hit = cache.get_snapshot("all")

        b = threading.Thread(target=build, daemon=True)
        b.start()
        assert entered.wait(2.0)
        # Waiter observes rev 21 and blocks on _build_lock behind the builder.
        time.sleep(0.05)
        release.set()
        b.join(2.0)
        w.join(2.0)
        assert b.is_alive() is False and w.is_alive() is False
        assert builder_snap is not None and builder_snap.revision == 20
        assert builder_hit is False
        assert results, "waiter produced no result"
        w_rev, w_hit, w_ms = results[0]
        assert w_rev == 20 and w_hit is True, (results, builds, cache.stats())
        assert builds["n"] == 1, builds  # waiter must not chain a second sync project
        assert cache.stats()["stale_serves"] >= 1
        assert w_ms < 500.0, w_ms


def test_list_apis_gzip_and_304_content_length(tmp_path, ro_jobs_db):
    db = tmp_path / "gz.db"
    cache = portal_catalog.PortalCatalogCache(jobs_db_path=ro_jobs_db)
    token = user_portal_db.register_user("gz@example.test", "DummyPass!123", path=db)["session_token"]
    gz = {"Accept-Encoding": "gzip"}
    jobs = _get("/api/u/jobs?queue=open&limit=5", db_path=db, cookie=token, headers=gz, cache=cache)
    assert jobs._status == 200
    assert jobs.header_map().get("content-encoding") == "gzip"
    assert "accept-encoding" in (jobs.header_map().get("vary") or "").lower()
    etag = jobs.header_map()["etag"]
    nm = _get(
        "/api/u/jobs?queue=open&limit=5",
        db_path=db,
        cookie=token,
        headers={**gz, "If-None-Match": etag},
        cache=cache,
    )
    assert nm._status == 304
    assert nm.header_map().get("content-length") == "0"
    assert nm.wfile.getvalue() == b""


def test_empty_catalog_snap_not_persisted_or_loaded(tmp_path, monkeypatch):
    """Empty rebuilds must not pin Open=0 across a web restart."""
    snap_dir = tmp_path / "portal_catalog_snap"
    snap_dir.mkdir()
    monkeypatch.setattr(portal_catalog, "_DISK_SNAP_DIR", snap_dir)
    empty = portal_catalog._build_snapshot(99, "all", [], {})
    assert empty.count == 0
    portal_catalog._save_snapshot_disk(empty)
    assert list(snap_dir.glob("r99-all*")) == []

    # Hand-plant an empty durable snap (historical restart bug) and refuse it.
    planted = portal_catalog._build_snapshot(
        100,
        "all",
        [{"id": "keep", "company": "A", "title": "B", "region": "us"}],
        {"us": 1},
    )
    portal_catalog._save_snapshot_disk(planted)
    gz_path, meta_path = portal_catalog._disk_snap_paths(101, "all")
    empty101 = portal_catalog._build_snapshot(101, "all", [], {})
    gz_path.write_bytes(empty101.gzip_bytes)
    meta_path.write_text(
        json.dumps(
            {
                "v": portal_catalog._DISK_SNAP_VERSION,
                "revision": 101,
                "region": "all",
                "etag": empty101.etag,
                "count": 0,
                "regions": {},
                "built_ms": 0.2,
                "built_at": empty101.built_at,
                "gzip_sha": __import__("hashlib")
                .blake2b(empty101.gzip_bytes, digest_size=8)
                .hexdigest(),
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    assert portal_catalog._load_snapshot_disk(101, "all") is None
    assert not gz_path.is_file() and not meta_path.is_file()
    loaded = portal_catalog._load_snapshot_disk(100, "all")
    assert loaded is not None and loaded.count == 1

