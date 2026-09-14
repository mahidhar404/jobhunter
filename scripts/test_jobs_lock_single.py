#!/usr/bin/env python3
"""Single-row RMW must not call load_all_as_dict (Discover RAM residual)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


class LockedJobForWriteTests(unittest.TestCase):
    def test_sqlite_path_loads_one_row_only(self) -> None:
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "jobs.db"
            jobs_db.init_db(db)
            jobs_db.upsert_job(
                {
                    "id": "j1",
                    "status": "discovered",
                    "title": "ML Eng",
                    "company": "Acme",
                },
                path=db,
            )
            jobs_db.upsert_job(
                {
                    "id": "j2",
                    "status": "discovered",
                    "title": "DE",
                    "company": "Beta",
                },
                path=db,
            )
            with mock.patch.object(jobs_lock, "use_jobs_db", return_value=True), mock.patch.object(
                jobs_lock, "_jobs_db", return_value=jobs_db
            ), mock.patch.object(
                jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
            ), mock.patch.object(jobs_db, "_db_path", db), mock.patch.dict(
                "os.environ", {"JOBS_STORE": "sqlite"}
            ):
                # Point module path used by get_job/upsert.
                jobs_db._db_path = db  # noqa: SLF001
                with jobs_lock.locked_job_for_write("j1") as job:
                    self.assertIsNotNone(job)
                    assert job is not None
                    self.assertEqual(job["id"], "j1")
                    job["title"] = "ML Engineer"
                got = jobs_db.get_job("j1", path=db)
                self.assertEqual(got["title"], "ML Engineer")
                self.assertEqual(jobs_db.get_job("j2", path=db)["title"], "DE")


if __name__ == "__main__":
    unittest.main()
