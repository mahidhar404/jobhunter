"""Tests for filtered job PDF export."""

from __future__ import annotations

import importlib.util
import io
import sys
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

from apply_urls import is_aggregator_url  # noqa: E402

EXPORT_PATH = HERE / "jobs_export.py"


def _load_export():
    spec = importlib.util.spec_from_file_location("jh_jobs_export", EXPORT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_jobs_export"] = mod
    spec.loader.exec_module(mod)
    return mod


def _sample_jobs():
    return [
        {
            "id": "j1",
            "company": "Acme Corp",
            "title": "ML Engineer",
            "location": "Remote, US",
            "status": "discovered",
            "work_mode": "remote",
            "date_posted": (date.today() - timedelta(days=2)).isoformat(),
            "source": "greenhouse",
            "salary_min": 150000,
            "salary_max": 180000,
            "min_yoe": 3,
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "job_description": "Build models.",
        },
        {
            "id": "j2",
            "company": "Beta Inc",
            "title": "Data Scientist",
            "location": "Austin, TX",
            "status": "discovered",
            "work_mode": "hybrid",
            "date_posted_fallback": (date.today() - timedelta(days=3)).isoformat(),
            "source": "linkedin",
            "min_yoe": 6,
            "apply_url": "https://www.linkedin.com/jobs/view/123",
            "job_description": "Analyze data pipelines and ship dashboards.",
        },
        {
            "id": "j3",
            "company": "Old Co",
            "title": "Deleted role",
            "status": "deleted",
            "job_description": "Should not export from open queue.",
        },
    ]


def test_filter_jobs_for_export_respects_yoe_and_queue():
    exp = _load_export()
    jobs = _sample_jobs()
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "yoe": "le5"},
        is_aggregator=is_aggregator_url,
    )
    ids = {j["id"] for j in matched}
    assert ids == {"j1"}


def test_filter_jobs_for_export_respects_lt5_yoe():
    exp = _load_export()
    jobs = [
        {
            "id": "lt4",
            "company": "A",
            "title": "ML",
            "status": "discovered",
            "min_yoe": 4,
            "apply_url": "https://boards.greenhouse.io/a/j/1",
            "job_description": "Build.",
        },
        {
            "id": "eq5",
            "company": "B",
            "title": "ML",
            "status": "discovered",
            "min_yoe": 5,
            "apply_url": "https://boards.greenhouse.io/b/j/1",
            "job_description": "Build.",
        },
    ]
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "yoe": "lt5"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in matched} == {"lt4"}


def test_filter_jobs_for_export_unresolved_apply_filter():
    exp = _load_export()
    jobs = [
        {
            "id": "u1",
            "company": "U",
            "title": "ML",
            "status": "discovered",
            "apply_url": "https://www.linkedin.com/jobs/view/1",
            "unresolved_apply_url": True,
            "job_description": "Build.",
        },
        {
            "id": "u2",
            "company": "V",
            "title": "ML",
            "status": "discovered",
            "apply_url": "https://boards.greenhouse.io/v/j/1",
            "job_description": "Build.",
        },
        {
            "id": "u3",
            "company": "Jobright.ai",
            "title": "Analytics Engineer",
            "status": "discovered",
            "apply_url": "https://jobright.ai/jobs/info/b2b_fixture",
            "unresolved_apply_url": True,
            "job_description": "Build.",
        },
        {
            "id": "u4",
            "company": "DiceCo",
            "title": "Analytics Engineer",
            "status": "discovered",
            "apply_url": "https://www.dice.com/job-detail/abc",
            "unresolved_apply_url": True,
            "job_description": "Build.",
        },
    ]
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "apply": "unresolved_url"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in matched} == {"u1"}


def test_filter_jobs_for_export_posted_accuracy_exact():
    exp = _load_export()
    jobs = _sample_jobs()
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "postedAccuracy": "exact"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in matched} == {"j1"}


def test_filter_jobs_for_export_date_uses_calendar_days():
    """Nd filter must match Posted column calendar age, not continuous UTC hours."""
    from datetime import date, timedelta

    exp = _load_export()
    today = date.today()
    # Posted 2 calendar days ago — still within a 2d window; continuous age can
    # exceed 2.0 late in the evening if midnight→now is used.
    older = (today - timedelta(days=2)).isoformat()
    too_old = (today - timedelta(days=3)).isoformat()
    jobs = [
        {
            "id": "in-window",
            "company": "A",
            "title": "ML",
            "status": "discovered",
            "date_posted": older,
            "apply_url": "https://boards.greenhouse.io/a/j/1",
            "job_description": "Build.",
        },
        {
            "id": "out-window",
            "company": "B",
            "title": "ML",
            "status": "discovered",
            "date_posted": too_old,
            "apply_url": "https://boards.greenhouse.io/b/j/1",
            "job_description": "Build.",
        },
    ]
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "date": "2d"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in matched} == {"in-window"}
    assert exp.posted_age_days(jobs[0]) == 2
    assert exp.posted_age_days(jobs[1]) == 3
    assert exp.is_stale_listing(
        {"date_posted": (today - timedelta(days=16)).isoformat()},
    )
    assert exp.is_stale_listing(
        {"date_posted": (today - timedelta(days=15)).isoformat()},
    )
    assert not exp.is_stale_listing(
        {"date_posted": (today - timedelta(days=14)).isoformat()},
    )


def test_filter_jobs_for_export_staffing_and_c2c_flags():
    exp = _load_export()
    jobs = [
        {
            "id": "agency",
            "company": "Acme Staffing",
            "title": "ML",
            "status": "discovered",
            "staffing_agency": True,
            "apply_url": "https://boards.greenhouse.io/a/j/1",
            "job_description": "Build.",
        },
        {
            "id": "c2c",
            "company": "ContractCo",
            "title": "ML",
            "status": "discovered",
            "c2c": True,
            "apply_url": "https://boards.greenhouse.io/c/j/1",
            "job_description": "Build.",
        },
        {
            "id": "direct",
            "company": "Direct",
            "title": "ML",
            "status": "discovered",
            "apply_url": "https://boards.greenhouse.io/d/j/1",
            "job_description": "Build.",
        },
    ]
    staffing = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "flags": "staffing_agency"},
        is_aggregator=is_aggregator_url,
    )
    c2c = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "flags": "c2c"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in staffing} == {"agency"}
    assert {j["id"] for j in c2c} == {"c2c"}


def test_filter_jobs_for_export_closed_posting_umbrella():
    exp = _load_export()
    jobs = [
        {
            "id": "dead",
            "company": "A",
            "title": "ML",
            "status": "deleted",
            "deleted_reason": "dead/404",
            "apply_url": "https://boards.greenhouse.io/a/j/1",
            "job_description": "Build.",
        },
        {
            "id": "lever",
            "company": "B",
            "title": "ML",
            "status": "deleted",
            "deleted_reason": "closed/lever",
            "apply_url": "https://jobs.lever.co/b/1",
            "job_description": "Build.",
        },
        {
            "id": "stale",
            "company": "C",
            "title": "ML",
            "status": "deleted",
            "deleted_reason": "stale_listing",
            "apply_url": "https://boards.greenhouse.io/c/j/1",
            "job_description": "Build.",
        },
    ]
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "deleted", "deletedReason": "closed_posting"},
        is_aggregator=is_aggregator_url,
    )
    assert {j["id"] for j in matched} == {"dead", "lever"}


def test_filter_jobs_for_export_excludes_deleted_by_default():
    exp = _load_export()
    jobs = _sample_jobs()
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open"},
        is_aggregator=is_aggregator_url,
    )
    assert all(j["status"] != "deleted" for j in matched)


def test_build_jobs_export_pdf_returns_valid_pdf_bytes():
    exp = _load_export()
    jobs = _sample_jobs()[:2]
    pdf_bytes = exp.build_jobs_export_pdf(
        jobs,
        filters={"queue": "open"},
        is_aggregator=is_aggregator_url,
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_pdf_page1_summary_table_no_descriptions():
    exp = _load_export()
    jobs = _sample_jobs()[:2]
    long_jd = "UNIQUE_JD_MARKER_" + ("x" * 800)
    jobs[0] = dict(jobs[0], job_description=long_jd)
    pdf_bytes = exp.build_jobs_export_pdf(
        jobs,
        filters={"queue": "open"},
        is_aggregator=is_aggregator_url,
    )
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 3  # summary + 2 detail pages
    page1 = reader.pages[0].extract_text() or ""
    assert "Company" in page1
    assert "Apply link" in page1
    assert "UNIQUE_JD_MARKER_" not in page1
    page2 = reader.pages[1].extract_text() or ""
    assert "UNIQUE_JD_MARKER_" in page2 or "Description" in page2


def test_api_jobs_export_pdf_route():
    server_path = HERE / "server.py"
    spec = importlib.util.spec_from_file_location("jh_export_srv", server_path)
    assert spec and spec.loader
    srv = importlib.util.module_from_spec(spec)
    sys.modules["jh_export_srv"] = srv
    spec.loader.exec_module(srv)

    handler = srv.Handler.__new__(srv.Handler)
    payload = b'{"queue":"open","yoe":"le5"}'
    handler.path = "/api/jobs/export/pdf"
    handler.headers = {"Content-Length": str(len(payload)), "Origin": "http://127.0.0.1:8787"}
    handler.rfile = io.BytesIO(payload)
    captured: dict = {}

    def _write(body: bytes) -> None:
        captured["body"] = body

    handler.send_response = lambda code: captured.setdefault("status", code)
    handler.send_header = lambda k, v: captured.setdefault("headers", {}).update({k: v})
    handler.end_headers = lambda: None
    handler.wfile = mock.Mock(write=_write)

    sample = _sample_jobs()
    with mock.patch.object(srv.Handler, "_reject_if_not_owner", return_value=False), mock.patch.object(
        srv.Handler, "_reject_if_origin_blocked", return_value=False
    ), mock.patch.object(srv, "read_jobs", return_value={"jobs": sample}), mock.patch.object(
        srv,
        "enabled_discovery_regions",
        return_value=["us"],
    ), mock.patch.object(
        srv,
        "load_raw_job_description",
        side_effect=lambda j: (j.get("job_description") or "", "jobs.json"),
    ), mock.patch.object(
        srv,
        "sanitize_job_description_for_display",
        side_effect=lambda t: t,
    ):
        handler.do_POST()

    assert captured.get("status") == 200
    body = captured.get("body") or b""
    assert body.startswith(b"%PDF")
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert 'attachment; filename="job-hunter-export-' in cd
    assert cd.endswith('.pdf"')


def test_build_jobs_export_xlsx_returns_valid_workbook():
    exp = _load_export()
    jobs = _sample_jobs()[:2]
    xlsx_bytes = exp.build_jobs_export_xlsx(
        jobs,
        filters={"queue": "open"},
        is_aggregator=is_aggregator_url,
    )
    assert xlsx_bytes[:2] == b"PK"
    assert len(xlsx_bytes) > 500

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx_bytes), read_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert any("Job Hunter" in str(cell or "") for row in rows for cell in row)
    header = next(row for row in rows if row and row[0] == "Company")
    assert "Title" in header
    assert "Apply URL" in header
    assert "Description" in header
    data_rows = [row for row in rows if row and row[0] == "Acme Corp"]
    assert len(data_rows) == 1
    assert data_rows[0][1] == "ML Engineer"


def test_api_jobs_export_xlsx_route():
    server_path = HERE / "server.py"
    spec = importlib.util.spec_from_file_location("jh_export_srv_xlsx", server_path)
    assert spec and spec.loader
    srv = importlib.util.module_from_spec(spec)
    sys.modules["jh_export_srv_xlsx"] = srv
    spec.loader.exec_module(srv)

    handler = srv.Handler.__new__(srv.Handler)
    payload = b'{"queue":"open","yoe":"le5"}'
    handler.path = "/api/jobs/export/xlsx"
    handler.headers = {"Content-Length": str(len(payload)), "Origin": "http://127.0.0.1:8787"}
    handler.rfile = io.BytesIO(payload)
    captured: dict = {}

    def _write(body: bytes) -> None:
        captured["body"] = body

    handler.send_response = lambda code: captured.setdefault("status", code)
    handler.send_header = lambda k, v: captured.setdefault("headers", {}).update({k: v})
    handler.end_headers = lambda: None
    handler.wfile = mock.Mock(write=_write)

    sample = _sample_jobs()
    with mock.patch.object(srv.Handler, "_reject_if_not_owner", return_value=False), mock.patch.object(
        srv.Handler, "_reject_if_origin_blocked", return_value=False
    ), mock.patch.object(srv, "read_jobs", return_value={"jobs": sample}), mock.patch.object(
        srv,
        "enabled_discovery_regions",
        return_value=["us"],
    ), mock.patch.object(
        srv,
        "load_raw_job_description",
        side_effect=lambda j: (j.get("job_description") or "", "jobs.json"),
    ), mock.patch.object(
        srv,
        "sanitize_job_description_for_display",
        side_effect=lambda t: t,
    ):
        handler.do_POST()

    assert captured.get("status") == 200
    body = captured.get("body") or b""
    assert body[:2] == b"PK"
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert 'attachment; filename="job-hunter-export-' in cd
    assert cd.endswith('.xlsx"')


def test_filter_jobs_for_export_india_region_matches_ui():
    """India filter must exclude clearly non-US/non-India locs (parity with app.js)."""
    exp = _load_export()
    jobs = [
        {
            "id": "london",
            "company": "UK Co",
            "title": "ML Eng",
            "location": "London, UK",
            "status": "discovered",
            "apply_url": "https://boards.greenhouse.io/uk/jobs/1",
        },
        {
            "id": "blr",
            "company": "IN Co",
            "title": "DS",
            "location": "Bangalore, India",
            "status": "discovered",
            "region": "india",
            "apply_url": "https://boards.greenhouse.io/in/jobs/2",
        },
        {
            "id": "remote",
            "company": "Remote Co",
            "title": "DE",
            "location": "Remote",
            "status": "discovered",
            "apply_url": "https://boards.greenhouse.io/r/jobs/3",
        },
    ]
    matched = exp.filter_jobs_for_export(
        jobs,
        {"queue": "open", "region": "india"},
        enabled_regions=("us", "india"),
        is_aggregator=is_aggregator_url,
    )
    ids = {j["id"] for j in matched}
    assert "blr" in ids
    assert "london" not in ids  # clearly non-US/non-India — must not pass india filter
    assert "remote" in ids  # inclusive unknown (parity with app.js)

if __name__ == "__main__":
    test_filter_jobs_for_export_respects_yoe_and_queue()
    test_filter_jobs_for_export_respects_lt5_yoe()
    test_filter_jobs_for_export_unresolved_apply_filter()
    test_filter_jobs_for_export_posted_accuracy_exact()
    test_filter_jobs_for_export_date_uses_calendar_days()
    test_filter_jobs_for_export_staffing_and_c2c_flags()
    test_filter_jobs_for_export_closed_posting_umbrella()
    test_filter_jobs_for_export_excludes_deleted_by_default()
    test_filter_jobs_for_export_india_region_matches_ui()
    print("ok")
