#!/usr/bin/env python3
"""Fixture tests for scrape_remoteok (no network)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_remoteok as sr  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_normalize_relevant_jobs(self):
        rows = [
            {"id": "meta"},  # API metadata row — skipped
            {
                "id": "1",
                "position": "Machine Learning Engineer",
                "company": "Acme",
                "url": "https://remoteOK.com/remote-jobs/remote-ml-acme-1",
                "description": "<p>Build models</p>",
                "date": "2026-08-18T08:00:07+00:00",
                "location": "Remote",
            },
            {
                "id": "2",
                "position": "Office Manager",
                "url": "https://remoteOK.com/remote-jobs/office-2",
            },
        ]
        jobs = sr.normalize_jobs(rows)
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j["site"], "remoteok")
        self.assertTrue(sr.is_relevant("AI agent engineer"))
        self.assertFalse(sr.is_relevant("Office Manager"))
        self.assertEqual(j["company"], "Acme")
        self.assertEqual(j["date_posted"], "2026-08-18")
        self.assertIn("Build models", j["description"])
        self.assertTrue(j["search_term"].startswith("us:remoteok"))

    def test_scrape_fixture(self):
        payload = [
            {"legal": "terms"},
            {
                "id": "9",
                "position": "Data Scientist",
                "company": "Lab",
                "url": "https://remoteOK.com/remote-jobs/data-9",
                "description": "<p>Analyze</p>",
                "date": "2026-08-01",
            },
        ]
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remoteok.com/api", payload)],
        ):
            jobs, ok, fail, raw_n = sr.scrape()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Scientist")
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)
        self.assertGreaterEqual(raw_n, 1)

    def test_query_urls_include_tag_feeds(self):
        urls = sr.query_urls()
        self.assertIn(sr.API_URL, urls)
        joined = " ".join(urls)
        for tag in ("ai", "python", "data", "ml"):
            self.assertIn(f"tag={tag}", joined)

    def test_scrape_unions_tags_and_dedups(self):
        def fake_fetch(url: str):
            if url.endswith("/api") and "tag=" not in url:
                return [{"legal": "terms"}]
            if "tag=ai" in url:
                return [
                    {"legal": "terms"},
                    {
                        "id": "1",
                        "position": "Machine Learning Engineer",
                        "company": "A",
                        "url": "https://remoteOK.com/remote-jobs/1",
                    },
                ]
            if "tag=python" in url:
                return [
                    {"legal": "terms"},
                    {
                        "id": "1",
                        "position": "Machine Learning Engineer",
                        "company": "A",
                        "url": "https://remoteOK.com/remote-jobs/1",
                    },
                    {
                        "id": "2",
                        "position": "Data Engineer",
                        "company": "B",
                        "url": "https://remoteOK.com/remote-jobs/2",
                    },
                    {
                        "id": "3",
                        "position": "Office Manager",
                        "url": "https://remoteOK.com/remote-jobs/3",
                    },
                ]
            return [{"legal": "terms"}]

        def fake_many(urls):
            return [(url, fake_fetch(url)) for url in urls]

        with mock.patch.object(sr, "fetch_json_many", side_effect=fake_many):
            jobs, ok, fail, raw_n = sr.scrape()
        titles = {j["title"] for j in jobs}
        self.assertEqual(titles, {"Machine Learning Engineer", "Data Engineer"})
        self.assertGreater(ok, 0)
        self.assertEqual(fail, 0)
        self.assertGreater(raw_n, 0)

    def test_poll_query_urls_include_untagged(self):
        urls = sr.query_urls(poll_mode=True)
        self.assertIn(sr.API_URL, urls)
        joined = " ".join(urls)
        for tag in ("python", "data", "ml", "ai"):
            self.assertIn(f"tag={tag}", joined)

    def test_all_fetches_failed_soft_exits(self):
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[
                ("https://remoteok.com/api?tag=python", None),
                ("https://remoteok.com/api?tag=data", None),
            ],
        ):
            jobs, ok, fail, raw_n = sr.scrape(poll_mode=True)
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 0)
        self.assertEqual(fail, 2)
        self.assertEqual(raw_n, 0)
        with self.assertRaises(SystemExit) as cm:
            from india_scrape_common import exit_if_all_fetches_failed

            exit_if_all_fetches_failed(
                site="remoteok", fetch_ok=ok, fetch_fail=fail, wrote=0,
            )
        self.assertEqual(cm.exception.code, 2)

    def test_error_object_is_not_fetch_ok(self):
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remoteok.com/api", {"message": "blocked"})],
        ):
            jobs, ok, fail, raw_n = sr.scrape(poll_mode=True)
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 0)
        self.assertEqual(fail, 1)
        self.assertEqual(raw_n, 0)
        with self.assertRaises(SystemExit) as cm:
            from india_scrape_common import exit_if_all_fetches_failed

            exit_if_all_fetches_failed(
                site="remoteok", fetch_ok=ok, fetch_fail=fail, wrote=0,
            )
        self.assertEqual(cm.exception.code, 2)

    def test_empty_array_is_still_fetch_ok(self):
        with mock.patch.object(
            sr,
            "fetch_json_many",
            return_value=[("https://remoteok.com/api", [])],
        ):
            jobs, ok, fail, raw_n = sr.scrape(poll_mode=True)
        self.assertEqual(jobs, [])
        self.assertEqual(ok, 1)
        self.assertEqual(fail, 0)
        self.assertEqual(raw_n, 0)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
