"""Same company + title + specific apply URL collapses. Generic links do not."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dedup_jobs import apply_dup_key, apply_dup_winner, specific_posting_url


def test_equest_response_id_is_one_posting():
    url = "https://ars2.equest.com/?response_id=3641b245f681ee3bde10e7ef6f18a51f"
    assert specific_posting_url(url) is True


def test_smartrecruiters_posting_is_specific():
    url = (
        "https://jobs.smartrecruiters.com/SAPITBusinessSysteme/"
        "744000162716119-expert-data-scientist-agentic-ai"
    )
    assert specific_posting_url(url) is True


def test_generic_forms_and_recruitics_are_not_specific():
    assert specific_posting_url("https://forms.gle/qd9vhvdkvht17lah9") is False
    assert specific_posting_url("https://jsv3.recruitics.com/redirect?rx_cid=3239") is False
    assert specific_posting_url("https://jobgether.com/how-jobgether-works") is False


def test_greenhouse_gh_jid_and_lever_apply_are_specific():
    assert specific_posting_url(
        "https://careers.withwaymo.com/jobs?gh_jid=8407414"
    ) is True
    assert specific_posting_url(
        "https://www.coupang.jobs/en/jobs/?gh_jid=8416347"
    ) is True
    assert specific_posting_url(
        "https://jobs.lever.co/15five/efe2feb2-4d8d-4ad5-bc01-5a0c3ab526be/apply"
    ) is True
    assert specific_posting_url("https://talent.fonzi.ai") is False


def test_apply_dup_key_requires_same_specific_url():
    job = {
        "status": "discovered",
        "company": "Deloitte",
        "title": "Customer Agentic AI Engineer",
        "apply_url": "https://ars2.equest.com/?response_id=3641b245f681ee3bde10e7ef6f18a51f",
    }
    assert apply_dup_key(job) is not None
    other = dict(job)
    other["apply_url"] = (
        "https://jobs.smartrecruiters.com/SAPITBusinessSysteme/"
        "744000163692188-solution-sales-senior-expert-ai-expertise"
    )
    assert apply_dup_key(job) != apply_dup_key(other)


def test_winner_prefers_applied_over_longer_jd():
    applied = {
        "id": "kept",
        "status": "applied",
        "created_at": "2026-12-01T00:00:00",
        "_jd_len": 10,
    }
    longer = {
        "id": "copy",
        "status": "discovered",
        "created_at": "2026-11-01T00:00:00",
        "_jd_len": 5000,
    }
    assert apply_dup_winner([longer, applied])["id"] == "kept"


def test_winner_prefers_longer_jd_then_earlier_create():
    short = {
        "id": "short",
        "status": "discovered",
        "created_at": "2026-11-01T00:00:00",
        "_jd_len": 20,
    }
    long = {
        "id": "long",
        "status": "discovered",
        "created_at": "2026-12-01T00:00:00",
        "_jd_len": 400,
    }
    assert apply_dup_winner([short, long])["id"] == "long"
