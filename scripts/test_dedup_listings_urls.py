#!/usr/bin/env python3
"""Unit tests for load_existing_job_urls SQLite streaming path."""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent))

from dedup_listings import (
    load_existing_job_urls,
    punch_existing_url_cache_after_merge,
    url_columns_fingerprint,
)
from known_job_urls import add_url_keys
from posting_identity import owned_job_urls


def _expected_from_rows(rows: list[dict]) -> set[str]:
    out: set[str] = set()
    for job in rows:
        urls = owned_job_urls(job)
        if not urls:
            for f in ("job_url", "apply_url", "source_url"):
                if job.get(f):
                    urls.append(job[f])
            for u in job.get("alternate_urls") or []:
                if u:
                    urls.append(u)
        for u in urls:
            add_url_keys(out, u)
    return out


class TestLoadExistingJobUrlsSqlite(unittest.TestCase):
    def setUp(self) -> None:
        from dedup_listings import clear_existing_url_cache

        clear_existing_url_cache()

    def tearDown(self) -> None:
        from dedup_listings import clear_existing_url_cache

        clear_existing_url_cache()

    def test_streams_url_columns_without_locked_read(self):
        row_a = {
            "job_url": "https://boards.greenhouse.io/acme/jobs/111",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/111",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "boards.greenhouse.io/acme/jobs/111",
        }
        row_b = {
            "job_url": (
                "https://jobs.ashbyhq.com/g2i/"
                "11111111-1111-1111-1111-111111111111"
            ),
            "apply_url": (
                "https://jobs.ashbyhq.com/g2i/"
                "11111111-1111-1111-1111-111111111111/application"
            ),
            "source_url": "",
            "alternate_urls": [
                "https://jobs.ashbyhq.com/g2i/"
                "22222222-2222-2222-2222-222222222222",
            ],
            "posting_key": (
                "jobs.ashbyhq.com:11111111-1111-1111-1111-111111111111"
            ),
        }
        rows = [row_a, row_b]
        expected = _expected_from_rows(rows)

        mock_locked = MagicMock()
        mock_locked.side_effect = AssertionError("locked_jobs_for_read must not be called")

        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch(
                "jobs_db.iter_job_url_columns",
                return_value=iter(rows),
            ):
                with patch("jobs_db.get_revision", return_value=3):
                    with patch("jobs_lock.locked_jobs_for_read", mock_locked):
                        result = load_existing_job_urls()

        self.assertEqual(result, expected)
        self.assertNotIn(
            "22222222-2222-2222-2222-222222222222",
            " ".join(result),
        )
        mock_locked.assert_not_called()

    def test_stores_url_set_when_revision_drifts_during_scan_but_gen_unchanged(
        self,
    ) -> None:
        rows = [{
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }]
        calls = {"n": 0}
        rev = {"n": 10}
        gen = {"n": 23}

        def _iter(**_kwargs):
            calls["n"] += 1
            rev["n"] = 11
            return iter(rows)

        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch(
                        "jobs_db.get_url_generation",
                        side_effect=lambda: gen["n"],
                    ):
                        with patch(
                            "jobs_db.ensure_url_generation_initialized",
                            return_value=gen["n"],
                        ):
                            started = time.perf_counter()
                            first = load_existing_job_urls()
                            first_elapsed = time.perf_counter() - started
                            self.assertEqual(calls["n"], 1)
                            calls["n"] = 0
                            started = time.perf_counter()
                            second = load_existing_job_urls()
                            second_elapsed = time.perf_counter() - started
        self.assertIs(second, first)
        self.assertEqual(calls["n"], 0)
        self.assertLess(second_elapsed, 0.05)

    def test_reuses_url_set_when_url_generation_unchanged(self) -> None:
        rows = [{
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }]
        calls = {"n": 0}

        def _iter(**_kwargs):
            calls["n"] += 1
            return iter(rows)

        gen = {"n": 7}
        rev = {"n": 4}
        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch(
                        "jobs_db.get_url_generation",
                        side_effect=lambda: gen["n"],
                    ):
                        first = load_existing_job_urls()
                        second = load_existing_job_urls()
                        self.assertIs(first, second)
                        self.assertEqual(calls["n"], 1)
                        rev["n"] = 5
                        third = load_existing_job_urls()
                        self.assertEqual(calls["n"], 1)
                        self.assertIs(third, first)

    def test_reuses_url_set_when_revision_changes_but_rows_match(self) -> None:
        rows = [{
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }]
        calls = {"n": 0}

        def _iter(**_kwargs):
            calls["n"] += 1
            return iter(rows)

        rev = {"n": 4}
        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch("jobs_db.get_url_generation", return_value=None):
                        first = load_existing_job_urls()
                        second = load_existing_job_urls()
                        self.assertIs(first, second)
                        self.assertEqual(calls["n"], 1)
                        rev["n"] = 5
                        third = load_existing_job_urls()
                        # Fingerprint pass only — the derived set is the same object.
                        self.assertEqual(calls["n"], 2)
                        self.assertIs(third, first)

    def test_rescans_when_url_rows_change(self) -> None:
        row_a = {
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_b = {
            "job_url": "https://example.com/jobs/2",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        rows = {"cur": [row_a]}
        calls = {"n": 0}

        def _iter(**_kwargs):
            calls["n"] += 1
            return iter(rows["cur"])

        rev = {"n": 1}
        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch("jobs_db.get_url_generation", return_value=None):
                        with patch(
                            "jobs_db.ensure_url_generation_initialized",
                            return_value=None,
                        ):
                            first = load_existing_job_urls()
                            self.assertEqual(calls["n"], 1)
                            rev["n"] = 2
                            rows["cur"] = [row_b]
                            second = load_existing_job_urls()
                            # Fingerprint mismatch, then a full derive.
                            self.assertEqual(calls["n"], 3)
                            self.assertNotEqual(first, second)
                            self.assertTrue(
                                any("example.com/jobs/2" in k for k in second)
                            )

    def test_punch_skips_column_hash_when_generation_set(self) -> None:
        row_a = {
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_b = {
            "id": "job-new",
            "job_url": "https://example.com/jobs/gen-punch",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        rows = {"all": [row_a]}
        iter_calls = {"n": 0}

        def _iter(**_kwargs):
            iter_calls["n"] += 1
            return iter(rows["all"])

        rev = {"n": 20}
        gen = {"n": 5}
        fp_mock = MagicMock(side_effect=AssertionError("must not fingerprint"))
        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch(
                        "jobs_db.get_url_generation",
                        side_effect=lambda: gen["n"],
                    ):
                        load_existing_job_urls()
                        iter_calls["n"] = 0
                        t0 = time.perf_counter()
                        with patch(
                            "dedup_listings._fingerprint_url_columns",
                            fp_mock,
                        ):
                            punch_existing_url_cache_after_merge(21, [row_b])
                        elapsed = time.perf_counter() - t0
        fp_mock.assert_not_called()
        self.assertEqual(iter_calls["n"], 0)
        self.assertLess(elapsed, 0.05)
        from dedup_listings import _URL_GEN_PUNCH_FP, _existing_url_cache

        self.assertIsNotNone(_existing_url_cache)
        assert _existing_url_cache is not None
        self.assertEqual(_existing_url_cache[2], _URL_GEN_PUNCH_FP)

    def test_punch_after_insert_matches_full_set_without_rescan(self) -> None:
        row_a = {
            "job_url": "https://example.com/jobs/1",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_b = {
            "id": "job-new",
            "job_url": "https://example.com/jobs/99",
            "apply_url": "",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        rows = {"all": [row_a]}
        calls = {"n": 0}

        def _iter(**_kwargs):
            calls["n"] += 1
            return iter(rows["all"])

        rev = {"n": 8}
        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch("jobs_db.get_url_generation", return_value=None):
                        first = load_existing_job_urls()
                        self.assertEqual(calls["n"], 1)
                        rows["all"].append(
                            {
                                "job_url": row_b["job_url"],
                                "apply_url": "",
                                "source_url": "",
                                "alternate_urls": [],
                                "posting_key": "",
                            }
                        )
                        with patch(
                            "dedup_listings._fingerprint_url_columns",
                            return_value="deadbeef",
                        ):
                            rev["n"] = 9
                            punch_existing_url_cache_after_merge(9, [row_b])
                        calls["n"] = 0
                        started = time.perf_counter()
                        second = load_existing_job_urls()
                        elapsed = time.perf_counter() - started
        expected = _expected_from_rows([row_a, row_b])
        self.assertEqual(second, expected)
        self.assertEqual(calls["n"], 0)
        self.assertLess(elapsed, 0.05)

    def test_splice_edit_delete_matches_full_set_without_rescan(self) -> None:
        shared = "https://example.com/jobs/shared"
        row_keep = {
            "id": "job-keep",
            "job_url": shared,
            "apply_url": shared,
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_edit = {
            "id": "job-edit",
            "job_url": "https://example.com/jobs/edit-old",
            "apply_url": "https://example.com/jobs/edit-old",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_del = {
            "id": "job-del",
            "job_url": "https://example.com/jobs/del-only",
            "apply_url": "https://example.com/jobs/del-only",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        rows = {"all": [row_keep, row_edit, row_del]}
        calls = {"n": 0}

        def _iter(**_kwargs):
            calls["n"] += 1
            slim = [
                {
                    "job_url": r["job_url"],
                    "apply_url": r["apply_url"],
                    "source_url": r.get("source_url") or "",
                    "alternate_urls": r.get("alternate_urls") or [],
                    "posting_key": r.get("posting_key") or "",
                }
                for r in rows["all"]
            ]
            return iter(slim)

        rev = {"n": 3}
        gen = {"n": 11}
        edit_new = dict(row_edit)
        edit_new["apply_url"] = "https://example.com/jobs/edit-new"
        rows["after"] = [row_keep, edit_new]

        with patch("jobs_lock.use_jobs_db", return_value=True):
            with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                with patch("jobs_db.get_revision", side_effect=lambda: rev["n"]):
                    with patch(
                        "jobs_db.get_url_generation",
                        side_effect=lambda: gen["n"],
                    ):
                        first = load_existing_job_urls()
                        self.assertEqual(calls["n"], 1)
                        with patch(
                            "dedup_listings._fingerprint_url_columns",
                            return_value="splicefp",
                        ):
                            punch_existing_url_cache_after_merge(
                                4,
                                [],
                                removed_jobs=[row_edit, row_del],
                                updated_url_jobs=[edit_new],
                                deleted_ids={"job-del"},
                            )
                        calls["n"] = 0
                        rows["all"] = rows["after"]
                        rev["n"] = 4
                        started = time.perf_counter()
                        second = load_existing_job_urls()
                        elapsed = time.perf_counter() - started
                        truth = set()
                        for r in rows["after"]:
                            for k in _expected_from_rows([r]):
                                truth.add(k)
        self.assertEqual(second, truth)
        self.assertEqual(calls["n"], 0)
        self.assertLess(elapsed, 0.05)

    def test_shared_url_remains_when_one_job_deleted(self) -> None:
        shared = "https://example.com/jobs/twin"
        row_a = {
            "id": "job-a",
            "job_url": shared,
            "apply_url": shared,
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        row_b = dict(row_a)
        row_b["id"] = "job-b"
        keys = _expected_from_rows([row_a])
        with patch("jobs_db.iter_jobs_sharing_raw_urls", return_value=iter([row_a])):
            from dedup_listings import _derive_job_url_keys, _splice_remove_job_keys

            cache: set[str] = set(keys)
            _splice_remove_job_keys(
                cache,
                [row_b],
                deleted_ids={"job-b"},
            )
            self.assertEqual(cache, keys)

    def test_url_fingerprint_detects_apply_url_change(self) -> None:
        a = {
            "job_url": "https://example.com/1",
            "apply_url": "https://example.com/apply/1",
            "source_url": "",
            "alternate_urls": [],
            "posting_key": "",
        }
        b = dict(a)
        b["apply_url"] = "https://example.com/apply/2"
        self.assertNotEqual(url_columns_fingerprint(a), url_columns_fingerprint(b))


    def test_replays_url_gen_events_without_column_scan(self) -> None:
        import os
        import tempfile

        import jobs_db

        from dedup_listings import clear_existing_url_cache

        clear_existing_url_cache()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "jobs.db"
            os.environ["JOBS_STORE"] = "sqlite"
            jobs_db.init_db(db_path)
            jobs_db.ensure_url_generation_initialized(path=db_path)
            job_a = {
                "id": "job-a",
                "company": "Co",
                "title": "T",
                "status": "open",
                "date_posted": "2026-01-01",
                "date_posted_fallback": None,
                "date_posted_source": "s",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-01-01T00:00:00+00:00",
                "apply_url": "https://example.com/jobs/a",
                "job_url": "https://example.com/jobs/a",
                "source_names": [],
                "job_description": "d",
            }
            jobs_db.upsert_job(job_a, path=db_path)
            prev_path = jobs_db.DEFAULT_DB_PATH
            jobs_db.set_db_path(db_path)
            try:
                calls = {"n": 0}

                def _iter(**_kwargs):
                    calls["n"] += 1
                    return iter(
                        [
                            {
                                "job_url": job_a["job_url"],
                                "apply_url": job_a["apply_url"],
                                "source_url": "",
                                "alternate_urls": [],
                                "posting_key": "",
                            }
                        ]
                    )

                with patch("jobs_lock.use_jobs_db", return_value=True):
                    with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                        first = load_existing_job_urls()
                self.assertEqual(calls["n"], 1)
                jobs_db.update_job_fields(
                    "job-a",
                    {"apply_url": "https://example.com/jobs/b"},
                    path=db_path,
                )
                job_b = dict(job_a)
                job_b["apply_url"] = "https://example.com/jobs/b"
                calls["n"] = 0
                with patch("jobs_lock.use_jobs_db", return_value=True):
                    with patch("jobs_db.iter_job_url_columns", side_effect=_iter):
                        started = time.perf_counter()
                        second = load_existing_job_urls()
                        elapsed = time.perf_counter() - started
                self.assertEqual(calls["n"], 0)
                self.assertLess(elapsed, 0.05)
                expected = _expected_from_rows(
                    [
                        {
                            "job_url": job_b["job_url"],
                            "apply_url": job_b["apply_url"],
                            "source_url": "",
                            "alternate_urls": [],
                            "posting_key": "",
                        }
                    ]
                )
                self.assertEqual(second, expected)
            finally:
                jobs_db.set_db_path(prev_path)


if __name__ == "__main__":
    unittest.main()