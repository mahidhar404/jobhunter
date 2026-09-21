#!/usr/bin/env python3
"""Tests for shared posted_date extraction + merge rules.

No network, no jobs.json, dummy HTML only.
  python3 scripts/test_posted_date.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from posted_date import apply_posted_dates, extract_date_posted  # noqa: E402


class TestExtractDatePosted(unittest.TestCase):
    def test_ldjson_exact(self):
        html = (
            '<script type="application/ld+json">'
            '{"@type":"JobPosting","datePosted":"2026-08-04T09:00:00Z"}'
            "</script>"
        )
        exact, approx = extract_date_posted(html)
        self.assertEqual(exact, "2026-08-04T09:00:00Z")
        self.assertIsNone(approx)

    def test_relative_approx(self):
        exact, approx = extract_date_posted("<span>Posted 2 Days Ago</span>")
        self.assertIsNone(exact)
        self.assertIsNotNone(approx)
        self.assertRegex(approx or "", r"^\d{4}-\d{2}-\d{2}$")

    def test_reposted_relative(self):
        exact, approx = extract_date_posted("<span>Reposted 5 Days Ago</span>")
        self.assertIsNone(exact)
        self.assertIsNotNone(approx)

    def test_exact_preferred_when_both(self):
        html = '{"datePosted":"2026-08-04"}<span>Posted 2 Days Ago</span>'
        exact, approx = extract_date_posted(html)
        self.assertEqual(exact, "2026-08-04")
        # approx still computed by extractor; callers drop it when exact present
        self.assertIsNotNone(approx)


    def test_relative_hours_utc_iso(self):
        from datetime import datetime, timezone
        from posted_date import relative_posted_approx

        now = datetime(2026, 9, 17, 15, 30, 0, tzinfo=timezone.utc)
        approx = relative_posted_approx("Posted 2 hours ago", now=now)
        self.assertEqual(approx, "2026-09-17T13:30:00Z")

    def test_relative_compact_h(self):
        from datetime import datetime, timezone
        from posted_date import relative_posted_approx

        now = datetime(2026, 9, 17, 15, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(
            relative_posted_approx("<span>Posted 5h ago</span>", now=now),
            "2026-09-17T10:00:00Z",
        )

    def test_relative_an_hour_ago(self):
        """Built In chrome uses 'Posted An Hour Ago' (word form, not digit)."""
        from datetime import datetime, timezone
        from posted_date import relative_posted_approx

        now = datetime(2026, 9, 17, 15, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(
            relative_posted_approx("<span>Posted An Hour Ago</span>", now=now),
            "2026-09-17T14:00:00Z",
        )
        self.assertEqual(
            relative_posted_approx("Posted a minute ago", now=now),
            "2026-09-17T14:59:00Z",
        )

    def test_date_only_exact_keeps_subday_fallback(self):
        job = {}
        self.assertTrue(
            apply_posted_dates(
                job, "2026-09-17", "2026-09-17T14:00:00Z", source="builtin_page"
            )
        )
        self.assertEqual(job["date_posted"], "2026-09-17")
        self.assertEqual(job["date_posted_fallback"], "2026-09-17T14:00:00Z")
        self.assertEqual(job["date_posted_source"], "builtin_page")

    def test_relative_days_still_date_only(self):
        from datetime import datetime, timezone, timedelta
        from posted_date import extract_date_posted

        now = datetime(2026, 9, 17, 15, 0, 0, tzinfo=timezone.utc)
        exact, approx = extract_date_posted("<span>Posted 2 Days Ago</span>", now=now)
        self.assertIsNone(exact)
        self.assertEqual(approx, (now.date() - timedelta(days=2)).isoformat())

    def test_empty(self):
        self.assertEqual(extract_date_posted("<html>nothing</html>"), (None, None))


class TestApplyPostedDates(unittest.TestCase):
    def test_exact_fills_and_clears_fallback(self):
        job = {"date_posted_fallback": "2026-08-01"}
        self.assertTrue(apply_posted_dates(job, "2026-08-10", None, source="t"))
        self.assertEqual(job["date_posted"], "2026-08-10")
        self.assertIsNone(job["date_posted_fallback"])
        self.assertEqual(job["date_posted_source"], "t")

    def test_exact_does_not_overwrite_existing_exact(self):
        job = {"date_posted": "2026-08-01"}
        self.assertFalse(apply_posted_dates(job, "2026-08-10", None))
        self.assertEqual(job["date_posted"], "2026-08-01")

    def test_approx_never_overwrites_exact(self):
        job = {"date_posted": "2026-08-01"}
        self.assertFalse(apply_posted_dates(job, None, "2026-08-10"))
        self.assertEqual(job["date_posted"], "2026-08-01")
        self.assertNotIn("date_posted_fallback", job)

    def test_approx_fills_when_undated(self):
        job: dict = {}
        self.assertTrue(apply_posted_dates(job, None, "2026-08-10", source="li"))
        self.assertEqual(job["date_posted_fallback"], "2026-08-10")
        self.assertEqual(job["date_posted_source"], "li")

    def test_approx_does_not_overwrite_fallback(self):
        job = {"date_posted_fallback": "2026-08-01"}
        self.assertFalse(apply_posted_dates(job, None, "2026-08-10"))
        self.assertEqual(job["date_posted_fallback"], "2026-08-01")

    def test_approx_upgrades_discovered_fallback(self):
        job = {
            "date_posted_fallback": "2026-08-01",
            "date_posted_source": "discovered_at",
        }
        self.assertTrue(apply_posted_dates(job, None, "2026-08-10", source="builtin_page"))
        self.assertEqual(job["date_posted_fallback"], "2026-08-10")
        self.assertEqual(job["date_posted_source"], "builtin_page")

    def test_approx_same_day_upgrades_discovered_source(self):
        job = {
            "date_posted_fallback": "2026-08-10",
            "date_posted_source": "discovered_at",
        }
        self.assertTrue(apply_posted_dates(job, None, "2026-08-10", source="builtin_page"))
        self.assertEqual(job["date_posted_fallback"], "2026-08-10")
        self.assertEqual(job["date_posted_source"], "builtin_page")


class TestDiscoveredFallback(unittest.TestCase):
    def test_fills_from_created_at(self):
        from posted_date import apply_discovered_posted_fallback

        job = {"created_at": "2026-08-17T09:10:50.444968+00:00"}
        self.assertTrue(apply_discovered_posted_fallback(job))
        self.assertEqual(job["date_posted_fallback"], "2026-08-17")
        self.assertEqual(job["date_posted_source"], "discovered_at")
        self.assertIsNone(job.get("date_posted"))

    def test_prefers_discovered_at(self):
        from posted_date import apply_discovered_posted_fallback

        job = {
            "discovered_at": "2026-08-10T00:00:00+00:00",
            "created_at": "2026-08-17T00:00:00+00:00",
        }
        self.assertTrue(apply_discovered_posted_fallback(job))
        self.assertEqual(job["date_posted_fallback"], "2026-08-10")

    def test_skips_when_exact_present(self):
        from posted_date import apply_discovered_posted_fallback

        job = {
            "date_posted": "2026-08-01",
            "created_at": "2026-08-17T00:00:00+00:00",
        }
        self.assertFalse(apply_discovered_posted_fallback(job))
        self.assertNotIn("date_posted_fallback", job)

    def test_exact_can_upgrade_discovered_fallback(self):
        from posted_date import apply_discovered_posted_fallback, apply_posted_dates

        job = {"created_at": "2026-08-17T00:00:00+00:00"}
        apply_discovered_posted_fallback(job)
        self.assertTrue(apply_posted_dates(job, "2026-08-19", None, source="builtin"))
        self.assertEqual(job["date_posted"], "2026-08-19")
        self.assertIsNone(job["date_posted_fallback"])


if __name__ == "__main__":
    unittest.main()
