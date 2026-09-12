#!/usr/bin/env python3
"""Fixture tests for scrape_jobicy (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_jobicy as sj  # noqa: E402


from datetime import date, timedelta

# Fixture dates must stay inside the scraper's recency window
# (DEFAULT_MAX_DAYS = 21). A hardcoded literal silently expires: these
# tests passed in August and failed in September with no code change.
RECENT_ISO = (date.today() - timedelta(days=3)).isoformat()


class JobicyTests(unittest.TestCase):
    def test_normalize_relevant_jobs(self):
        rows = [
            {
                "id": 1,
                "jobTitle": "Data Engineer",
                "companyName": "Acme",
                "url": "https://jobicy.com/jobs/1-data-engineer",
                "jobDescription": "<p>Build pipelines</p>",
                "pubDate": RECENT_ISO,
                "jobType": ["Full-Time"],
                "jobGeo": "USA",
            },
            {
                "id": 2,
                "jobTitle": "Office Manager",
                "url": "https://jobicy.com/jobs/2-office",
            },
        ]
        jobs = sj.normalize_jobs(rows)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["site"], "jobicy")

    def test_scrape_fixture(self):
        from datetime import date
        today_iso = date.today().isoformat()
        payload = {
            "friendlyNotice": "Credit Jobicy with a link.",
            "jobs": [{
                "id": 9,
                "jobTitle": "Data Scientist",
                "companyName": "Lab",
                "url": "https://jobicy.com/jobs/9-data-scientist",
                "jobDescription": "<p>Analyze</p>",
                "pubDate": today_iso,
            }],
        }
        with mock.patch.object(
            sj,
            "fetch_json_many",
            return_value=[("https://jobicy.com/api/v2/remote-jobs?count=100", payload)],
        ):
            jobs = sj.scrape()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Scientist")

    def test_query_urls_use_count_100_and_industries(self):
        urls = sj.query_urls()
        self.assertTrue(all("count=100" in u for u in urls))
        joined = " ".join(urls)
        for industry in ("data-science", "engineering", "admin"):
            self.assertIn(industry, joined)
        self.assertGreaterEqual(len(urls), 4)

    def test_scrape_unions_industry_feeds_and_dedups(self):
        payload_a = {
            "jobs": [{
                "id": 1,
                "jobTitle": "Data Engineer",
                "url": "https://jobicy.com/jobs/1",
                "companyName": "A",
            }],
        }
        payload_b = {
            "jobs": [{
                "id": 1,
                "jobTitle": "Data Engineer",
                "url": "https://jobicy.com/jobs/1",
                "companyName": "A",
            }, {
                "id": 2,
                "jobTitle": "ML Engineer",
                "url": "https://jobicy.com/jobs/2",
                "companyName": "B",
            }],
        }
        # scrape() batches every query URL through fetch_json_many, which calls
        # india_scrape_common's OWN module-global fetch_json — so patching
        # sj.fetch_json intercepts nothing and the test hits jobicy.com for
        # real (observed: ~30 requests, HTTP 429). Patch fetch_json_many and
        # return one (url, payload) pair per query URL. The fetch_json guard
        # below keeps a future edit from silently reintroducing live calls.
        urls = sj.query_urls()
        payloads = [payload_a] + [payload_b] * (len(urls) - 1)
        with mock.patch.object(
            sj, "fetch_json_many", return_value=list(zip(urls, payloads)),
        ), mock.patch.object(
            sj, "fetch_json",
            side_effect=AssertionError("scrape() must not fetch per-URL"),
        ):
            jobs = sj.scrape()
        titles = {j["title"] for j in jobs}
        self.assertEqual(titles, {"Data Engineer", "ML Engineer"})


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
