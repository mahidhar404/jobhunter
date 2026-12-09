"""Unresolved Apply-URL drip covers every source, and ingest misses stay Open."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from jobhunter import apply_resolve_drain as drain  # noqa: E402


def _job(jid: str, **extra) -> dict:
    row = {
        "id": jid,
        "status": "discovered",
        "title": "ML Engineer",
        "company": "Acme",
        "created_at": "2026-09-01T00:00:00+00:00",
    }
    row.update(extra)
    return row


class IngestResolveMissTests(unittest.TestCase):
    def test_resolve_failure_leaves_job_open_unresolved(self) -> None:
        job = _job(
            "miss",
            source="builtin",
            apply_url="https://builtin.com/job/ml/1",
            job_url="https://builtin.com/job/ml/1",
        )
        out = drain.keep_open_after_resolve_miss(
            job,
            {
                "confidence": "low",
                "reason": "challenge",
                "message": "Bot check / challenge page — stopped (never solve CAPTCHA).",
            },
        )
        self.assertEqual(out["status"], "discovered")
        self.assertTrue(out["unresolved_apply_url"])
        self.assertNotEqual(out.get("deleted_reason"), "unresolved_apply_url")
        self.assertNotIn("deleted_at", out)
        self.assertEqual(out["apply_resolve_reason"], "challenge")

    def test_easy_apply_is_not_restamped_unresolved(self) -> None:
        job = _job("easy", apply_resolve_status="easy_apply", easy_apply=True)
        out = drain.keep_open_after_resolve_miss(job, {"reason": "easy_apply"})
        self.assertNotEqual(out.get("unresolved_apply_url"), True)


class ApplyResolveDripTests(unittest.TestCase):
    def setUp(self) -> None:
        drain._HOST_BACKOFF.clear()
        drain._BACKOFF_LOADED = False
        self._state_tmp = tempfile.TemporaryDirectory()
        self._state_path = Path(self._state_tmp.name) / "apply_resolve_drain.json"
        self._state_patch = mock.patch.object(
            drain, "state_path", return_value=self._state_path
        )
        self._state_patch.start()

    def tearDown(self) -> None:
        self._state_patch.stop()
        self._state_tmp.cleanup()
        drain._HOST_BACKOFF.clear()
        drain._BACKOFF_LOADED = False

    def test_ready_for_review_is_not_open(self) -> None:
        job = _job(
            "ready",
            status="ready_for_review",
            apply_url="https://www.adzuna.com/details/9",
            unresolved_apply_url=True,
        )
        self.assertFalse(drain.is_open_job(job))
        picked = drain.select_unresolved_drain_candidates([job], limit=3, cooldown_s=0)
        self.assertEqual(picked, [])

    def test_selects_any_source_and_waits_on_linkedin_session(self) -> None:
        jobs = [
            _job(
                "az",
                source="adzuna",
                apply_url="https://www.adzuna.com/details/1",
            ),
            _job(
                "bi",
                source="builtin",
                apply_url="https://builtin.com/job/data/9",
            ),
            _job(
                "li",
                source="linkedin",
                apply_url="https://www.linkedin.com/jobs/view/42/",
            ),
            _job(
                "ats",
                apply_url="https://boards.greenhouse.io/acme/jobs/1",
                apply_resolve_status="ok",
            ),
            _job("easy", apply_resolve_status="easy_apply", easy_apply=True),
            _job("gone", status="deleted", apply_url="https://www.adzuna.com/details/2"),
        ]
        cold = drain.select_unresolved_drain_candidates(
            jobs, limit=10, cooldown_s=0, session_ready=False
        )
        cold_ids = [j["id"] for j in cold]
        self.assertIn("az", cold_ids)
        self.assertIn("bi", cold_ids)
        self.assertNotIn("li", cold_ids)
        self.assertNotIn("ats", cold_ids)
        self.assertNotIn("easy", cold_ids)
        self.assertNotIn("gone", cold_ids)

        warm = drain.select_unresolved_drain_candidates(
            jobs, limit=10, cooldown_s=0, session_ready=True
        )
        self.assertIn("li", [j["id"] for j in warm])

    def test_older_unresolved_not_picked_before_newer(self) -> None:
        """Newest ingested (Open-list created_at) wins, even if listed first
        and even if the older row has a later date_posted.
        """
        older = _job(
            "old",
            created_at="2026-08-01T00:00:00+00:00",
            date_posted="2026-09-19",
            source="adzuna",
            apply_url="https://www.adzuna.com/details/1",
        )
        newer = _job(
            "new",
            created_at="2026-09-18T12:00:00+00:00",
            date_posted="2026-08-01",
            source="builtin",
            apply_url="https://builtin.com/job/data/2",
        )
        picked = drain.select_unresolved_drain_candidates(
            [older, newer],
            limit=1,
            cooldown_s=0,
            session_ready=False,
        )
        self.assertEqual([j["id"] for j in picked], ["new"])
        ordered = drain.select_unresolved_drain_candidates(
            [older, newer],
            limit=10,
            cooldown_s=0,
            session_ready=False,
        )
        self.assertEqual([j["id"] for j in ordered], ["new", "old"])

    def test_bot_wall_backs_off_that_host_only(self) -> None:
        now = 1_700_000_000.0
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_APPLY_RESOLVE_DRAIN_BACKOFF_S", None)
            until = drain.note_wall(
                "challenge",
                host="https://www.adzuna.com/details/9",
                now_ts=now,
                write_state=False,
            )
        self.assertGreaterEqual(until - now, 900.0 - 0.1)

        enqueued: list[str] = []
        payloads: dict[str, dict] = {}

        def _enqueue(_kind, job_id, payload):
            enqueued.append(job_id)
            payloads[job_id] = dict(payload or {})
            return len(enqueued)

        summary = drain.drain_once(
            load_jobs_fn=lambda: [
                _job(
                    "walled",
                    apply_url="https://www.adzuna.com/details/9",
                    source="adzuna",
                ),
                _job(
                    "other",
                    apply_url="https://builtin.com/job/data/3",
                    source="builtin",
                ),
            ],
            enqueue_fn=_enqueue,
            active_ids_fn=lambda: set(),
            session_ready_fn=lambda: True,
            now_ts=now + 30,
            cooldown_s=0,
            pause_s=0,
            write_state=False,
        )
        self.assertNotEqual(summary.get("skipped"), "backoff")
        self.assertIn("other", enqueued)
        # Adzuna stays in the drip while its host is backed off. The enqueue
        # skips the tracker fetch instead of freezing every Adzuna row.
        self.assertIn("walled", enqueued)
        self.assertTrue(payloads["walled"].get("skip_tracker"))
        self.assertGreater(drain.host_backoff_until("adzuna.com"), now + 30)

    def test_enqueue_stamp_cools_even_when_resolve_at_stale(self) -> None:
        """Soho pattern: resolve stamp frozen while drain re-enqueues."""
        now = 1_700_000_000.0
        sticky = _job(
            "soho",
            created_at="2026-09-19T14:50:00+00:00",
            apply_url="https://builtin.com/job/sr-data-engineer/1",
            apply_resolve_status="failed",
            apply_resolve_reason="low_confidence",
            # Stale resolve stamp from hours earlier — alone would not cool.
            apply_resolve_at=_iso_near(now - 10_000),
            unresolved_apply_url=True,
        )
        other = _job(
            "other",
            created_at="2026-09-19T14:00:00+00:00",
            apply_url="https://www.adzuna.com/details/2",
            source="adzuna",
        )
        picked = drain.select_unresolved_drain_candidates(
            [sticky, other],
            limit=3,
            now_ts=now,
            cooldown_s=900.0,
            session_ready=False,
            enqueue_times={"soho": now - 60},
        )
        self.assertEqual([j["id"] for j in picked], ["other"])

    def test_non_wall_failure_cools_job_so_others_get_turns(self) -> None:
        """Newest miss must not sticky-loop every tick (Soho/Cars pattern)."""
        now = 1_700_000_000.0
        sticky = _job(
            "soho",
            created_at="2026-09-19T12:40:00+00:00",
            apply_url="https://builtin.com/job/sr-data-engineer/1",
            apply_resolve_status="failed",
            apply_resolve_reason="low_confidence",
            apply_resolve_at=_iso_near(now - 60),
            unresolved_apply_url=True,
        )
        newer_other = _job(
            "adzuna-backlog",
            created_at="2026-09-18T12:00:00+00:00",
            source="adzuna",
            apply_url="https://www.adzuna.com/details/99",
        )
        picked = drain.select_unresolved_drain_candidates(
            [sticky, newer_other],
            limit=3,
            now_ts=now,
            cooldown_s=900.0,
            session_ready=False,
        )
        ids = [j["id"] for j in picked]
        self.assertNotIn("soho", ids)
        self.assertIn("adzuna-backlog", ids)

    def test_wall_without_host_backoff_still_cools_job(self) -> None:
        now = 1_700_000_000.0
        walled = _job(
            "challenge-job",
            created_at="2026-09-20T08:30:00+00:00",
            apply_url="https://boards.greenhouse.io/acme/jobs/1",
            apply_resolve_status="failed",
            apply_resolve_reason="challenge",
            apply_resolve_at=_iso_near(now - 30),
        )
        other = _job(
            "other",
            created_at="2026-09-20T08:00:00+00:00",
            apply_url="https://builtin.com/job/data/3",
        )
        picked = drain.select_unresolved_drain_candidates(
            [walled, other],
            limit=3,
            now_ts=now,
            cooldown_s=900.0,
            session_ready=False,
        )
        self.assertEqual([j["id"] for j in picked], ["other"])

    def test_store_drip_is_newest_first_batch_of_three(self) -> None:
        """SQLite drip pages newest-first and still returns a batch of 3."""
        import tempfile
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = Path(td) / "jobs.json"
                jobs_db.init_db(db)
                rows = [
                    _job(
                        "old",
                        created_at="2026-08-01T00:00:00+00:00",
                        apply_url="https://www.adzuna.com/details/1",
                        source="adzuna",
                    ),
                    _job(
                        "mid",
                        created_at="2026-09-10T00:00:00+00:00",
                        apply_url="https://builtin.com/job/data/2",
                        source="builtin",
                    ),
                    _job(
                        "new",
                        created_at="2026-09-20T00:00:00+00:00",
                        apply_url="https://www.adzuna.com/details/3",
                        source="adzuna",
                    ),
                    _job(
                        "newer",
                        created_at="2026-09-22T00:00:00+00:00",
                        apply_url="https://builtin.com/job/data/4",
                        source="builtin",
                    ),
                    _job(
                        "ats-done",
                        created_at="2026-09-23T00:00:00+00:00",
                        apply_url="https://boards.greenhouse.io/acme/jobs/1",
                        apply_resolve_status="ok",
                    ),
                ]
                for row in rows:
                    jobs_db.upsert_job(row, path=db)
                with mock.patch.object(
                    jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
                ):
                    picked = drain.select_unresolved_drain_candidates_from_store(
                        limit=3,
                        cooldown_s=0,
                        session_ready=False,
                    )
                self.assertEqual([j["id"] for j in picked], ["newer", "new", "mid"])
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_store_drip_pages_past_resolved_newest_open(self) -> None:
        """Resolved discovered rows must not starve older unresolved jobs."""
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = Path(td) / "jobs.json"
                jobs_db.init_db(db)
                for i in range(8):
                    jobs_db.upsert_job(
                        _job(
                            f"resolved-{i}",
                            created_at=f"2026-09-{20 + i:02d}T00:00:00+00:00",
                            apply_url=f"https://boards.greenhouse.io/acme/jobs/{i}",
                            apply_resolve_status="ok",
                        ),
                        path=db,
                    )
                jobs_db.upsert_job(
                    _job(
                        "old-adzuna",
                        created_at="2026-08-01T00:00:00+00:00",
                        apply_url="https://www.adzuna.com/details/old",
                        source="adzuna",
                        unresolved_apply_url=True,
                    ),
                    path=db,
                )
                with mock.patch.object(
                    jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
                ):
                    picked = drain.select_unresolved_drain_candidates_from_store(
                        limit=1,
                        cooldown_s=0,
                        session_ready=False,
                        page_size=2,
                        max_scan=5,
                    )
                self.assertEqual([j["id"] for j in picked], ["old-adzuna"])
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_store_drip_includes_omitted_aggregator_hosts(self) -> None:
        """Himalayas is newer than Adzuna, but the store SQL never returns it.

        Session down: Himalayas wins. Session ready: a newer LinkedIn row
        still wins. An already-ok Himalayas row stays out. Interval stays 90s.
        """
        import jobs_db
        import jobs_lock

        self.assertEqual(drain._DEFAULT_INTERVAL_S, 90.0)
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = Path(td) / "jobs.json"
                jobs_db.init_db(db)
                rows = [
                    _job(
                        "adzuna-old",
                        created_at="2026-09-20T00:00:00+00:00",
                        apply_url="https://www.adzuna.com/details/3",
                        source="adzuna",
                    ),
                    _job(
                        "hima",
                        created_at="2026-09-25T00:00:00+00:00",
                        apply_url="https://himalayas.app/companies/acme/jobs/ml-engineer",
                        job_url="https://himalayas.app/companies/acme/jobs/ml-engineer",
                        source="himalayas",
                    ),
                    _job(
                        "hima-ok",
                        created_at="2026-09-27T00:00:00+00:00",
                        apply_url="https://himalayas.app/companies/acme/jobs/done",
                        source="himalayas",
                        apply_resolve_status="ok",
                    ),
                    _job(
                        "li-new",
                        created_at="2026-09-26T00:00:00+00:00",
                        apply_url="https://www.linkedin.com/jobs/view/99",
                        job_url="https://www.linkedin.com/jobs/view/99",
                        source="linkedin",
                    ),
                ]
                for row in rows:
                    jobs_db.upsert_job(row, path=db)
                with mock.patch.object(
                    jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
                ):
                    down = drain.select_unresolved_drain_candidates_from_store(
                        limit=2,
                        cooldown_s=0,
                        session_ready=False,
                    )
                    ready = drain.select_unresolved_drain_candidates_from_store(
                        limit=2,
                        cooldown_s=0,
                        session_ready=True,
                    )
                self.assertEqual([j["id"] for j in down], ["hima", "adzuna-old"])
                self.assertEqual([j["id"] for j in ready], ["li-new", "hima"])
                self.assertEqual(drain._DEFAULT_INTERVAL_S, 90.0)
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_drain_once_from_store_without_full_hydrate(self) -> None:
        import tempfile
        import jobs_db
        import jobs_lock

        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "jobs.db"
            prev_path = jobs_db.get_db_path()
            prev_store = os.environ.get("JOBS_STORE")
            prev_jobs = jobs_lock.JOBS_FILE
            try:
                jobs_db.set_db_path(db)
                os.environ["JOBS_STORE"] = "sqlite"
                jobs_lock.JOBS_FILE = Path(td) / "jobs.json"
                jobs_db.init_db(db)
                for i, created in enumerate(
                    (
                        "2026-08-01T00:00:00+00:00",
                        "2026-09-10T00:00:00+00:00",
                        "2026-09-18T00:00:00+00:00",
                        "2026-09-20T00:00:00+00:00",
                        "2026-09-22T00:00:00+00:00",
                    )
                ):
                    jobs_db.upsert_job(
                        _job(
                            f"j{i}",
                            created_at=created,
                            apply_url=f"https://www.adzuna.com/details/{i}",
                            source="adzuna",
                            unresolved_apply_url=True,
                        ),
                        path=db,
                    )
                enqueued: list[str] = []

                def _enqueue(_kind, job_id, _payload):
                    enqueued.append(job_id)
                    return len(enqueued)

                with mock.patch.object(
                    jobs_db, "load_all_as_dict", side_effect=AssertionError("full hydrate")
                ):
                    summary = drain.drain_once(
                        enqueue_fn=_enqueue,
                        active_ids_fn=lambda: set(),
                        session_ready_fn=lambda: True,
                        cooldown_s=0,
                        pause_s=0,
                        write_state=False,
                    )
                self.assertEqual(summary["enqueued"], 3)
                self.assertEqual(enqueued, ["j4", "j3", "j2"])
            finally:
                jobs_db.set_db_path(prev_path)
                jobs_lock.JOBS_FILE = prev_jobs
                if prev_store is None:
                    os.environ.pop("JOBS_STORE", None)
                else:
                    os.environ["JOBS_STORE"] = prev_store

    def test_drain_requests_linkedin_chrome_when_pending_and_port_down(self) -> None:
        started: list[int] = []
        ready = {"ok": False}

        def _start() -> dict:
            started.append(1)
            ready["ok"] = True
            return {"ok": True, "started": True, "via": "noschtask"}

        enqueued: list[str] = []

        def _enqueue(_kind, job_id, _payload):
            enqueued.append(job_id)
            return len(enqueued)

        summary = drain.drain_once(
            load_jobs_fn=lambda: [
                _job(
                    "li",
                    source="linkedin",
                    apply_url="https://www.linkedin.com/jobs/view/42/",
                ),
            ],
            enqueue_fn=_enqueue,
            active_ids_fn=lambda: set(),
            session_ready_fn=lambda: ready["ok"],
            start_linkedin_fn=_start,
            linkedin_cdp_up_fn=lambda: False,
            linkedin_session0_fn=lambda: False,
            chrome_wait_s=0,
            sleep_fn=lambda _s: None,
            cooldown_s=0,
            pause_s=0,
            write_state=False,
        )
        self.assertEqual(started, [1])
        self.assertTrue(summary.get("linkedin_chrome", {}).get("requested"))
        self.assertIn("li", enqueued)

    def test_drain_does_not_start_chrome_when_no_linkedin_work(self) -> None:
        started: list[int] = []

        def _start() -> dict:
            started.append(1)
            return {"ok": True, "started": True}

        enqueued: list[str] = []

        def _enqueue(_kind, job_id, _payload):
            enqueued.append(job_id)
            return len(enqueued)

        summary = drain.drain_once(
            load_jobs_fn=lambda: [
                _job(
                    "az",
                    source="adzuna",
                    apply_url="https://www.adzuna.com/details/1",
                ),
            ],
            enqueue_fn=_enqueue,
            active_ids_fn=lambda: set(),
            session_ready_fn=lambda: False,
            start_linkedin_fn=_start,
            linkedin_cdp_up_fn=lambda: False,
            linkedin_session0_fn=lambda: False,
            chrome_wait_s=0,
            sleep_fn=lambda _s: None,
            cooldown_s=0,
            pause_s=0,
            write_state=False,
        )
        self.assertEqual(started, [])
        self.assertFalse(summary.get("linkedin_chrome", {}).get("requested"))
        self.assertEqual(summary.get("linkedin_chrome", {}).get("reason"), "no_linkedin_work")
        self.assertIn("az", enqueued)

    def test_drip_should_start_linkedin_rules(self) -> None:
        self.assertFalse(
            drain.drip_should_start_linkedin(
                waiting_li=0, session_ready=False, cdp_up=False, session0_only=False
            )
        )
        self.assertTrue(
            drain.drip_should_start_linkedin(
                waiting_li=2, session_ready=False, cdp_up=False, session0_only=False
            )
        )
        self.assertTrue(
            drain.drip_should_start_linkedin(
                waiting_li=1, session_ready=True, cdp_up=True, session0_only=True
            )
        )
        self.assertFalse(
            drain.drip_should_start_linkedin(
                waiting_li=1, session_ready=True, cdp_up=True, session0_only=False
            )
        )

    def test_drain_already_session1_does_not_start_linkedin(self) -> None:
        enqueued: list[str] = []

        def _enqueue(_kind, job_id, _payload):
            enqueued.append(job_id)
            return len(enqueued)

        with mock.patch("chrome_ondemand.start_linkedin_noschtask") as start:
            summary = drain.drain_once(
                load_jobs_fn=lambda: [
                    _job(
                        "li",
                        source="linkedin",
                        apply_url="https://www.linkedin.com/jobs/view/42/",
                    ),
                ],
                enqueue_fn=_enqueue,
                active_ids_fn=lambda: set(),
                session_ready_fn=lambda: True,
                start_linkedin_fn=None,
                linkedin_cdp_up_fn=lambda: True,
                linkedin_session0_fn=lambda: False,
                chrome_wait_s=0,
                sleep_fn=lambda _s: None,
                cooldown_s=0,
                pause_s=0,
                write_state=False,
            )
        start.assert_not_called()
        self.assertFalse(summary.get("linkedin_chrome", {}).get("requested"))
        self.assertEqual(summary.get("linkedin_chrome", {}).get("reason"), "already_session1")
        self.assertIn("li", enqueued)

    def test_pi_does_not_wait_for_linkedin_chrome(self) -> None:
        enqueued: list[str] = []

        def _enqueue(_kind, job_id, _payload):
            enqueued.append(job_id)
            return len(enqueued)

        def _boom():
            raise AssertionError("Pi must not probe or start Chrome")

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_INSTANCE": "orangepi",
                "JOBHUNTER_DESKTOP_CHROME": "",
                "JOBHUNTER_DOCTOR_SKIP_CDP": "",
            },
            clear=False,
        ):
            summary = drain.drain_once(
                load_jobs_fn=lambda: [
                    _job(
                        "li",
                        source="linkedin",
                        apply_url="https://www.linkedin.com/jobs/view/42/",
                    ),
                    _job(
                        "az",
                        source="adzuna",
                        apply_url="https://www.adzuna.com/details/1",
                    ),
                ],
                enqueue_fn=_enqueue,
                active_ids_fn=lambda: set(),
                session_ready_fn=_boom,
                start_linkedin_fn=_boom,
                linkedin_cdp_up_fn=_boom,
                linkedin_session0_fn=_boom,
                chrome_wait_s=25,
                sleep_fn=_boom,
                cooldown_s=0,
                pause_s=0,
                write_state=False,
            )
        self.assertFalse(summary.get("desktop_chrome"))
        self.assertEqual(summary.get("linkedin_chrome", {}).get("reason"), "desktop_only")
        self.assertFalse(summary.get("linkedin_chrome", {}).get("requested"))
        self.assertNotIn("li", enqueued)
        self.assertIn("az", enqueued)

    def test_pi_desktop_on_but_linkedin_drip_off_keeps_linkedin_rows_open(self) -> None:
        enqueued: list[str] = []

        def _enqueue(kind: str, job_id: str, payload: dict) -> int:
            enqueued.append(job_id)
            return 1

        def _boom(*_a, **_k):
            raise AssertionError("must not touch LinkedIn browser when drip is off")

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_INSTANCE": "orangepi",
                "JOBHUNTER_DESKTOP_CHROME": "1",
                "JOBHUNTER_LINKEDIN_DRIP": "",
            },
            clear=False,
        ):
            summary = drain.drain_once(
                load_jobs_fn=lambda: [
                    _job("li", source="linkedin",
                         apply_url="https://www.linkedin.com/jobs/view/42/"),
                    _job("az", source="adzuna",
                         apply_url="https://www.adzuna.com/details/1"),
                ],
                enqueue_fn=_enqueue,
                active_ids_fn=lambda: set(),
                session_ready_fn=_boom,
                start_linkedin_fn=_boom,
                linkedin_cdp_up_fn=_boom,
                linkedin_session0_fn=_boom,
                chrome_wait_s=25,
                sleep_fn=_boom,
                cooldown_s=0,
                pause_s=0,
                write_state=False,
            )
        self.assertTrue(summary.get("desktop_chrome"))
        self.assertFalse(summary.get("linkedin_drip"))
        self.assertEqual(summary.get("linkedin_chrome", {}).get("reason"), "linkedin_drip_off")
        self.assertNotIn("li", enqueued)
        self.assertIn("az", enqueued)

    def test_drain_once_preserves_host_backoff_in_state(self) -> None:
        import tempfile
        import time
        from pathlib import Path

        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "apply_resolve_drain.json"
            with mock.patch.object(drain, "state_path", return_value=state):
                drain._HOST_BACKOFF.clear()
                drain._BACKOFF_LOADED = False
                drain.note_wall(
                    "challenge",
                    host="https://www.adzuna.com/details/1",
                    now_ts=now,
                    write_state=True,
                )
                before = drain.read_drain_state().get("host_backoff") or {}
                self.assertIn("adzuna.com", before)
                drain.drain_once(
                    load_jobs_fn=lambda: [],
                    enqueue_fn=lambda *_a, **_k: 1,
                    active_ids_fn=lambda: set(),
                    session_ready_fn=lambda: True,
                    now_ts=now + 30,
                    cooldown_s=0,
                    write_state=True,
                )
                after = drain.read_drain_state().get("host_backoff") or {}
                self.assertIn("adzuna.com", after)


def _iso_near(ts: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()


class IngestPrunePathTests(unittest.TestCase):
    def test_listing_easy_apply_is_tagged_not_pruned(self) -> None:
        item = {"title": "ML Engineer", "easy_apply": True, "apply_url": "https://www.linkedin.com/jobs/view/1"}
        reason = drain.finalize_ingest_prune_reason(
            item,
            filter_reason=None,
            description="",
        )
        self.assertIsNone(reason)
        self.assertTrue(item.get("easy_apply"))
        self.assertEqual(item.get("apply_kind"), "easy_apply")

    def test_linkedin_url_alone_is_not_easy_apply(self) -> None:
        reason = drain.finalize_ingest_prune_reason(
            {
                "title": "ML Engineer",
                "apply_url": "https://www.linkedin.com/jobs/view/1",
                "job_url": "https://www.linkedin.com/jobs/view/1",
            },
            filter_reason=None,
            description="short stub",
        )
        self.assertIsNone(reason)

    def test_listing_dead_link_prunes_immediately(self) -> None:
        reason = drain.finalize_ingest_prune_reason(
            {"title": "ML Engineer", "closed_posting": True},
            filter_reason=None,
            description="",
        )
        self.assertEqual(reason, "closed_posting")

    def test_known_title_filter_prunes_at_ingest(self) -> None:
        reason = drain.finalize_ingest_prune_reason(
            {"title": "VP of Engineering"},
            filter_reason="management_track",
            description="",
        )
        self.assertEqual(reason, "management_track")

    def test_stub_description_does_not_guess_not_relevant(self) -> None:
        reason = drain.finalize_ingest_prune_reason(
            {"title": "Cashier"},
            filter_reason=None,
            description="Apply now",
        )
        self.assertIsNone(reason)

    def test_drip_easy_apply_prunes_after_new_info(self) -> None:
        job = _job("li", apply_url="https://www.linkedin.com/jobs/view/9")
        reason = drain.prune_reason_after_drip(
            job,
            {"resolved": False, "reason": "easy_apply", "message": "Easy Apply only"},
        )
        self.assertIsNone(reason)

    def test_drip_dead_link_prunes_after_fetch(self) -> None:
        job = _job("gone", apply_url="https://boards.greenhouse.io/acme/jobs/1")
        reason = drain.prune_reason_after_drip(
            job,
            {"ok": False, "reason": "closed", "message": "Posting appears closed (404/410)."},
        )
        self.assertEqual(reason, "closed_posting")

    def test_drip_wall_does_not_prune(self) -> None:
        job = _job("wall", apply_url="https://www.adzuna.com/details/1")
        reason = drain.prune_reason_after_drip(
            job,
            {"reason": "challenge", "captcha": True, "message": "Bot check"},
        )
        self.assertIsNone(reason)

    def test_drip_new_jd_can_match_existing_filter(self) -> None:
        desc = (
            "Requirements\n"
            "8+ years of experience in machine learning required. "
            "You will build production models and own evaluation. "
        )
        desc = (desc + "Additional scope for the role. ") * 8
        job = _job("yoe", title="Machine Learning Engineer", job_description=desc)
        reason = drain.prune_reason_after_drip(
            job,
            {
                "resolved": True,
                "jd_filled": True,
                "confidence": "high",
                "url": "https://boards.greenhouse.io/acme/jobs/9",
                "job_description": desc,
            },
        )
        self.assertIsNone(reason)

    def test_closed_posting_not_kept_open_and_not_redripped(self) -> None:
        job = _job("li-closed", apply_url="https://www.linkedin.com/jobs/view/123456/")
        drain.keep_open_after_resolve_miss(job, {"reason": "closed_posting"})
        self.assertFalse(job.get("unresolved_apply_url"))

        job["apply_resolve_status"] = "closed_posting"
        job["closed_posting"] = True
        self.assertFalse(drain.job_needs_unresolved_drip(job, session_ready=True))

    def test_run_enrich_prunes_linkedin_closed_posting(self) -> None:
        from contextlib import contextmanager
        from jobhunter import tasks

        job = _job(
            "li-closed-enrich",
            apply_url="https://www.linkedin.com/jobs/view/987654321/",
            unresolved_apply_url=True,
        )
        blocked: list[dict] = []

        @contextmanager
        def fake_locked(jid):
            yield job if jid == job["id"] else None

        with mock.patch.object(tasks, "_read_job", return_value=dict(job)), \
             mock.patch.object(tasks, "_locked_one", side_effect=fake_locked), \
             mock.patch(
                 "linkedin_resolve_apply.extract_linkedin_listing",
                 return_value={
                     "ok": False,
                     "jd_text": "",
                     "apply_url": None,
                     "confidence": "low",
                     "reason": "closed_posting",
                     "closed_posting": True,
                     "closed_posting_label": "closed/linkedin",
                     "message": "LinkedIn job is no longer accepting applications — pruned.",
                 },
             ), \
             mock.patch(
                 "blocked_urls.block_deleted_job",
                 side_effect=lambda snap, keep_tombstone=True: blocked.append(snap),
             ):
            code, body = tasks.run_enrich(job["id"], {"allow_browser": False})

        self.assertEqual(code, 200)
        self.assertTrue(body.get("pruned"))
        self.assertEqual(body.get("deleted_reason"), "closed_posting")
        self.assertEqual(job["status"], "deleted")
        self.assertEqual(job["deleted_reason"], "closed_posting")
        self.assertTrue(job["closed_posting"])
        self.assertEqual(job["closed_posting_label"], "closed/linkedin")
        self.assertEqual(len(blocked), 1)


if __name__ == "__main__":
    unittest.main()
