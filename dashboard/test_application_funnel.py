"""Application funnel + tools glossary tests."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import application_funnel as af  # noqa: E402
import applicant_glossary as ag  # noqa: E402
import http_applicant  # noqa: E402
import http_tools  # noqa: E402


def _job(**fields):
    base = {
        "id": "j1",
        "company": "Acme",
        "title": "ML Engineer",
        "status": "discovered",
        "apply_url": "https://boards.greenhouse.io/acme/j/1",
        "job_description": "x" * 50,
        "jd_incomplete": False,
    }
    base.update(fields)
    return base


def test_funnel_queue_and_checklist_counts():
    jobs = [
        _job(status="discovered"),
        _job(id="j2", status="ready_for_review", resume_path="r.pdf", status_detail="5 fields filled, 0 leftovers"),
        _job(id="j3", status="applied", resume_path="r.pdf", status_detail="filled"),
    ]
    out = af.build_payload(jobs)
    assert out["ok"] and out["llm_free"]
    assert out["queue"]["active_total"] >= 2
    assert out["checklist"]["jobs_total"] == 3
    assert out["checklist"]["rows"][0]["count"] >= 2
    hl = out["headline"]
    assert hl["active_jobs"] == out["queue"]["active_total"]
    assert hl["ready_for_review"] >= 1
    assert hl["applied"] >= 1
    assert hl["checklist_filled_pct"] is not None


def test_glossary_filter():
    all_p = ag.build_payload()
    assert all_p["count"] >= 10
    assert any(a["slug"] == "follow-ups" for a in all_p["group_anchors"])
    hive = ag.build_payload(query="hive")
    assert len(hive["entries"]) >= 3
    assert any(e["term"].startswith("Strict PASS") for e in hive["entries"])
    follow = ag.build_payload(query="follow")
    terms = {e["term"] for e in follow["entries"]}
    assert "First check-in" in terms
    assert "Follow-ups due (calendar)" in terms


def test_http_applicant_holidays():
    h = _H()
    assert http_applicant.try_handle_get(
        h, ["api", "applicant", "holidays"], mock.Mock(query="year=2026"), static_dir=HERE / "static"
    )
    body = h.json_calls[0][1]
    assert body["ok"] and body["year"] == 2026 and body["count"] == 11
    h2 = _H()
    http_applicant.try_handle_get(h2, ["api", "applicant", "holidays"], mock.Mock(query="year=nope"), static_dir=HERE / "static")
    assert h2.json_calls[0][0] == 400


class _H:
    def __init__(self, authed=True, guest=False):
        self.authed = authed
        self.guest = guest
        self.files = []
        self.json_calls = []

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self._send_json({"error": "login required"}, 401)
            return True
        return False

    def _reject_if_guest(self):
        if self.guest:
            self._send_json({"error": "forbidden"}, 403)
            return True
        return False

    def _send_json(self, body, status=200):
        self.json_calls.append((status, body))

    def _send_file(self, path, ctype):
        self.files.append((path, ctype))


def test_http_funnel_page_and_api():
    static = HERE / "static"
    h = _H()
    assert http_applicant.try_handle_get(h, ["applicant", "funnel"], mock.Mock(), static_dir=static, read_jobs=lambda: {"jobs": []})
    assert h.files[0][0].name == "applicant_funnel.html"
    h2 = _H(guest=True)
    assert http_applicant.try_handle_get(h2, ["api", "applicant", "funnel"], mock.Mock(query=""), static_dir=static, read_jobs=lambda: {"jobs": []})
    assert h2.json_calls[0][0] == 403


def test_http_tools_glossary():
    static = HERE / "static"
    h = _H()
    assert http_tools.try_handle_get(h, ["tools"], mock.Mock(), static_dir=static)
    assert h.files[0][0].name == "tools.html"
    h_g = _H()
    assert http_tools.try_handle_get(h_g, ["tools", "glossary"], mock.Mock(), static_dir=static)
    assert h_g.files[0][0].name == "tools_glossary.html"
    h2 = _H()
    assert http_tools.try_handle_get(h2, ["api", "tools", "glossary"], mock.Mock(query="open"), static_dir=static)
    assert h2.json_calls[0][1]["ok"]


def test_funnel_page_wires_api():
    html = (HERE / "static" / "applicant_funnel.html").read_text(encoding="utf-8")
    assert "/api/applicant/funnel" in html
    assert 'href="/tools/glossary"' in html
    assert 'href="/hive"' in html
    assert "setInterval" in html
    assert "since" in html
    assert "unchanged" in html
    assert "poll_ms" in html
    assert "8000" in html
    assert "visibilitychange" in html
    assert 'class="satellite-toolbar"' in html
    assert 'id="meta"' in html
    assert "#000000" in html


def test_glossary_page_wires_api():
    html = (HERE / "static" / "tools_glossary.html").read_text(encoding="utf-8")
    assert "/api/tools/glossary" in html


def _mixed_jobs():
    return [
        _job(id="open"),
        _job(id="stub", needs_url=True, apply_url="", job_url=""),
        _job(id="recovered", source="recovered", apply_url="", job_url=""),
        _job(id="cancelled", status="cancelled"),
        _job(id="short", job_description="hi"),
        _job(id="flagged", job_description="ab", has_description=True),
        _job(id="incomplete", jd_incomplete=True),
        _job(id="tailor", status="tailoring"),
        _job(
            id="ready",
            status="ready_for_review",
            resume_path="r.pdf",
            status_detail="5 fields filled, 2 leftovers",
        ),
        _job(
            id="applied",
            status="applied",
            resume_path="r.pdf",
            fill_summary={"attempted": True, "filled_count": 4, "leftover_count": 0},
        ),
        _job(id="captcha", status="blocked_captcha", resume_path="r.pdf"),
        _job(id="gone", status="deleted"),
        _job(id="skip", status="skipped_manual"),
    ]


def _signature(payload):
    return {
        "headline": payload["headline"],
        "queue": [(r["id"], r["count"]) for r in payload["queue"]["rows"]],
        "checklist": [
            (r["id"], r["count"], r.get("step_conversion_pct"))
            for r in payload["checklist"]["rows"]
        ],
        "leftovers": payload["checklist"]["with_leftovers"],
        "lifecycle": [(r["id"], r["count"]) for r in payload["lifecycle"]["rows"]],
    }


def test_funnel_matches_queue_and_checklist_steps():
    import application_checklist as ac
    from stats_aggregate import LEGACY_SKIPPED_STATUSES, aggregate_stats

    jobs = _mixed_jobs()
    out = af.build_payload(jobs)
    assert out["llm_free"] and out["continuous"] and out["poll_ms"] == af.POLL_MS
    stats = aggregate_stats(jobs)["funnel"]
    by_id = {r["id"]: r["count"] for r in out["queue"]["rows"]}
    for key in ("open", "progress", "stuck", "ready", "applied"):
        assert by_id[key] == stats[key]
    assert by_id["open"] == 5  # open, cancelled, short, flagged, incomplete — stubs excluded
    assert by_id["stuck"] == 1
    assert by_id["ready"] == 1
    assert by_id["applied"] == 1
    discovered = ready = filled = leftovers = total = 0
    for job in jobs:
        if job.get("status") in LEGACY_SKIPPED_STATUSES or job.get("status") == "deleted":
            continue
        total += 1
        row = ac.build_job_row(job)
        if row["steps"]["discovered"]["state"] == "done":
            discovered += 1
        if row["steps"]["ready"]["state"] == "done":
            ready += 1
        if row["steps"]["filled"]["state"] in ("done", "leftovers"):
            filled += 1
        if row["steps"]["filled"]["state"] == "leftovers":
            leftovers += 1
    assert out["checklist"]["jobs_total"] == total == 11
    assert out["checklist"]["rows"][0]["count"] == discovered
    assert out["checklist"]["rows"][1]["count"] == ready
    assert out["checklist"]["rows"][2]["count"] == filled
    assert out["checklist"]["with_leftovers"] == leftovers == 1
    lc = {r["id"]: r["count"] for r in out["lifecycle"]["rows"]}
    assert lc["other"] == 1  # blocked_captcha
    assert lc["discovered"] >= 2


def test_continuous_revision_skips_reload():
    af.reset_cache()
    calls = {"n": 0}
    clock = {"t": 1000.0}

    def reader():
        calls["n"] += 1
        return {"jobs": [_job(), _job(id="j2", status="applied", resume_path="r.pdf", status_detail="filled")]}

    def now():
        return clock["t"]

    first = af.cached_payload(read_jobs=reader, use_db=False, clock=now, revision=1)
    clock["t"] += 10_000
    second = af.cached_payload(read_jobs=reader, use_db=False, clock=now, revision=1)
    assert calls["n"] == 1
    assert second["headline"]["applied"] == first["headline"]["applied"] == 1
    third = af.cached_payload(read_jobs=reader, use_db=False, clock=now, revision=2)
    assert calls["n"] == 2
    assert third["revision"] == 2
    unchanged = af.cached_payload(read_jobs=reader, use_db=False, clock=now, revision=2, since=2)
    assert unchanged["unchanged"] is True and unchanged["llm_free"] is True
    assert calls["n"] == 2
    af.cached_payload(read_jobs=reader, use_db=False, clock=now, revision=2, force=True)
    assert calls["n"] == 3
    af.reset_cache()


def test_ttl_cache_without_revision():
    af.reset_cache()
    calls = {"n": 0}
    clock = {"t": 50.0}

    def reader():
        calls["n"] += 1
        return {"jobs": [_job()]}

    af.cached_payload(read_jobs=reader, use_db=False, clock=lambda: clock["t"])
    clock["t"] += 30
    af.cached_payload(read_jobs=reader, use_db=False, clock=lambda: clock["t"])
    assert calls["n"] == 1
    clock["t"] += af.CACHE_TTL_S + 1
    af.cached_payload(read_jobs=reader, use_db=False, clock=lambda: clock["t"])
    assert calls["n"] == 2
    af.reset_cache()


def test_slim_jobs_db_matches_in_memory_funnel():
    import jobs_db

    jobs = _mixed_jobs()
    af.reset_cache()
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "jobs.db"
        jobs_db.init_db(db)
        jobs_db.upsert_jobs_batch(jobs, path=db)
        slim = af.load_slim_jobs(db)
        assert any(job.get("needs_url") is True for job in slim)
        assert any(job.get("has_description") is True for job in slim)
        assert any(job.get("jd_incomplete") is True for job in slim)
        assert any(isinstance(job.get("fill_summary"), dict) for job in slim)
        assert _signature(af.build_payload(jobs)) == _signature(af.build_payload(slim, turbo=True))
        first = af.cached_payload(db_path=db, use_db=True)
        assert first["ok"] and first["turbo"] and first["llm_free"] and first["continuous"]
        assert isinstance(first["revision"], int)
        same = af.cached_payload(db_path=db, use_db=True, since=first["revision"])
        assert same["unchanged"] is True and same["revision"] == first["revision"]
        jobs_db.upsert_job(_job(id="extra", status="filling", resume_path="r.pdf"), path=db)
        nxt = af.cached_payload(db_path=db, use_db=True, since=first["revision"])
        assert nxt.get("unchanged") is not True
        assert nxt["revision"] != first["revision"]
        assert nxt["headline"]["in_progress"] == first["headline"]["in_progress"] + 1
    af.reset_cache()


def test_busy_revision_serves_stale_cache(monkeypatch):
    af.reset_cache()
    monkeypatch.setattr(af, "_revision_of", lambda path: 3)
    monkeypatch.setattr(af, "load_slim_jobs", lambda path: [_job()])
    db = HERE / "not-a-real-funnel.db"
    first = af.cached_payload(use_db=True, db_path=db)
    assert first["turbo"] and first["revision"] == 3 and "stale" not in first

    def busy(path):
        raise af._StoreBusy()

    monkeypatch.setattr(af, "_revision_of", busy)
    stale = af.cached_payload(use_db=True, db_path=db)
    assert stale["stale"] is True and stale["ok"] and stale["headline"]["open"] == 1
    monkeypatch.setattr(af, "_revision_of", lambda path: 3)
    live = af.cached_payload(use_db=True, db_path=db)
    assert live.get("stale") is not True
    af.reset_cache()


def test_http_funnel_since_and_refresh(monkeypatch):
    seen = {}

    def fake(*, force=False, read_jobs=None, since=None, **kwargs):
        seen["force"] = force
        seen["since"] = since
        if since == 7 and not force:
            return {
                "ok": True,
                "unchanged": True,
                "revision": 7,
                "llm_free": True,
                "continuous": True,
            }
        return {
            "ok": True,
            "llm_free": True,
            "revision": 8,
            "continuous": True,
            "turbo": True,
            "headline": {},
            "queue": {"rows": []},
            "checklist": {"rows": []},
            "lifecycle": {"rows": []},
        }

    monkeypatch.setattr(af, "cached_payload", fake)
    static = HERE / "static"
    h = _H()
    assert http_applicant.try_handle_get(
        h,
        ["api", "applicant", "funnel"],
        mock.Mock(query="since=7"),
        static_dir=static,
        read_jobs=lambda: {"jobs": []},
    )
    assert h.json_calls[0][1]["unchanged"] is True
    assert seen["since"] == 7 and seen["force"] is False
    bad = _H()
    assert http_applicant.try_handle_get(
        bad,
        ["api", "applicant", "funnel"],
        mock.Mock(query="since=nope"),
        static_dir=static,
        read_jobs=lambda: {"jobs": []},
    )
    assert bad.json_calls[0][0] == 400
    forced = _H()
    http_applicant.try_handle_get(
        forced,
        ["api", "applicant", "funnel"],
        mock.Mock(query="refresh=1&since=7"),
        static_dir=static,
        read_jobs=lambda: {"jobs": []},
    )
    assert seen["force"] is True
    assert forced.json_calls[0][1].get("unchanged") is not True
    assert forced.json_calls[0][1]["turbo"] is True
