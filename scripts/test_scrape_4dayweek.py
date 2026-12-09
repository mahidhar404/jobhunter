#!/usr/bin/env python3
"""Fixture tests for scrape_4dayweek (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_4dayweek as s4  # noqa: E402


def _job(**overrides):
    base = {
        "id": "1",
        "title": "Data Engineer",
        "url": "https://4dayweek.io/job/data-engineer-acme",
        "description": "<p>Pipelines</p>",
        "posted_at": "2026-12-07T00:52:52Z",
        "locations": [{
            "city": "Austin",
            "state": "Texas",
            "country": "United States",
            "is_primary": True,
        }],
        "company": {"name": "Acme"},
    }
    base.update(overrides)
    return base


class FourDayWeekTests(unittest.TestCase):
    def test_normalize_us_data_role(self):
        jobs = s4.normalize_jobs([
            _job(),
            _job(
                id="2",
                title="Data Engineer",
                url="https://4dayweek.io/job/berlin",
                locations=[{"city": "Berlin", "country": "Germany", "is_primary": True}],
            ),
            _job(
                id="3",
                title="Office Manager",
                url="https://4dayweek.io/job/office",
            ),
        ])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Engineer")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["site"], "fourdayweek")
        self.assertIn("Austin", jobs[0]["location"])
        self.assertIn("United States", jobs[0]["location"])
        self.assertEqual(jobs[0]["date_posted"], "2026-12-07")
        self.assertIn("Pipelines", jobs[0]["description"])
        self.assertNotIn("easy_apply", jobs[0])

    def test_easy_apply_is_tagged_and_kept(self):
        jobs = s4.normalize_jobs([_job(easy_apply=True)])
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0]["easy_apply"])
        self.assertEqual(jobs[0]["apply_kind"], "easy_apply")

    def test_poll_urls_match_discover_window(self):
        poll = s4.query_urls(poll_mode=True)
        full = s4.query_urls(poll_mode=False)
        self.assertEqual(poll, full)
        self.assertTrue(all("posted_after=14" in url for url in poll))
        self.assertTrue(any("category=data" in url and "page=1" in url for url in poll))
        self.assertTrue(any("category=data" in url and "page=2" in url for url in poll))
        self.assertTrue(any("q=machine+learning" in url or "q=machine%20learning" in url for url in poll))

    def test_scrape_counts_empty_page_as_success(self):
        payload = {"data": [], "page": 2, "total": 0}
        with mock.patch.object(
            s4, "fetch_json_many", return_value=[(s4.API_URL, payload)],
        ):
            jobs, ok, fail = s4.scrape(poll_mode=True)
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)


if __name__ == "__main__":
    unittest.main()
