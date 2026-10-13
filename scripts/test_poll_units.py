#!/usr/bin/env python3
"""Unit tests for poll_units night quiet hours + interval helpers."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import continuous_poll as cp  # noqa: E402
import poll_units as pu  # noqa: E402


ET = ZoneInfo("America/New_York")


class NightQuietHoursTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in (
            "JOBHUNTER_POLL_TZ",
            "JOBHUNTER_NIGHT_QUIET",
            "JOBHUNTER_NIGHT_QUIET_START",
            "JOBHUNTER_NIGHT_QUIET_END",
            "JOBHUNTER_NIGHT_INTERVAL_MULT",
            "JOBHUNTER_NIGHT_UNITS_FRACTION",
        ):
            os.environ.pop(key, None)

    def test_default_off_even_overnight(self):
        """Policy: night quiet is OFF unless JOBHUNTER_NIGHT_QUIET is set."""
        evening = datetime(2026, 9, 1, 22, 0, tzinfo=ET)
        morning = datetime(2026, 9, 2, 8, 30, tzinfo=ET)
        midday = datetime(2026, 9, 2, 10, 0, tzinfo=ET)
        self.assertFalse(pu.night_quiet_enabled())
        self.assertFalse(pu.in_night_quiet_hours(evening))
        self.assertFalse(pu.in_night_quiet_hours(morning))
        self.assertFalse(pu.in_night_quiet_hours(midday))
        self.assertEqual(pu.effective_interval_s(1200, evening), 1200)
        self.assertEqual(pu.night_units_limit(64, evening), 64)
        self.assertEqual(pu.night_interval_multiplier(evening), 1.0)

    def _enable_night_quiet(self) -> None:
        os.environ["JOBHUNTER_NIGHT_QUIET"] = "1"

    def test_quiet_evening_and_early_morning_when_enabled(self):
        self._enable_night_quiet()
        evening = datetime(2026, 9, 1, 22, 0, tzinfo=ET)
        morning = datetime(2026, 9, 2, 8, 30, tzinfo=ET)
        midday = datetime(2026, 9, 2, 10, 0, tzinfo=ET)
        self.assertTrue(pu.night_quiet_enabled())
        self.assertTrue(pu.in_night_quiet_hours(evening))
        self.assertTrue(pu.in_night_quiet_hours(morning))
        self.assertFalse(pu.in_night_quiet_hours(midday))

    def test_boundaries_6pm_inclusive_9am_exclusive_when_enabled(self):
        self._enable_night_quiet()
        at_6pm = datetime(2026, 9, 1, 18, 0, tzinfo=ET)
        at_859 = datetime(2026, 9, 2, 8, 59, tzinfo=ET)
        at_9am = datetime(2026, 9, 2, 9, 0, tzinfo=ET)
        self.assertTrue(pu.in_night_quiet_hours(at_6pm))
        self.assertTrue(pu.in_night_quiet_hours(at_859))
        self.assertFalse(pu.in_night_quiet_hours(at_9am))

    def test_effective_interval_triples_at_night_when_enabled(self):
        self._enable_night_quiet()
        night = datetime(2026, 9, 1, 20, 0, tzinfo=ET)
        day = datetime(2026, 9, 2, 12, 0, tzinfo=ET)
        self.assertEqual(pu.effective_interval_s(1200, night), 3600)
        self.assertEqual(pu.effective_interval_s(1200, day), 1200)

    def test_night_units_limit_cuts_budget_when_enabled(self):
        self._enable_night_quiet()
        night = datetime(2026, 9, 1, 23, 0, tzinfo=ET)
        day = datetime(2026, 9, 2, 11, 0, tzinfo=ET)
        self.assertEqual(pu.night_units_limit(64, night), 16)
        self.assertEqual(pu.night_units_limit(64, day), 64)

    def test_ramp_limit_keeps_full_budget_at_night(self):
        night = datetime(2026, 9, 1, 21, 0, tzinfo=ET)
        # Night cuts cold volume in _due_ats_units, not the VIP budget.
        state = {"started_at": "2026-08-01T00:00:00+00:00"}
        self.assertEqual(pu.ramp_limit(state, night), 64)

    def test_night_non_vip_cap_cuts_cold_not_vip_when_enabled(self):
        self._enable_night_quiet()
        night = datetime(2026, 9, 1, 21, 0, tzinfo=ET)
        day = datetime(2026, 9, 2, 12, 0, tzinfo=ET)
        self.assertEqual(pu.night_non_vip_cap(64, 5, night), 16)
        self.assertEqual(pu.night_non_vip_cap(64, 50, night), 14)
        self.assertEqual(pu.night_non_vip_cap(64, 5, day), 59)

    def test_vip_and_builtin_not_tripled_at_night_when_enabled(self):
        self._enable_night_quiet()
        night = datetime(2026, 9, 1, 20, 0, tzinfo=ET)
        self.assertEqual(
            pu.effective_interval_s(1200, night, platform="greenhouse"), 1200
        )
        self.assertEqual(
            pu.effective_interval_s(1800, night, source_id="builtin"), 1800
        )
        self.assertEqual(
            pu.effective_interval_s(1200, night, source_id="remoteok"), 3600
        )
        self.assertTrue(pu.night_quiet_exempt(platform="ashby"))
        self.assertFalse(pu.night_quiet_exempt(source_id="linkedin"))
        self.assertTrue(pu.night_quiet_exempt(source_id="rss_feeds"))
        self.assertTrue(pu.night_quiet_exempt(source_id="himalayas"))
        self.assertEqual(
            pu.effective_interval_s(25 * 60, night, source_id="rss_feeds"), 25 * 60
        )
        self.assertEqual(
            pu.effective_interval_s(15 * 60, night, source_id="himalayas"), 15 * 60
        )
        self.assertEqual(
            pu.effective_interval_s(4 * 3600, night, source_id="indeed"), 12 * 3600
        )

    def test_env_multiplier_override_when_enabled(self):
        self._enable_night_quiet()
        os.environ["JOBHUNTER_NIGHT_INTERVAL_MULT"] = "2"
        night = datetime(2026, 9, 1, 19, 0, tzinfo=ET)
        self.assertEqual(pu.effective_interval_s(1800, night), 3600)

    def test_kill_switch_zero_disables(self):
        os.environ["JOBHUNTER_NIGHT_QUIET"] = "0"
        night = datetime(2026, 9, 1, 20, 0, tzinfo=ET)
        self.assertFalse(pu.night_quiet_enabled())
        self.assertFalse(pu.in_night_quiet_hours(night))
        self.assertEqual(pu.effective_interval_s(1200, night), 1200)


class CeilingFloorConsistencyTests(unittest.TestCase):
    def test_ceiling_at_least_floor_per_tier(self):
        for tier in ("ACTIVE", "WARM", "COLD"):
            self.assertGreaterEqual(
                pu.ceiling_for_tier(tier),
                pu.floor_for_tier(tier),
                msg=tier,
            )

    def test_cold_unchanged_exponential_from_floor(self):
        """One zero-yield step doubles from cold floor toward ceiling."""
        base = pu.unit_backoff_base_s("COLD", "workable")
        nxt = pu.next_interval(base, "unchanged", "COLD", streak=1, platform="workable")
        self.assertGreaterEqual(nxt, pu.FLOOR_COLD_S)
        self.assertLessEqual(nxt, pu.ceiling_for_tier("COLD"))
        self.assertEqual(nxt, min(pu.ceiling_for_tier("COLD"), base * 2))

    def test_active_unchanged_capped_at_active_ceiling(self):
        high_streak = 20
        nxt = pu.next_interval(
            pu.FLOOR_ACTIVE_S, "unchanged", "ACTIVE", streak=high_streak,
        )
        self.assertEqual(nxt, pu.CEILING_ACTIVE_S)


class ContinuousPollNightDueTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["JOBHUNTER_NIGHT_QUIET"] = "1"

    def tearDown(self) -> None:
        os.environ.pop("JOBHUNTER_POLL_TZ", None)
        os.environ.pop("JOBHUNTER_NIGHT_QUIET", None)

    def test_is_due_respects_night_multiplier(self):
        state = cp.default_state()
        # 19:00 ET = 23:00 UTC in September (EDT, UTC-4)
        now = datetime(2026, 9, 1, 23, 0, tzinfo=ZoneInfo("UTC"))
        # last check 90 minutes ago; day interval 60m -> due by day, not due at 3x night
        last = datetime(2026, 9, 1, 21, 30, tzinfo=ZoneInfo("UTC"))
        cp.mark_checked(state, "remoteok", ok=True, now=last, base_interval_s=60 * 60)
        state["sources"]["remoteok"]["interval_s"] = 60 * 60
        intervals = {"remoteok": 60 * 60}
        self.assertFalse(cp.is_due("remoteok", state, now=now, intervals=intervals))
        later = datetime(2026, 9, 2, 1, 0, tzinfo=ZoneInfo("UTC"))
        self.assertTrue(cp.is_due("remoteok", state, now=later, intervals=intervals))

    def test_builtin_stays_due_at_night_without_triple(self):
        state = cp.default_state()
        now = datetime(2026, 9, 1, 23, 0, tzinfo=ZoneInfo("UTC"))
        last = datetime(2026, 9, 1, 21, 30, tzinfo=ZoneInfo("UTC"))
        cp.mark_checked(state, "builtin", ok=True, now=last, base_interval_s=60 * 60)
        state["sources"]["builtin"]["interval_s"] = 60 * 60
        intervals = {"builtin": 60 * 60}
        self.assertTrue(cp.is_due("builtin", state, now=now, intervals=intervals))

    def test_rss_and_himalayas_stay_due_at_night_without_triple(self):
        state = cp.default_state()
        now = datetime(2026, 9, 1, 23, 0, tzinfo=ZoneInfo("UTC"))
        last = datetime(2026, 9, 1, 21, 30, tzinfo=ZoneInfo("UTC"))
        for sid, interval in (("rss_feeds", 25 * 60), ("himalayas", 15 * 60)):
            cp.mark_checked(state, sid, ok=True, now=last, base_interval_s=interval)
            state["sources"][sid]["interval_s"] = interval
            self.assertTrue(
                cp.is_due(sid, state, now=now, intervals={sid: interval}),
                msg=sid,
            )


class CircuitBreakerTests(unittest.TestCase):
    def test_failed_streak_opens_circuit(self):
        from datetime import timezone

        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        for _ in range(pu.CIRCUIT_FAILURES - 1):
            pu.update_unit_after_check(rec, outcome="failed", tier="ACTIVE", now=now)
            self.assertFalse(pu.is_circuit_open(rec, now))
        pu.update_unit_after_check(rec, outcome="failed", tier="ACTIVE", now=now)
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertIsNotNone(rec.get("circuit_open_until"))

    def test_circuit_expires(self):
        from datetime import timedelta, timezone

        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        rec = {
            "circuit_open_until": (now + timedelta(seconds=60))
            .replace(tzinfo=timezone.utc)
            .isoformat()
        }
        self.assertTrue(pu.is_circuit_open(rec, now))
        later = now + timedelta(seconds=120)
        self.assertFalse(pu.is_circuit_open(rec, later))

    def test_due_ats_units_skips_open_circuit(self):
        from datetime import timezone
        from unittest import mock

        now = datetime(2026, 9, 2, 15, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        state["units"]["greenhouse:open"] = {
            "interval_s": 60,
            "circuit_open_until": (now + __import__("datetime").timedelta(hours=1))
            .replace(tzinfo=timezone.utc)
            .isoformat(),
        }
        state["units"]["greenhouse:ok"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=[
            ("greenhouse", "open"),
            ("greenhouse", "ok"),
        ]), mock.patch("poll_units.compute_tier", return_value="ACTIVE"), mock.patch(
            "poll_units._active_set", return_value=set()
        ):
            due, deferred = cp._due_ats_units(state, now, limit=10)
        self.assertEqual(due, [("greenhouse", "ok")])
        self.assertEqual(deferred, 0)


class ZeroYieldSkipTests(unittest.TestCase):
    def test_active_never_skipped(self):
        with mock.patch("ats_board_activity.should_skip_cold", return_value=True):
            self.assertFalse(
                pu.should_skip_zero_yield_unit("lever", "binance", "ACTIVE")
            )

    def test_cold_skipped_after_threshold(self):
        with mock.patch("ats_board_activity.should_skip_cold", return_value=True) as fn:
            self.assertTrue(
                pu.should_skip_zero_yield_unit("workable", "ghost", "COLD")
            )
            fn.assert_called_once_with("workable", "ghost", max_zero_hits=5)

    def test_vip_never_zero_yield_skipped(self):
        with mock.patch("ats_board_activity.should_skip_cold", return_value=True):
            self.assertFalse(
                pu.should_skip_zero_yield_unit("ashby", "ghost", "COLD")
            )
            self.assertFalse(
                pu.should_skip_zero_yield_unit("greenhouse", "acme", "WARM")
            )

    def test_due_ats_zero_yield_stale_still_selected(self):
        """Ghosts past t_max stay in oldest-first -> skip is defer, not disable."""
        now = datetime(2026, 9, 14, 16, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        state["units"]["workable:ghost"] = {
            "interval_s": 7200,
            "last_checked_at": "2026-09-01T00:00:00+00:00",
            "last_ok_at": "2026-09-01T00:00:00+00:00",
        }
        state["units"]["workable:fresh_ghost"] = {
            "interval_s": 7200,
            "last_checked_at": (now - timedelta(minutes=10)).isoformat(),
            "last_ok_at": (now - timedelta(minutes=10)).isoformat(),
        }
        slugs = [("workable", "ghost"), ("workable", "fresh_ghost")]
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", return_value="WARM"
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=True
        ):
            due, _ = cp._due_ats_units(state, now, limit=8)
        self.assertEqual(due, [("workable", "ghost")])

    def test_due_ats_oldest_stale_ghost_first(self):
        now = datetime(2026, 9, 14, 16, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        state["coverage_adaptation"] = {
            "level": 4,
            "coverage_slots": 32,
            "interval_scale": 0.25,
        }
        state["units"]["workable:newer"] = {
            "interval_s": 7200,
            "last_checked_at": "2026-09-10T00:00:00+00:00",
            "last_ok_at": "2026-09-10T00:00:00+00:00",
        }
        state["units"]["workable:older"] = {
            "interval_s": 7200,
            "last_checked_at": "2026-09-01T00:00:00+00:00",
            "last_ok_at": "2026-09-01T00:00:00+00:00",
        }
        slugs = [("workable", "newer"), ("workable", "older")]
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", return_value="WARM"
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=True
        ):
            due, _ = cp._due_ats_units(state, now, limit=8)
        self.assertEqual(due[0], ("workable", "older"))

    def test_due_ats_prefers_active_tier(self):
        from datetime import timezone

        now = datetime(2026, 9, 3, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        state["units"]["greenhouse:warm"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }
        state["units"]["greenhouse:active"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }

        def tier_side_effect(plat, slug, **kwargs):
            return "ACTIVE" if slug == "active" else "WARM"

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=[
            ("greenhouse", "warm"),
            ("greenhouse", "active"),
        ]), mock.patch("poll_units.compute_tier", side_effect=tier_side_effect), mock.patch(
            "poll_units._active_set", return_value=set()
        ), mock.patch("poll_units.should_skip_zero_yield_unit", return_value=False):
            due, _ = cp._due_ats_units(state, now, limit=1)
        self.assertEqual(due, [("greenhouse", "active")])

    def test_units_default_is_64_not_160(self):
        self.assertEqual(pu.UNITS_PER_TICK_DEFAULT, 64)
        self.assertNotEqual(pu.UNITS_PER_TICK_DEFAULT, 160)
        prev = os.environ.pop("JOBHUNTER_UNITS_PER_TICK", None)
        try:
            self.assertEqual(pu.units_per_tick(), 64)
        finally:
            if prev is not None:
                os.environ["JOBHUNTER_UNITS_PER_TICK"] = prev

    def test_due_ats_prefer_hot_keeps_cold_when_only_cold_due(self):
        from datetime import timezone

        now = datetime(2026, 9, 3, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        state["units"]["greenhouse:cold"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=[
            ("greenhouse", "cold"),
        ]), mock.patch("poll_units.compute_tier", return_value="COLD"), mock.patch(
            "poll_units._active_set", return_value=set()
        ), mock.patch("poll_units.should_skip_zero_yield_unit", return_value=False):
            due, _ = cp._due_ats_units(state, now, limit=10, prefer_hot=True)
        self.assertEqual(due, [("greenhouse", "cold")])

    def test_due_ats_prefer_hot_drops_cold_when_warm_due(self):
        from datetime import timezone

        now = datetime(2026, 9, 3, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        for slug in ("warm", "cold"):
            state["units"][f"breezy:{slug}"] = {
                "interval_s": 60,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
            }

        def tier_side_effect(plat, slug, **kwargs):
            return "WARM" if slug == "warm" else "COLD"

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=[
            ("breezy", "warm"),
            ("breezy", "cold"),
        ]), mock.patch("poll_units.compute_tier", side_effect=tier_side_effect), mock.patch(
            "poll_units._active_set", return_value=set()
        ), mock.patch("poll_units.should_skip_zero_yield_unit", return_value=False):
            due, _ = cp._due_ats_units(state, now, limit=10, prefer_hot=True)
        # Reserved coverage slot takes COLD; leftover VIP slots may take WARM.
        self.assertIn(("breezy", "cold"), due)
        self.assertIn(("breezy", "warm"), due)


class ScoutSlowLaneTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in (
            "JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN",
            "JOBHUNTER_SCOUT_POLL_RESULTS_PER_TERM",
            "JOBHUNTER_SCOUT_CIRCUIT_OPEN_S",
            "JOBHUNTER_CONTINUOUS_POLL_SCOUT",
            "JOBHUNTER_CONTINUOUS_POLL_BUILTIN_TERMS_PER_RUN",
        ):
            os.environ.pop(key, None)

    def test_builtin_drip_two_terms_per_tick(self):
        state: dict = {}
        first = pu.next_builtin_terms(state)
        self.assertEqual(
            first,
            [pu.BUILTIN_CONTINUOUS_TERMS[0], pu.BUILTIN_CONTINUOUS_TERMS[1]],
        )
        second = pu.next_builtin_terms(state)
        self.assertEqual(
            second,
            [pu.BUILTIN_CONTINUOUS_TERMS[2], pu.BUILTIN_CONTINUOUS_TERMS[3]],
        )
        self.assertEqual(state["builtin_term_idx"], 4)

    def test_builtin_terms_per_run_env_clamp(self):
        os.environ["JOBHUNTER_CONTINUOUS_POLL_BUILTIN_TERMS_PER_RUN"] = "1"
        state: dict = {}
        self.assertEqual(pu.next_builtin_terms(state), [pu.BUILTIN_CONTINUOUS_TERMS[0]])
        self.assertEqual(state["builtin_term_idx"], 1)

    def test_builtin_failed_streak_opens_circuit(self):
        from datetime import timezone

        now = datetime(2026, 9, 11, 12, 0, tzinfo=timezone.utc)
        rec = {
            "interval_s": 30 * 60,
            "consecutive_failed": 0,
            "consecutive_unchanged": 0,
        }
        for _ in range(pu.BUILTIN_CIRCUIT_FAILURES - 1):
            pu.update_source_after_check(
                rec, source_id="builtin", outcome="failed", now=now,
                base_interval_s=30 * 60,
            )
            self.assertFalse(pu.is_circuit_open(rec, now))
        pu.update_source_after_check(
            rec, source_id="builtin", outcome="failed", now=now,
            base_interval_s=30 * 60,
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        until = rec.get("circuit_open_until")
        self.assertIsNotNone(until)
        self.assertEqual(rec.get("circuit_reason"), "empty_or_failed_search")
        later = now + timedelta(seconds=pu.BUILTIN_CIRCUIT_OPEN_S + 1)
        self.assertFalse(pu.is_circuit_open(rec, later))
        self.assertGreaterEqual(pu.BUILTIN_CIRCUIT_OPEN_S, 2 * 3600)
        self.assertLessEqual(pu.BUILTIN_CIRCUIT_OPEN_S, 4 * 3600)

    def test_builtin_blocker_opens_circuit_immediately(self):
        from datetime import timezone

        now = datetime(2026, 9, 11, 12, 0, tzinfo=timezone.utc)
        rec = {
            "interval_s": 30 * 60,
            "consecutive_failed": 1,
            "consecutive_unchanged": 0,
        }
        self.assertTrue(pu.builtin_error_is_blocker("failed: builtin_blocker:login_wall"))
        self.assertTrue(pu.builtin_error_is_blocker("HTTP 429 exhausted for url"))
        self.assertFalse(pu.builtin_error_is_blocker("empty listing -> 0 search URLs"))
        pu.open_builtin_circuit(rec, now, reason="builtin_blocker:login_wall")
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertIn("login_wall", rec.get("circuit_reason") or "")
        later = now + timedelta(seconds=pu.BUILTIN_BLOCKER_CIRCUIT_OPEN_S + 1)
        self.assertFalse(pu.is_circuit_open(rec, later))

    def test_builtin_blocker_circuit_survives_partial_changed(self):
        """429/login open must not clear when the same tick merges a partial yield."""
        from datetime import timezone

        now = datetime(2026, 9, 18, 9, 27, tzinfo=timezone.utc)
        rec = {
            "interval_s": 60 * 60,
            "consecutive_failed": 1,
            "consecutive_unchanged": 0,
        }
        pu.open_builtin_circuit(rec, now, reason="HTTP 429 exhausted for url")
        until = rec.get("circuit_open_until")
        self.assertTrue(pu.is_circuit_open(rec, now))
        pu.update_source_after_check(
            rec,
            source_id="builtin",
            outcome="changed",
            now=now,
            base_interval_s=60 * 60,
            relevant_new=3,
        )
        self.assertEqual(rec.get("circuit_open_until"), until)
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(int(rec["interval_s"]), 60 * 60)
        # Empty/failed streak circuits still clear on a real hit.
        rec2 = {
            "interval_s": 60 * 60,
            "consecutive_failed": 0,
            "consecutive_unchanged": 0,
        }
        for _ in range(pu.BUILTIN_CIRCUIT_FAILURES):
            pu.update_source_after_check(
                rec2,
                source_id="builtin",
                outcome="failed",
                now=now,
                base_interval_s=60 * 60,
            )
        self.assertTrue(pu.is_circuit_open(rec2, now))
        self.assertEqual(rec2.get("circuit_reason"), "empty_or_failed_search")
        pu.update_source_after_check(
            rec2,
            source_id="builtin",
            outcome="changed",
            now=now,
            base_interval_s=60 * 60,
            relevant_new=1,
        )
        self.assertIsNone(rec2.get("circuit_open_until"))
        self.assertFalse(pu.is_circuit_open(rec2, now))

    def test_changed_outcome_resets_empty_streak_without_yield(self):
        """Listing hash changed is a hit -> do not empty-stretch even at 0 relevant."""
        from datetime import timezone

        now = datetime(2026, 9, 11, 16, 0, tzinfo=timezone.utc)
        rec = {
            "interval_s": 1200,
            "consecutive_unchanged": 4,
            "consecutive_failed": 0,
        }
        pu.update_source_after_check(
            rec,
            source_id="greenhouse",
            outcome="changed",
            now=now,
            base_interval_s=1200,
            relevant_new=0,
        )
        self.assertEqual(rec["consecutive_unchanged"], 0)
        self.assertEqual(int(rec["interval_s"]), 1200)

    def test_remoteok_empty_keeps_mean_fail_backs_off(self):
        """RemoteOK: unchanged stays at 1h mean; failures stretch toward 12h tmax."""
        from datetime import timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        mean = pu.INTERVAL_REMOTEOK_S
        self.assertEqual(mean, 60 * 60)
        self.assertEqual(pu.REMOTEOK_TMAX_S, 12 * 3600)
        rec = {
            "interval_s": mean,
            "consecutive_unchanged": 0,
            "consecutive_failed": 0,
        }
        pu.update_source_after_check(
            rec,
            source_id="remoteok",
            outcome="unchanged",
            now=now,
            base_interval_s=mean,
            relevant_new=0,
        )
        self.assertEqual(int(rec["interval_s"]), mean)
        self.assertEqual(int(rec["consecutive_unchanged"]), 1)
        pu.update_source_after_check(
            rec,
            source_id="remoteok",
            outcome="failed",
            now=now,
            base_interval_s=mean,
        )
        self.assertEqual(int(rec["interval_s"]), 2 * 3600)
        pu.update_source_after_check(
            rec,
            source_id="remoteok",
            outcome="failed",
            now=now,
            base_interval_s=mean,
        )
        self.assertEqual(int(rec["interval_s"]), 4 * 3600)

    def test_term_rotation_advances_cursor(self):
        state: dict = {}
        first = pu.next_scout_terms(state, "indeed", n=3)
        self.assertEqual(len(first), 3)
        self.assertEqual(first, pu.SCOUT_CONTINUOUS_TERMS[:3])
        second = pu.next_scout_terms(state, "indeed", n=3)
        self.assertEqual(second, pu.SCOUT_CONTINUOUS_TERMS[3:6])
        # Independent cursors per source
        li = pu.next_scout_terms(state, "linkedin", n=2)
        self.assertEqual(li, pu.SCOUT_CONTINUOUS_TERMS[:2])
        self.assertEqual(state["scout_term_idx"]["indeed"], 6)
        self.assertEqual(state["scout_term_idx"]["linkedin"], 2)

    def test_terms_per_run_clamped(self):
        os.environ["JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN"] = "99"
        self.assertEqual(pu.scout_terms_per_run(), pu.SCOUT_TERMS_PER_RUN_MAX)
        os.environ["JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN"] = "1"
        self.assertEqual(pu.scout_terms_per_run(), pu.SCOUT_TERMS_PER_RUN_MIN)

    def test_challenge_opens_circuit_and_blocks_due(self):
        from datetime import timezone

        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        self.assertTrue(pu.scout_error_is_challenge("HTTP 429 too many requests"))
        self.assertTrue(pu.scout_error_is_challenge("blocked by captcha wall"))
        self.assertTrue(pu.scout_error_is_challenge("indeed login_wall -> stop"))
        self.assertTrue(pu.scout_error_is_challenge("login wall detected"))
        self.assertFalse(pu.scout_error_is_challenge("timeout after 90s"))
        cp.mark_checked(
            state, "linkedin", ok=False,
            error="LinkedIn 429 Blocked -> too many requests",
            now=now,
        )
        rec = state["sources"]["linkedin"]
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertFalse(
            cp.is_due("linkedin", state, now=now, intervals={"linkedin": 60})
        )
        # Peak ET weekday so overnight scout-delay does not hide the reset.
        later = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)  # 12:00 ET
        self.assertFalse(pu.is_circuit_open(rec, later))
        self.assertTrue(
            cp.is_due("linkedin", state, now=later, intervals={"linkedin": 60})
        )

    def test_scout_intervals_match_slow_lane(self):
        self.assertEqual(pu.INTERVAL_SCOUT_INDEED_S, 60 * 60)
        self.assertEqual(pu.INTERVAL_SCOUT_LINKEDIN_S, 60 * 60)
        self.assertEqual(pu.FLOOR_WARM_S, 60 * 60)
        self.assertEqual(pu.INTERVAL_BUILTIN_S, 60 * 60)
        self.assertEqual(pu.SCOUT_LEAN_HOURS_OLD, 24)
        self.assertEqual(pu.SCOUT_POLL_RESULTS_PER_TERM, 50)

    def test_continuous_feed_terms_drop_noisy_buckets(self):
        self.assertEqual(
            pu.JOBICY_CONTINUOUS_INDUSTRIES,
            ("data-science", "engineering"),
        )
        self.assertEqual(
            pu.REMOTEOK_CONTINUOUS_TAGS,
            ("python", "data", "ml", "ai", "datascience"),
        )
        self.assertNotIn("devops", pu.REMOTEOK_CONTINUOUS_TAGS)
        self.assertNotIn("admin", pu.JOBICY_CONTINUOUS_INDUSTRIES)
        self.assertEqual(pu.SCOUT_TERMS_PER_RUN_DEFAULT, 8)
        self.assertEqual(pu.scout_results_per_term(), 50)
        self.assertEqual(pu.PEAK_END_HM, (19, 0))
        self.assertIn((18, 20), pu.FLOOR_ANCHORS_HM)
        self.assertIn((20, 10), pu.FLOOR_ANCHORS_HM)


class AtsSlotSplitTests(unittest.TestCase):
    def test_64_is_52_plus_12(self):
        self.assertEqual(pu.ats_slot_split(64), (52, 12))
        self.assertEqual(pu.ATS_VIP_SLOTS + pu.ATS_COVERAGE_SLOTS, 64)

    def test_adapted_coverage_slots_max(self):
        self.assertEqual(pu.ats_slot_split(64, coverage_slots=16), (48, 16))
        self.assertEqual(pu.ats_slot_split(64, coverage_slots=32), (32, 32))
        self.assertEqual(pu.ATS_COVERAGE_SLOTS_MAX, 32)

    def test_due_ats_reserves_coverage_when_vip_fills_budget(self):
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))  # 12:00 ET weekday
        state = cp.default_state()
        slugs = [("greenhouse", f"vip{i}") for i in range(70)]
        slugs += [("workable", f"cold{i}") for i in range(20)]
        for plat, slug in slugs:
            state["units"][f"{plat}:{slug}"] = {
                "interval_s": 60,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
                "last_ok_at": "2020-01-01T00:00:00+00:00",
            }

        def tier_side_effect(plat, slug, **kwargs):
            return "COLD" if plat == "workable" else "ACTIVE"

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", side_effect=tier_side_effect
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=False
        ):
            due, deferred = cp._due_ats_units(state, now, limit=64)
        vip = [(p, s) for p, s in due if p == "greenhouse"]
        cov = [(p, s) for p, s in due if p == "workable"]
        self.assertEqual(len(vip), 52, due)
        self.assertEqual(len(cov), 12, due)
        self.assertEqual(len(due), 64)
        self.assertGreater(deferred, 0)

    def test_due_ats_adapted_coverage_slots(self):
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        state["coverage_adaptation"] = {
            "level": 4,
            "coverage_slots": 32,
            "interval_scale": 0.25,
        }
        slugs = [("greenhouse", f"vip{i}") for i in range(70)]
        slugs += [("workable", f"cold{i}") for i in range(50)]
        for plat, slug in slugs:
            state["units"][f"{plat}:{slug}"] = {
                "interval_s": 60,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
                "last_ok_at": "2020-01-01T00:00:00+00:00",
            }

        def tier_side_effect(plat, slug, **kwargs):
            return "COLD" if plat == "workable" else "ACTIVE"

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", side_effect=tier_side_effect
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=False
        ):
            due, _ = cp._due_ats_units(state, now, limit=64)
        cov = [(p, s) for p, s in due if p == "workable"]
        vip = [(p, s) for p, s in due if p == "greenhouse"]
        self.assertEqual(len(cov), 32, due)
        self.assertEqual(len(vip), 32, due)


class FlakyAtsCircuitTests(unittest.TestCase):
    def test_pinpoint_circuits_after_three_failures(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=2 * 3600)
        rec["unit_key"] = "pinpoint:acme"
        for i in range(pu.FLAKY_CIRCUIT_FAILURES - 1):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="pinpoint",
            )
            self.assertFalse(pu.is_circuit_open(rec, now), i)
        pu.update_unit_after_check(
            rec, outcome="failed", tier="WARM", now=now, platform="pinpoint",
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "flaky_ats_failures")

    def test_personio_http_429_opens_coverage_circuit(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=2 * 3600)
        rec["unit_key"] = "personio:salesforce"
        pu.update_unit_after_check(
            rec, outcome="http_429", tier="WARM", now=now, platform="personio",
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "http_429")
        self.assertEqual(rec.get("consecutive_failed"), 1)
        later = now + __import__("datetime").timedelta(
            seconds=pu.COVERAGE_ATS_429_CIRCUIT_OPEN_S + 1
        )
        self.assertFalse(pu.is_circuit_open(rec, later))

    def test_coverage_ats_fail_circuit_sets_reason(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=2 * 3600)
        rec["unit_key"] = "bamboohr:acme"
        for _ in range(pu.CIRCUIT_FAILURES):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="bamboohr",
            )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "consecutive_failures")


class ChronicFailParkTests(unittest.TestCase):
    def test_bamboohr_chronic_fail_parks_for_a_week(self):
        now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=3600)
        rec["unit_key"] = "bamboohr:vpl"
        for _ in range(pu.CHRONIC_FAIL_STREAK - 1):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="bamboohr",
            )
        self.assertEqual(rec.get("circuit_reason"), "consecutive_failures")
        self.assertFalse(
            pu.is_circuit_open(rec, now + timedelta(seconds=pu.CIRCUIT_OPEN_S + 5))
        )
        pu.update_unit_after_check(
            rec, outcome="failed", tier="WARM", now=now, platform="bamboohr",
        )
        self.assertEqual(rec.get("consecutive_failed"), pu.CHRONIC_FAIL_STREAK)
        self.assertEqual(rec.get("circuit_reason"), "chronic_failures")
        still = now + timedelta(hours=6)
        self.assertTrue(pu.is_circuit_open(rec, still))
        later = now + timedelta(seconds=pu.CHRONIC_FAIL_PARK_S + 5)
        self.assertFalse(pu.is_circuit_open(rec, later))

    def test_greenhouse_failures_do_not_chronic_park(self):
        now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        rec["unit_key"] = "greenhouse:acme"
        for _ in range(pu.CHRONIC_FAIL_STREAK + 2):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="greenhouse",
            )
        self.assertNotEqual(rec.get("circuit_reason"), "chronic_failures")
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertFalse(
            pu.is_circuit_open(rec, now + timedelta(hours=2))
        )

    def test_heal_parks_recent_chronic_coverage_only(self):
        now = datetime(2026, 10, 12, 12, 0, tzinfo=timezone.utc)
        units = {
            "bamboohr:vpl": {
                "unit_key": "bamboohr:vpl",
                "consecutive_failed": 152,
                "outcome": "failed",
                "tier": "WARM",
                "last_checked_at": (now - timedelta(hours=2)).isoformat(),
                "circuit_open_until": None,
            },
            "bamboohr:quiet": {
                "consecutive_failed": 0,
                "outcome": "unchanged",
                "last_checked_at": now.isoformat(),
            },
            "greenhouse:old": {
                "consecutive_failed": 40,
                "outcome": "failed",
                "last_checked_at": (now - timedelta(hours=1)).isoformat(),
            },
            "bamboohr:probe": {
                "consecutive_failed": 80,
                "outcome": "failed",
                "last_checked_at": (now - timedelta(hours=8)).isoformat(),
                "circuit_open_until": None,
            },
        }
        n = pu.park_chronic_fail_units(units, now)
        self.assertEqual(n, 1)
        self.assertEqual(units["bamboohr:vpl"]["circuit_reason"], "chronic_failures")
        self.assertTrue(pu.is_circuit_open(units["bamboohr:vpl"], now))
        self.assertIsNone(units["greenhouse:old"].get("circuit_reason"))
        self.assertIsNone(units["bamboohr:probe"].get("circuit_open_until"))
        self.assertEqual(pu.park_chronic_fail_units(units, now), 0)

    def test_state_migrate_parks_chronic_bamboohr(self):
        real_now = datetime.now(timezone.utc)
        raw = {
            "units": {
                "bamboohr:vpl": {
                    "consecutive_failed": 152,
                    "outcome": "failed",
                    "tier": "WARM",
                    "interval_s": 14400,
                    "last_checked_at": (real_now - timedelta(hours=1)).isoformat(),
                    "circuit_open_until": None,
                }
            }
        }
        out = cp._migrate_state(raw)
        rec = out["units"]["bamboohr:vpl"]
        self.assertEqual(rec.get("circuit_reason"), "chronic_failures")
        self.assertTrue(pu.is_circuit_open(rec, real_now))


class AshbyCircuitTests(unittest.TestCase):
    def test_ashby_slug_pollable_rejects_whitespace(self):
        self.assertTrue(pu.ashby_slug_is_pollable("p-1ai"))
        self.assertTrue(pu.ashby_slug_is_pollable("edison%20scientific"))
        self.assertFalse(pu.ashby_slug_is_pollable("p-1 ai"))
        self.assertFalse(pu.ashby_slug_is_pollable(""))
        self.assertTrue(pu.should_skip_ashby_unit("ashby", "p-1 ai"))
        self.assertFalse(pu.should_skip_ashby_unit("ashby", "acme"))
        self.assertFalse(pu.should_skip_ashby_unit("greenhouse", "p-1 ai"))

    def test_teamtailor_short_slug_circuit_heal_once(self):
        state = {
            "units": {
                "teamtailor:grouponede": {
                    "circuit_open_until": "2099-01-01T00:00:00+00:00",
                    "circuit_reason": "flaky_ats_failures",
                    "consecutive_failed": 5,
                    "outcome": "failed",
                },
                "teamtailor:spokeo.na.teamtailor.com": {
                    "circuit_open_until": "2099-01-01T00:00:00+00:00",
                    "circuit_reason": "flaky_ats_failures",
                    "consecutive_failed": 5,
                    "outcome": "failed",
                },
            }
        }
        n = pu.heal_teamtailor_short_slug_circuits(state)
        self.assertEqual(n, 1)
        short = state["units"]["teamtailor:grouponede"]
        self.assertIsNone(short["circuit_open_until"])
        self.assertEqual(short["consecutive_failed"], 0)
        host = state["units"]["teamtailor:spokeo.na.teamtailor.com"]
        self.assertEqual(host["circuit_reason"], "flaky_ats_failures")
        self.assertEqual(pu.heal_teamtailor_short_slug_circuits(state), 0)
        self.assertTrue(state["teamtailor_short_slug_healed"])

    def test_clear_expired_circuits_keeps_live_opens(self):
        now = datetime(2026, 9, 27, 12, 0, tzinfo=ZoneInfo("UTC"))
        state = {
            "units": {
                "personio:old": {
                    "circuit_open_until": "2026-09-15T00:00:00+00:00",
                    "circuit_reason": "http_429",
                    "last_ok_at": "2026-09-10T00:00:00+00:00",
                },
                "ashby:live": {
                    "circuit_open_until": "2026-09-28T00:00:00+00:00",
                    "circuit_reason": "ashby_challenge",
                },
            },
            "sources": {
                "builtin": {
                    "circuit_open_until": "2026-09-01T00:00:00+00:00",
                    "circuit_reason": "builtin_blocker",
                },
            },
        }
        n = pu.clear_expired_circuits(state, now)
        self.assertEqual(n, 2)
        self.assertIsNone(state["units"]["personio:old"]["circuit_open_until"])
        self.assertIsNone(state["units"]["personio:old"]["circuit_reason"])
        self.assertEqual(
            state["units"]["ashby:live"]["circuit_open_until"],
            "2026-09-28T00:00:00+00:00",
        )
        self.assertIsNone(state["sources"]["builtin"]["circuit_open_until"])
        self.assertEqual(state["units"]["personio:old"]["last_ok_at"], "2026-09-10T00:00:00+00:00")

    def test_ashby_circuits_after_three_failures(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=20 * 60)
        rec["unit_key"] = "ashby:acme"
        for i in range(pu.ASHBY_CIRCUIT_FAILURES - 1):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="ashby",
            )
            self.assertFalse(pu.is_circuit_open(rec, now), i)
        pu.update_unit_after_check(
            rec, outcome="failed", tier="WARM", now=now, platform="ashby",
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "ashby_failures")

    def test_ashby_challenge_opens_day_circuit(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=20 * 60)
        rec["unit_key"] = "ashby:acme"
        pu.update_unit_after_check(
            rec, outcome="challenge", tier="WARM", now=now, platform="ashby",
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "ashby_challenge")
        later = now + __import__("datetime").timedelta(
            seconds=pu.ASHBY_CHALLENGE_CIRCUIT_OPEN_S + 1
        )
        self.assertFalse(pu.is_circuit_open(rec, later))

    def test_ashby_invalid_slug_demotes(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=20 * 60)
        rec["unit_key"] = "ashby:p-1 ai"
        pu.update_unit_after_check(
            rec, outcome="failed", tier="WARM", now=now, platform="ashby",
        )
        self.assertEqual(rec.get("circuit_reason"), "ashby_invalid_slug")
        self.assertTrue(pu.is_http_404_demoted(rec))
        self.assertTrue(pu.is_circuit_open(rec, now))

    def test_http_404_sets_circuit_reason(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=ZoneInfo("UTC"))
        rec = pu.empty_unit_state(interval_s=20 * 60)
        rec["unit_key"] = "ashby:egra"
        pu.update_unit_after_check(
            rec, outcome="http_404", tier="WARM", now=now, platform="ashby",
        )
        self.assertEqual(rec.get("circuit_reason"), "http_404")
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertTrue(rec.get("circuit_open_until"))

    def test_due_ats_skips_invalid_ashby_slug(self):
        now = datetime(2026, 9, 14, 15, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        state["units"]["ashby:p-1 ai"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }
        state["units"]["ashby:ok"] = {
            "interval_s": 60,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        }
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=[
            ("ashby", "p-1 ai"),
            ("ashby", "ok"),
        ]), mock.patch("poll_units.compute_tier", return_value="ACTIVE"), mock.patch(
            "poll_units._active_set", return_value=set()
        ):
            due, deferred = cp._due_ats_units(state, now, limit=10)
        self.assertEqual(due, [("ashby", "ok")])
        self.assertEqual(deferred, 0)


class NightQuietMetaTests(unittest.TestCase):
    def test_clear_stale_night_quiet_meta_when_off(self):
        prev = os.environ.pop("JOBHUNTER_NIGHT_QUIET", None)
        try:
            state = {
                "night_quiet": True,
                "_ats_probe_meta": {
                    "workable:x": {"night_quiet": True, "coverage_slot": True},
                },
            }
            self.assertFalse(pu.night_quiet_enabled())
            n = pu.clear_stale_night_quiet_meta(state)
            self.assertGreaterEqual(n, 1)
            self.assertFalse(state["night_quiet"])
            self.assertFalse(state["_ats_probe_meta"]["workable:x"]["night_quiet"])
        finally:
            if prev is not None:
                os.environ["JOBHUNTER_NIGHT_QUIET"] = prev


class TmaxAndWatchdogTests(unittest.TestCase):
    def test_stretch_never_exceeds_tmax(self):
        rec = pu.empty_unit_state(interval_s=20 * 60)
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        for _ in range(12):
            pu.update_source_after_check(
                rec,
                source_id="himalayas",
                outcome="unchanged",
                now=now,
                base_interval_s=20 * 60,
            )
        self.assertLessEqual(int(rec["interval_s"]), pu.source_tmax_s("himalayas"))
        self.assertEqual(pu.source_tmax_s("himalayas"), pu.DRIP_CEILING_S)

    def test_watchdog_forces_probe_after_silence(self):
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        rec = {
            "last_ok_at": "2026-09-04T13:00:00+00:00",  # 3h ago
            "last_checked_at": "2026-09-04T13:00:00+00:00",
            "interval_s": 2 * 3600,
            "outcome": "unchanged",
        }
        self.assertTrue(
            pu.watchdog_force_due(rec, now, mean_s=20 * 60, tmax_s=2 * 3600)
        )
        rec["last_checked_at"] = "2026-09-04T15:50:00+00:00"  # probed 10m ago
        self.assertFalse(
            pu.watchdog_force_due(rec, now, mean_s=20 * 60, tmax_s=2 * 3600)
        )

    def test_watchdog_respects_scheduled_interval(self):
        """VIP boards backed off to 2h must not be force-due at 3Ã—20m (1h)."""
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        rec = {
            "last_ok_at": "2026-09-04T14:50:00+00:00",  # 70m ago
            "last_checked_at": "2026-09-04T14:50:00+00:00",
            "interval_s": 2 * 3600,
            "outcome": "unchanged",
        }
        # Without interval_s, mean floor alone would allow a 1h force.
        self.assertTrue(
            pu.watchdog_force_due(rec, now, mean_s=20 * 60, tmax_s=2 * 3600)
        )
        # With scheduled interval, stay quiet until the 2h wait elapses.
        self.assertFalse(
            pu.watchdog_force_due(
                rec, now, mean_s=20 * 60, tmax_s=2 * 3600, interval_s=2 * 3600
            )
        )


class VipWatchdogBudgetTests(unittest.TestCase):
    def test_backed_off_vip_does_not_preempt_20m_lane(self):
        """Quiet VIP at 70m with 2h backoff must not steal slots from 20m ACTIVE."""
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))  # 12:00 ET
        state = cp.default_state()
        slugs = []
        for i in range(20):
            key_slug = f"hot{i}"
            slugs.append(("greenhouse", key_slug))
            state["units"][f"greenhouse:{key_slug}"] = {
                "interval_s": 20 * 60,
                "last_checked_at": "2026-09-04T15:30:00+00:00",  # 30m ago -> due
                "last_ok_at": "2026-09-04T15:30:00+00:00",
            }
        for i in range(40):
            key_slug = f"quiet{i}"
            slugs.append(("ashby", key_slug))
            state["units"][f"ashby:{key_slug}"] = {
                "interval_s": 2 * 3600,
                "last_checked_at": "2026-09-04T14:50:00+00:00",  # 70m ago
                "last_ok_at": "2026-09-04T14:50:00+00:00",
            }
        slugs += [("workable", f"cov{i}") for i in range(16)]
        for i in range(16):
            state["units"][f"workable:cov{i}"] = {
                "interval_s": 4 * 3600,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
                "last_ok_at": "2020-01-01T00:00:00+00:00",
            }

        def tier_side_effect(plat, slug, **kwargs):
            return "COLD" if plat == "workable" else "ACTIVE"

        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", side_effect=tier_side_effect
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=False
        ):
            due, _ = cp._due_ats_units(state, now, limit=64)
        meta = state.get("_ats_probe_meta") or {}
        hot = [(p, s) for p, s in due if p == "greenhouse"]
        quiet = [(p, s) for p, s in due if p == "ashby"]
        cov = [(p, s) for p, s in due if p == "workable"]
        self.assertEqual(len(hot), 20, due)
        self.assertEqual(len(quiet), 0, "backed-off VIP must wait full interval")
        # Reserved coverage slots stay at ATS_COVERAGE_SLOTS; leftover VIP
        # capacity may pull more long-tail boards (not counted as coverage_slot).
        self.assertEqual(
            sum(1 for p, s in due if meta.get(f"{p}:{s}", {}).get("coverage_slot")),
            pu.ATS_COVERAGE_SLOTS,
        )
        self.assertGreaterEqual(len(cov), pu.ATS_COVERAGE_SLOTS)
        for p, s in hot:
            self.assertFalse(meta[f"{p}:{s}"].get("watchdog"), meta[f"{p}:{s}"])
            self.assertTrue(meta[f"{p}:{s}"].get("interval_due"))

    def test_interval_due_vip_not_flagged_watchdog(self):
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        slugs = [("lever", "acme")]
        state["units"]["lever:acme"] = {
            "interval_s": 2 * 3600,
            "last_checked_at": "2026-09-04T13:00:00+00:00",  # 3h -> interval due
            "last_ok_at": "2026-09-04T13:00:00+00:00",
        }
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", return_value="ACTIVE"
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=False
        ):
            due, _ = cp._due_ats_units(state, now, limit=64)
        self.assertEqual(due, [("lever", "acme")])
        flags = state["_ats_probe_meta"]["lever:acme"]
        self.assertTrue(flags["interval_due"])
        self.assertFalse(flags["watchdog"])


class ScoutDelayVsPeakTests(unittest.TestCase):
    def tearDown(self) -> None:
        os.environ.pop("JOBHUNTER_NIGHT_QUIET", None)

    def _overdue(self, sid: str, now: datetime, *, hours_ago: int = 3) -> dict:
        state = cp.default_state()
        last = now - timedelta(hours=hours_ago)
        cp.mark_checked(state, sid, ok=True, now=last, base_interval_s=60 * 60)
        state["sources"][sid]["interval_s"] = 60 * 60
        return state

    def test_scout_due_saturday_2am_and_friday_9pm_et(self):
        """Normal interval stays due overnight and on weekends (no peak gate)."""
        sat_2am = datetime(2026, 9, 19, 2, 0, tzinfo=ET)
        fri_9pm = datetime(2026, 9, 18, 21, 0, tzinfo=ET)
        self.assertEqual(sat_2am.strftime("%A"), "Saturday")
        self.assertEqual(fri_9pm.strftime("%A"), "Friday")
        for now in (sat_2am, fri_9pm):
            self.assertFalse(pu.in_peak_hours(now), now.isoformat())
            self.assertFalse(pu.floor_blitz_allowed(now), now.isoformat())
            self.assertFalse(pu.in_night_quiet_hours(now))
            for sid in ("linkedin", "indeed", "builtin"):
                state = self._overdue(sid, now)
                self.assertTrue(
                    cp.is_due(sid, state, now=now, intervals={sid: 60 * 60}),
                    msg=f"{sid} {now.isoformat()}",
                )
                self.assertTrue(pu.scout_due_now(now, True, sid))
            # Coverage ATS keeps the weekday interval (no weekend 4h clamp).
            self.assertEqual(
                pu.effective_interval_s(60 * 60, now, platform="workable"),
                60 * 60,
            )
            self.assertEqual(
                pu.effective_interval_s(20 * 60, now, platform="greenhouse"),
                20 * 60,
            )

    def test_scout_not_due_before_interval_overnight(self):
        now = datetime(2026, 9, 19, 2, 0, tzinfo=ET)
        state = cp.default_state()
        last = now - timedelta(minutes=20)
        cp.mark_checked(state, "linkedin", ok=True, now=last, base_interval_s=60 * 60)
        state["sources"]["linkedin"]["interval_s"] = 60 * 60
        self.assertFalse(
            cp.is_due("linkedin", state, now=now, intervals={"linkedin": 60 * 60})
        )

    def test_night_quiet_does_not_hard_skip_scouts(self):
        """Opt-in quiet may stretch non-exempt intervals; it must not zero the due bit."""
        os.environ["JOBHUNTER_NIGHT_QUIET"] = "1"
        now = datetime(2026, 9, 19, 2, 0, tzinfo=ET)
        self.assertTrue(pu.in_night_quiet_hours(now))
        state = self._overdue("indeed", now, hours_ago=5)
        self.assertTrue(pu.scout_due_now(now, True, "indeed"))
        self.assertTrue(
            cp.is_due("indeed", state, now=now, intervals={"indeed": 60 * 60})
        )

    def test_peak_due_runs_now(self):
        state = cp.default_state()
        now = datetime(2026, 9, 3, 16, 0, tzinfo=ZoneInfo("UTC"))  # 12:00 ET
        last = datetime(2026, 9, 3, 11, 0, tzinfo=ZoneInfo("UTC"))  # 5h ago
        cp.mark_checked(state, "indeed", ok=True, now=last, base_interval_s=3 * 3600)
        state["sources"]["indeed"]["interval_s"] = 3 * 3600
        self.assertTrue(pu.in_peak_hours(now))
        self.assertTrue(cp.is_due("indeed", state, now=now, intervals={"indeed": 3 * 3600}))



    def test_linkedin_waits_15m_after_indeed_when_both_overdue(self):
        """Peak: Indeed wins when both due; LinkedIn clears 15m after Indeed check."""
        state = cp.default_state()
        enabled = ["linkedin", "indeed"]
        fri = datetime(2026, 9, 11, 13, 37, tzinfo=ZoneInfo("UTC"))
        cp.mark_checked(state, "linkedin", ok=True, now=fri, base_interval_s=4 * 3600)
        cp.mark_checked(state, "indeed", ok=True, now=fri, base_interval_s=3 * 3600)
        state["sources"]["linkedin"]["interval_s"] = 4 * 3600
        state["sources"]["indeed"]["interval_s"] = 3 * 3600

        peak = datetime(2026, 9, 14, 13, 35, tzinfo=ZoneInfo("UTC"))  # 09:35 ET Mon
        self.assertTrue(pu.in_peak_hours(peak))
        self.assertTrue(cp.is_due("linkedin", state, now=peak))
        self.assertTrue(cp.is_due("indeed", state, now=peak))
        work = cp.select_family_work("scouts", state, now=peak, enabled=enabled)
        self.assertEqual(work.get("sources"), ["indeed"])

        ind_done = datetime(2026, 9, 14, 13, 22, tzinfo=ZoneInfo("UTC"))
        state["sources"]["indeed"]["last_checked_at"] = ind_done.isoformat()
        state["sources"]["indeed"]["last_ok_at"] = ind_done.isoformat()

        still_gated = datetime(2026, 9, 14, 13, 36, tzinfo=ZoneInfo("UTC"))  # 09:36 ET
        self.assertTrue(cp.is_due("linkedin", state, now=still_gated))
        self.assertFalse(cp.is_due("indeed", state, now=still_gated))
        work = cp.select_family_work("scouts", state, now=still_gated, enabled=enabled)
        self.assertEqual(work.get("sources"), [])

        clear = datetime(2026, 9, 14, 13, 37, tzinfo=ZoneInfo("UTC"))  # 09:37 ET
        work = cp.select_family_work("scouts", state, now=clear, enabled=enabled)
        self.assertEqual(work.get("sources"), ["linkedin"])


class DripJitterBoundsTests(unittest.TestCase):
    def test_himalayas_jitter_clamped(self):
        rng = __import__("random").Random(0)
        mean = pu.INTERVAL_DRIP_HIMALAYAS_S
        for _ in range(200):
            wait = pu.drip_next_wait_s("himalayas", mean_s=mean, rng=rng)
            self.assertGreaterEqual(wait, pu.FLOOR_TIER0_S)
            self.assertLessEqual(wait, pu.DRIP_CEILING_S)
            self.assertGreaterEqual(wait, int(mean * pu.DRIP_JITTER_MIN_MULT) if mean * 0.5 >= pu.FLOOR_TIER0_S else pu.FLOOR_TIER0_S)
            self.assertLessEqual(wait, max(int(mean * pu.DRIP_JITTER_MAX_MULT), pu.FLOOR_TIER0_S))

    def test_rss_jitter_around_mean(self):
        rng = __import__("random").Random(1)
        mean = pu.INTERVAL_DRIP_RSS_S
        samples = [pu.drip_next_wait_s("rss_feeds", mean_s=mean, rng=rng) for _ in range(80)]
        self.assertEqual(mean, 30 * 60)
        self.assertTrue(min(samples) >= pu.FLOOR_TIER0_S)
        self.assertTrue(max(samples) <= pu.DRIP_CEILING_S)
        # 30m mean has headroom under 2h ceiling -> jitter both sides of mean.
        self.assertLess(min(samples), mean)
        self.assertGreater(max(samples), mean)
        self.assertLessEqual(max(samples), int(mean * pu.DRIP_JITTER_MAX_MULT))


class AnchorJitterTests(unittest.TestCase):
    def test_anchors_are_jittered_not_metronome(self):
        offsets = {pu.anchor_offset_s(f"remoteok:{i}", "2026-09-04") for i in range(40)}
        self.assertGreater(len(offsets), 5)
        self.assertTrue(all(0 <= o <= pu.FLOOR_ANCHOR_JITTER_S for o in offsets))
        # No exact :00 hour metronome -> anchors themselves are 9:10 / 12:15 / 15:40.
        for hour, minute in pu.FLOOR_ANCHORS_HM:
            self.assertNotEqual(minute, 0)

    def test_window_hits_jittered_910(self):
        key = "remoteok"
        day = "2026-09-04"
        offset = pu.anchor_offset_s(key, day)
        local = datetime(2026, 9, 4, 9, 10, tzinfo=ET) + __import__("datetime").timedelta(seconds=offset)
        self.assertEqual(pu.which_floor_anchor(local, key), "09:10")
        self.assertFalse(pu.is_fast_poll_source("remoteok"))
        self.assertTrue(pu.is_fast_poll_source("himalayas"))


class PollTermCoverageTests(unittest.TestCase):
    """Lock poll term banks vs Discover / target US AI/ML/DS/DE titles."""

    def tearDown(self) -> None:
        os.environ.pop("JOBHUNTER_SCOUT_POLL_RESULTS_PER_TERM", None)
        os.environ.pop("JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN", None)

    def test_scout_poll_terms_match_discover_set(self):
        import scout

        self.assertEqual(set(pu.SCOUT_CONTINUOUS_TERMS), set(scout.SEARCH_TERMS))
        self.assertEqual(len(pu.SCOUT_CONTINUOUS_TERMS), len(set(pu.SCOUT_CONTINUOUS_TERMS)))

    def test_scout_full_bank_in_two_hourly_ticks(self):
        n = pu.scout_terms_per_run()
        self.assertEqual(n, 8)
        seen: set[str] = set()
        state: dict = {}
        for _ in range(2):
            seen.update(pu.next_scout_terms(state, "linkedin", n=n))
        self.assertEqual(seen, set(pu.SCOUT_CONTINUOUS_TERMS))

    def test_adzuna_poll_covers_target_families_not_nlp(self):
        terms = pu.ADZUNA_CONTINUOUS_TERMS
        self.assertEqual(len(terms), len(set(terms)))
        self.assertEqual(len(terms), 13)
        for required in (
            "machine learning engineer",
            "data scientist",
            "data engineer",
            "applied scientist",
            "analytics engineer",
            "mlops engineer",
            "llm engineer",
            "ml platform engineer",
            "computer vision engineer",
        ):
            self.assertIn(required, terms)
        self.assertNotIn("nlp engineer", terms)
        # K=13 × 45m fits inside tmax so empty backoff does not park mid-cycle.
        self.assertGreaterEqual(
            pu.ADZUNA_TMAX_S,
            len(terms) * pu.INTERVAL_ADZUNA_TERM_S,
        )

    def test_rss_poll_includes_applied_scientist_and_ai_engineer(self):
        import scrape_rss_feeds as rss

        poll = rss.feeds_for_mode(poll_mode=True)
        labels = {label for _pid, _u, label in poll}
        urls = [u for _pid, u, _label in poll]
        self.assertIn("authenticjobs-applied-scientist", labels)
        self.assertIn("authenticjobs-ai-engineer", labels)
        self.assertTrue(any("applied+scientist" in u for u in urls))
        self.assertTrue(any("ai+engineer" in u for u in urls))
        self.assertNotIn("jobspresso", {pid for pid, _u, _label in poll})


if __name__ == "__main__":
    unittest.main()
