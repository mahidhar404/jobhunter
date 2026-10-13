#!/usr/bin/env python3
"""Tests for the incremental, Pass-3-only repost merge API."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dedup_jobs import merge_reposts_for_ids  # noqa: E402


def _job(job_id: str, posting_id: str, date_posted=None) -> dict:
    job = {
        "id": job_id,
        "company": "Acme",
        "title": "Data Scientist",
        "status": "discovered",
        "apply_url": f"https://jobs.ashbyhq.com/acme/{posting_id}",
    }
    if date_posted is not None:
        job["date_posted"] = date_posted
    return job


class TestIncrementalReposts(unittest.TestCase):
    def test_fresher_repost_merges_and_keeps_newer_apply_url(self):
        old = _job(
            "old",
            "11111111-1111-1111-1111-111111111111",
            "2026-07-01",
        )
        new = _job(
            "new",
            "22222222-2222-2222-2222-222222222222",
            "2026-08-01",
        )
        newer_url = new["apply_url"]
        jobs = [old, new]

        stats = merge_reposts_for_ids(["new"], jobs=jobs)

        self.assertEqual(stats["merged"], 1)
        self.assertEqual(stats["groups"], 1)
        self.assertEqual(stats["seed_ids"], 1)
        self.assertEqual(new["apply_url"], newer_url)
        self.assertEqual(old["status"], "deleted")
        self.assertEqual(old["deleted_reason"], "repost")
        self.assertNotIn("blocked_urls", new)
        self.assertNotIn("blocked_urls", old)

    def test_equal_dates_stay_unmerged(self):
        a = _job("a", "11111111-1111-1111-1111-111111111111", "2026-08-01")
        b = _job("b", "22222222-2222-2222-2222-222222222222", "2026-08-01")
        jobs = [a, b]

        stats = merge_reposts_for_ids(["a"], jobs=jobs)

        self.assertEqual(stats["merged"], 0)
        self.assertNotEqual(a.get("status"), "deleted")
        self.assertNotEqual(b.get("status"), "deleted")

    def test_missing_date_stays_unmerged(self):
        dated = _job(
            "dated",
            "11111111-1111-1111-1111-111111111111",
            "2026-08-01",
        )
        undated = _job("undated", "22222222-2222-2222-2222-222222222222")
        jobs = [dated, undated]

        stats = merge_reposts_for_ids(["dated"], jobs=jobs)

        self.assertEqual(stats["merged"], 0)
        self.assertNotEqual(dated.get("status"), "deleted")
        self.assertNotEqual(undated.get("status"), "deleted")

    def test_newer_survivor_url_is_not_blocked(self):
        old = _job(
            "old-url",
            "11111111-1111-1111-1111-111111111111",
            "2026-07-01",
        )
        new = _job(
            "new-url",
            "22222222-2222-2222-2222-222222222222",
            "2026-08-01",
        )
        expected_url = new["apply_url"]
        jobs = [old, new]

        merge_reposts_for_ids(["old-url"], jobs=jobs)

        self.assertEqual(new["apply_url"], expected_url)
        self.assertEqual(old["status"], "deleted")
        self.assertNotIn("blocked_urls", new)


if __name__ == "__main__":
    unittest.main(verbosity=2)
