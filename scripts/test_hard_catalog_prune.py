"""Hard catalog prune: age (including ~), missing URL, missing JD. Not personal fit."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from discovery_complete import (  # noqa: E402
    ALWAYS_ON_PRUNE_REASONS,
    AUTO_PRUNE_REASONS,
    PERSONAL_FIT_PRUNE_REASONS,
)
from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    hard_catalog_prune_reason,
    has_plain_job_description,
    is_excluded_title,
    is_stale_listing_dates,
    requires_excessive_experience,
    requires_security_clearance,
    usable_http_url,
)


def _day(delta: int) -> str:
    return (date.today() - timedelta(days=delta)).isoformat()


def test_personal_fit_does_not_auto_delete():
    assert auto_delete_reason(title="Staff Engineer") is None
    assert is_excluded_title("Staff Engineer")
    assert auto_delete_reason(
        title="Engineer",
        description="Active TS/SCI clearance required.",
    ) is None
    assert requires_security_clearance(
        title="Engineer", description="Active TS/SCI clearance required."
    )
    assert auto_delete_reason(
        title="Engineer", description="8+ years of experience required."
    ) is None
    assert requires_excessive_experience(
        title="Engineer", description="8+ years of experience required."
    )
    assert auto_delete_reason(location="London, UK") is None
    assert auto_delete_reason(job_type="intern") is None
    assert auto_delete_reason(
        title="Engineer", description="US citizens only."
    ) is None
    for code in (
        "management_track",
        "non_us_location",
        "clearance_or_intel",
        "excessive_yoe",
        "citizenship_or_greencard",
        "contract",
    ):
        assert code in PERSONAL_FIT_PRUNE_REASONS
        assert code not in ALWAYS_ON_PRUNE_REASONS
        assert code not in AUTO_PRUNE_REASONS


def test_age_includes_fallback_when_exact_missing():
    assert auto_delete_reason(date_posted=_day(15)) == "stale_listing"
    assert auto_delete_reason(date_posted=_day(14)) is None
    assert auto_delete_reason(date_posted_fallback=_day(15)) == "stale_listing"
    assert auto_delete_reason(date_posted_fallback="~" + _day(20)) == "stale_listing"
    assert auto_delete_reason(date_posted=_day(2), date_posted_fallback=_day(40)) is None
    assert is_stale_listing_dates(None, _day(15))


def test_builtin_past_month_is_not_stale_at_21_days():
    """A 21-day Built In repost lands. The same age still prunes other sources."""
    posted = _day(21)
    assert auto_delete_reason(date_posted=posted) == "stale_listing"
    assert auto_delete_reason(
        date_posted=posted,
        site="builtin",
        job_url="https://builtin.com/job/machine-learning-engineer-2/12255076",
    ) is None
    assert hard_catalog_prune_reason(
        date_posted=posted,
        urls=("https://builtin.com/job/machine-learning-engineer-2/12255076",),
    ) is None
    assert hard_catalog_prune_reason(date_posted=_day(31), source="builtin") == "stale_listing"
    from discovery_filters import stale_tombstone_blocks

    assert stale_tombstone_blocks(
        "stale_listing",
        posted,
        None,
        site="builtin",
        job_url="https://builtin.com/job/x/1",
    ) is False
    assert stale_tombstone_blocks("stale_listing", posted, None, site="indeed") is True


def test_live_ats_board_is_not_age_pruned():
    """A board that still lists the role is open even past Built In's 31 days."""
    posted = _day(90)
    assert auto_delete_reason(date_posted=posted, site="indeed") == "stale_listing"
    for site, url in (
        ("rippling", "https://ats.rippling.com/resulting-careers/jobs/1"),
        ("breezy", "https://urrly.breezy.hr/p/abc"),
        ("pinpoint", "https://kharon.pinpointhq.com/postings/1"),
        ("greenhouse", "https://boards.greenhouse.io/acme/jobs/1"),
    ):
        assert auto_delete_reason(date_posted=posted, site=site, url=url) is None
        assert hard_catalog_prune_reason(
            date_posted=posted, source=site, urls=(url,)
        ) is None
    assert hard_catalog_prune_reason(
        date_posted=_day(174),
        source="pinpoint",
        urls=("https://kharon.pinpointhq.com/en/postings/old",),
    ) is None
    assert hard_catalog_prune_reason(
        date_posted=_day(15),
        source="indeed",
        urls=("https://www.indeed.com/viewjob?jk=abc",),
    ) == "stale_listing"
    assert hard_catalog_prune_reason(date_posted=_day(31), source="builtin") == "stale_listing"
    from discovery_filters import stale_max_age_days_for, stale_tombstone_blocks

    assert stale_max_age_days_for(site="rippling") is None
    assert stale_max_age_days_for(site="indeed") == 15
    assert stale_tombstone_blocks(
        "stale_listing", posted, None, site="breezy"
    ) is False
    assert stale_tombstone_blocks(
        "stale_listing", posted, None, site="indeed"
    ) is True


def test_missing_url_and_jd_are_explicit():
    assert usable_http_url("", "https://boards.greenhouse.io/acme/jobs/1")
    assert hard_catalog_prune_reason(urls=("",), check_url=True) == "missing_url"
    assert hard_catalog_prune_reason(
        urls=("https://example.com/jobs/1",), check_url=True
    ) is None
    assert hard_catalog_prune_reason(description="", check_jd=False) is None
    assert hard_catalog_prune_reason(description="  ", check_jd=True) == "missing_jd"
    assert hard_catalog_prune_reason(
        description="Build models.", check_jd=True
    ) is None
    assert has_plain_job_description("[full text in resumes/x/jd_full.txt]")
    assert "missing_url" in ALWAYS_ON_PRUNE_REASONS
    assert "missing_jd" in ALWAYS_ON_PRUNE_REASONS
    assert "stale_listing" in ALWAYS_ON_PRUNE_REASONS
