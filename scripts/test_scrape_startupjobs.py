#!/usr/bin/env python3
"""Fixture tests for scrape_startupjobs (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_startupjobs as sj  # noqa: E402


def _row(**overrides):
    base = {
        "title": "Data Scientist at Acme",
        "link": "https://startup.jobs/data-scientist-acme-1?utm_source=rss&utm_medium=feed",
        "pubDate": "Tue, 08 Dec 2026 00:00:00 +0000",
        "description": "Build models.\n\nBoston, MA",
        "categories": ["Data Scientist"],
    }
    base.update(overrides)
    return base


class StartupJobsTests(unittest.TestCase):
    def test_normalize_keeps_us_role_and_strips_utm(self):
        jobs = sj.normalize_jobs([
            _row(),
            _row(
                title="Data Scientist at PayPal",
                link="https://startup.jobs/paypal-india",
                description="Models.\n\nBengaluru, India",
            ),
            _row(
                title="Office Manager at Acme",
                link="https://startup.jobs/office",
                description="Front desk.\n\nBoston, MA",
            ),
        ])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Scientist")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["site"], "startupjobs")
        self.assertEqual(jobs[0]["job_url"], "https://startup.jobs/data-scientist-acme-1")
        self.assertEqual(jobs[0]["location"], "Boston, MA")
        self.assertEqual(jobs[0]["date_posted"], "2026-12-08")
        self.assertNotIn("easy_apply", jobs[0])

    def test_easy_apply_is_tagged_and_kept(self):
        jobs = sj.normalize_jobs([_row(easy_apply=True)])
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0]["easy_apply"])
        self.assertEqual(jobs[0]["apply_kind"], "easy_apply")

    def test_category_easy_apply_is_tagged(self):
        jobs = sj.normalize_jobs([_row(categories=["Data Scientist", "Easy Apply"])])
        self.assertEqual(jobs[0]["apply_kind"], "easy_apply")

    def test_query_urls_are_role_feeds(self):
        urls = sj.query_urls()
        self.assertEqual(sj.query_urls(poll_mode=True), urls)
        self.assertTrue(any("role=data-scientist" in url for url in urls))
        self.assertTrue(any("role=machine-learning-engineer" in url for url in urls))
        self.assertFalse(any("role=engineering" in url for url in urls))

    def test_new_boards_count_as_aggregators(self):
        from apply_urls import is_aggregator_url

        self.assertTrue(is_aggregator_url("https://startup.jobs/data-scientist-acme-1"))
        self.assertTrue(is_aggregator_url("https://4dayweek.io/job/data-engineer-acme"))
        self.assertTrue(is_aggregator_url("https://news.ycombinator.com/item?id=1"))
        self.assertFalse(is_aggregator_url("https://boards.greenhouse.io/acme/jobs/1"))


if __name__ == "__main__":
    unittest.main()
