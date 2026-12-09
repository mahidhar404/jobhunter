"""Unresolved URL badge follows a direct ATS/company URL already on the job."""
from __future__ import annotations

import sys
from pathlib import Path

_DASH = Path(__file__).resolve().parent
_ROOT = _DASH.parent
for _p in (_DASH, _ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from jobs_list import slim_job_for_list  # noqa: E402
from portal_catalog import project_public_job  # noqa: E402


def test_portal_projection_clears_grnh_stamp():
    projected = project_public_job({
        "id": "talkdesk-applied-ai",
        "company": "Talkdesk",
        "title": "Applied AI Engineer",
        "status": "discovered",
        "apply_url": "https://grnh.se/abc123",
        "job_url": "https://builtin.com/job/1",
        "unresolved_apply_url": True,
        "easy_apply": False,
    })
    assert projected["unresolved_apply_url"] is False
    assert projected["apply_resolved"] is True
    assert projected["apply_url"] == "https://grnh.se/abc123"


def test_portal_projection_keeps_linkedin_stamp():
    projected = project_public_job({
        "id": "li-only",
        "company": "Example",
        "title": "ML Engineer",
        "apply_url": "https://www.linkedin.com/jobs/view/1",
        "job_url": "https://www.linkedin.com/jobs/view/1",
        "unresolved_apply_url": True,
    })
    assert projected["unresolved_apply_url"] is True
    assert projected["apply_resolved"] is False


def test_portal_projection_source_url_ats_clears_stamp():
    projected = project_public_job({
        "id": "src-ats",
        "company": "Example",
        "title": "ML Engineer",
        "apply_url": "https://www.indeed.com/viewjob?jk=1",
        "source_url": "https://jobs.ashbyhq.com/acme/role",
        "unresolved_apply_url": True,
    })
    assert projected["unresolved_apply_url"] is False
    assert "source_url" not in projected


def test_omnidex_list_payload_clears_stamp():
    slim = slim_job_for_list({
        "id": "photon-fde",
        "status": "discovered",
        "company": "Photon",
        "title": "Forward Deployed Engineer",
        "apply_url": "https://fa-ertb.fa.ocs.oraclecloud.com/hcmUI/job/1",
        "job_url": "https://www.builtin.com/job/photon",
        "unresolved_apply_url": True,
    })
    assert slim.get("unresolved_apply_url") is not True


def test_omnidex_list_payload_keeps_aggregator_stamp():
    slim = slim_job_for_list({
        "id": "li-only",
        "status": "discovered",
        "company": "Example",
        "title": "ML Engineer",
        "apply_url": "https://www.linkedin.com/jobs/view/9",
        "unresolved_apply_url": True,
    })
    assert slim["unresolved_apply_url"] is True
