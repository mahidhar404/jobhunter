#!/usr/bin/env python3
"""Skip-URL SQLite membership without hydrating the full jobs store."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import jobs_db  # noqa: E402
import jobs_lock  # noqa: E402
from known_job_urls import (  # noqa: E402
    load_jobs_url_keys,
    store_url_is_known,
)


class JobsDbSkipUrlMembershipTests(unittest.TestCase):
    def test_membership_without_load_all_as_dict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            db_path = td_path / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            try:
                jobs_db.set_db_path(db_path)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_db.init_db(db_path)
                jobs_db.upsert_job(
                    {
                        "id": "live",
                        "company": "Acme",
                        "title": "ML Engineer",
                        "status": "discovered",
                        "job_url": "https://boards.greenhouse.io/acme/jobs/42",
                        "apply_url": "https://boards.greenhouse.io/acme/jobs/42",
                    },
                    path=db_path,
                )
                with mock.patch.object(
                    jobs_db,
                    "load_all_as_dict",
                    side_effect=AssertionError("full hydrate"),
                ):
                    self.assertTrue(
                        store_url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/42?utm=1",
                            path=db_path,
                        )
                    )
                    self.assertTrue(
                        jobs_db.url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/42",
                            path=db_path,
                            include_blocked=False,
                        )
                    )
                    self.assertFalse(
                        jobs_db.url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/999",
                            path=db_path,
                            include_blocked=False,
                        )
                    )
                    keys = load_jobs_url_keys()
                    self.assertIn(
                        "https://boards.greenhouse.io/acme/jobs/42",
                        keys,
                    )
            finally:
                jobs_db.set_db_path(prev_path)
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_readonly_membership_does_not_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            db_path = td_path / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db_path)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = td_path / "jobs.json"
                jobs_db.init_db(db_path)
                jobs_db.ensure_url_keys_schema(path=db_path)
                with mock.patch(
                    "known_job_urls.rebuild_store_url_keys",
                    side_effect=AssertionError("readonly rebuild"),
                ):
                    self.assertFalse(
                        store_url_is_known(
                            "https://boards.greenhouse.io/acme/jobs/1",
                            path=db_path,
                            readonly=True,
                            include_blocked=False,
                        )
                    )
                    keys = load_jobs_url_keys(readonly=True)
                    self.assertEqual(keys, set())
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store


if __name__ == "__main__":
    unittest.main()
