"""Unresolved Apply-URL drip covers every source, and ingest misses stay Open."""

from __future__ import annotations

import os
import sys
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

    def tearDown(self) -> None:
        drain._HOST_BACKOFF.clear()
        drain._BACKOFF_LOADED = False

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

        def _enqueue(_kind, job_id, _payload):
            enqueued.append(job_id)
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
        self.assertNotIn("walled", enqueued)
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
    def test_listing_easy_apply_prunes_without_waiting(self) -> None:
        reason = drain.finalize_ingest_prune_reason(
            {"title": "ML Engineer", "easy_apply": True, "apply_url": "https://www.linkedin.com/jobs/view/1"},
            filter_reason=None,
            description="",
        )
        self.assertEqual(reason, "easy_apply")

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
        self.assertEqual(reason, "easy_apply")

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
        self.assertEqual(reason, "excessive_yoe")


if __name__ == "__main__":
    unittest.main()
