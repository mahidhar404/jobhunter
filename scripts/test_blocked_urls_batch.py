#!/usr/bin/env python3
"""Tests for batch Empty Deleted tombstone writes."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import unittest.mock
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


class BlockKeysMemoTests(unittest.TestCase):
    def test_repeat_url_uses_cache(self):
        bu.clear_block_keys_for_url_cache()
        url = "https://boards.greenhouse.io/acme/jobs/12345"
        calls: list[int] = []
        real_norm = bu.normalize_url

        def counting_norm(u, *args, **kwargs):
            calls.append(1)
            return real_norm(u, *args, **kwargs)

        with unittest.mock.patch.object(bu, "normalize_url", side_effect=counting_norm):
            k1 = bu.block_keys_for_url(url)
            k2 = bu.block_keys_for_url(url)
        self.assertEqual(k1, k2)
        self.assertGreaterEqual(len(calls), 1)
        info = bu._block_keys_for_url_tuple.cache_info()
        self.assertGreaterEqual(info.hits, 1)


class TrustStoredBlockKeysTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self._prev_file = bu.BLOCKED_URLS_FILE
        self._prev_lock = bu.LOCK_FILE
        bu.BLOCKED_URLS_FILE = root / "blocked_urls.json"
        bu.LOCK_FILE = root / "blocked_urls.json.lock"
        bu.clear_blocked_url_set_cache()

    def tearDown(self):
        bu.clear_blocked_url_set_cache()
        bu.BLOCKED_URLS_FILE = self._prev_file
        bu.LOCK_FILE = self._prev_lock
        self._td.cleanup()

    def test_expanded_stamp_matches_legacy_expand(self):
        seed = ["https://boards.greenhouse.io/acme/jobs/12345"]
        raw = {
            "urls": list(seed),
            "ids": [],
            "tombstones": [],
            "updated_at": None,
            bu.URLS_KEYS_EXPANDED: False,
        }
        legacy = bu._expand_blocked_url_keys_legacy(raw)
        raw["urls"] = sorted(legacy)
        raw[bu.URLS_KEYS_EXPANDED] = True
        trusted = bu._expand_blocked_url_keys_fast(raw)
        bu.BLOCKED_URLS_FILE.write_text(json.dumps(raw) + "\n")
        loaded = bu.load_blocked_url_set()
        self.assertEqual(trusted, legacy)
        self.assertEqual(loaded, set(trusted))

    def test_expanded_stamp_skips_block_keys_for_url(self):
        url = "https://boards.greenhouse.io/acme/jobs/99999"
        posting = "posting:gh:acme:99999"
        bu.BLOCKED_URLS_FILE.write_text(
            json.dumps(
                {
                    "urls": [url, posting],
                    "ids": [],
                    "tombstones": [],
                    bu.URLS_KEYS_EXPANDED: True,
                }
            )
            + "\n"
        )
        calls: list[int] = []

        def counting_block(_url):
            calls.append(1)
            return []

        with unittest.mock.patch.object(
            bu, "block_keys_for_url", side_effect=counting_block
        ):
            s = bu.load_blocked_url_set()
        self.assertEqual(calls, [])
        self.assertEqual(s, {url, posting})


class TrustStoredIdentityKeysTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self._prev_file = bu.BLOCKED_URLS_FILE
        self._prev_lock = bu.LOCK_FILE
        bu.BLOCKED_URLS_FILE = root / "blocked_urls.json"
        bu.LOCK_FILE = root / "blocked_urls.json.lock"
        bu.clear_blocked_url_set_cache()

    def tearDown(self):
        bu.clear_blocked_url_set_cache()
        bu.BLOCKED_URLS_FILE = self._prev_file
        bu.LOCK_FILE = self._prev_lock
        self._td.cleanup()

    def test_expanded_stamp_matches_legacy_derive(self):
        tombs = [
            {
                "id": "j-1",
                "company": "Acme Corp",
                "title": "Software Engineer",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
            },
            {
                "id": "j-2",
                "company": "Beta Inc",
                "title": "Data Scientist",
                "url": "https://jobs.lever.co/beta/abc",
            },
        ]
        legacy = bu.identity_keys_from_tombstones(tombs)
        raw = {
            "urls": [],
            "ids": [],
            "tombstones": tombs,
            "updated_at": None,
            bu.URLS_KEYS_EXPANDED: True,
            bu.IDENTITY_KEYS_EXPANDED: True,
            "identity_keys": [list(k) for k in sorted(legacy)],
        }
        bu.BLOCKED_URLS_FILE.write_text(json.dumps(raw) + "\n")
        loaded = bu.load_blocked_identity_keys()
        self.assertEqual(loaded, legacy)

    def test_expanded_stamp_skips_listing_identity_key(self):
        tombs = [
            {
                "id": "j-1",
                "company": "Acme Corp",
                "title": "Software Engineer",
                "url": "https://example.com/j/1",
            },
        ]
        keys = bu.identity_keys_from_tombstones(tombs)
        bu.BLOCKED_URLS_FILE.write_text(
            json.dumps(
                {
                    "urls": [],
                    "ids": [],
                    "tombstones": tombs,
                    bu.URLS_KEYS_EXPANDED: True,
                    bu.IDENTITY_KEYS_EXPANDED: True,
                    "identity_keys": [list(k) for k in sorted(keys)],
                }
            )
            + "\n"
        )
        calls: list[int] = []

        def counting_identity(_rec):
            calls.append(1)
            return None

        with unittest.mock.patch.object(
            bu, "listing_identity_key", side_effect=counting_identity
        ):
            s = bu.load_blocked_identity_keys()
        self.assertEqual(calls, [])
        self.assertEqual(s, keys)


class BlockedDocMtimeTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self._prev_file = bu.BLOCKED_URLS_FILE
        self._prev_lock = bu.LOCK_FILE
        bu.BLOCKED_URLS_FILE = root / "blocked_urls.json"
        bu.LOCK_FILE = root / "blocked_urls.json.lock"
        bu.BLOCKED_URLS_FILE.write_text(
            json.dumps({
                "urls": ["https://example.com/j/1"],
                "ids": ["j-1", "j-2"],
                "tombstones": [],
                "updated_at": None,
                bu.URLS_KEYS_EXPANDED: True,
            })
            + "\n"
        )
        bu.clear_blocked_url_set_cache()

    def tearDown(self):
        bu.clear_blocked_url_set_cache()
        bu.BLOCKED_URLS_FILE = self._prev_file
        bu.LOCK_FILE = self._prev_lock
        self._td.cleanup()

    def test_second_id_load_skips_disk_parse(self):
        disk_reads: list[int] = []
        real_read_text = Path.read_text

        def counting_read_text(self, *args, **kwargs):
            if self == bu.BLOCKED_URLS_FILE:
                disk_reads.append(1)
            return real_read_text(self, *args, **kwargs)

        with unittest.mock.patch.object(Path, "read_text", counting_read_text):
            cold = bu.load_blocked_id_set()
            warm = bu.load_blocked_id_set()
        self.assertEqual(disk_reads, [1])
        self.assertEqual(warm, cold)

    def test_touch_mtime_reloads_ids(self):
        cold = bu.load_blocked_id_set()
        bu.BLOCKED_URLS_FILE.write_text(
            json.dumps({
                "urls": [],
                "ids": ["j-3"],
                "tombstones": [],
                "updated_at": None,
                bu.URLS_KEYS_EXPANDED: True,
            })
            + "\n"
        )
        # Guarantee mtime advances on coarse clocks (same-second writes share a stamp).
        new_mtime = time.time() + 2.0
        os.utime(bu.BLOCKED_URLS_FILE, (new_mtime, new_mtime))
        fresh = bu.load_blocked_id_set()
        self.assertEqual(cold, {"j-1", "j-2"})
        self.assertEqual(fresh, {"j-3"})


class BlockedUrlSetCacheTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self._prev_file = bu.BLOCKED_URLS_FILE
        self._prev_lock = bu.LOCK_FILE
        bu.BLOCKED_URLS_FILE = root / "blocked_urls.json"
        bu.LOCK_FILE = root / "blocked_urls.json.lock"
        bu.BLOCKED_URLS_FILE.write_text(json.dumps(bu._empty()) + "\n")
        bu.clear_blocked_url_set_cache()

    def tearDown(self):
        bu.clear_blocked_url_set_cache()
        bu.BLOCKED_URLS_FILE = self._prev_file
        bu.LOCK_FILE = self._prev_lock
        self._td.cleanup()

    def test_second_load_reuses_mtime_cache(self):
        reads: list[int] = []
        real_read = bu._read_unlocked

        def counting_read():
            reads.append(1)
            return real_read()

        with unittest.mock.patch.object(bu, "_read_unlocked", side_effect=counting_read):
            s1 = bu.load_blocked_url_set()
            s2 = bu.load_blocked_url_set()
        self.assertEqual(reads, [1])
        self.assertEqual(s1, s2)

    def test_write_invalidates_cache(self):
        job = {
            "id": "cache-test",
            "company": "Acme",
            "title": "Eng",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/77",
        }
        before = bu.load_blocked_url_set()
        bu.block_deleted_job(job, keep_tombstone=True)
        after = bu.load_blocked_url_set()
        self.assertNotEqual(before, after)
        self.assertTrue(
            bu.is_url_blocked(
                "https://boards.greenhouse.io/acme/jobs/77", after
            )
        )


if __name__ == "__main__":
    unittest.main()
