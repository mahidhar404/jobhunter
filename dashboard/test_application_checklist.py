"""Application checklist — LLM-free jobs.db pipeline steps."""

from __future__ import annotations

import json
import sqlite3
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

import application_checklist as ac  # noqa: E402
import http_applicant  # noqa: E402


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


def test_discovered_blocked_without_url():
    row = ac.build_job_row(_job(apply_url="", job_url=""))
    assert row["steps"]["discovered"]["state"] == "blocked"


def test_ready_requires_resume_or_post_tailor_status():
    row = ac.build_job_row(_job())
    assert row["steps"]["ready"]["state"] == "pending"
    row2 = ac.build_job_row(_job(resume_path="resumes/j1/resume.pdf"))
    assert row2["steps"]["ready"]["state"] == "done"


def test_filled_parses_status_detail_leftovers():
    detail = (
        "[TEST] Fast fill done via playwright: 42 fields filled, 3 leftovers, "
        "10s, coverage=0.9. Never submitted."
    )
    row = ac.build_job_row(
        _job(
            status="ready_for_review",
            resume_path="resumes/j1/resume.pdf",
            status_detail=detail,
        )
    )
    filled = row["steps"]["filled"]
    assert filled["state"] == "leftovers"
    assert filled["leftover_count"] == 3
    assert filled["filled_count"] == 42


def test_fill_summary_on_payload():
    row = ac.build_job_row(
        _job(
            status="stuck",
            resume_path="r.pdf",
            fill_summary={"attempted": True, "filled_count": 10, "leftover_count": 0},
        )
    )
    assert row["steps"]["filled"]["state"] == "done"
    assert row["steps"]["filled"]["leftover_count"] == 0


def test_build_snapshot_summary_counts():
    jobs = [
        _job(id="a", resume_path="r.pdf"),
        _job(
            id="b",
            status="ready_for_review",
            resume_path="r.pdf",
            status_detail="Fast fill done: 1 fields filled, 2 leftovers, 1s. Never submitted.",
        ),
    ]
    snap = ac.build_snapshot(jobs, scope="all", limit=50)
    assert snap["ok"] is True
    assert snap["summary"]["total"] == 2
    assert snap["summary"]["with_leftovers"] == 1


def test_load_from_jobs_db_roundtrip():
    import jobs_db

    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "jobs.db"
        jobs_db.init_db(db)
        payload = {
            "job_description": "y" * 60,
            "resume_path": "resumes/x/resume.pdf",
            "status_detail": "Fast fill done: 5 fields filled, 0 leftovers, 2s.",
        }
        jobs_db.upsert_job(
            {
                "id": "db1",
                "company": "Co",
                "title": "Role",
                "status": "ready_for_review",
                "apply_url": "https://example.com/apply",
                **payload,
            },
            path=db,
        )
        rows = ac.load_from_jobs_db(db)
        assert len(rows) == 1
        assert rows[0]["resume_path"] == "resumes/x/resume.pdf"
        row = ac.build_job_row(rows[0])
        assert row["steps"]["filled"]["leftover_count"] == 0


class _H:
    def __init__(self, authed=True, guest=False):
        self.authed = authed
        self.guest = guest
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


def test_http_applicant_checklist_api():
    fake_jobs = [_job(id="x", resume_path="r.pdf")]
    h = _H()
    with mock.patch.object(ac, "cached_payload", return_value={"ok": True, "jobs": [], "summary": {}}):
        assert http_applicant.try_handle_get(
            h,
            ["api", "applicant", "checklist"],
            mock.Mock(query="scope=open"),
            static_dir=HERE / "static",
            read_jobs=lambda: {"jobs": fake_jobs},
        )
    assert h.json_calls[0][1]["ok"] is True


def test_applications_checklist_alias_routes():
    static = HERE / "static"
    h = _H()
    h.files = []

    def send_file(path, ctype):
        h.files.append((path, ctype))

    h._send_file = send_file  # type: ignore[method-assign]
    assert http_applicant.try_handle_get(
        h, ["applications", "checklist"], mock.Mock(), static_dir=static
    )
    assert h.files[0][0].name == "applicant_checklist.html"
