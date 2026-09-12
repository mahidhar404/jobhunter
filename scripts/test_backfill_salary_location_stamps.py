#!/usr/bin/env python3
"""Dry-run test for backfill_salary_location_stamps."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import backfill_salary_location_stamps as bf  # noqa: E402


class BackfillSalaryLocationTests(unittest.TestCase):
    def test_dry_run_stamps_from_jd_full(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            resumes = root / "resumes"
            job_id = "acme-ml-engineer"
            (resumes / job_id).mkdir(parents=True)
            (resumes / job_id / "jd_full.txt").write_text(
                "Remote, US ML Engineer. Salary: $120k-$150k annually.\n"
                "Build models with PyTorch.",
                encoding="utf-8",
            )
            jobs_path = root / "jobs.json"
            jobs_path.write_text(
                json.dumps({
                    "jobs": [{
                        "id": job_id,
                        "title": "ML Engineer",
                        "location": "Remote, US",
                        "region": "unknown",
                        "salary_min": None,
                        "work_mode": "unknown",
                    }],
                }),
                encoding="utf-8",
            )
            with mock.patch.object(bf, "ROOT", root), mock.patch.object(
                bf, "RESUMES_DIR", resumes
            ), mock.patch.object(bf, "locked_jobs_for_write") as lock_ctx:
                data = json.loads(jobs_path.read_text(encoding="utf-8"))
                lock_ctx.return_value.__enter__ = mock.Mock(return_value=data)
                lock_ctx.return_value.__exit__ = mock.Mock(return_value=False)
                stats = bf.run(dry_run=True, limit=10)
            self.assertEqual(stats["candidates"], 1)
            self.assertEqual(stats["updated"], 1)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
