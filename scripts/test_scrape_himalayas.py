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


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
