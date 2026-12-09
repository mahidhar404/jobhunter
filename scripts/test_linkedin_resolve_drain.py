"""Unit/contract tests for LinkedIn background resolve drain."""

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

from jobhunter import linkedin_resolve_drain as drain  # noqa: E402


def _li_job(jid: str, **extra) -> dict:
    row = {
        "id": jid,
        "status": "discovered",
        "title": "ML Engineer",
        "company": "Acme",
        "apply_url": f"https://www.linkedin.com/jobs/view/{jid}/",
        "created_at": "2026-09-01T00:00:00+00:00",
    }
    row.update(extra)
    return row


class LinkedInResolveDrainGateTests(unittest.TestCase):
    def test_drain_enabled_default_on(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_LI_RESOLVE_DRAIN", None)
            self.assertTrue(drain.drain_enabled())

    def test_drain_disabled_via_env(self) -> None:
        with mock.patch.dict(os.environ, {"JOBHUNTER_LI_RESOLVE_DRAIN": "0"}):
            self.assertFalse(drain.drain_enabled())

    def test_session_gate_skips_when_not_ready(self) -> None:
        summary = drain.drain_once(
            session_ready_fn=lambda: False,
            load_jobs_fn=lambda: [_li_job("1")],
            enqueue_fn=lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no enqueue")),
            active_ids_fn=lambda: set(),
            write_state=False,
        )
        self.assertFalse(summary["session_ready"])
        self.assertEqual(summary["skipped"], "session_not_ready")
        self.assertEqual(summary["enqueued"], 0)

    def test_disabled_skips_without_session_probe_work(self) -> None:
        with mock.patch.dict(os.environ, {"JOBHUNTER_LI_RESOLVE_DRAIN": "off"}):
            called = {"ready": 0}

            def ready() -> bool:
                called["ready"] += 1
                return True

            summary = drain.drain_once(
                session_ready_fn=ready,
                load_jobs_fn=lambda: [_li_job("1")],
                enqueue_fn=lambda *_a, **_k: 1,
                write_state=False,
            )
            self.assertEqual(summary["skipped"], "disabled")
            self.assertEqual(called["ready"], 0)


class LinkedInResolveDrainSelectTests(unittest.TestCase):
    def test_selects_unresolved_linkedin_open_jobs(self) -> None:
        jobs = [
            _li_job("a"),
            _li_job("b", apply_url="https://boards.greenhouse.io/acme/jobs/1"),
            _li_job("c", status="deleted"),
            _li_job("d", apply_resolve_status="easy_apply"),
            _li_job(
                "e",
                apply_url="https://jobs.lever.co/acme/uuid",
                apply_resolve_status="ok",
            ),
        ]

        def should(job, include_linkedin=False):
            # Mirror should_auto_resolve_job(..., include_linkedin=True) contract.
            if job["id"] == "a" and include_linkedin:
                return True
            if job["id"] == "d":
                return False
            return False

        picked = drain.select_linkedin_drain_candidates(
            jobs, limit=10, should_resolve_fn=should
        )
        self.assertEqual([j["id"] for j in picked], ["a"])

    def test_select_respects_limit_newest_first(self) -> None:
        jobs = [
            _li_job("old", created_at="2026-08-01T00:00:00+00:00"),
            _li_job("new", created_at="2026-09-10T00:00:00+00:00"),
            _li_job("mid", created_at="2026-09-05T00:00:00+00:00"),
        ]
        picked = drain.select_linkedin_drain_candidates(
            jobs, limit=2, should_resolve_fn=lambda j, include_linkedin=True: True
        )
        self.assertEqual([j["id"] for j in picked], ["new", "mid"])
        # Even without hitting limit, order is strictly newest-to-oldest.
        all_picked = drain.select_linkedin_drain_candidates(
            jobs, limit=10, should_resolve_fn=lambda j, include_linkedin=True: True
        )
        self.assertEqual([j["id"] for j in all_picked], ["new", "mid", "old"])

    def test_select_skips_active_queue_ids(self) -> None:
        jobs = [_li_job("queued"), _li_job("free")]
        picked = drain.select_linkedin_drain_candidates(
            jobs,
            skip_ids={"queued"},
            should_resolve_fn=lambda j, include_linkedin=True: True,
        )
        self.assertEqual([j["id"] for j in picked], ["free"])

    def test_uses_real_should_auto_resolve_include_linkedin(self) -> None:
        import resolve_apply_urls as rau

        jobs = [
            _li_job("li-open"),
            {
                "id": "ats",
                "status": "discovered",
                "apply_url": "https://boards.greenhouse.io/x/jobs/9",
                "apply_resolve_status": "ok",
            },
            _li_job("ea", apply_resolve_status="easy_apply"),
        ]
        picked = drain.select_linkedin_drain_candidates(jobs, limit=10)
        ids = {j["id"] for j in picked}
        self.assertIn("li-open", ids)
        self.assertNotIn("ats", ids)
        self.assertNotIn("ea", ids)
        self.assertTrue(rau.should_auto_resolve_job(jobs[0], include_linkedin=True))
        self.assertFalse(rau.should_auto_resolve_job(jobs[0], include_linkedin=False))


class LinkedInResolveDrainEnqueueTests(unittest.TestCase):
    def test_enqueues_bounded_batch_when_ready(self) -> None:
        jobs = [_li_job(str(i)) for i in range(8)]
        enqueued: list[tuple] = []

        def enqueue(kind, job_id, payload):
            enqueued.append((kind, job_id, payload))
            return len(enqueued)

        summary = drain.drain_once(
            session_ready_fn=lambda: True,
            load_jobs_fn=lambda: jobs,
            enqueue_fn=enqueue,
            active_ids_fn=lambda: set(),
            should_resolve_fn=lambda j, include_linkedin=True: True,
            batch_size=3,
            pause_s=0.0,
            write_state=False,
        )
        self.assertEqual(summary["enqueued"], 3)
        self.assertEqual(len(enqueued), 3)
        self.assertTrue(all(k == "enrich" for k, _, _ in enqueued))
        self.assertEqual(summary["pending_estimate"], 8)
        self.assertTrue(summary.get("more_remaining"))

    def test_stops_when_session_drops_mid_batch(self) -> None:
        jobs = [_li_job(str(i)) for i in range(5)]
        ready_calls = {"n": 0}

        def ready() -> bool:
            ready_calls["n"] += 1
            # Initial gate True; first mid-batch re-check (i>0) drops.
            return ready_calls["n"] == 1

        enqueued: list[str] = []

        summary = drain.drain_once(
            session_ready_fn=ready,
            load_jobs_fn=lambda: jobs,
            enqueue_fn=lambda kind, jid, payload: enqueued.append(jid) or len(enqueued),
            active_ids_fn=lambda: set(),
            should_resolve_fn=lambda j, include_linkedin=True: True,
            batch_size=5,
            pause_s=0.0,
            write_state=False,
        )
        self.assertTrue(summary["stopped_session_drop"])
        self.assertEqual(summary["enqueued"], 1)
        self.assertEqual(enqueued, ["0"])

    def test_writes_state_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "linkedin_resolve_drain.json"
            with mock.patch.object(drain, "state_path", return_value=path):
                drain.drain_once(
                    session_ready_fn=lambda: False,
                    load_jobs_fn=lambda: [],
                    enqueue_fn=lambda *_a, **_k: 1,
                    write_state=True,
                )
                self.assertTrue(path.is_file())
                st = drain.read_drain_state()
            self.assertEqual(st.get("last_skip_reason"), "session_not_ready")


class LinkedInResolveDrainContractTests(unittest.TestCase):
    def test_worker_imports_drain_tick(self) -> None:
        src = (ROOT / "jobhunter" / "worker.py").read_text(encoding="utf-8")
        # One drip for every source. LinkedIn still waits on session_ready
        # inside apply_resolve_drain, not a second worker product.
        self.assertIn("apply_resolve_drain", src)
        self.assertIn("maybe_drain", src)
        self.assertNotIn("linkedin_resolve_drain.maybe_drain", src)

    def test_status_exposes_drain_block(self) -> None:
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        self.assertIn("drain_status_for_api", src)
        self.assertIn('payload["drain"]', src)

    def test_discovery_auto_resolve_linkedin_still_default_off(self) -> None:
        import resolve_apply_urls as rau

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN", None)
            self.assertFalse(rau.discovery_auto_resolve_linkedin_enabled())


if __name__ == "__main__":
    unittest.main()
