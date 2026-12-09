#!/usr/bin/env python3
"""Fixture tests for scrape_hackernews (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_hackernews as sh  # noqa: E402


class HackerNewsTests(unittest.TestCase):
    def test_normalize_keeps_us_ml_post_and_external_url(self):
        jobs = sh.normalize_jobs([
            {
                "id": 10,
                "type": "job",
                "title": "Acme (YC S24) Is Hiring a Machine Learning Engineer in San Francisco",
                "time": 1765152000,
                "text": "<p>Train models</p>",
                "url": "https://acme.example/jobs/ml",
            },
            {
                "id": 11,
                "type": "job",
                "title": "Zeit (YC S24) Is Hiring a Data Engineer (London)",
                "time": 1765152000,
                "text": "<p>Pipelines</p>",
                "url": "https://zeit.example/jobs",
            },
            {
                "id": 12,
                "type": "job",
                "title": "Office Manager",
                "time": 1765152000,
            },
            {
                "id": 13,
                "type": "job",
                "deleted": True,
                "title": "Deleted Data Scientist",
                "time": 1765152000,
            },
        ])
        self.assertEqual(len(jobs), 1)
        row = jobs[0]
        self.assertEqual(row["company"], "Acme")
        self.assertEqual(row["site"], "hackernews")
        self.assertEqual(row["job_url"], "https://news.ycombinator.com/item?id=10")
        self.assertEqual(row["job_url_direct"], "https://acme.example/jobs/ml")
        self.assertIn("San Francisco", row["location"])
        self.assertIn("Train models", row["description"])
        self.assertNotIn("easy_apply", row)

    def test_easy_apply_is_tagged_and_kept(self):
        jobs = sh.normalize_jobs([{
            "id": 20,
            "type": "job",
            "title": "Lab Is Hiring a Data Scientist",
            "time": 1765152000,
            "easy_apply": True,
        }])
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0]["easy_apply"])
        self.assertEqual(jobs[0]["apply_kind"], "easy_apply")
        self.assertEqual(
            jobs[0]["job_url_direct"],
            "https://news.ycombinator.com/item?id=20",
        )

    def test_ycombinator_url_is_not_the_apply_link(self):
        jobs = sh.normalize_jobs([{
            "id": 21,
            "type": "job",
            "title": "Weave (YC W25) is hiring an ML engineer",
            "time": 1765152000,
            "url": "https://www.ycombinator.com/companies/weave",
        }])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(
            jobs[0]["job_url_direct"],
            "https://news.ycombinator.com/item?id=21",
        )

    def test_index_url_only(self):
        self.assertEqual(sh.query_urls(), [sh.INDEX_URL])
        self.assertEqual(sh.query_urls(poll_mode=True), [sh.INDEX_URL])


if __name__ == "__main__":
    unittest.main()
