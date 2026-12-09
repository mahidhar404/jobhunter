#!/usr/bin/env python3
"""Unit tests for scripts/jobs_db.py (temp DB; no real jobs.json writes)."""
from __future__ import annotations

import inspect
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import jobs_db  # noqa: E402
import jobs_lock  # noqa: E402


class JobsDbTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "jobs.db"
        self.json_path = Path(self._tmpdir.name) / "jobs.json"
        jobs_db.set_db_path(self.db_path)
        self._prev_store = os.environ.get("JOBS_STORE")
        self._prev_jobs_file = jobs_lock.JOBS_FILE
        self._prev_lock_file = jobs_lock.LOCK_FILE
        os.environ["JOBS_STORE"] = "sqlite"
        jobs_lock.JOBS_FILE = self.json_path
        jobs_lock.LOCK_FILE = self.json_path.with_suffix(".json.lock")

    def tearDown(self) -> None:
        if self._prev_store is None:
            os.environ.pop("JOBS_STORE", None)
        else:
            os.environ["JOBS_STORE"] = self._prev_store
        jobs_lock.JOBS_FILE = self._prev_jobs_file
        jobs_lock.LOCK_FILE = self._prev_lock_file
        jobs_db.set_db_path(jobs_db.DEFAULT_DB_PATH)
        self._tmpdir.cleanup()

    def test_init_and_empty(self) -> None:
        jobs_db.init_db(self.db_path)
        self.assertTrue(self.db_path.is_file())
        self.assertEqual(jobs_db.job_count(self.db_path), 0)
        self.assertEqual(jobs_db.get_revision(self.db_path), 0)
        self.assertEqual(jobs_db.list_stamps(path=self.db_path), [])

    def test_upsert_get_and_list_stamps(self) -> None:
        jobs_db.init_db(self.db_path)
        job = {
            "id": "acme-ml-engineer",
            "company": "Acme",
            "title": "ML Engineer",
            "status": "discovered",
            "date_posted": "2026-08-01",
            "date_posted_fallback": None,
            "date_posted_source": "source",
            "created_at": "2026-08-01T00:00:00+00:00",
            "updated_at": "2026-08-01T00:00:00+00:00",
            "apply_url": "https://example.com/apply",
            "job_url": "https://example.com/job",
            "source_names": ["greenhouse"],
            "job_description": "Build models.",
        }
        jobs_db.upsert_job(job, path=self.db_path)
        self.assertEqual(jobs_db.job_count(self.db_path), 1)
        got = jobs_db.get_job("acme-ml-engineer", path=self.db_path)
        assert got is not None
        self.assertEqual(got["title"], "ML Engineer")
        self.assertEqual(got["source_names"], ["greenhouse"])
        stamps = jobs_db.list_stamps(path=self.db_path)
        self.assertEqual(len(stamps), 1)
        self.assertEqual(stamps[0]["id"], "acme-ml-engineer")

        job["status"] = "ready"
        job["title"] = "Senior ML Engineer"
        jobs_db.upsert_job(job, path=self.db_path)
        got2 = jobs_db.get_job("acme-ml-engineer", path=self.db_path)
        assert got2 is not None
        self.assertEqual(got2["status"], "ready")
        self.assertEqual(got2["title"], "Senior ML Engineer")
        self.assertEqual(jobs_db.job_count(self.db_path), 1)

    def test_update_job_fields(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "x-1",
                "company": "X",
                "title": "T",
                "status": "discovered",
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            },
            path=self.db_path,
        )
        updated = jobs_db.update_job_fields(
            "x-1",
            {"status": "ready", "date_posted_fallback": "2026-08-02"},
            path=self.db_path,
        )
        assert updated is not None
        self.assertEqual(updated["status"], "ready")
        self.assertEqual(updated["date_posted_fallback"], "2026-08-02")
        self.assertIsNotNone(updated.get("updated_at"))

    def test_import_export_roundtrip(self) -> None:
        payload = {
            "revision": 42,
            "jobs": [
                {
                    "id": "a-1",
                    "company": "A",
                    "title": "One",
                    "status": "discovered",
                    "created_at": "2026-08-01T00:00:00+00:00",
                    "updated_at": "2026-08-01T00:00:00+00:00",
                },
                {
                    "id": "b-2",
                    "company": "B",
                    "title": "Two",
                    "status": "deleted",
                    "created_at": "2026-08-02T00:00:00+00:00",
                    "updated_at": "2026-08-02T00:00:00+00:00",
                },
            ],
        }
        self.json_path.write_text(json.dumps(payload), encoding="utf-8")
        stats = jobs_db.import_from_jobs_json(self.json_path, path=self.db_path)
        self.assertEqual(stats["imported"], 2)
        self.assertEqual(jobs_db.job_count(self.db_path), 2)
        self.assertEqual(jobs_db.get_revision(self.db_path), 42)

        out = Path(self._tmpdir.name) / "out.json"
        exp = jobs_db.export_to_jobs_json(out, path=self.db_path)
        self.assertEqual(exp["exported"], 2)
        loaded = json.loads(out.read_text(encoding="utf-8"))
        ids = {j["id"] for j in loaded["jobs"]}
        self.assertEqual(ids, {"a-1", "b-2"})
        self.assertEqual(loaded["revision"], 42)

    def test_batch_upsert(self) -> None:
        jobs_db.init_db(self.db_path)
        batch = [
            {
                "id": f"job-{i}",
                "company": "C",
                "title": f"T{i}",
                "status": "discovered",
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            }
            for i in range(25)
        ]
        n = jobs_db.upsert_jobs_batch(batch, path=self.db_path)
        self.assertEqual(n, 25)
        self.assertEqual(jobs_db.job_count(self.db_path), 25)

    def test_locked_jobs_for_write_uses_sqlite(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "lock-1",
                "company": "L",
                "title": "Old",
                "status": "discovered",
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            },
            path=self.db_path,
        )
        self.assertTrue(jobs_db.use_jobs_db(self.db_path))
        with jobs_lock.locked_jobs_for_write() as data:
            job = next(j for j in data["jobs"] if j["id"] == "lock-1")
            job["title"] = "New"
            data["jobs"].append(
                {
                    "id": "lock-2",
                    "company": "L",
                    "title": "Added",
                    "status": "discovered",
                    "created_at": "2026-08-03T00:00:00+00:00",
                    "updated_at": "2026-08-03T00:00:00+00:00",
                }
            )
        self.assertEqual(jobs_db.job_count(self.db_path), 2)
        got = jobs_db.get_job("lock-1", path=self.db_path)
        assert got is not None
        self.assertEqual(got["title"], "New")
        self.assertIsNotNone(jobs_db.get_job("lock-2", path=self.db_path))

    def test_auto_mode_requires_populated_db(self) -> None:
        os.environ["JOBS_STORE"] = "auto"
        jobs_db.init_db(self.db_path)
        self.assertFalse(jobs_db.use_jobs_db(self.db_path))
        jobs_db.upsert_job(
            {
                "id": "auto-1",
                "company": "A",
                "title": "T",
                "status": "discovered",
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            },
            path=self.db_path,
        )
        self.assertTrue(jobs_db.use_jobs_db(self.db_path))

    def test_list_stamps_page_and_sql_counts_readonly(self) -> None:
        jobs_db.init_db(self.db_path)
        for i, status in enumerate(
            ("discovered", "discovered", "applied", "ready_for_review", "deleted")
        ):
            jobs_db.upsert_job(
                {
                    "id": f"q-{i}",
                    "company": "C",
                    "title": f"T{i}",
                    "status": status,
                    "created_at": f"2026-08-0{i + 1}T00:00:00+00:00",
                    "updated_at": f"2026-08-0{i + 1}T00:00:00+00:00",
                },
                path=self.db_path,
            )
        counts = jobs_db.count_jobs_by_queue(
            path=self.db_path, readonly=True, fast=True
        )
        self.assertEqual(counts["open"], 2)
        self.assertEqual(counts["applied"], 1)
        self.assertEqual(counts["ready"], 1)
        self.assertEqual(counts["deleted"], 1)
        page = jobs_db.list_stamps(
            path=self.db_path,
            queue="open",
            limit=1,
            offset=0,
            readonly=True,
            fast=True,
        )
        self.assertEqual(len(page), 1)
        self.assertEqual(page[0]["status"], "discovered")
        self.assertEqual(
            jobs_db.count_stamps(
                path=self.db_path, queue="open", readonly=True, fast=True
            ),
            2,
        )
        got = jobs_db.get_job("q-2", path=self.db_path, readonly=True, fast=True)
        assert got is not None
        self.assertEqual(got["status"], "applied")

    def test_fingerprint_matches_stdlib_canonical(self) -> None:
        job = {
            "id": "fp-1",
            "title": "B",
            "company": "A",
            "ok": True,
            "n": 2,
            "f": 1.5,
            "note": "café",
            "tags": ["b", "a"],
            "meta": {"z": 1, "a": None},
            "alts": [],
        }
        canon = json.dumps(
            job, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        self.assertEqual(jobs_db._fingerprint(job), canon)
        job["tags"].append("c")
        self.assertNotEqual(jobs_db._fingerprint(job), canon)

    def test_apply_rmw_diff_rejects_stale_snapshot(self) -> None:
        """Concurrent writer changing a touched row must not be silently clobbered."""
        jobs_db.init_db(self.db_path)
        job = {
            "id": "race-1",
            "company": "R",
            "title": "Old",
            "status": "discovered",
            "created_at": "2026-08-01T00:00:00+00:00",
            "updated_at": "2026-08-01T00:00:00+00:00",
        }
        jobs_db.upsert_job(job, path=self.db_path)
        before = jobs_db.fingerprint_jobs([job])
        # Concurrent writer updates the row after our snapshot.
        jobs_db.upsert_job({**job, "title": "Concurrent"}, path=self.db_path)
        with self.assertRaises(RuntimeError) as ctx:
            jobs_db.apply_rmw_diff(
                before,
                [{**job, "title": "Stale writer"}],
                path=self.db_path,
            )
        self.assertIn("RMW conflict", str(ctx.exception))
        got = jobs_db.get_job("race-1", path=self.db_path)
        assert got is not None
        self.assertEqual(got["title"], "Concurrent")

    def test_replace_all_jobs_rebuilds_url_keys(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "old",
                "status": "discovered",
                "job_url": "https://boards.greenhouse.io/old/jobs/1",
            },
            path=self.db_path,
        )
        self.assertTrue(
            jobs_db.url_is_known(
                "https://boards.greenhouse.io/old/jobs/1",
                path=self.db_path,
                include_blocked=False,
            )
        )
        jobs_db.replace_all_jobs(
            [
                {
                    "id": "new",
                    "status": "discovered",
                    "job_url": "https://boards.greenhouse.io/new/jobs/2",
                }
            ],
            path=self.db_path,
        )
        self.assertFalse(
            jobs_db.url_is_known(
                "https://boards.greenhouse.io/old/jobs/1",
                path=self.db_path,
                include_blocked=False,
            )
        )
        self.assertTrue(
            jobs_db.url_is_known(
                "https://boards.greenhouse.io/new/jobs/2",
                path=self.db_path,
                include_blocked=False,
            )
        )

    def test_apply_rmw_diff_indexes_url_keys_without_hydrate(self) -> None:
        """Poll merge RMW must add skip keys so new listing URLs are not reingested."""
        jobs_db.init_db(self.db_path)
        seed = {
            "id": "seed",
            "company": "Seed",
            "title": "Old",
            "status": "discovered",
            "job_url": "https://boards.greenhouse.io/seed/jobs/1",
        }
        jobs_db.upsert_job(seed, path=self.db_path)
        before = jobs_db.fingerprint_jobs([seed])
        incoming = {
            "id": "indeed-new",
            "company": "Acme",
            "title": "Data Engineer",
            "status": "discovered",
            "source": "indeed",
            "job_url": "https://www.indeed.com/viewjob?jk=abcdef0123456789",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/99",
        }
        result = jobs_db.apply_rmw_diff(
            before,
            [seed, incoming],
            path=self.db_path,
        )
        self.assertEqual(result["upserted"], 1)
        with mock.patch.object(
            jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
        ):
            self.assertTrue(
                jobs_db.url_is_known(
                    "https://www.indeed.com/viewjob?jk=abcdef0123456789",
                    path=self.db_path,
                    include_blocked=False,
                )
            )
            self.assertTrue(
                jobs_db.has_any_url_key(
                    ["https://boards.greenhouse.io/acme/jobs/99"],
                    path=self.db_path,
                )
            )

    def test_list_stamps_status_limit_skips_other_statuses(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "open-1",
                "status": "discovered",
                "created_at": "2026-08-02T00:00:00+00:00",
                "updated_at": "2026-08-02T00:00:00+00:00",
            },
            path=self.db_path,
        )
        jobs_db.upsert_job(
            {
                "id": "del-1",
                "status": "deleted",
                "created_at": "2026-08-03T00:00:00+00:00",
                "updated_at": "2026-08-03T00:00:00+00:00",
            },
            path=self.db_path,
        )
        stamps = jobs_db.list_stamps(
            path=self.db_path, status="discovered", limit=80
        )
        self.assertEqual([j["id"] for j in stamps], ["open-1"])
        hist = jobs_db.count_by_status(path=self.db_path)
        self.assertEqual(hist.get("discovered"), 1)
        self.assertEqual(hist.get("deleted"), 1)
        rev_src = inspect.getsource(jobs_db.get_revision)
        self.assertIn("connect_readonly_hot", rev_src)
        self.assertNotIn("busy_timeout=60000", rev_src)

    def test_list_deleted_slim_uses_column_status_not_body(self) -> None:
        """Quarantine split: column deleted, body discovered, blank reason."""
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "split-no-reason",
                "company": "Fixture Co",
                "title": "Fixture Role",
                "status": "discovered",
                "apply_url": "https://example.com/split",
                "created_at": "2026-09-10T00:00:00+00:00",
                "updated_at": "2026-09-10T00:00:00+00:00",
                "description": "x" * 5000,
            },
            path=self.db_path,
        )
        jobs_db.upsert_job(
            {
                "id": "keep-easy",
                "status": "deleted",
                "deleted_reason": "easy_apply",
                "apply_url": "https://example.com/easy",
                "created_at": "2026-09-10T00:00:00+00:00",
                "updated_at": "2026-09-10T00:00:00+00:00",
            },
            path=self.db_path,
        )
        with jobs_db.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE jobs SET status = 'deleted' WHERE id = ?",
                ("split-no-reason",),
            )
        slim = jobs_db.list_deleted_slim_jobs(path=self.db_path)
        by_id = {j["id"]: j for j in slim}
        self.assertEqual(by_id["split-no-reason"]["status"], "deleted")
        self.assertNotIn("deleted_reason", by_id["split-no-reason"])
        self.assertNotIn("description", by_id["split-no-reason"])
        self.assertEqual(by_id["keep-easy"]["deleted_reason"], "easy_apply")
        body = jobs_db.get_job("split-no-reason", path=self.db_path)
        assert body is not None
        self.assertEqual(body["status"], "discovered")
        n = jobs_db.delete_jobs_by_ids(["split-no-reason"], path=self.db_path)
        self.assertEqual(n, 1)
        self.assertIsNone(jobs_db.get_job("split-no-reason", path=self.db_path))
        self.assertIsNotNone(jobs_db.get_job("keep-easy", path=self.db_path))

    def test_url_keys_and_open_newest_skip_full_hydrate(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "new",
                "status": "discovered",
                "title": "New",
                "company": "Acme",
                "created_at": "2026-09-22T00:00:00+00:00",
                "job_url": "https://boards.greenhouse.io/acme/jobs/1",
                "apply_url": "https://www.adzuna.com/details/1",
                "unresolved_apply_url": True,
            },
            path=self.db_path,
        )
        jobs_db.upsert_job(
            {
                "id": "old",
                "status": "discovered",
                "title": "Old",
                "company": "Beta",
                "created_at": "2026-08-01T00:00:00+00:00",
                "job_url": "https://boards.greenhouse.io/beta/jobs/2",
                "apply_url": "https://builtin.com/job/x/2",
                "unresolved_apply_url": True,
            },
            path=self.db_path,
        )
        jobs_db.upsert_job(
            {
                "id": "li",
                "status": "discovered",
                "title": "LI",
                "company": "Gamma",
                "created_at": "2026-09-23T00:00:00+00:00",
                "job_url": "https://www.linkedin.com/jobs/view/9",
                "apply_url": "https://www.linkedin.com/jobs/view/9",
            },
            path=self.db_path,
        )
        newest = jobs_db.list_open_jobs_newest(path=self.db_path, limit=1, readonly=True)
        self.assertEqual([j["id"] for j in newest], ["li"])
        unresolved = jobs_db.list_open_jobs_newest(
            path=self.db_path,
            limit=10,
            readonly=True,
            unresolved_only=True,
        )
        self.assertEqual([j["id"] for j in unresolved], ["li", "new", "old"])
        no_li = jobs_db.list_open_jobs_newest(
            path=self.db_path,
            limit=10,
            readonly=True,
            unresolved_only=True,
            exclude_linkedin=True,
        )
        self.assertEqual([j["id"] for j in no_li], ["new", "old"])
        self.assertEqual(jobs_db.count_open_linkedin_estimate(path=self.db_path), 1)
        jobs_db.upsert_job(
            {
                "id": "li-ok",
                "status": "discovered",
                "title": "Resolved shell",
                "company": "Gamma",
                "created_at": "2026-09-22T00:00:00+00:00",
                "job_url": "https://www.linkedin.com/jobs/view/10",
                "apply_url": "https://www.linkedin.com/jobs/view/10",
                "apply_resolve_status": "ok",
            },
            path=self.db_path,
        )
        self.assertEqual(jobs_db.count_open_linkedin_estimate(path=self.db_path), 1)
        jobs_db.upsert_job(
            {
                "id": "done",
                "status": "discovered",
                "title": "Done",
                "company": "Done",
                "created_at": "2026-09-21T00:00:00+00:00",
                "apply_url": "https://www.adzuna.com/details/done",
                "apply_resolve_status": "ok",
            },
            path=self.db_path,
        )
        self.assertEqual(
            jobs_db.count_open_unresolved_estimate(path=self.db_path), 3
        )
        unresolved2 = jobs_db.list_open_jobs_newest(
            path=self.db_path,
            limit=10,
            readonly=True,
            unresolved_only=True,
        )
        self.assertEqual([j["id"] for j in unresolved2], ["li", "new", "old"])
        jobs_db.ensure_url_keys_schema(path=self.db_path)
        jobs_db.insert_url_keys(
            ["https://boards.greenhouse.io/acme/jobs/1"], path=self.db_path
        )
        self.assertTrue(
            jobs_db.has_any_url_key(
                ["https://boards.greenhouse.io/acme/jobs/1"], path=self.db_path
            )
        )
        self.assertFalse(
            jobs_db.has_any_url_key(["https://example.com/missing"], path=self.db_path)
        )
        self.assertGreaterEqual(
            jobs_db.count_open_unresolved_estimate(path=self.db_path), 1
        )

    def test_insert_url_keys_commits_once_per_call(self) -> None:
        # Per-key autocommit fsynced the WAL once per key (Pi SD wear).
        jobs_db.init_db(self.db_path)
        jobs_db.ensure_url_keys_schema(path=self.db_path)
        keys = [f"https://boards.greenhouse.io/acme/jobs/{i}" for i in range(600)]
        holder = sqlite3.connect(str(self.db_path))
        try:
            holder.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.assertEqual(jobs_db.insert_url_keys(keys, path=self.db_path), 600)
            _busy, wal_frames, _done = holder.execute(
                "PRAGMA wal_checkpoint(PASSIVE)"
            ).fetchone()
        finally:
            holder.close()
        self.assertLess(wal_frames, 50)
        self.assertEqual(jobs_db.url_keys_count(path=self.db_path), 600)
        self.assertEqual(jobs_db.sqlite_synchronous_mode(), "FULL")

    def test_list_chips_skip_full_blob_parse(self) -> None:
        jobs_db.init_db(self.db_path)
        blob = "x" * 8000
        jobs_db.upsert_job(
            {
                "id": "chip-1",
                "company": "Acme",
                "title": "ML Engineer",
                "status": "discovered",
                "location": "Remote, US",
                "work_mode": "remote",
                "min_yoe": 3,
                "clearance": False,
                "jd_incomplete": False,
                "job_description": "Build models. " + blob,
                "qa_log": [{"q": blob}],
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            },
            path=self.db_path,
        )
        chips = jobs_db.list_stamps(
            path=self.db_path, chips_only=True, readonly=True, fast=True
        )
        self.assertEqual(len(chips), 1)
        row = chips[0]
        self.assertEqual(row["title"], "ML Engineer")
        self.assertEqual(row["work_mode"], "remote")
        self.assertEqual(row["min_yoe"], 3)
        self.assertNotIn("qa_log", row)
        self.assertLess(len(row.get("job_description") or ""), 2500)
        full = jobs_db.get_job("chip-1", path=self.db_path)
        assert full is not None
        self.assertEqual(len(full["qa_log"]), 1)
        self.assertGreater(len(full["job_description"]), 8000)

    def test_search_index_updates_on_write_and_scans_when_cold(self) -> None:
        jobs_db.init_db(self.db_path)
        jobs_db.upsert_job(
            {
                "id": "search-1",
                "company": "Acme",
                "title": "Staff Analyst",
                "status": "discovered",
                "job_description": "Needs a unique-zephyr-token in the preview",
                "created_at": "2026-08-01T00:00:00+00:00",
            },
            path=self.db_path,
        )
        warm = jobs_db.search_preview_tokens(
            ["zephyr"], timeout_s=2.5, limit=100, path=self.db_path
        )
        assert warm is not None
        self.assertEqual(warm["zephyr"], ["search-1"])
        with jobs_db.connect(self.db_path) as conn:
            conn.execute("DELETE FROM job_search")
            conn.execute("DELETE FROM job_search_fts")
        cold = jobs_db.search_preview_tokens(
            ["zephyr"], timeout_s=2.5, limit=100, path=self.db_path
        )
        self.assertIsNone(cold)

    def test_search_preview_caps_ids_per_token(self) -> None:
        jobs_db.init_db(self.db_path)
        for i in range(6):
            jobs_db.upsert_job(
                {
                    "id": f"cap-{i}",
                    "company": "Acme",
                    "title": "unique-cap-token role",
                    "status": "discovered",
                    "job_description": "unique-cap-token in the preview",
                    "created_at": "2026-08-01T00:00:00+00:00",
                },
                path=self.db_path,
            )
        hits = jobs_db.search_preview_tokens(
            ["unique-cap-token"], timeout_s=2.5, limit=2, path=self.db_path
        )
        assert hits is not None
        self.assertEqual(len(hits["unique-cap-token"]), 2)

    def test_default_safety_pragmas_full_sync_and_no_mmap(self) -> None:
        jobs_db.init_db(self.db_path)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_SQLITE_SYNCHRONOUS", None)
            os.environ.pop("JOBHUNTER_SQLITE_MMAP_BYTES", None)
            with jobs_db.connect(self.db_path) as conn:
                jm = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
                sync = int(conn.execute("PRAGMA synchronous").fetchone()[0])
                mmap = int(conn.execute("PRAGMA mmap_size").fetchone()[0])
                fk = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
            with jobs_db.connect_readonly(self.db_path) as ro_conn:
                ro_mmap = int(ro_conn.execute("PRAGMA mmap_size").fetchone()[0])
                ro_qonly = int(ro_conn.execute("PRAGMA query_only").fetchone()[0])
        self.assertEqual(jm, "wal")
        self.assertEqual(sync, 2)  # FULL
        self.assertEqual(mmap, 0)
        self.assertEqual(fk, 1)
        self.assertEqual(ro_mmap, 0)
        self.assertEqual(ro_qonly, 1)

    def test_synchronous_env_override_rejects_off(self) -> None:
        jobs_db.init_db(self.db_path)
        for bad in ("OFF", "off", "0", "bogus", ""):
            with mock.patch.dict(
                os.environ, {"JOBHUNTER_SQLITE_SYNCHRONOUS": bad}, clear=False
            ):
                self.assertEqual(jobs_db.sqlite_synchronous_mode(), "FULL")
                with jobs_db.connect(self.db_path) as conn:
                    self.assertEqual(
                        int(conn.execute("PRAGMA synchronous").fetchone()[0]), 2
                    )
        with mock.patch.dict(
            os.environ, {"JOBHUNTER_SQLITE_SYNCHRONOUS": "normal"}, clear=False
        ):
            self.assertEqual(jobs_db.sqlite_synchronous_mode(), "NORMAL")
            with jobs_db.connect(self.db_path) as conn:
                self.assertEqual(
                    int(conn.execute("PRAGMA synchronous").fetchone()[0]), 1
                )
        with mock.patch.dict(
            os.environ, {"JOBHUNTER_SQLITE_SYNCHRONOUS": "EXTRA"}, clear=False
        ):
            self.assertEqual(jobs_db.sqlite_synchronous_mode(), "EXTRA")
            with jobs_db.connect(self.db_path) as conn:
                self.assertEqual(
                    int(conn.execute("PRAGMA synchronous").fetchone()[0]), 3
                )

    def test_mmap_env_override(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_SQLITE_MMAP_BYTES", None)
            self.assertEqual(jobs_db.sqlite_mmap_bytes(), 0)
        for bad in ("-1", "abc", ""):
            with mock.patch.dict(
                os.environ, {"JOBHUNTER_SQLITE_MMAP_BYTES": bad}, clear=False
            ):
                self.assertEqual(jobs_db.sqlite_mmap_bytes(), 0)
        with mock.patch.dict(
            os.environ, {"JOBHUNTER_SQLITE_MMAP_BYTES": "16777216"}, clear=False
        ):
            self.assertEqual(jobs_db.sqlite_mmap_bytes(), 16777216)


if __name__ == "__main__":
    unittest.main()
