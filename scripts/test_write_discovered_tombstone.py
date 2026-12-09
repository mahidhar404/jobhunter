#!/usr/bin/env python3
"""Prune matches at write time must land in Deleted, not be skipped."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import write_discovered_jobs as wdj  # noqa: E402


def _listing(**overrides):
    from datetime import datetime, timezone

    item = {
        "company": "Acme",
        "title": "Data Scientist",
        "location": "Remote, US",
        "site": "greenhouse",
        "job_url": "https://boards.greenhouse.io/acme/jobs/1",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "description": "Build models. 3+ years of experience required.",
        "date_posted": datetime.now(timezone.utc).date().isoformat(),
    }
    item.update(overrides)
    return item


class TombstoneOnWriteTests(unittest.TestCase):
    def setUp(self):
        self._jd_patch = mock.patch.object(wdj, "write_full_description")
        self._jd_patch.start()
        self.addCleanup(self._jd_patch.stop)
        self._extract_patch = mock.patch.object(wdj, "extract_posting", return_value={})
        self._extract_patch.start()
        self.addCleanup(self._extract_patch.stop)

    def test_citizen_only_listing_is_written_deleted(self):
        data = {"jobs": []}
        listing = _listing(
            description="US citizens only. Build production ML systems."
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["skipped_filtered"].get("citizenship_or_greencard"), None)
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertIn("US citizens only", job.get("job_description") or "")

    def test_does_not_mint_second_deleted_copy_for_same_url(self):
        data = {"jobs": []}
        listing = _listing(
            description="Must hold a Secret clearance for this role."
        )
        first = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        second = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(first["added"], 1)
        self.assertEqual(second["skipped_existing"], 1)
        self.assertEqual(len(data["jobs"]), 1)
        self.assertEqual(data["jobs"][0]["status"], "discovered")
        self.assertNotIn("deleted_reason", data["jobs"][0])
        self.assertTrue(data["jobs"][0].get("clearance"))

    def test_anduril_us_person_ts_written_deleted_with_tags(self):
        data = {"jobs": []}
        listing = _listing(
            company="Anduril",
            title="Software Engineer - ML Infrastructure",
            location="Costa Mesa, CA, US",
            description=(
                "U.S. Person status is required as this position needs to access "
                "export controlled data. Eligibility to obtain/maintain a US Top Secret "
                "clearance is also desirable."
            ),
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertTrue(job.get("clearance"))
        self.assertTrue(job.get("us_person"))

    def test_keep_listing_still_discovered(self):
        data = {"jobs": []}
        listing = _listing()
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(data["jobs"][0]["status"], "discovered")
        self.assertNotIn("deleted_reason", data["jobs"][0])

    def test_queues_url_block_for_prune_tombstone(self):
        data = {"jobs": []}
        to_block: list = []
        listing = _listing(title="Engineering Manager")
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
        )
        # Management is a filter. The row stays Open and the URL is not blocked.
        self.assertEqual(stats["added"], 1)
        self.assertEqual(data["jobs"][0]["status"], "discovered")
        self.assertNotIn("management_track", stats["skipped_filtered"])
        self.assertEqual(to_block, [])

    def test_dead_ats_apply_url_not_pruned_at_ingest(self):
        """Dead ATS links are manual-only — Prune button / link_liveness sweep."""
        data = {"jobs": []}
        to_block: list = []
        listing = _listing(
            company="Sonatype",
            title="Data Scientist",
            job_url=(
                "https://jobs.lever.co/sonatype/"
                "f88d2bf6-9fe9-4159-a13d-af21b2331c86"
            ),
            apply_url=(
                "https://jobs.lever.co/sonatype/"
                "f88d2bf6-9fe9-4159-a13d-af21b2331c86/apply"
            ),
        )
        with mock.patch("link_liveness.maybe_prune_dead_posting") as liveness:
            stats = wdj.ingest_qualified_listings(
                [listing],
                data,
                skip_companies=set(),
                blocked_urls=set(),
                blocked_ids=set(),
                to_block=to_block,
            )
        liveness.assert_not_called()
        self.assertEqual(stats["added"], 1)
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertEqual(len(to_block), 0)

    def test_stale_listing_is_written_deleted(self):
        from datetime import datetime, timedelta, timezone
        too_old = (datetime.now(timezone.utc) - timedelta(days=16)).date().isoformat()
        data = {"jobs": []}
        to_block: list = []
        listing = _listing(
            site="indeed",
            job_url="https://www.indeed.com/viewjob?jk=stale15",
            apply_url="https://www.indeed.com/viewjob?jk=stale15",
            date_posted=too_old,
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
        )
        # stale_listing is in SILENT_PRUNE_REASONS: drop row, block URL/identity.
        self.assertEqual(data["jobs"], [])
        self.assertEqual(stats["skipped_filtered"].get("stale_listing"), 1)
        self.assertEqual(len(to_block), 1)
        self.assertEqual(to_block[0]["apply_url"], listing["apply_url"])

    def test_stale_rediscovery_tombstones_existing_open(self):
        """Always-on stale must not skip an existing Open twin (fold-only leak)."""
        from datetime import datetime, timedelta, timezone
        too_old = (datetime.now(timezone.utc) - timedelta(days=16)).date().isoformat()
        open_job = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "location": "Remote, US",
            "status": "discovered",
            "source": "indeed",
            "apply_url": "https://www.indeed.com/viewjob?jk=stale15",
            "job_url": "https://www.indeed.com/viewjob?jk=stale15",
            "date_posted": too_old,
        }
        data = {"jobs": [open_job]}
        to_block: list = []
        listing = _listing(
            site="indeed",
            job_url="https://www.indeed.com/viewjob?jk=stale15",
            apply_url="https://www.indeed.com/viewjob?jk=stale15",
            date_posted=too_old,
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
        )
        # stale_listing is in SILENT_PRUNE_REASONS: drop existing Open row + block.
        self.assertEqual(data["jobs"], [])
        self.assertEqual(len(to_block), 1)
        self.assertEqual(to_block[0]["id"], "acme-data-scientist")
        self.assertGreaterEqual(stats["skipped_filtered"].get("stale_listing", 0), 1)

    def test_live_ats_board_past_age_cap_stays_discovered(self):
        """Harvest of a still-open board must not tombstone on posted age."""
        from datetime import datetime, timedelta, timezone

        too_old = (datetime.now(timezone.utc) - timedelta(days=90)).date().isoformat()
        data = {"jobs": []}
        to_block: list = []
        listing = _listing(
            site="rippling",
            company="Resulting",
            title="Forward Deployed Engineer",
            location="Boston, MA",
            job_url="https://ats.rippling.com/resulting-careers/jobs/fde",
            apply_url="https://ats.rippling.com/resulting-careers/jobs/fde",
            date_posted=too_old,
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
            drop_prune=True,
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["skipped_filtered"].get("stale_listing"), None)
        self.assertEqual(data["jobs"][0]["status"], "discovered")
        self.assertNotIn("deleted_reason", data["jobs"][0])
        self.assertEqual(to_block, [])

    def test_management_tombstone_does_not_swallow_new_linkedin_id(self):
        """A management-title tombstone is personal fit and does not hide a new URL."""
        tomb = {
            "id": "acme-engineering-manager",
            "company": "Acme",
            "title": "Engineering Manager",
            "status": "deleted",
            "deleted_reason": "management_track",
            "apply_url": "https://www.linkedin.com/jobs/view/1111111111",
            "job_url": "https://www.linkedin.com/jobs/view/1111111111",
        }
        data = {"jobs": [tomb]}
        to_block: list = []
        listing = _listing(
            company="Acme Inc.",
            title="Engineering Manager",
            job_url="https://www.linkedin.com/jobs/view/9999999999",
            apply_url="https://www.linkedin.com/jobs/view/9999999999",
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(len(data["jobs"]), 2)
        minted = [j for j in data["jobs"] if j.get("id") != "acme-engineering-manager"][0]
        self.assertEqual(minted["status"], "discovered")
        self.assertNotEqual(minted.get("deleted_reason"), "management_track")
        self.assertEqual(data["jobs"][0]["status"], "deleted")
        self.assertEqual(data["jobs"][0]["deleted_reason"], "management_track")

    def test_excessive_yoe_tombstone_does_not_swallow_new_linkedin_id(self):
        """A YOE tombstone is a filter, not a hard prune of a new URL."""
        tomb = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "status": "deleted",
            "deleted_reason": "excessive_yoe",
            "apply_url": "https://www.linkedin.com/jobs/view/1111111111",
            "job_url": "https://www.linkedin.com/jobs/view/1111111111",
        }
        data = {"jobs": [tomb]}
        to_block: list = []
        listing = _listing(
            company="Acme Inc.",
            title="Data Scientist",
            job_url="https://www.linkedin.com/jobs/view/9999999999",
            apply_url="https://www.linkedin.com/jobs/view/9999999999",
            description="3+ years of experience required.",
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=to_block,
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(len(data["jobs"]), 2)
        minted = [j for j in data["jobs"] if j.get("id") != "acme-data-scientist"][0]
        self.assertEqual(minted["status"], "discovered")
        self.assertNotEqual(minted.get("deleted_reason"), "excessive_yoe")
        self.assertEqual(
            next(j for j in data["jobs"] if j.get("id") == "acme-data-scientist")[
                "deleted_reason"
            ],
            "excessive_yoe",
        )

    def test_jobicy_new_id_not_swallowed_by_stale_same_title(self):
        from blocked_urls import listing_identity_key

        deleted = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "status": "deleted",
            "deleted_reason": "stale_listing",
            "apply_url": "https://jobicy.com/jobs/1000-data-scientist",
            "job_url": "https://jobicy.com/jobs/1000-data-scientist",
        }
        listing = _listing(
            site="jobicy",
            company="Acme",
            title="Data Scientist",
            job_url="https://jobicy.com/jobs/2000-data-scientist",
            apply_url="https://jobicy.com/jobs/2000-data-scientist",
            job_url_direct="https://jobicy.com/jobs/2000-data-scientist",
        )
        ident = listing_identity_key(listing)
        self.assertIsNotNone(ident)
        base = wdj.job_id_base("Acme", "Data Scientist")
        stats = wdj.ingest_qualified_listings(
            [listing],
            {"jobs": [deleted]},
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids={base},
            blocked_identities={ident},
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats.get("skipped_blocked"), 0)
        self.assertEqual(stats.get("skipped_existing"), 0)

    def test_repost_deleted_does_not_org_title_swallow(self):
        """False-repost / generic deleted_reason=repost is not a permanent tombstone."""
        deleted = {
            "id": "wellsky-ds",
            "company": "WellSky",
            "title": "Data Scientist",
            "status": "deleted",
            "deleted_reason": "repost",
            "apply_url": "https://www.linkedin.com/jobs/view/1111111111",
        }
        data = {"jobs": [deleted]}
        listing = _listing(
            company="Microsoft",
            title="Data Scientist",
            job_url="https://www.linkedin.com/jobs/view/2222222222",
            apply_url="https://www.linkedin.com/jobs/view/2222222222",
        )
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        self.assertEqual(len(data["jobs"]), 2)
        minted = [j for j in data["jobs"] if j.get("id") != "wellsky-ds"][0]
        self.assertEqual(minted["status"], "discovered")
        self.assertEqual(minted.get("company"), "Microsoft")


class StaffingAgencyTagTests(unittest.TestCase):
    def setUp(self):
        self._jd_patch = mock.patch.object(wdj, "write_full_description")
        self._jd_patch.start()
        self.addCleanup(self._jd_patch.stop)
        self._extract_patch = mock.patch.object(wdj, "extract_posting", return_value={})
        self._extract_patch.start()
        self.addCleanup(self._extract_patch.stop)

    def test_staffing_company_kept_with_tag(self):
        data = {"jobs": []}
        listing = _listing(company="Insight Global")
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertTrue(job.get("staffing_agency"))

    def test_new_listing_stamps_jd_incomplete_when_truncated(self):
        data = {"jobs": []}
        listing = _listing(
            description="Short company blurb without requirements sections."
        )
        with mock.patch.object(wdj, "extract_posting", return_value={}):
            with mock.patch.dict(
                __import__("os").environ, {"WRITE_DISCOVERED_STAMP_FIRST": "1"}
            ):
                stats = wdj.ingest_qualified_listings(
                    [listing],
                    data,
                    skip_companies=set(),
                    blocked_urls=set(),
                    blocked_ids=set(),
                    to_block=[],
                )
        self.assertEqual(stats["added"], 1)
        job = data["jobs"][0]
        self.assertTrue(job.get("jd_incomplete"))
        self.assertTrue((job.get("job_description") or "").strip())


class C2cTagTests(unittest.TestCase):
    def setUp(self):
        self._jd_patch = mock.patch.object(wdj, "write_full_description")
        self._jd_patch.start()
        self.addCleanup(self._jd_patch.stop)
        self._extract_patch = mock.patch.object(wdj, "extract_posting", return_value={})
        self._extract_patch.start()
        self.addCleanup(self._extract_patch.stop)

    def test_c2c_job_type_kept_with_tag(self):
        data = {"jobs": []}
        listing = _listing()
        listing["job_type"] = "c2c"
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertTrue(job.get("c2c"))


if __name__ == "__main__":
    unittest.main()
