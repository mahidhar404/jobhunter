#!/usr/bin/env python3
"""Discovery merge on SQLite must not hydrate every job description."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import jobs_db  # noqa: E402
from dedup_jobs import soft_link_exact_title_peers  # noqa: E402
import write_discovered_jobs as wdj  # noqa: E402


class SlimMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "jobs.db"
        jobs_db.set_db_path(self.db_path)
        jobs_db.init_db()
        self._prev = os.environ.get("JOBS_STORE")
        os.environ["JOBS_STORE"] = "sqlite"
        self.kept = "KEEP THIS DESCRIPTION " * 40
        jobs_db.upsert_jobs_batch(
            [
                {
                    "id": "untouched",
                    "company": "Keep Co",
                    "title": "Stay",
                    "status": "discovered",
                    "apply_url": "https://example.com/untouched",
                    "job_url": "https://example.com/untouched",
                    "job_description": self.kept,
                    "created_at": "2026-01-01T00:00:00+00:00",
                },
                {
                    "id": "match-me",
                    "company": "Acme",
                    "title": "Engineer",
                    "status": "discovered",
                    "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
                    "job_url": "https://boards.greenhouse.io/acme/jobs/1",
                    "job_description": "short preview",
                    "created_at": "2026-01-02T00:00:00+00:00",
                },
            ]
        )

    def tearDown(self) -> None:
        if self._prev is None:
            os.environ.pop("JOBS_STORE", None)
        else:
            os.environ["JOBS_STORE"] = self._prev
        self._tmpdir.cleanup()

    def test_resident_warm_path_skips_reload_and_matches_cold(self) -> None:
        wdj.clear_merge_resident()
        _prep_defaults = {
            "location": "Remote",
            "full_description": "",
            "prune_reason": None,
            "enriched": {},
            "date_posted": None,
            "date_posted_fallback": None,
            "work_mode": None,
            "wm_fb": None,
            "sal": None,
            "sal_fb": None,
            "inr": None,
            "tags": {
                "clearance": None,
                "us_person": None,
                "staffing_agency": False,
                "c2c": False,
            },
            "skill_tags": [],
            "extra_tags": {},
        }
        dup_prep = {
            "item": {
                "site": "greenhouse",
                "company": "Acme",
                "title": "Engineer",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
                "job_url": "https://boards.greenhouse.io/acme/jobs/1",
            },
            "company": "Acme",
            "url": "https://boards.greenhouse.io/acme/jobs/1",
            "direct_url": "https://boards.greenhouse.io/acme/jobs/1",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "title": "Engineer",
            **_prep_defaults,
        }
        new_prep = {
            "item": {
                "site": "greenhouse",
                "company": "Beta",
                "title": "Scientist",
                "apply_url": "https://boards.greenhouse.io/beta/jobs/99",
                "job_url": "https://boards.greenhouse.io/beta/jobs/99",
            },
            "company": "Beta",
            "url": "https://boards.greenhouse.io/beta/jobs/99",
            "direct_url": "https://boards.greenhouse.io/beta/jobs/99",
            "apply_url": "https://boards.greenhouse.io/beta/jobs/99",
            "title": "Scientist",
            **_prep_defaults,
        }
        load_calls: list[int] = []
        real_load = jobs_db.load_merge_slim_jobs

        def _tracking_load() -> list[dict]:
            load_calls.append(1)
            return real_load()

        with mock.patch.object(
            jobs_db, "load_merge_slim_jobs", side_effect=_tracking_load
        ):
            with jobs_db.write_serial():
                data, before_ids = wdj._acquire_slim_merge_store(jobs_db)
                self.assertEqual(len(load_calls), 1)
                stats_cold = wdj._ingest_prepared(
                    [dup_prep, new_prep],
                    data,
                    blocked_ids=set(),
                    blocked_urls=set(),
                    to_block=[],
                    blocked_identities=set(),
                )
                wdj._flush_slim_merge(data, before_ids)
                idx = data.get("_resident_identity_index")
                self.assertIsNotNone(idx)
                wdj._commit_slim_merge_resident(jobs_db, data, idx)

                data_warm, before_warm = wdj._acquire_slim_merge_store(jobs_db)
                self.assertIs(data_warm["jobs"], data["jobs"])
                self.assertIs(
                    data_warm.get("_resident_identity_index"),
                    idx,
                )
                stats_warm = wdj._ingest_prepared(
                    [dup_prep, new_prep],
                    data_warm,
                    blocked_ids=set(),
                    blocked_urls=set(),
                    to_block=[],
                    blocked_identities=set(),
                )
                wdj._flush_slim_merge(data_warm, before_warm)
                self.assertEqual(len(load_calls), 1)

                wdj.clear_merge_resident()
                data_cold2, before_cold2 = wdj._acquire_slim_merge_store(jobs_db)
                stats_cold2 = wdj._ingest_prepared(
                    [dup_prep, new_prep],
                    data_cold2,
                    blocked_ids=set(),
                    blocked_urls=set(),
                    to_block=[],
                    blocked_identities=set(),
                )
                self.assertEqual(len(load_calls), 2)

        self.assertEqual(stats_cold.get("added"), 1)
        self.assertEqual(stats_warm.get("added"), stats_cold2.get("added"))
        self.assertEqual(
            stats_warm.get("skipped_existing"), stats_cold2.get("skipped_existing")
        )
        self.assertTrue(
            jobs_db.get_job("untouched")["job_description"].startswith(
                "KEEP THIS DESCRIPTION"
            )
        )

    def test_slim_rows_omit_description_and_fold_keeps_others(self) -> None:
        slim = jobs_db.load_merge_slim_jobs()
        self.assertEqual({j["id"] for j in slim}, {"untouched", "match-me"})
        for job in slim:
            self.assertNotIn("job_description", job)
            self.assertTrue(job.get("_merge_slim"))

        item = {
            "site": "greenhouse",
            "company": "Acme",
            "title": "Engineer",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "job_url": "https://jobs.lever.co/other/abc",
        }
        prep = {
            "item": item,
            "company": "Acme",
            "url": item["job_url"],
            "direct_url": item["apply_url"],
            "apply_url": item["apply_url"],
            "title": "Engineer",
            "location": "Remote",
            "full_description": "",
            "prune_reason": None,
            "enriched": {},
        }
        data = {"jobs": slim, "_merge_slim": True, "_merge_fp": {}}
        before = {j["id"] for j in slim}
        with mock.patch.object(
            jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
        ):
            wdj._ingest_prepared(
                [prep],
                data,
                blocked_ids=set(),
                blocked_urls=set(),
                to_block=[],
                blocked_identities=set(),
            )
            wdj._flush_slim_merge(data, before)

        untouched = jobs_db.get_job("untouched")
        matched = jobs_db.get_job("match-me")
        self.assertEqual(untouched["job_description"], self.kept)
        urls = " ".join(
            [
                matched.get("apply_url") or "",
                matched.get("job_url") or "",
                " ".join(matched.get("alternate_urls") or []),
            ]
        )
        self.assertIn("jobs.lever.co", urls)
        self.assertIn("short preview", matched.get("job_description") or "")

    def test_soft_link_skipped_when_ingest_does_not_mutate_peers(self) -> None:
        slim = jobs_db.load_merge_slim_jobs()
        data = {
            "jobs": slim,
            "_merge_slim": True,
            "_merge_fp": {},
            "_resident_identity_index": wdj._JobIdentityIndex(slim),
        }
        calls = {"n": 0}
        real = wdj.soft_link_exact_title_peers

        def _track(jobs: list) -> None:
            calls["n"] += 1
            real(jobs)

        with mock.patch.object(wdj, "soft_link_exact_title_peers", side_effect=_track):
            wdj._ingest_prepared(
                [],
                data,
                blocked_ids=set(),
                blocked_urls=set(),
                to_block=[],
                blocked_identities=set(),
            )
        self.assertEqual(calls["n"], 0)

    def test_soft_link_peer_parity_when_adding_exact_title_peer(self) -> None:
        jobs_db.upsert_jobs_batch(
            [
                {
                    "id": "peer-a",
                    "company": "Acme",
                    "title": "Scientist",
                    "status": "discovered",
                    "apply_url": "https://boards.greenhouse.io/acme/jobs/10",
                    "job_url": "https://boards.greenhouse.io/acme/jobs/10",
                    "created_at": "2026-02-01T00:00:00+00:00",
                },
                {
                    "id": "peer-b",
                    "company": "Acme",
                    "title": "Scientist",
                    "status": "discovered",
                    "apply_url": "https://boards.greenhouse.io/acme/jobs/11",
                    "job_url": "https://boards.greenhouse.io/acme/jobs/11",
                    "created_at": "2026-02-02T00:00:00+00:00",
                },
            ]
        )
        slim = jobs_db.load_merge_slim_jobs()
        new_prep = {
            "item": {
                "site": "greenhouse",
                "company": "Acme",
                "title": "Scientist",
                "apply_url": "https://boards.greenhouse.io/acme/jobs/12",
                "job_url": "https://boards.greenhouse.io/acme/jobs/12",
            },
            "company": "Acme",
            "url": "https://boards.greenhouse.io/acme/jobs/12",
            "direct_url": "https://boards.greenhouse.io/acme/jobs/12",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/12",
            "title": "Scientist",
            "location": "Remote",
            "full_description": "",
            "prune_reason": None,
            "enriched": {},
            "date_posted": None,
            "date_posted_fallback": None,
            "work_mode": None,
            "wm_fb": None,
            "sal": None,
            "sal_fb": None,
            "inr": None,
            "tags": {
                "clearance": None,
                "us_person": None,
                "staffing_agency": False,
                "c2c": False,
            },
            "skill_tags": [],
            "extra_tags": {},
        }
        data = {"jobs": slim, "_merge_slim": True, "_merge_fp": {}}
        wdj._ingest_prepared(
            [new_prep],
            data,
            blocked_ids=set(),
            blocked_urls=set(),
            to_block=[],
            blocked_identities=set(),
        )
        by_id = {j["id"]: dict(j) for j in data["jobs"]}
        expected = [dict(j) for j in data["jobs"]]
        soft_link_exact_title_peers(expected)
        exp_links = {
            str(j["id"]): j.get("related_listing_ids") for j in expected if j.get("id")
        }
        got_links = {jid: j.get("related_listing_ids") for jid, j in by_id.items()}
        self.assertEqual(got_links, exp_links)
        new_id = next(
            j["id"]
            for j in data["jobs"]
            if j.get("apply_url", "").endswith("/jobs/12")
        )
        self.assertIn(new_id, got_links)
        self.assertEqual(len(got_links[new_id]), 2)

    def test_replays_slim_rev_events_without_full_load(self) -> None:
        wdj.clear_merge_resident()
        from write_discovered_jobs import _JobIdentityIndex

        data, _ = wdj._acquire_slim_merge_store(jobs_db)
        idx = _JobIdentityIndex(data["jobs"])
        wdj._commit_slim_merge_resident(jobs_db, data, idx)
        calls: list[int] = []
        real = jobs_db.load_merge_slim_jobs

        def _tracking_load(**_kwargs):
            calls.append(1)
            return real(**_kwargs)

        jobs_db.update_job_fields("untouched", {"title": "Replay title bench"})
        with mock.patch.object(
            jobs_db, "load_merge_slim_jobs", side_effect=_tracking_load
        ):
            started = time.perf_counter()
            data2, _ = wdj._acquire_slim_merge_store(jobs_db)
            elapsed = time.perf_counter() - started
        truth = jobs_db.load_merge_slim_jobs()
        self.assertEqual(len(data2["jobs"]), len(truth))
        by_truth = {str(j["id"]): j for j in truth}
        for job in data2["jobs"]:
            jid = str(job["id"])
            self.assertEqual(
                {k: v for k, v in job.items() if not str(k).startswith("_")},
                {k: v for k, v in by_truth[jid].items() if not str(k).startswith("_")},
            )
        self.assertEqual(calls, [])
        self.assertLess(elapsed, 0.15)


if __name__ == "__main__":
    unittest.main()
