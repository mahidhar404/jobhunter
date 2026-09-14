#!/usr/bin/env python3
"""Unit tests for poll_units night quiet hours + interval helpers."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta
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
            pu.effective_interval_s(20 * 60, night, source_id="himalayas"), 20 * 60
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
        # last check 90 minutes ago; day interval 60m → due by day, not due at 3x night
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
        cp.mark_checked(state, "builtin", ok=True, now=last)
        intervals = {"builtin": 60 * 60}
        self.assertTrue(cp.is_due("builtin", state, now=now, intervals=intervals))

    def test_rss_and_himalayas_stay_due_at_night_without_triple(self):
        state = cp.default_state()
        now = datetime(2026, 9, 1, 23, 0, tzinfo=ZoneInfo("UTC"))
        last = datetime(2026, 9, 1, 21, 30, tzinfo=ZoneInfo("UTC"))
        for sid, interval in (("rss_feeds", 25 * 60), ("himalayas", 20 * 60)):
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
        with mock.patch("poll_units.load_hot_slugs", return_value=[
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
        """Ghosts past t_max stay in oldest-first — skip is defer, not disable."""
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
        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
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
        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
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

        with mock.patch("poll_units.load_hot_slugs", return_value=[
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

        with mock.patch("poll_units.load_hot_slugs", return_value=[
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

        with mock.patch("poll_units.load_hot_slugs", return_value=[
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
            "JOBHUNTER_SCOUT_CIRCUIT_OPEN_S",
            "JOBHUNTER_CONTINUOUS_POLL_SCOUT",
        ):
            os.environ.pop(key, None)

    def test_builtin_drip_one_term_per_tick(self):
        state: dict = {}
        first = pu.next_builtin_terms(state)
        self.assertEqual(first, [pu.BUILTIN_CONTINUOUS_TERMS[0]])
        second = pu.next_builtin_terms(state)
        self.assertEqual(second, [pu.BUILTIN_CONTINUOUS_TERMS[1]])
        self.assertEqual(state["builtin_term_idx"], 2)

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

    def test_changed_outcome_resets_empty_streak_without_yield(self):
        """Listing hash changed is a hit — do not empty-stretch even at 0 relevant."""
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
        os.environ["JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN"] = "9"
        self.assertEqual(pu.scout_terms_per_run(), 4)
        os.environ["JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN"] = "1"
        self.assertEqual(pu.scout_terms_per_run(), 2)

    def test_challenge_opens_circuit_and_blocks_due(self):
        from datetime import timezone

        now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        self.assertTrue(pu.scout_error_is_challenge("HTTP 429 too many requests"))
        self.assertTrue(pu.scout_error_is_challenge("blocked by captcha wall"))
        self.assertFalse(pu.scout_error_is_challenge("timeout after 90s"))
        cp.mark_checked(
            state, "linkedin", ok=False,
            error="LinkedIn 429 Blocked — too many requests",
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
        self.assertEqual(pu.INTERVAL_SCOUT_INDEED_S, 3 * 3600)
        self.assertEqual(pu.INTERVAL_SCOUT_LINKEDIN_S, 4 * 3600)
        self.assertEqual(pu.SCOUT_LEAN_HOURS_OLD, 24)

    def test_continuous_feed_terms_drop_noisy_buckets(self):
        self.assertEqual(pu.JOBICY_CONTINUOUS_INDUSTRIES, ("data-science",))
        self.assertEqual(pu.REMOTEOK_CONTINUOUS_TAGS, ("python", "data", "ml"))
        self.assertNotIn("devops", pu.REMOTEOK_CONTINUOUS_TAGS)
        self.assertNotIn("engineering", pu.JOBICY_CONTINUOUS_INDUSTRIES)
        self.assertNotIn("admin", pu.JOBICY_CONTINUOUS_INDUSTRIES)


class AtsSlotSplitTests(unittest.TestCase):
    def test_64_is_56_plus_8(self):
        self.assertEqual(pu.ats_slot_split(64), (56, 8))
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

        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier", side_effect=tier_side_effect
        ), mock.patch("poll_units._active_set", return_value=set()), mock.patch(
            "poll_units.should_skip_zero_yield_unit", return_value=False
        ):
            due, deferred = cp._due_ats_units(state, now, limit=64)
        vip = [(p, s) for p, s in due if p == "greenhouse"]
        cov = [(p, s) for p, s in due if p == "workable"]
        self.assertEqual(len(vip), 56, due)
        self.assertEqual(len(cov), 8, due)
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

        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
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
        """VIP boards backed off to 2h must not be force-due at 3×20m (1h)."""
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
                "last_checked_at": "2026-09-04T15:30:00+00:00",  # 30m ago → due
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
        slugs += [("workable", f"cov{i}") for i in range(10)]
        for i in range(10):
            state["units"][f"workable:cov{i}"] = {
                "interval_s": 4 * 3600,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
                "last_ok_at": "2020-01-01T00:00:00+00:00",
            }

        def tier_side_effect(plat, slug, **kwargs):
            return "COLD" if plat == "workable" else "ACTIVE"

        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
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
        # Reserved coverage slots stay 8; leftover VIP capacity may pull more
        # long-tail boards (not counted as coverage_slot).
        self.assertEqual(
            sum(1 for p, s in due if meta.get(f"{p}:{s}", {}).get("coverage_slot")),
            8,
        )
        self.assertGreaterEqual(len(cov), 8)
        for p, s in hot:
            self.assertFalse(meta[f"{p}:{s}"].get("watchdog"), meta[f"{p}:{s}"])
            self.assertTrue(meta[f"{p}:{s}"].get("interval_due"))

    def test_interval_due_vip_not_flagged_watchdog(self):
        now = datetime(2026, 9, 4, 16, 0, tzinfo=ZoneInfo("UTC"))
        state = cp.default_state()
        slugs = [("lever", "acme")]
        state["units"]["lever:acme"] = {
            "interval_s": 2 * 3600,
            "last_checked_at": "2026-09-04T13:00:00+00:00",  # 3h → interval due
            "last_ok_at": "2026-09-04T13:00:00+00:00",
        }
        with mock.patch("poll_units.load_hot_slugs", return_value=slugs), mock.patch(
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

    def test_overnight_due_is_delayed(self):
        state = cp.default_state()
        # 02:00 ET Thursday — scouts still wait for peak/anchor (not night quiet).
        now = datetime(2026, 9, 3, 6, 0, tzinfo=ZoneInfo("UTC"))
        last = datetime(2026, 9, 2, 20, 0, tzinfo=ZoneInfo("UTC"))
        cp.mark_checked(state, "indeed", ok=True, now=last, base_interval_s=3 * 3600)
        state["sources"]["indeed"]["interval_s"] = 3 * 3600
        self.assertFalse(pu.in_night_quiet_hours(now))  # default OFF
        self.assertFalse(cp.is_due("indeed", state, now=now, intervals={"indeed": 3 * 3600}))

    def test_overnight_due_delayed_when_night_quiet_enabled(self):
        os.environ["JOBHUNTER_NIGHT_QUIET"] = "1"
        state = cp.default_state()
        now = datetime(2026, 9, 3, 6, 0, tzinfo=ZoneInfo("UTC"))
        last = datetime(2026, 9, 2, 20, 0, tzinfo=ZoneInfo("UTC"))
        cp.mark_checked(state, "indeed", ok=True, now=last, base_interval_s=3 * 3600)
        state["sources"]["indeed"]["interval_s"] = 3 * 3600
        self.assertTrue(pu.in_night_quiet_hours(now))
        self.assertFalse(cp.is_due("indeed", state, now=now, intervals={"indeed": 3 * 3600}))

    def test_peak_due_runs_now(self):
        state = cp.default_state()
        now = datetime(2026, 9, 3, 16, 0, tzinfo=ZoneInfo("UTC"))  # 12:00 ET
        last = datetime(2026, 9, 3, 11, 0, tzinfo=ZoneInfo("UTC"))  # 5h ago
        cp.mark_checked(state, "indeed", ok=True, now=last, base_interval_s=3 * 3600)
        state["sources"]["indeed"]["interval_s"] = 3 * 3600
        self.assertTrue(pu.in_peak_hours(now))
        self.assertTrue(cp.is_due("indeed", state, now=now, intervals={"indeed": 3 * 3600}))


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
        self.assertTrue(min(samples) >= pu.FLOOR_TIER0_S)
        self.assertTrue(max(samples) <= pu.DRIP_CEILING_S)
        # RSS mean equals the 2h ceiling, so jitter can only go down from mean.
        self.assertLessEqual(max(samples), mean)
        self.assertTrue(min(samples) < mean or min(samples) == max(samples) == mean)


class AnchorJitterTests(unittest.TestCase):
    def test_anchors_are_jittered_not_metronome(self):
        offsets = {pu.anchor_offset_s(f"remoteok:{i}", "2026-09-04") for i in range(40)}
        self.assertGreater(len(offsets), 5)
        self.assertTrue(all(0 <= o <= pu.FLOOR_ANCHOR_JITTER_S for o in offsets))
        # No exact :00 hour metronome — anchors themselves are 9:10 / 12:15 / 15:40.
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


if __name__ == "__main__":
    unittest.main()
