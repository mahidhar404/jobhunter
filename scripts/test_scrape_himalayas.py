#!/usr/bin/env python3
"""Fixture tests for scrape_himalayas (no network)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_himalayas as sh  # noqa: E402

FIXTURE = ROOT / "scripts" / "fixtures" / "himalayas_sample.json"


class HimalayasTests(unittest.TestCase):
    def test_normalize_relevant_us_jobs(self):
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        jobs = sh.normalize_jobs(payload["jobs"])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["site"], "himalayas")
        self.assertEqual(jobs[0]["title"], "Machine Learning Engineer")
        self.assertEqual(jobs[0]["location"], "Remote, US")
        self.assertIn("PyTorch", jobs[0]["description"])

    def test_scrape_fixture(self):
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        with mock.patch.object(sh, "fetch_pages", return_value=payload["jobs"]):
            jobs = sh.scrape()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "Acme AI")

    def test_fetch_pages_raises_on_total_miss(self):
        with mock.patch.object(
            sh, "_fetch_cursor_pages", return_value=([], 429, "HTTP 429"),
        ):
            with self.assertRaises(sh.HimalayasFetchError) as ctx:
                sh.fetch_pages(poll_mode=True)
        self.assertEqual(ctx.exception.status, 429)

    def test_poll_mode_still_runs_search_queries(self):
        """Drip must keep q= walks — latest-only misses relevance-ranked jobs."""
        calls: list[dict] = []

        def _fake_ok(*, q=None, skip_keys=None, early_stop=True):
            calls.append({"q": q, "early_stop": early_stop})
            return ([{"guid": f"https://himalayas.app/{q or 'latest'}"}], None, None)

        with mock.patch.object(sh, "_fetch_cursor_pages", side_effect=_fake_ok):
            rows = sh.fetch_pages(poll_mode=True)
        self.assertGreaterEqual(len(calls), 1 + len(sh.SEARCH_QUERIES))
        self.assertIsNone(calls[0]["q"])
        self.assertTrue(calls[0]["early_stop"])
        q_calls = [c for c in calls[1:] if c["q"] in sh.SEARCH_QUERIES]
        self.assertEqual(len(q_calls), len(sh.SEARCH_QUERIES))
        self.assertTrue(all(c["early_stop"] is False for c in q_calls))
        self.assertGreaterEqual(len(rows), 1 + len(sh.SEARCH_QUERIES))

    def test_max_pages_allows_deeper_walk(self):
        self.assertGreaterEqual(sh.MAX_PAGES, 3)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
