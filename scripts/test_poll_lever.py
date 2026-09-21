#!/usr/bin/env python3
"""Unit tests for Lever-owned poll knobs + scrape recency/backoff."""
from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest import mock

import poll_lever as pl
import poll_units as pu
import scrape_ats as sa


class TestPollLever(unittest.TestCase):
    def test_active_base_tighter_than_warm(self):
        self.assertEqual(pl.unit_base_s("ACTIVE"), 15 * 60)
        self.assertEqual(pl.unit_base_s("WARM"), 20 * 60)

    def test_unit_backoff_base_uses_lever_helper(self):
        self.assertEqual(pu.unit_backoff_base_s("ACTIVE", "lever"), 15 * 60)
        self.assertEqual(pu.unit_backoff_base_s("WARM", "lever"), 20 * 60)
        # Ashby peer unchanged.
        self.assertEqual(pu.unit_backoff_base_s("ACTIVE", "ashby"), 20 * 60)

    def test_304_stretch_active_stays_tight_warm_stretches(self):
        active: dict = {}
        warm: dict = {}
        self.assertEqual(pl.interval_after_skipped_304(active, "ACTIVE"), 15 * 60)
        self.assertEqual(active["consecutive_304"], 1)
        # First WARM 304 stays at base; second+ stretches.
        self.assertEqual(pl.interval_after_skipped_304(warm, "WARM"), 20 * 60)
        self.assertEqual(pl.interval_after_skipped_304(warm, "WARM"), 30 * 60)
        self.assertLessEqual(
            pl.interval_after_skipped_304(warm, "WARM"),
            pl.warm_304_max_s(),
        )

    def test_update_unit_skipped_304_uses_lever_stretch(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec: dict = {"unit_key": "lever:zoox"}
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="lever",
        )
        self.assertEqual(rec["interval_s"], 20 * 60)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="lever",
        )
        self.assertEqual(rec["interval_s"], 30 * 60)

    def test_http_429_opens_unit_circuit_not_family(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec: dict = {"unit_key": "lever:zoox", "interval_s": 1200}
        pu.update_unit_after_check(
            rec, outcome="http_429", tier="ACTIVE", now=now, platform="lever",
        )
        self.assertTrue(rec.get("circuit_open_until"))
        self.assertEqual(rec.get("circuit_reason"), "http_429")
        self.assertGreaterEqual(int(rec.get("interval_s") or 0), 1200)

    def test_should_defer_warm_304_respects_tmax(self):
        rec = {"consecutive_304": 3, "interval_s": 45 * 60}
        self.assertTrue(
            pl.should_defer_warm_304(rec, "WARM", elapsed_s=20 * 60, tmax_s=2 * 3600)
        )
        self.assertFalse(
            pl.should_defer_warm_304(rec, "WARM", elapsed_s=3 * 3600, tmax_s=2 * 3600)
        )
        self.assertFalse(
            pl.should_defer_warm_304(rec, "ACTIVE", elapsed_s=60, tmax_s=2 * 3600)
        )


class TestLeverBoardOutcomeMergeSignal(unittest.TestCase):
    """Seeded daily listing must not hide scrape hits from continuous_poll merge."""

    def test_got_n_marks_changed_even_when_seen_already_seeded(self):
        # added_ids=0 (already in seeded seen) but scraper still emitted rows.
        self.assertEqual(
            sa.listing_board_outcome(got_n=3, added_ids=0, not_modified=False),
            "changed",
        )
        self.assertEqual(
            sa.listing_board_outcome(got_n=0, added_ids=0, not_modified=False),
            "unchanged",
        )
        self.assertEqual(
            sa.listing_board_outcome(got_n=0, added_ids=0, not_modified=True),
            "skipped_304",
        )


class TestLeverPostingNotBlockedByTitleBaseId(unittest.TestCase):
    def test_distinct_lever_uuid_bypasses_job_id_base_block(self):
        import write_discovered_jobs as wdj

        item = {
            "title": "Applied AI Engineer",
            "company": "jobgether",
            "site": "lever",
            "job_url": "https://jobs.lever.co/jobgether/ed600f5a-f1c9-4279-9454-054beeeef89b",
            "apply_url": "https://jobs.lever.co/jobgether/ed600f5a-f1c9-4279-9454-054beeeef89b/apply",
        }
        base = wdj.job_id_base("jobgether", "Applied AI Engineer")
        self.assertTrue(
            wdj._item_blocked_by_sets(
                {"title": "Applied AI Engineer", "company": "jobgether"},
                blocked_urls=set(),
                blocked_ids={base},
            )
        )
        self.assertFalse(
            wdj._item_blocked_by_sets(
                item,
                blocked_urls=set(),
                blocked_ids={base},
            )
        )

    def test_distinct_jobicy_id_bypasses_job_id_base_block(self):
        import write_discovered_jobs as wdj

        item = {
            "title": "Sr. Data Engineer",
            "company": "Acme",
            "site": "jobicy",
            "job_url": "https://jobicy.com/jobs/123456-sr-data-engineer",
            "apply_url": "https://jobicy.com/jobs/123456-sr-data-engineer",
        }
        base = wdj.job_id_base("Acme", "Sr. Data Engineer")
        self.assertFalse(
            wdj._item_blocked_by_sets(
                item,
                blocked_urls=set(),
                blocked_ids={base},
            )
        )


class TestScrapeLeverRecency(unittest.TestCase):
    def setUp(self) -> None:
        sa.reset_lever_host_pause_for_tests()

    def tearDown(self) -> None:
        sa.reset_lever_host_pause_for_tests()

    def test_scrape_lever_emits_newest_first(self):
        payload = [
            {
                "id": "old",
                "text": "Machine Learning Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/old",
                "applyUrl": "https://jobs.lever.co/acme/old/apply",
                "createdAt": 1_700_000_000_000,
                "categories": {"location": "Remote"},
                "descriptionPlain": "old role",
                "lists": [],
            },
            {
                "id": "new",
                "text": "ML Platform Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/new",
                "applyUrl": "https://jobs.lever.co/acme/new/apply",
                "createdAt": 1_800_000_000_000,
                "categories": {"location": "Remote"},
                "descriptionPlain": "new role",
                "lists": [],
            },
        ]
        with mock.patch.object(sa, "_listing_fetch_json", return_value=payload), \
             mock.patch.object(sa, "_record_board_listing_fingerprint", return_value=("fp", False)), \
             mock.patch.object(sa, "fingerprint_gate_enabled", return_value=False), \
             mock.patch.object(sa, "_skip_if_known", return_value=False):
            jobs = sa.scrape_lever("acme")
        self.assertEqual([j["job_url"] for j in jobs], [
            "https://jobs.lever.co/acme/new",
            "https://jobs.lever.co/acme/old",
        ])

    def test_lever_host_pause_raises_transient(self):
        sa.trip_lever_host_pause(60)
        with self.assertRaises(sa.TransientFetchError):
            sa.scrape_lever("acme")

    def test_lever_worker_class_caps_concurrency(self):
        self.assertEqual(sa.ats_fetch_worker_class("lever"), "lever")
        self.assertEqual(sa.effective_fetch_workers("lever", 16), 4)
        groups = sa._group_fetch_tasks([
            ("greenhouse", "a"),
            ("lever", "b"),
            ("lever", "c"),
        ])
        self.assertEqual(groups["lever"], [("lever", "b"), ("lever", "c")])
        self.assertEqual(groups["json"], [("greenhouse", "a")])


if __name__ == "__main__":
    unittest.main()
