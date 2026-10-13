#!/usr/bin/env python3
"""Fixture tests for scrape_remotive (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_remotive as sr  # noqa: E402


class RemotiveTests(unittest.TestCase):
    def test_normalize_relevant_jobs(self):
        rows = [
            {
                "id": 1,
                "title": "Machine Learning Engineer",
                "company_name": "Acme",
                "url": "https://remotive.com/remote-jobs/ml-1",
                "description": "<p>Build models</p>",
                "publication_date": "2026-08-18T08:00:07",
                "candidate_required_location": "USA",
                "job_type": "full_time",
            },
            {
                "id": 2,
                "title": "Office Manager",
                "url": "https://remotive.com/remote-jobs/office-2",
            },
        ]
        jobs = sr.normalize_jobs(rows)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["site"], "remotive")
        self.assertIn("Build models", jobs[0]["description"])

    def test_scrape_fixture(self):
        payload = {
            "jobs": [{
                "id": 9,
                "title": "Data Scientist",
                "company_name": "Lab",
                "url": "https://remotive.com/remote-jobs/data-9",
                "description": "<p>Analyze</p>",
                "publication_date": "2026-08-01",
            }],
        }
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remotive.com/api/remote-jobs", payload)],
        ):
            jobs, ok, fail = sr.scrape()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Scientist")
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)

    def test_query_urls_single_untagged(self):
        urls = sr.query_urls()
        self.assertEqual(urls, [sr.API_URL])
        self.assertEqual(sr.query_urls(poll_mode=True), [sr.API_URL])
        self.assertEqual(sr.query_urls(poll_mode=False), [sr.API_URL])

    def test_scrape_title_filter_from_untagged_feed(self):
        payload = {
            "jobs": [
                {
                    "id": 1,
                    "title": "Data Engineer",
                    "url": "https://remotive.com/j/1",
                    "company_name": "A",
                },
                {
                    "id": 2,
                    "title": "Machine Learning Engineer",
                    "url": "https://remotive.com/j/2",
                    "company_name": "B",
                },
                {
                    "id": 3,
                    "title": "Office Manager",
                    "url": "https://remotive.com/j/3",
                    "company_name": "C",
                },
            ]
        }

        def fake_many(urls):
            self.assertEqual(list(urls), [sr.API_URL])
            return [(sr.API_URL, payload)]

        with mock.patch.object(sr, "fetch_json_many", side_effect=fake_many):
            jobs, ok, fail = sr.scrape()
        titles = {j["title"] for j in jobs}
        self.assertEqual(titles, {"Data Engineer", "Machine Learning Engineer"})
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)

    def test_error_object_is_not_fetch_ok(self):
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remotive.com/api/remote-jobs", {"message": "blocked"})],
        ):
            jobs, ok, fail = sr.scrape()
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 0)
        self.assertEqual(fail, 1)

    def test_empty_jobs_array_is_still_fetch_ok(self):
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remotive.com/api/remote-jobs", {"jobs": []})],
        ):
            jobs, ok, fail = sr.scrape()
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
