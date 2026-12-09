"""Applicant dashboard hub — checklist, ATS difficulty, aging, filter presets (one file)."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import applicant_dashboard as ad  # noqa: E402
import http_applicant_dashboard as had  # noqa: E402
import ops_filter_presets as ofp  # noqa: E402
import satellite_nav as sn  # noqa: E402

NOW = datetime(2026, 10, 30, 16, 0, tzinfo=timezone.utc)


def _job(i, **kw):
    base = {
        "id": f"j{i}",
        "company": "Acme",
        "title": "Data Engineer",
        "status": "discovered",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "job_description": "x" * 50,
        "created_at": (NOW - timedelta(days=5)).isoformat(),
    }
    base.update(kw)
    return base


def test_aging_alerts_thresholds_and_samples():
    jobs = [
        _job(1, created_at=(NOW - timedelta(days=20)).isoformat()),
        _job(2, created_at=(NOW - timedelta(days=40)).isoformat()),
        _job(3, created_at=(NOW - timedelta(days=100)).isoformat()),
        _job(4, status="applied"),
    ]
    ag = ad.build_aging_alerts(jobs, now=NOW)
    assert ag["n_open"] == 3
    assert ag["counts"]["over_14d"] == 3
    assert ag["counts"]["over_30d"] == 2
    assert ag["counts"]["over_90d"] == 1
    assert len(ag["alerts"]) >= 2
    assert all(a["kind"] == "open_aging" for a in ag["alerts"])


def test_ats_difficulty_scores_workday_as_harder_than_greenhouse():
    jobs = [
        _job(1, apply_url="https://acme.myworkdayjobs.com/x/job/1"),
        _job(2, apply_url="https://boards.greenhouse.io/acme/jobs/9"),
    ]
    ats = ad.build_ats_difficulty(jobs)
    assert ats["n_pipeline"] == 2
    hardest = ats["hardest_jobs"]
    assert len(hardest) >= 1
    wd = next(r for r in hardest if "workday" in str(r.get("ats", "")).lower())
    gh = next(r for r in ats["hardest_jobs"] if r["id"] == "j2")
    assert wd["ease_score"] <= gh["ease_score"]


def test_checklist_summary_in_payload():
    jobs = [_job(1), _job(2, resume_path="r.pdf", status="ready_for_review")]
    payload = ad.build_payload(jobs, now=NOW)
    assert payload["ok"] and payload["llm_free"]
    assert payload["checklist"]["summary"]["total"] == 2
    assert payload["filter_presets_key"] == ofp.STORAGE_KEY


def test_ops_filter_presets_builtins_and_sanitize(tmp_path):
    ofp.set_presets_path(tmp_path / "ops_filter_presets.json")
    store = ofp.load_presets()
    ids = {p["id"] for p in store["presets"]}
    assert "builtin_today" in ids
    fam, flt = ofp.apply_preset(store["presets"][0])
    assert fam == "open" and flt["yoe"] == "le5"
    with pytest.raises(ValueError, match="unsupported version"):
        ofp.save_presets({"version": 99, "presets": []})


class _H:
    def __init__(self, *, authed=True, owner=True, guest=False):
        self.authed = authed
        self.owner = owner
        self.guest = guest
        self.sent = []
        self.files = []

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self._send_json({"error": "login"}, 401)
            return True
        return False

    def _reject_if_guest(self, _action=""):
        if not self.guest:
            return False
        self._send_json({"error": "forbidden", "role": "guest"}, 403)
        return True

    def _reject_if_not_owner(self, _msg=""):
        if not self.owner:
            self._send_json({"error": "forbidden"}, 403)
            return True
        return False

    def _send_json(self, body, code=200):
        self.sent.append((code, body))

    def _send_file(self, path, ctype):
        self.files.append((path, ctype))


def test_http_dashboard_routes():
    static = HERE / "static"
    h = _H()
    assert had.try_handle_get(h, ["applicant", "dashboard"], mock.Mock(), static_dir=static, read_jobs=lambda: {"jobs": []})
    assert h.files and h.files[0][0].name == "applicant_dashboard.html"

    h2 = _H()
    jobs = [_job(1)]
    ok = had.try_handle_get(
        h2,
        ["api", "applicant", "dashboard"],
        mock.Mock(query=""),
        static_dir=static,
        read_jobs=lambda: {"jobs": jobs},
    )
    assert ok and h2.sent[0][0] == 200 and h2.sent[0][1]["checklist"]

    h3 = _H(owner=False)
    had.try_handle_post(h3, ["api", "applicant", "filter-presets"], {"version": 1, "presets": []})
    assert h3.sent[0][0] == 403

    guest = _H(guest=True, owner=False)
    assert had.try_handle_get(
        guest,
        ["api", "applicant", "dashboard"],
        mock.Mock(query=""),
        static_dir=static,
        read_jobs=lambda: {"jobs": jobs},
    )
    assert guest.sent[0][0] == 403
    assert guest.sent[0][1]["role"] == "guest"

    guest_presets = _H(guest=True, owner=False)
    assert had.try_handle_get(
        guest_presets,
        ["api", "applicant", "filter-presets"],
        mock.Mock(query=""),
        static_dir=static,
    )
    assert guest_presets.sent[0][0] == 403


def test_page_satellite_theme_and_api_wiring():
    page = (HERE / "static" / "applicant_dashboard.html").read_text(encoding="utf-8")
    sn.assert_page_has_satellite_nav(page, active_href="/applicant/dashboard")
    assert "/api/applicant/dashboard" in page
    assert "ops_filter_presets.js" in page
    assert "#000000" in page
    js = (HERE / "static" / "ops_filter_presets.js").read_text(encoding="utf-8")
    assert ofp.STORAGE_KEY in js
    json.dumps({"ok": True})
