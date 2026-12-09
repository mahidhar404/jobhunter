"""missing_jd must not tombstone a row still waiting on auto-enrich."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import poll_batch_pipeline as pbp  # noqa: E402
from discovery_complete import awaiting_auto_enrich  # noqa: E402


class _JobLock:
    def __init__(self, job):
        self._job = job

    def __enter__(self):
        return self._job

    def __exit__(self, *args):
        return False


class AwaitingAutoEnrichTests(unittest.TestCase):
    def test_pending_flags(self) -> None:
        self.assertTrue(
            awaiting_auto_enrich({"linkedin_auto_enrich_pending": True})
        )
        self.assertFalse(
            awaiting_auto_enrich(
                {
                    "linkedin_auto_enrich_pending": True,
                    "linkedin_auto_enrich_at": "2026-12-08T00:00:00+00:00",
                }
            )
        )
        self.assertTrue(
            awaiting_auto_enrich({"adzuna_auto_enrich_pending": True})
        )
        self.assertFalse(awaiting_auto_enrich({"source": "greenhouse"}))

    def test_poll_prune_spares_pending_and_deletes_other_empty_jd(self) -> None:
        jobs = {
            "pending-li": {
                "id": "pending-li",
                "status": "discovered",
                "source": "linkedin",
                "title": "ML Engineer",
                "company": "Acme",
                "apply_url": "https://www.linkedin.com/jobs/view/1",
                "job_url": "https://www.linkedin.com/jobs/view/1",
                "job_description": "",
                "linkedin_auto_enrich_pending": True,
            },
            "empty-gh": {
                "id": "empty-gh",
                "status": "discovered",
                "source": "greenhouse",
                "title": "Data Engineer",
                "company": "Gamma",
                "apply_url": "https://boards.greenhouse.io/gamma/jobs/1",
                "job_url": "https://boards.greenhouse.io/gamma/jobs/1",
                "job_description": "",
            },
        }

        def lock(jid):
            return _JobLock(jobs[jid])

        with mock.patch("jobs_lock.locked_job_for_write", side_effect=lock), mock.patch(
            "blocked_urls.block_deleted_job", return_value=None
        ):
            out = pbp.prune_jobs_for_ids(["pending-li", "empty-gh"])

        self.assertEqual(jobs["pending-li"]["status"], "discovered")
        self.assertNotIn("deleted_reason", jobs["pending-li"])
        self.assertEqual(jobs["empty-gh"]["status"], "deleted")
        self.assertEqual(jobs["empty-gh"]["deleted_reason"], "missing_jd")
        self.assertEqual(out["by_reason"], {"missing_jd": 1})
        self.assertEqual(out["moved"], 1)


if __name__ == "__main__":
    unittest.main()
