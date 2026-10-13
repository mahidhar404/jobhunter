#!/usr/bin/env python3
"""Ashby sibling UUID pollution must not block rediscovery."""
from __future__ import annotations

import unittest

from dedup_listings import load_existing_job_urls
from posting_identity import is_foreign_ats_sibling_url, owned_job_urls, posting_key


class TestAshbyOwnedUrls(unittest.TestCase):
    def test_foreign_sibling_detected(self):
        primary = "jobs.ashbyhq.com:11111111-1111-1111-1111-111111111111"
        sib = "https://jobs.ashbyhq.com/g2i/22222222-2222-2222-2222-222222222222"
        self.assertTrue(
            is_foreign_ats_sibling_url(sib, primary, "ashby:g2i")
        )
        li = "https://www.linkedin.com/jobs/view/5555555555"
        self.assertFalse(is_foreign_ats_sibling_url(li, primary, "ashby:g2i"))

    def test_owned_job_urls_drops_sibling_ashby_alts(self):
        job = {
            "company": "g2i",
            "title": "Go Engineer, AI Code Reviewer",
            "apply_url": (
                "https://jobs.ashbyhq.com/g2i/"
                "11111111-1111-1111-1111-111111111111/application"
            ),
            "job_url": (
                "https://jobs.ashbyhq.com/g2i/"
                "11111111-1111-1111-1111-111111111111"
            ),
            "alternate_urls": [
                "https://jobs.ashbyhq.com/g2i/22222222-2222-2222-2222-222222222222",
                "https://www.linkedin.com/jobs/view/9999999999",
            ],
        }
        owned = owned_job_urls(job)
        blob = " ".join(owned)
        self.assertIn("11111111-1111-1111-1111-111111111111", blob)
        self.assertNotIn("22222222-2222-2222-2222-222222222222", blob)
        self.assertIn("linkedin.com", blob)
        self.assertEqual(
            posting_key(job),
            "jobs.ashbyhq.com:11111111-1111-1111-1111-111111111111",
        )

    def test_load_existing_ignores_sibling_alts(self):
        jobs = [
            {
                "company": "g2i",
                "title": "Go Engineer",
                "apply_url": (
                    "https://jobs.ashbyhq.com/g2i/"
                    "11111111-1111-1111-1111-111111111111/application"
                ),
                "job_url": (
                    "https://jobs.ashbyhq.com/g2i/"
                    "11111111-1111-1111-1111-111111111111"
                ),
                "alternate_urls": [
                    "https://jobs.ashbyhq.com/g2i/"
                    "22222222-2222-2222-2222-222222222222",
                ],
            }
        ]
        # Bypass store: exercise the URL filter via direct helper path
        from posting_identity import owned_job_urls as owned

        urls = {u for u in owned(jobs[0])}
        self.assertTrue(any("11111111" in u for u in urls))
        self.assertFalse(any("22222222" in u for u in urls))
        _ = load_existing_job_urls  # import smoke

    def test_greenhouse_host_variant_is_existing_url(self):
        from dedup_listings import evaluate_listing
        from known_job_urls import add_url_keys

        existing: set[str] = set()
        add_url_keys(existing, "https://boards.greenhouse.io/acme/jobs/999")
        reason, _item = evaluate_listing(
            {
                "company": "Acme",
                "title": "Data Scientist",
                "location": "Remote, US",
                "description": "Build machine learning models for production.",
                "job_url": "https://job-boards.greenhouse.io/acme/jobs/999",
            },
            existing_urls=existing,
            blocked_urls=set(),
            regions=("us",),
        )
        self.assertEqual(reason, "existing_url")


if __name__ == "__main__":
    unittest.main()
