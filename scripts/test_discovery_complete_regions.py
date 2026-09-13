#!/usr/bin/env python3
"""Unit tests: scout region-gap helpers for Discover resume."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import discovery_complete as dc  # noqa: E402


def test_parse_scout_regions_log_text() -> None:
    assert dc.parse_scout_regions_log_text(
        "[05:06:49] regions: india; hours_old=48\n"
    ) == ("india",)
    assert dc.parse_scout_regions_log_text(
        "regions: us, india; hours_old=168\n"
    ) == ("us", "india")
    assert dc.parse_scout_regions_log_text("regions: us\n") == ("us",)
    assert dc.parse_scout_regions_log_text("no regions here\n") is None


def test_scout_missing_regions_india_only_vs_us() -> None:
    missing = dc.scout_missing_regions(
        "indeed",
        {"regions_scraped": ["india"], "status": "merged"},
        ["us"],
    )
    assert missing == ["us"]
    assert dc.scout_missing_regions(
        "indeed",
        {"regions_scraped": ["us", "india"]},
        ["us"],
    ) == []
    assert dc.scout_missing_regions(
        "greenhouse",
        {"regions_scraped": ["india"]},
        ["us"],
    ) == []
    # Non-region JobSpy ids must not trigger US/India resume gaps.
    assert dc.scout_missing_regions(
        "glassdoor",
        {"regions_scraped": ["india"]},
        ["us"],
    ) == []
    assert "glassdoor" in dc.SCOUT_SOURCE_IDS
    assert "glassdoor" not in dc.REGION_SCOUT_SOURCE_IDS


def test_scrape_work_remaining_region_gap() -> None:
    ck = {
        "status": "incomplete",
        "sources": {
            "indeed": {
                "status": "merged",
                "regions_scraped": ["india"],
            },
        },
    }
    assert dc.scrape_work_remaining(
        ck, {"indeed"}, enabled_regions=["us"],
    ) is True
    assert dc.scrape_work_remaining(
        ck, {"indeed"}, enabled_regions=["india"],
    ) is False


def test_load_scout_regions_from_log_file() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "scout_indeed.log"
        p.write_text("[05:06:49] regions: india; hours_old=48\n")
        assert dc.load_scout_regions_from_log(p) == ("india",)
        assert dc.regions_scraped_for_scout_source({}, log_path=p) == frozenset({"india"})


def test_merged_without_annotation_ignores_stale_scout_log() -> None:
    """DONE rows without regions_scraped must not inherit a prior India-only log."""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "scout_indeed.log"
        p.write_text("[05:06:49] regions: india; hours_old=48\n")
        info = {"status": "merged", "count": 456}
        assert dc.regions_scraped_for_scout_source(info, log_path=p) is None
        assert dc.scout_missing_regions("indeed", info, ["us"], log_path=p) == []
        ck = {
            "status": "incomplete",
            "sources": {"indeed": dict(info)},
        }
        assert (
            dc.scrape_work_remaining(
                ck, {"indeed"}, enabled_regions=["us"], logs_dir=Path(td),
            )
            is False
        )


def test_scrape_work_remaining_skips_stopped_merged_listing() -> None:
    """After write interrupt, merged partial listings should not force re-scrape."""
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td) / "listings"
        listings.mkdir()
        day = "2026-08-26"
        linkedin = listings / f"{day}-linkedin.json"
        linkedin.write_text('[{"url":"https://example.com/j/1"}]')
        ck = {
            "status": "incomplete",
            "sources": {
                "linkedin": {
                    "status": "stopped",
                    "merged": True,
                    "listing_path": str(linkedin),
                },
                "builtin": {
                    "status": "collecting",
                    "merged": False,
                },
            },
        }
        assert dc.scrape_work_remaining(ck, {"linkedin", "builtin"}) is True
        ck["sources"]["builtin"]["merged"] = True
        builtin = listings / f"{day}-builtin.json"
        builtin.write_text('[{"url":"https://example.com/j/2"}]')
        ck["sources"]["builtin"]["listing_path"] = str(builtin)
        ck["sources"]["builtin"]["status"] = "stopped"
        assert dc.scrape_work_remaining(ck, {"linkedin", "builtin"}) is False


def test_scan_orphan_listings_respects_enabled_ids() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td)
        day = "2026-08-26"
        (listings / f"{day}-linkedin.json").write_text('[{"url":"x"}]')
        (listings / f"{day}-adzuna-us.json").write_text('[{"url":"y"}]')
        orphans = dc.scan_orphan_listings(
            listings, date=day, merged_paths=(), enabled_ids={"linkedin"},
        )
        assert [sid for sid, _ in orphans] == ["linkedin"]


def test_scan_orphan_listings_skips_poll_dir_and_qualified() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td)
        day = "2026-09-01"
        (listings / f"{day}-builtin.json").write_text('[{"job_url":"https://builtin.com/job/x/1"}]')
        (listings / f"{day}-qualified-builtin.json").write_text('[{"job_url":"https://x"}]')
        poll = listings / "poll"
        poll.mkdir()
        (poll / f"{day}-greenhouse.json").write_text('[{"job_url":"https://boards.greenhouse.io/x/jobs/1"}]')
        orphans = dc.scan_orphan_listings(listings, date=day, merged_paths=())
        assert [sid for sid, _ in orphans] == ["builtin"]
        assert dc._infer_source_id_from_listing(f"{day}-qualified-ats.json", day) is None
        assert dc._infer_source_id_from_listing(f"{day}-qualified-builtin.json", day) is None


def test_scan_orphan_listings_matches_resolved_merged_path() -> None:
    """Absolute vs relative listing paths must not look like unmerged orphans."""
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td)
        day = "2026-08-31"
        listing = listings / f"{day}-ats-recruitee.json"
        listing.write_text('[{"job_url":"https://example.com/r1"}]\n')
        orphans = dc.scan_orphan_listings(
            listings,
            date=day,
            merged_paths=[str(listing.resolve())],
            enabled_ids={"recruitee"},
        )
        assert orphans == []


if __name__ == "__main__":
    test_parse_scout_regions_log_text()
    test_scout_missing_regions_india_only_vs_us()
    test_scrape_work_remaining_region_gap()
    test_load_scout_regions_from_log_file()
    test_merged_without_annotation_ignores_stale_scout_log()
    test_scrape_work_remaining_skips_stopped_merged_listing()
    test_scan_orphan_listings_respects_enabled_ids()
    test_scan_orphan_listings_skips_poll_dir_and_qualified()
    test_scan_orphan_listings_matches_resolved_merged_path()
    print("ok: discovery_complete region helpers")
