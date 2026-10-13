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


class JobicyTests(unittest.TestCase):
    def test_normalize_relevant_jobs(self):
        rows = [
            {
                "id": 1,
                "jobTitle": "Data Engineer",
                "companyName": "Acme",
                "url": "https://jobicy.com/jobs/1-data-engineer",
                "jobDescription": "<p>Build pipelines</p>",
                "pubDate": "2026-08-18",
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
        payload = {
            "friendlyNotice": "Credit Jobicy with a link.",
            "jobs": [{
                "id": 9,
                "jobTitle": "Data Scientist",
                "companyName": "Lab",
                "url": "https://jobicy.com/jobs/9-data-scientist",
                "jobDescription": "<p>Analyze</p>",
                "pubDate": "2026-08-01",
            }],
        }
        with mock.patch.object(
            sj,
            "fetch_json_many",
            return_value=[("https://jobicy.com/api/v2/remote-jobs?count=100", payload)],
        ):
            jobs, ok, fail = sj.scrape()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Scientist")
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)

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
        def fake_many(urls):
            out = []
            for i, url in enumerate(urls):
                out.append((url, payload_a if i == 0 else payload_b))
            return out

        with mock.patch.object(sj, "fetch_json_many", side_effect=fake_many):
            jobs, ok, fail = sj.scrape()
        titles = {j["title"] for j in jobs}
        self.assertEqual(titles, {"Data Engineer", "ML Engineer"})
        self.assertGreater(ok, 0)

    def test_error_object_is_not_fetch_ok(self):
        with mock.patch.object(
            sj,
            "fetch_json_many",
            return_value=[("https://jobicy.com/api/v2/remote-jobs", {"message": "blocked"})],
        ):
            jobs, ok, fail = sj.scrape()
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 0)
        self.assertEqual(fail, 1)

    def test_empty_jobs_array_is_still_fetch_ok(self):
        with mock.patch.object(
            sj,
            "fetch_json_many",
            return_value=[("https://jobicy.com/api/v2/remote-jobs", {"jobs": []})],
        ):
            jobs, ok, fail = sj.scrape()
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
