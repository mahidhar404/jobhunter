#!/usr/bin/env python3
"""Tests for continuous-poll ↔ Discover merge orchestrator."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import poll_orchestrator as orch  # noqa: E402


class GapLookbackTests(unittest.TestCase):
    def test_gap_hours_and_lookback(self):
        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        stopped = "2026-09-01T12:00:00+00:00"  # 24h off
        gap = orch.gap_hours_since(stopped, now=now)
        self.assertAlmostEqual(gap, 24.0, places=3)
        self.assertEqual(orch.catchup_lookback_days(gap), 1)

        # 50h → 3d (ceil)
        gap2 = orch.gap_hours_since("2026-08-31T10:00:00+00:00", now=now)
        self.assertEqual(orch.catchup_lookback_days(gap2), 3)

        # Cap at Discover band (10)
        self.assertEqual(orch.catchup_lookback_days(30 * 24), 10)

    def test_missing_orch_state_does_not_invent_168h(self):
        """Missing orch / no history → small default, never Discover-max 168h."""
        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        # No stamp at all
        gap = orch.gap_hours_since(None, now=now)
        self.assertLess(gap, 168.0)
        self.assertLessEqual(gap, orch.DEFAULT_NO_HISTORY_GAP_HOURS + 0.001)
        self.assertEqual(gap, orch.no_history_gap_hours())

        # Missing orch file → default state with null last_poll_stopped_at
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "missing_orch.json"
            self.assertFalse(path.is_file())
            loaded = orch.read_orchestrator(path)
            self.assertIsNone(loaded.get("last_poll_stopped_at"))
            plan = orch.plan_start(loaded, now=now)
            self.assertEqual(plan["action"], "catchup")
            self.assertEqual(plan["gap_anchor"], "none")
            self.assertLess(plan["gap_hours"], 168.0)
            self.assertLessEqual(plan["gap_hours"], orch.DEFAULT_NO_HISTORY_GAP_HOURS + 0.001)
            # 2h default → 1d lookback (floor), not 7–10d
            self.assertEqual(plan["catchup_lookback_days"], 1)

    def test_plan_start_prefers_history_over_no_stamp(self):
        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        orch_state = orch.default_orchestrator()  # last_poll_stopped_at None
        # Poll tick 6h ago should win over inventing max lookback
        plan = orch.plan_start(
            orch_state,
            now=now,
            history={"last_poll_tick_at": "2026-09-02T06:00:00+00:00"},
        )
        self.assertEqual(plan["gap_anchor"], "last_poll_tick_at")
        self.assertAlmostEqual(plan["gap_hours"], 6.0, places=3)
        self.assertEqual(plan["catchup_lookback_days"], 1)

        # Explicit stop stamp still beats later discover finish
        orch_state["last_poll_stopped_at"] = "2026-09-01T12:00:00+00:00"
        plan2 = orch.plan_start(
            orch_state,
            now=now,
            history={
                "last_poll_tick_at": "2026-09-02T06:00:00+00:00",
                "last_discover_finished_at": "2026-09-02T10:00:00+00:00",
            },
        )
        self.assertEqual(plan2["gap_anchor"], "last_poll_stopped_at")
        self.assertAlmostEqual(plan2["gap_hours"], 24.0, places=3)

    def test_plan_start_always_catchup_when_merge_on(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "orch.json"
            state = orch.default_orchestrator()
            state["last_poll_stopped_at"] = "2026-09-02T01:00:00+00:00"
            orch.write_orchestrator(path, state)
            loaded = orch.read_orchestrator(path)
            now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
            plan = orch.plan_start(loaded, now=now)
            self.assertEqual(plan["action"], "catchup")
            self.assertGreater(plan["gap_hours"], 0)
            self.assertGreaterEqual(plan["catchup_lookback_days"], 1)
            self.assertEqual(plan["gap_anchor"], "last_poll_stopped_at")

    def test_mark_off_and_on(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "orch.json"
            orch.mark_off(path, stopped_at="2026-09-02T10:00:00+00:00")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["intent"], "off")
            self.assertEqual(raw["state"], "off")
            self.assertEqual(raw["last_poll_stopped_at"], "2026-09-02T10:00:00+00:00")
            orch.mark_intent_on_catchup(path, gap_hours=5.0, lookback_days=1)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["state"], "catchup")
            orch.mark_catchup_done_polling(path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["state"], "polling")

    def test_catchup_timeout_soft_and_hard(self):
        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        orch_state = orch.default_orchestrator()
        orch_state["intent"] = "on"
        orch_state["state"] = "catchup"
        orch_state["catchup_started_at"] = "2026-09-02T10:00:00+00:00"  # 120m ago
        # Soft: stranded (not live) past stale window
        should, reason = orch.should_force_polling_heal(
            orch_state, None, discovery_running=False, now=now, stale_minutes=45,
        )
        self.assertTrue(should)
        self.assertEqual(reason, "stale_catchup_state")
        # Soft: live Discover still owns → no soft heal yet
        should2, reason2 = orch.should_force_polling_heal(
            orch_state, None, discovery_running=True, now=now, stale_minutes=45,
        )
        self.assertFalse(should2)
        self.assertEqual(reason2, "discovery_running")
        # Hard: live catch-up past hard ceiling
        orch_state["catchup_started_at"] = "2026-09-01T12:00:00+00:00"  # 24h ago
        with mock.patch.dict(
            "os.environ", {"JOBHUNTER_CATCHUP_HARD_TIMEOUT_MIN": "360"}, clear=False,
        ):
            should3, reason3 = orch.should_force_polling_heal(
                orch_state, None, discovery_running=True, now=now,
            )
            self.assertTrue(should3)
            self.assertEqual(reason3, "hard_timeout_live_catchup")

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "orch.json"
            orch.mark_intent_on_catchup(path, gap_hours=5.0, lookback_days=1)
            out = orch.mark_catchup_timed_out_polling(path, reason="stale_catchup_state")
            self.assertEqual(out["state"], "polling")
            self.assertEqual(out["catchup_timeout_reason"], "stale_catchup_state")

    def test_independent_discover_default_off(self):
        self.assertTrue(orch.merge_enabled())
        self.assertFalse(orch.independent_discover_allowed())

    def test_plan_start_skips_catchup_during_peak_et(self):
        """Noon ET weekday must not auto-start Discover catch-up."""
        now = datetime(2026, 9, 2, 16, 0, tzinfo=timezone.utc)  # 12:00 ET Wednesday
        state = orch.default_orchestrator()
        state["last_poll_stopped_at"] = "2026-09-01T16:00:00+00:00"
        plan = orch.plan_start(state, now=now)
        self.assertEqual(plan["action"], "polling")
        self.assertIn("peak", plan["reason"])

    def test_plan_start_skips_catchup_weekend(self):
        now = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc)  # Saturday 08:00 ET
        state = orch.default_orchestrator()
        state["last_poll_stopped_at"] = "2026-09-04T12:00:00+00:00"
        plan = orch.plan_start(state, now=now)
        self.assertEqual(plan["action"], "polling")
        self.assertIn("weekend", plan["reason"])

    def test_plan_start_allows_catchup_off_peak_weekday(self):
        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)  # 08:00 ET Wednesday
        state = orch.default_orchestrator()
        state["last_poll_stopped_at"] = "2026-09-01T12:00:00+00:00"
        plan = orch.plan_start(state, now=now)
        self.assertEqual(plan["action"], "catchup")

    def test_stale_catchup_forces_polling_heal(self):
        """Stranded catch-up / incomplete merge past N minutes → force polling."""
        now = datetime(2026, 9, 2, 14, 0, tzinfo=timezone.utc)
        orch_state = orch.default_orchestrator()
        orch_state["intent"] = "on"
        orch_state["state"] = "catchup"
        orch_state["catchup_started_at"] = "2026-09-02T12:00:00+00:00"  # 120m ago

        should, reason = orch.should_force_polling_heal(
            orch_state,
            None,
            discovery_running=False,
            now=now,
            stale_minutes=45,
        )
        self.assertTrue(should)
        self.assertEqual(reason, "stale_catchup_state")

        # Live Discover within hard window must not be interrupted by soft timer.
        should_live, reason_live = orch.should_force_polling_heal(
            orch_state,
            None,
            discovery_running=True,
            now=now,
            stale_minutes=45,
        )
        self.assertFalse(should_live)
        self.assertEqual(reason_live, "discovery_running")

        # Hard timeout while Discover is live (past JOBHUNTER_CATCHUP_HARD_TIMEOUT_MIN).
        with mock.patch.object(orch, "catchup_hard_timeout_minutes", return_value=60.0):
            should_hard, reason_hard = orch.should_force_polling_heal(
                orch_state,
                None,
                discovery_running=True,
                now=now,
                stale_minutes=45,
            )
        self.assertTrue(should_hard)
        self.assertEqual(reason_hard, "hard_timeout_live_catchup")

        # Incomplete checkpoint alone (orch already polling) still heals.
        orch_poll = orch.default_orchestrator()
        orch_poll["intent"] = "on"
        orch_poll["state"] = "polling"
        ck = {
            "status": "incomplete",
            "updated_at": "2026-09-02T12:30:00+00:00",  # 90m ago
            "completion": {"merge": False},
        }
        should_ck, reason_ck = orch.should_force_polling_heal(
            orch_poll,
            ck,
            discovery_running=False,
            now=now,
            stale_minutes=45,
        )
        self.assertTrue(should_ck)
        self.assertEqual(reason_ck, "stale_incomplete_checkpoint")

        # Fresh incomplete within window → no heal.
        ck_fresh = {
            "status": "incomplete",
            "updated_at": "2026-09-02T13:50:00+00:00",  # 10m ago
        }
        should_fresh, reason_fresh = orch.should_force_polling_heal(
            orch_poll,
            ck_fresh,
            discovery_running=False,
            now=now,
            stale_minutes=45,
        )
        self.assertFalse(should_fresh)
        self.assertEqual(reason_fresh, "ok")

        # Timer disabled.
        should_off, reason_off = orch.should_force_polling_heal(
            orch_state,
            None,
            discovery_running=False,
            now=now,
            stale_minutes=0,
        )
        self.assertFalse(should_off)
        self.assertEqual(reason_off, "timer_disabled")


if __name__ == "__main__":
    unittest.main()
