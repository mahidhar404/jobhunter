#!/usr/bin/env python3
"""Fixture tests for scrape_adzuna (no network)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_adzuna as sa  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_normalize_results(self):
        data = {
            "results": [
                {
                    "title": "Machine Learning Engineer",
                    "company": {"display_name": "Acme India"},
                    "location": {"display_name": "Bengaluru, Karnataka"},
                    "created": "2026-08-01T10:00:00Z",
                    "redirect_url": "https://www.adzuna.in/details/123",
                    "description": "Build ML systems in India.",
                },
                {"title": "No URL", "company": {}, "location": {}},  # dropped: no url
            ]
        }
        jobs = sa.normalize_results(data, search_term="machine learning")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j["site"], "adzuna")
        self.assertEqual(j["company"], "Acme India")
        self.assertEqual(j["location"], "Bengaluru, Karnataka")
        self.assertEqual(j["date_posted"], "2026-08-01")
        self.assertEqual(j["job_url"], "https://www.adzuna.in/details/123")
        self.assertTrue(j["search_term"].startswith("india:adzuna"))

    def test_normalize_us_results(self):
        data = {
            "results": [{
                "title": "Data Engineer",
                "company": {"display_name": "Acme US"},
                "location": {"display_name": "San Francisco, CA"},
                "created": "2026-08-02T12:00:00Z",
                "redirect_url": "https://www.adzuna.com/details/456",
                "description": "US data pipelines.",
            }]
        }
        jobs = sa.normalize_results(data, search_term="data engineer", country="us")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["search_term"], "us:adzuna:data engineer")
        self.assertEqual(jobs[0]["company"], "Acme US")

    def test_normalize_bad_input(self):
        self.assertEqual(sa.normalize_results(None), [])
        self.assertEqual(sa.normalize_results({}), [])
        self.assertEqual(sa.normalize_results({"results": []}), [])


class SkipWithoutKeysTests(unittest.TestCase):
    def test_main_skips_cleanly_without_keys(self):
        out = ROOT / "listings" / "_test_adzuna_skip.json"
        argv = ["scrape_adzuna.py", "--out", str(out)]
        env = {k: v for k, v in os.environ.items()
               if k not in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")}
        try:
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(sa, "load_web_keys", return_value={}), \
                 mock.patch.object(sa, "fetch_json") as fj:
                sa.main()
                fj.assert_not_called()  # never hit the network without keys
            self.assertTrue(out.exists())
            self.assertEqual(json.loads(out.read_text()), [])
        finally:
            if out.exists():
                out.unlink()

    def test_resolve_keys_prefers_env(self):
        with mock.patch.dict(os.environ,
                             {"ADZUNA_APP_ID": "eid", "ADZUNA_APP_KEY": "ekey"}), \
             mock.patch.object(sa, "load_web_keys",
                               return_value={"adzuna_app_id": "fid"}):
            self.assertEqual(sa._resolve_keys(), ("eid", "ekey"))
        with mock.patch.dict(os.environ,
                             {k: v for k, v in os.environ.items()
                              if k not in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")},
                             clear=True), \
             mock.patch.object(sa, "load_web_keys",
                               return_value={"adzuna_app_id": "fid",
                                             "adzuna_app_key": "fkey"}):
            self.assertEqual(sa._resolve_keys(), ("fid", "fkey"))


class PaginationDefaultsTests(unittest.TestCase):
    def test_us_defaults_to_three_pages_india_one(self):
        self.assertEqual(sa.resolve_max_pages("us", None), 3)
        self.assertEqual(sa.resolve_max_pages("in", None), 1)
        self.assertEqual(sa.resolve_max_pages("us", 99), sa.ADZUNA_MAX_PAGES_CAP)
        self.assertEqual(sa.resolve_max_pages("us", 2), 2)

    def test_us_scrape_requests_multiple_pages(self):
        page_payload = {
            "results": [{
                "title": "Data Engineer",
                "company": {"display_name": "Acme"},
                "location": {"display_name": "Remote"},
                "created": "2026-08-02T12:00:00Z",
                "redirect_url": "https://www.adzuna.com/details/1",
            }]
        }
        calls = []

        def fake_fetch(url: str):
            calls.append(url)
            return page_payload

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            jobs = sa.scrape("id", "key", country="us",
                             results_per_term=50, max_pages=3)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(calls), 3)
        self.assertTrue(any("/1?" in u for u in calls))
        self.assertTrue(any("/3?" in u for u in calls))

    def test_max_days_query_param(self):
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            return {"results": []}

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            sa.scrape("id", "key", country="us",
                      results_per_term=50, max_pages=1, max_days=7)
        self.assertTrue(calls)
        self.assertIn("max_days_old=7", calls[0])
        self.assertNotIn("max_days=7", calls[0])


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
