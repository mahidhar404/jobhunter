#!/usr/bin/env python3
"""False-repost restore: different companies only; ATS same-org stays deleted."""
from __future__ import annotations

import unittest

from restore_false_reposts import (
    apply_restores,
    is_false_repost_victim,
    strip_folded_urls,
)
from posting_identity import ats_org_key


def _li(company: str, jid: str, linkedin_id: str, **extra) -> dict:
    job = {
        "id": jid,
        "company": company,
        "title": "Data Scientist",
        "apply_url": f"https://www.linkedin.com/jobs/view/{linkedin_id}",
        "job_url": f"https://www.linkedin.com/jobs/view/{linkedin_id}",
        "status": extra.pop("status", "deleted"),
        "deleted_reason": extra.pop("deleted_reason", "repost"),
        "duplicate_of": extra.pop("duplicate_of", None),
    }
    job.update(extra)
    return job


class RestoreFalseRepostTests(unittest.TestCase):
    def test_linkedin_cross_company_is_victim(self):
        loser = _li("Microsoft", "msft", "1111111111", duplicate_of="wellsky")
        winner = _li(
            "WellSky", "wellsky", "2222222222", status="discovered", deleted_reason=""
        )
        winner.pop("deleted_reason", None)
        self.assertEqual(ats_org_key(loser), "company:microsoft")
        self.assertTrue(is_false_repost_victim(loser, winner))

    def test_ashby_same_org_is_not_victim(self):
        loser = {
            "id": "old",
            "company": "Acme",
            "title": "Data Scientist",
            "status": "deleted",
            "deleted_reason": "repost",
            "apply_url": "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111",
            "duplicate_of": "new",
        }
        winner = {
            "id": "new",
            "company": "Acme Holdings",
            "title": "Data Scientist",
            "status": "discovered",
            "apply_url": "https://jobs.ashbyhq.com/acme/22222222-2222-2222-2222-222222222222",
        }
        self.assertFalse(is_false_repost_victim(loser, winner))

    def test_user_deleted_and_recovered_stub_skipped(self):
        winner = _li("WellSky", "w", "2222222222", status="discovered", deleted_reason="")
        winner.pop("deleted_reason", None)
        user = _li("Microsoft", "u", "1111111111", deleted_reason="user", duplicate_of="w")
        self.assertFalse(is_false_repost_victim(user, winner))
        stub = {
            "id": "stub",
            "company": "Microsoft",
            "title": "Data Scientist",
            "status": "deleted",
            "deleted_reason": "repost",
            "source": "recovered",
            "duplicate_of": "w",
        }
        self.assertFalse(is_false_repost_victim(stub, winner))

    def test_apply_restores_unmerges_urls(self):
        winner = _li(
            "WellSky",
            "wellsky",
            "2222222222",
            status="discovered",
            deleted_reason="",
        )
        winner.pop("deleted_reason", None)
        winner["alternate_urls"] = ["https://www.linkedin.com/jobs/view/1111111111"]
        loser = _li("Microsoft", "msft", "1111111111", duplicate_of="wellsky")
        jobs = [winner, loser]
        summary = apply_restores(jobs, blocked_ids=set())
        self.assertEqual(summary["restored"], 1)
        self.assertEqual(loser["status"], "discovered")
        self.assertNotIn("deleted_reason", loser)
        self.assertNotIn(
            "1111111111",
            " ".join(winner.get("alternate_urls") or []),
        )

    def test_blocked_id_left_deleted(self):
        winner = _li("WellSky", "wellsky", "2222222222", status="discovered", deleted_reason="")
        winner.pop("deleted_reason", None)
        loser = _li("Microsoft", "msft", "1111111111", duplicate_of="wellsky")
        summary = apply_restores([winner, loser], blocked_ids={"msft"})
        self.assertEqual(summary["restored"], 0)
        self.assertEqual(loser["status"], "deleted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
