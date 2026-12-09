"""Live delta: /api/u/jobs/delta from slim_rev_events + in-memory snapshot (temp DB, dummy jobs only)."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import jobs_db  # noqa: E402
import portal_catalog  # noqa: E402
import user_portal_db  # noqa: E402
from test_portal_audit_api import _H  # noqa: E402

PW = "DummyPass!Delta47"
COOKIE = user_portal_db.PORTAL_COOKIE_NAME
PRIVATE_KEYS = ("resume_path", "session_key", "status_detail", "qa_log", "applied_email")


def _job(i: int, **over) -> dict:
    job = {
        "id": f"job-{i}",
        "company": f"Fixture AI {i % 9}",
        "title": f"ML Engineer {i}",
        "status": "discovered",
        "location": "Remote, US",
        "region": "us",
        "source": "greenhouse",
        "created_at": f"2026-12-0{1 + i % 5}T10:00:00+00:00",
        "updated_at": "2026-12-05T10:00:00+00:00",
        "apply_url": f"https://boards.example.test/fixture/{i}",
        "job_url": f"https://boards.example.test/fixture/{i}",
        "resume_path": f"resumes/job-{i}/r.pdf",
        "session_key": f"agent:job-{i}",
        "status_detail": "owner-private-note",
        "qa_log": [{"q": "x", "a": "y"}],
        "applied_email": "private-owner@example.com",
    }
    job.update(over)
    return job


@pytest.fixture(autouse=True)
def _isolate_portal_catalog_snap(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(portal_catalog, "_DISK_SNAP_DIR", tmp_path_factory.mktemp("portal_catalog_snap_delta"))


@pytest.fixture(autouse=True)
def _reset_portal_limiter():
    user_portal_db.get_rate_limiter().reset()
    yield
    user_portal_db.get_rate_limiter().reset()


@pytest.fixture
def delta_db(tmp_path, monkeypatch):
    db = tmp_path / "jobs.db"
    prev = jobs_db.get_db_path()
    monkeypatch.setenv("JOBS_STORE", "sqlite")
    jobs_db.set_db_path(db)
    jobs_db.init_db(db)
    with jobs_db.transaction(db) as conn:
        jobs_db.set_meta(conn, "revision", "5000")
    jobs_db.upsert_jobs_batch([_job(i) for i in range(10)], path=db)
    try:
        yield db
    finally:
        jobs_db.set_db_path(prev)


def _cache(db: Path) -> portal_catalog.PortalCatalogCache:
    return portal_catalog.PortalCatalogCache(jobs_db_path=db, rev_memo_ttl_s=0)


def _current(cache) -> int:
    # Synchronous rebuild so each assertion sees the new revision (no stale serve).
    cache.invalidate()
    snap, _ = cache.get_snapshot("all")
    return snap.revision


def test_delta_add_update_delete_and_exclusion(delta_db):
    cache = _cache(delta_db)
    base = _current(cache)
    jobs_db.upsert_jobs_batch([_job(100), _job(101)], path=delta_db)
    jobs_db.update_job_fields("job-3", {"title": "Renamed Fixture Role"}, path=delta_db)
    jobs_db.delete_job("job-4", path=delta_db)
    jobs_db.update_job_fields("job-5", {"status": "deleted"}, path=delta_db)
    rev = _current(cache)
    assert rev == base + 4

    out = cache.delta_since(base)
    assert out["revision"] == rev and not out.get("invalidate")
    ids = {j["id"] for j in out["upserts"]}
    assert ids == {"job-100", "job-101", "job-3"}
    assert next(j for j in out["upserts"] if j["id"] == "job-3")["title"] == "Renamed Fixture Role"
    assert set(out["removed"]) == {"job-4", "job-5"}
    for job in out["upserts"]:
        for key in PRIVATE_KEYS:
            assert key not in job, key
    snap, _ = cache.get_snapshot("all")
    assert out["catalog_etag"] == snap.etag and out["count"] == snap.count

    assert cache.delta_since(rev) == {
        "ok": True, "since": rev, "revision": rev, "catalog_etag": snap.etag,
        "count": snap.count, "upserts": [], "removed": [],
    }


def test_delta_invalidate_gap_and_cap(delta_db, monkeypatch):
    cache = _cache(delta_db)
    base = _current(cache)
    with jobs_db.transaction(delta_db) as conn:
        jobs_db.bump_revision(conn, slim_invalidate=True)
    _current(cache)
    out = cache.delta_since(base)
    assert out["invalidate"] is True and out["reason"] == "events" and "upserts" not in out

    with jobs_db.transaction(delta_db) as conn:
        jobs_db.bump_revision(conn)  # unrecorded bump = gap in slim_rev_events
    rev = _current(cache)
    assert cache.delta_since(rev - 1)["reason"] == "events"
    assert cache.delta_since(rev - portal_catalog.DELTA_MAX_REVS - 1)["reason"] == "gap"

    base2 = rev
    monkeypatch.setattr(portal_catalog, "DELTA_MAX_JOBS", 1)
    jobs_db.upsert_jobs_batch([_job(200), _job(201)], path=delta_db)
    _current(cache)
    assert cache.delta_since(base2)["reason"] == "too_large"


def test_read_slim_rev_touched_ro_is_read_only(delta_db):
    rev = jobs_db.get_revision(delta_db, fast=False)
    jobs_db.upsert_jobs_batch([_job(300)], path=delta_db)
    touched = portal_catalog.read_slim_rev_touched_ro(delta_db, rev + 1, rev + 1)
    assert touched == ({"job-300"}, set())
    assert portal_catalog.read_slim_rev_touched_ro(delta_db, rev + 1, rev + 5) is None
    assert portal_catalog.read_slim_rev_touched_ro(delta_db.parent / "missing.db", 1, 2) is None


def test_delta_http_auth_gzip_etag(tmp_path, delta_db):
    cache = _cache(delta_db)
    base = _current(cache)
    jobs_db.upsert_jobs_batch([_job(400), _job(401), _job(402)], path=delta_db)
    _current(cache)
    pdb = tmp_path / "portal.db"
    token = user_portal_db.register_user("delta-api@example.test", PW, path=pdb)["session_token"]

    def get(path, headers=None, cookie=True):
        hdrs = dict(headers or {})
        if cookie:
            hdrs["Cookie"] = f"{COOKIE}={token}"
        h = _H("GET", path, headers=hdrs)
        parsed = urlparse(path)
        parts = [p for p in parsed.path.split("/") if p]
        assert http_portal.try_handle_get(h, parts, parsed, catalog_cache=cache, db_path=pdb)
        return h

    assert get(f"/api/u/jobs/delta?since={base}", cookie=False)._status == 401
    assert get("/api/u/jobs/delta?since=abc")._status == 400

    first = get(f"/api/u/jobs/delta?since={base}", {"Accept-Encoding": "gzip"})
    hm = first.header_map()
    assert first._status == 200 and hm.get("content-encoding") == "gzip"
    assert "Cookie" in hm.get("vary", "") and hm.get("etag")
    body = json.loads(gzip.decompress(first.wfile.getvalue()))
    assert sorted(j["id"] for j in body["upserts"]) == ["job-400", "job-401", "job-402"]
    assert len(first.wfile.getvalue()) < 5000

    again = get(f"/api/u/jobs/delta?since={base}", {"If-None-Match": hm["etag"]})
    assert again._status == 304 and again.wfile.getvalue() == b""
