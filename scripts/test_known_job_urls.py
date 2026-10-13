#!/usr/bin/env python3
"""Unit tests for known_job_urls skip-key helpers."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from known_job_urls import (  # noqa: E402
    _keys_from_jobs,
    filter_out_known_listings,
    load_jobs_url_keys,
    load_known_url_keys,
    load_skip_urls_file,
    rebuild_store_url_keys,
    store_url_is_known,
    url_is_known,
    write_skip_urls_file,
)


class KnownJobUrlsTests(unittest.TestCase):
    def test_keys_from_jobs_keeps_listing_url_when_owned_urls_exist(self) -> None:
        """Incremental skip keys must include Indeed/Built In listing URLs."""
        keys = _keys_from_jobs(
            [
                {
                    "id": "x",
                    "job_url": "https://www.indeed.com/viewjob?jk=deadbeefcafebabe",
                    "apply_url": "https://boards.greenhouse.io/acme/jobs/42",
                    "source_url": "https://www.indeed.com/viewjob?jk=deadbeefcafebabe",
                    "posting_key": "greenhouse.io:42",
                }
            ]
        )
        self.assertTrue(
            url_is_known("https://www.indeed.com/viewjob?jk=deadbeefcafebabe", keys)
        )
        self.assertTrue(
            url_is_known("https://boards.greenhouse.io/acme/jobs/42", keys)
        )
        self.assertIn("posting:greenhouse.io:42", keys)

    def test_url_is_known_normalizes(self) -> None:
        known = {"https://boards.greenhouse.io/acme/jobs/1"}
        self.assertTrue(
            url_is_known("https://boards.greenhouse.io/acme/jobs/1?utm_source=x", known)
        )
        self.assertFalse(url_is_known("https://boards.greenhouse.io/acme/jobs/2", known))

    def test_load_from_jobs_and_listings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            jobs = td_path / "jobs.json"
            jobs.write_text(json.dumps({
                "jobs": [{
                    "id": "a",
                    "job_url": "https://jobs.lever.co/acme/abc",
                    "apply_url": "https://jobs.lever.co/acme/abc/apply",
                    "alternate_urls": ["https://www.indeed.com/viewjob?jk=1"],
                    "posting_key": "lever.co:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                }]
            }))
            listing = td_path / "listing.json"
            listing.write_text(json.dumps([{
                "job_url": "https://builtin.com/job/foo/123",
                "title": "ML Engineer",
            }]))
            keys = load_known_url_keys(
                jobs_path=jobs,
                extra_listing_paths=[listing],
                include_blocked=False,
            )
            self.assertTrue(url_is_known("https://jobs.lever.co/acme/abc", keys))
            self.assertTrue(url_is_known("https://builtin.com/job/foo/123", keys))
            self.assertIn(
                "posting:lever.co:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", keys
            )
            out = td_path / "skip.json"
            write_skip_urls_file(out, keys)
            loaded = load_skip_urls_file(out)
            self.assertEqual(keys, loaded)

    def test_filter_out_known_listings(self) -> None:
        known = {"https://remoteok.com/remote-jobs/1"}
        rows = [
            {"job_url": "https://remoteok.com/remote-jobs/1", "title": "Old"},
            {"job_url": "https://remoteok.com/remote-jobs/2", "title": "New"},
        ]
        kept, skipped = filter_out_known_listings(rows, known)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["title"], "New")

    def test_load_jobs_url_keys_prefers_sqlite_store(self) -> None:
        """When jobs_db is active, skip keys come from locked read — not stale JSON."""
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            db_path = td_path / "jobs.db"
            stale_json = td_path / "jobs.json"
            stale_json.write_text(json.dumps({
                "jobs": [{
                    "id": "stale",
                    "job_url": "https://example.com/stale-only",
                }]
            }))
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs_file = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db_path)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = stale_json
                jobs_db.init_db(db_path)
                jobs_db.upsert_job(
                    {
                        "id": "live",
                        "company": "Acme",
                        "title": "ML Engineer",
                        "status": "discovered",
                        "job_url": "https://boards.greenhouse.io/acme/jobs/999",
                        "apply_url": "https://boards.greenhouse.io/acme/jobs/999",
                        "posting_key": "greenhouse.io:999",
                    },
                    path=db_path,
                )
                keys = load_jobs_url_keys()  # no jobs_path → store path
                self.assertTrue(
                    url_is_known("https://boards.greenhouse.io/acme/jobs/999", keys)
                )
                self.assertFalse(
                    url_is_known("https://example.com/stale-only", keys)
                )
                self.assertIn("posting:greenhouse.io:999", keys)
                # Explicit JSON path still reads that file (fixture / offline).
                json_keys = load_jobs_url_keys(jobs_path=stale_json)
                self.assertTrue(
                    url_is_known("https://example.com/stale-only", json_keys)
                )
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs_file
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_store_url_is_known_skips_full_hydrate(self) -> None:
        """Skip-URL membership queries url_keys — never load_all_as_dict."""
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            db_path = td_path / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs_file = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db_path)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = td_path / "jobs.json"
                jobs_db.init_db(db_path)
                jobs_db.upsert_job(
                    {
                        "id": "live",
                        "company": "Acme",
                        "title": "ML Engineer",
                        "status": "discovered",
                        "job_url": "https://boards.greenhouse.io/acme/jobs/42",
                        "apply_url": "https://boards.greenhouse.io/acme/jobs/42",
                        "job_description": "huge payload that must not be hydrated",
                    },
                    path=db_path,
                )
                n = rebuild_store_url_keys(path=db_path, include_blocked=False, force=True)
                self.assertGreater(n, 0)
                with mock.patch.object(
                    jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
                ):
                    self.assertTrue(
                        store_url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/42",
                            path=db_path,
                            include_blocked=False,
                        )
                    )
                    self.assertFalse(
                        store_url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/99",
                            path=db_path,
                            include_blocked=False,
                        )
                    )
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs_file
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store


if __name__ == "__main__":
    unittest.main()
