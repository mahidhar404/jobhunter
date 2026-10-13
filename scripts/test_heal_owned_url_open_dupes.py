from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from heal_owned_url_open_dupes import heal_owned_url_open_dupes  # noqa: E402


class TestHealOwnedUrlOpenDupes(unittest.TestCase):
    def test_same_owned_apply_url_soft_deletes_duplicate(self):
        shared = "https://jobs.example.com/apply/role-1"
        jobs = [
            {
                "id": "job-a",
                "status": "discovered",
                "posting_key": "example:role-a",
                "apply_url": shared,
                "job_url": shared,
                "created_at": "2026-09-01T00:00:00+00:00",
            },
            {
                "id": "job-b",
                "status": "discovered",
                "posting_key": "example:role-b",
                "apply_url": shared,
                "job_url": shared,
                "created_at": "2026-09-02T00:00:00+00:00",
            },
        ]

        folded = heal_owned_url_open_dupes(jobs)

        self.assertEqual(folded, 1)
        self.assertEqual(sum(job["status"] == "deleted" for job in jobs), 1)
        winner = next(job for job in jobs if job["status"] == "discovered")
        loser = next(job for job in jobs if job["status"] == "deleted")
        self.assertEqual(winner["apply_url"], shared)
        self.assertEqual(loser["deleted_reason"], "duplicate")
        self.assertNotEqual(loser.get("deleted_reason"), "repost")

    def test_foreign_ashby_sibling_alternate_does_not_merge(self):
        jobs = [
            {
                "id": "job-a",
                "status": "discovered",
                "company": "acme",
                "posting_key": "jobs.ashbyhq.com:11111111-1111-1111-1111-111111111111",
                "apply_url": "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111/application",
                "job_url": "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111",
                "alternate_urls": [
                    "https://jobs.ashbyhq.com/acme/22222222-2222-2222-2222-222222222222"
                ],
            },
            {
                "id": "job-b",
                "status": "discovered",
                "company": "acme",
                "posting_key": "jobs.ashbyhq.com:22222222-2222-2222-2222-222222222222",
                "apply_url": "https://jobs.ashbyhq.com/acme/22222222-2222-2222-2222-222222222222/application",
                "job_url": "https://jobs.ashbyhq.com/acme/22222222-2222-2222-2222-222222222222",
                "alternate_urls": [
                    "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111"
                ],
            },
        ]

        folded = heal_owned_url_open_dupes(jobs)

        self.assertEqual(folded, 0)
        self.assertEqual([job["status"] for job in jobs], ["discovered", "discovered"])


if __name__ == "__main__":
    unittest.main()
