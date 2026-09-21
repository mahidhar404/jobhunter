"""Adzuna unresolved apply-URL drain — not gated on LinkedIn session."""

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

from jobhunter import adzuna_resolve_drain as drain  # noqa: E402


def _az(jid: str, **extra) -> dict:
    row = {
        "id": jid,
        "status": "discovered",
        "source": "adzuna",
        "source_names": ["adzuna"],
        "company": "Workday",
        "title": "Software Development Engineer - AI Tools",
        "apply_url": f"https://www.adzuna.com/details/{jid}",
        "job_url": f"https://www.adzuna.com/details/{jid}",
        "created_at": "2026-09-19T06:05:00+00:00",
    }
    row.update(extra)
    return row


class AdzunaResolveDrainTests(unittest.TestCase):
    def test_selects_unresolved_adzuna_not_linkedin_or_easy_apply(self) -> None:
        now = 1_800_000_000.0
        jobs = [
            _az("old"),
            _az(
                "recent",
                apply_resolve_at="2026-09-19T06:20:00+00:00",
            ),
            _az("li", apply_url="https://www.linkedin.com/jobs/view/1", source="linkedin", source_names=["linkedin"]),
            _az("easy", apply_resolve_status="easy_apply", easy_apply=True),
            _az("gone", status="deleted"),
            _az(
                "hopped",
                apply_url="https://www.umb.com/about/apply-now?req=99",
                apply_resolve_status="ok",
                apply_resolve_reason="board_unwrap",
            ),
        ]
        # recent stamp is years after `now` if we use real ISO vs a small now.
        # Use cooldown 0 for the positive case, then a separate cooldown check.
        picked = drain.select_adzuna_drain_candidates(jobs, limit=10, cooldown_s=0)
        ids = [j["id"] for j in picked]
        self.assertIn("old", ids)
        self.assertNotIn("li", ids)
        self.assertNotIn("easy", ids)
        self.assertNotIn("gone", ids)
        self.assertNotIn("hopped", ids)

    def test_cooldown_skips_recent_attempt(self) -> None:
        jobs = [
            _az("fresh", apply_resolve_at="2026-09-19T06:20:00+00:00"),
            _az("stale", apply_resolve_at="2026-09-19T05:00:00+00:00"),
        ]
        now = drain._parse_iso("2026-09-19T06:25:00+00:00")
        assert now is not None
        picked = drain.select_adzuna_drain_candidates(
            jobs, limit=10, now_ts=now, cooldown_s=900
        )
        self.assertEqual([j["id"] for j in picked], ["stale"])

    def test_drain_once_enqueues_without_linkedin_session(self) -> None:
        enqueued: list[str] = []

        def enqueue(kind, jid, payload):
            self.assertEqual(kind, "enrich")
            self.assertEqual(payload.get("source"), "adzuna_resolve_drain")
            enqueued.append(jid)
            return len(enqueued)

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_ADZUNA_RESOLVE_DRAIN", None)
            summary = drain.drain_once(
                load_jobs_fn=lambda: [_az("a"), _az("b", source="linkedin", source_names=["linkedin"], apply_url="https://www.linkedin.com/jobs/view/9")],
                enqueue_fn=enqueue,
                active_ids_fn=lambda: set(),
                batch_size=5,
                pause_s=0,
                cooldown_s=0,
                write_state=False,
            )
        self.assertEqual(summary["enqueued"], 1)
        self.assertEqual(enqueued, ["a"])
        self.assertIsNone(summary.get("session_ready"))


if __name__ == "__main__":
    unittest.main()
