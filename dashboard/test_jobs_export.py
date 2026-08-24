"""Tests for filtered job PDF export."""

from __future__ import annotations

import importlib.util
import io
import sys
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
            "date_posted": "2026-08-20",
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
            "date_posted_fallback": "2026-08-18",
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
    with mock.patch.object(srv, "read_jobs", return_value={"jobs": sample}), mock.patch.object(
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
