#!/usr/bin/env python3
"""Tests for batch Empty Deleted tombstone writes."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import blocked_urls as bu


class BlockDeletedJobsBatchTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self._prev_file = bu.BLOCKED_URLS_FILE
        self._prev_lock = bu.LOCK_FILE
        bu.BLOCKED_URLS_FILE = root / "blocked_urls.json"
        bu.LOCK_FILE = root / "blocked_urls.json.lock"
        bu.BLOCKED_URLS_FILE.write_text(json.dumps(bu._empty()) + "\n")

    def tearDown(self):
        bu.BLOCKED_URLS_FILE = self._prev_file
        bu.LOCK_FILE = self._prev_lock
        self._td.cleanup()

    def test_batch_writes_once_and_keeps_tombstones(self):
        jobs = [
            {
                "id": "acme-eng",
                "company": "Acme",
                "title": "Engineer",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            },
            {
                "id": "beta-ml",
                "company": "Beta",
                "title": "ML Eng",
                "job_url": "https://jobs.lever.co/beta/abc",
            },
        ]
        keys = bu.block_deleted_jobs_batch(jobs, keep_tombstone=True)
        self.assertTrue(keys)
        data = json.loads(bu.BLOCKED_URLS_FILE.read_text())
        self.assertIn("acme-eng", data["ids"])
        self.assertIn("beta-ml", data["ids"])
        self.assertEqual(len(data["tombstones"]), 2)
        # Idempotent second batch
        keys2 = bu.block_deleted_jobs_batch(jobs, keep_tombstone=True)
        self.assertTrue(keys2)
        data2 = json.loads(bu.BLOCKED_URLS_FILE.read_text())
        self.assertEqual(len(data2["tombstones"]), 2)
        self.assertEqual(sorted(data2["ids"]), sorted(data["ids"]))

    def test_single_wrapper_matches_batch(self):
        job = {
            "id": "solo",
            "company": "Solo",
            "title": "Dev",
            "apply_url": "https://example.com/jobs/solo",
        }
        keys = bu.block_deleted_job(job, keep_tombstone=True)
        self.assertTrue(keys)
        data = json.loads(bu.BLOCKED_URLS_FILE.read_text())
        self.assertEqual(data["ids"], ["solo"])
        self.assertEqual(len(data["tombstones"]), 1)

    def test_load_blocked_id_set_keeps_user_delete_ids(self):
        bu.BLOCKED_URLS_FILE.write_text(json.dumps({
            "urls": [],
            "ids": ["acme-data-scientist"],
            "tombstones": [],
            "updated_at": None,
        }) + "\n")
        self.assertEqual(bu.load_blocked_id_set(), {"acme-data-scientist"})

    def test_greenhouse_host_variants_share_posting_block_key(self):
        boards = "https://boards.greenhouse.io/acme/jobs/999"
        job_boards = "https://job-boards.greenhouse.io/acme/jobs/999"
        bu.block_deleted_job({
            "id": "acme-ds",
            "company": "Acme",
            "title": "Data Scientist",
            "apply_url": boards,
        })
        blocked = bu.load_blocked_url_set()
        self.assertTrue(bu.is_url_blocked(job_boards, blocked))
        self.assertTrue(
            set(bu.block_keys_for_url(boards)) & set(bu.block_keys_for_url(job_boards))
        )

    def test_indeed_viewjob_block_is_jk_scoped(self):
        """One deleted Indeed job must not tombstone every /viewjob URL."""
        a = "https://www.indeed.com/viewjob?jk=aaa111"
        b = "https://www.indeed.com/viewjob?jk=bbb222"
        bu.block_deleted_job({
            "id": "indeed-a",
            "company": "Acme",
            "title": "ML Eng",
            "job_url": a,
        })
        blocked = bu.load_blocked_url_set()
        self.assertTrue(bu.is_url_blocked(a, blocked))
        self.assertFalse(bu.is_url_blocked(b, blocked))
        keys_a = bu.block_keys_for_url(a)
        self.assertTrue(any("jk=aaa111" in k for k in keys_a))
        self.assertFalse(any(k.endswith("/viewjob") and "jk=" not in k for k in keys_a))
        # Bare path-only keys are poison and must not enter the set.
        self.assertNotIn("https://indeed.com/viewjob", blocked)

    def test_flexon_job_query_block_is_id_scoped(self):
        """One deleted Flexon ``?job=`` URL must not tombstone the whole /jobs board."""
        a = "https://flexontechnologies.com/jobs?job=aaa111"
        b = "https://flexontechnologies.com/jobs?job=bbb222"
        bu.block_deleted_job({
            "id": "flexon-a",
            "company": "Flexon Technologies",
            "title": "Data Engineer",
            "job_url": a,
        })
        blocked = bu.load_blocked_url_set()
        self.assertTrue(bu.is_url_blocked(a, blocked))
        self.assertFalse(bu.is_url_blocked(b, blocked))
        keys_a = bu.block_keys_for_url(a)
        self.assertTrue(any("job=aaa111" in k for k in keys_a))
        self.assertNotIn("https://flexontechnologies.com/jobs", keys_a)
        self.assertNotIn("https://flexontechnologies.com/jobs", blocked)

    def test_path_id_ats_url_still_gets_path_only_key(self):
        """Greenhouse-style path ids still strip tracking query via path-only key."""
        url = "https://boards.greenhouse.io/acme/jobs/999?gh_src=track"
        keys = bu.block_keys_for_url(url)
        self.assertIn("https://boards.greenhouse.io/acme/jobs/999", keys)

    def test_purge_poison_indeed_viewjob_keys(self):
        bu.BLOCKED_URLS_FILE.write_text(json.dumps({
            "urls": [
                "https://indeed.com/viewjob",
                "https://in.indeed.com/viewjob",
                "https://indeed.com/viewjob?jk=keepme",
            ],
            "ids": [],
            "tombstones": [],
            "updated_at": None,
        }) + "\n")
        removed = bu.purge_poison_indeed_viewjob_keys()
        self.assertEqual(removed, 2)
        data = json.loads(bu.BLOCKED_URLS_FILE.read_text())
        self.assertEqual(data["urls"], ["https://indeed.com/viewjob?jk=keepme"])

    def test_purge_poison_bare_query_board_keys_flexon(self):
        bu.BLOCKED_URLS_FILE.write_text(json.dumps({
            "urls": [
                "https://flexontechnologies.com/jobs",
                "https://flexontechnologies.com/jobs?job=keepme",
                "https://boards.greenhouse.io/acme/jobs/999",
                # Real posting paths that happen to end in /apply must stay.
                "https://account.amazon.jobs/jobs/10512074/apply",
            ],
            "ids": [],
            "tombstones": [],
            "updated_at": None,
        }) + "\n")
        removed = bu.purge_poison_bare_query_board_keys()
        self.assertEqual(removed, 1)
        data = json.loads(bu.BLOCKED_URLS_FILE.read_text())
        self.assertEqual(
            sorted(data["urls"]),
            [
                "https://account.amazon.jobs/jobs/10512074/apply",
                "https://boards.greenhouse.io/acme/jobs/999",
                "https://flexontechnologies.com/jobs?job=keepme",
            ],
        )
        blocked = bu.load_blocked_url_set()
        self.assertFalse(
            bu.is_url_blocked(
                "https://flexontechnologies.com/jobs?job=newjob", blocked
            )
        )
        self.assertTrue(
            bu.is_url_blocked(
                "https://flexontechnologies.com/jobs?job=keepme", blocked
            )
        )
        self.assertTrue(
            bu.is_url_blocked(
                "https://account.amazon.jobs/jobs/10512074/apply", blocked
            )
        )

    def test_apply_suffix_path_only_key_preserved(self):
        url = "https://account.amazon.jobs/jobs/10512074/apply?utm_source=x"
        keys = bu.block_keys_for_url(url)
        self.assertIn("https://account.amazon.jobs/jobs/10512074/apply", keys)


if __name__ == "__main__":
    unittest.main()
