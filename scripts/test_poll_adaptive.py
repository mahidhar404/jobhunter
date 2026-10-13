#!/usr/bin/env python3
"""Tests for poll_adaptive EWMA intervals + global network throttle."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import poll_adaptive as pa  # noqa: E402
import poll_backoff as pb  # noqa: E402
import poll_units as pu  # noqa: E402


class EwmaTests(unittest.TestCase):
    def test_first_sample_seeds(self):
        self.assertEqual(pa.ewma_update(None, 10.0), 10.0)

    def test_blends_toward_new_sample(self):
        v = pa.ewma_update(10.0, 20.0, alpha=0.3)
        self.assertAlmostEqual(v, 0.3 * 20.0 + 0.7 * 10.0)

    def test_observe_resets_empty_streak_on_yield(self):
        rec: dict = {}
        pa.observe_ewma(rec, relevant_new=0, latency_ms=100, failed=False)
        pa.observe_ewma(rec, relevant_new=0, latency_ms=120, failed=False)
        self.assertEqual(rec["ewma"]["empty_streak"], 2)
        pa.observe_ewma(rec, relevant_new=3, latency_ms=80, failed=False)
        self.assertEqual(rec["ewma"]["empty_streak"], 0)
        self.assertGreaterEqual(rec["ewma"]["relevant_new"], 0.5)

    def test_error_rate_ewma(self):
        rec: dict = {}
        pa.observe_ewma(rec, failed=True)
        self.assertEqual(rec["ewma"]["error_rate"], 1.0)
        pa.observe_ewma(rec, failed=False)
        self.assertLess(rec["ewma"]["error_rate"], 1.0)
        self.assertGreater(rec["ewma"]["error_rate"], 0.0)

    def test_learned_interval_uses_poll_backoff(self):
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 2
        ewma["relevant_new"] = 0.0
        ewma["error_rate"] = 0.0
        got = pa.learned_interval_s(
            ewma, floor_s=3600, ceiling_s=86400, base_s=3600,
        )
        self.assertEqual(got, pb.exponential_interval_s(3600, 2, max_s=86400, floor_s=3600))

    def test_high_yield_pulls_to_floor(self):
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 8
        ewma["relevant_new"] = 2.0
        got = pa.learned_interval_s(
            ewma, floor_s=1200, ceiling_s=14400, base_s=1200,
        )
        self.assertEqual(got, 1200)

    def test_builtin_hot_floor_and_sla(self):
        """Built In is a 1-term drip — empty may stretch to 2h, not the 30m VIP SLA."""
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 10
        ewma["relevant_new"] = 0.0
        got = pa.learned_interval_s(
            ewma,
            floor_s=pa.FLOOR_TIER0_S,
            ceiling_s=pa.TIER0_BACKOFF_MAX_S,
            base_s=30 * 60,
            source_id="builtin",
            storm=False,
        )
        self.assertGreaterEqual(got, pa.FLOOR_TIER0_S)
        self.assertGreater(got, pa.HOT_SLA_MAX_S)
        self.assertLessEqual(got, pa.DRIP_CEILING_S)

    def test_builtin_never_faster_than_15m(self):
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 0
        ewma["relevant_new"] = 5.0
        got = pa.learned_interval_s(
            ewma,
            floor_s=60,
            ceiling_s=7200,
            base_s=30 * 60,
            source_id="builtin",
        )
        self.assertGreaterEqual(got, pa.FLOOR_TIER0_S)

    def test_storm_allows_stretch_past_sla(self):
        """LinkedIn stays on the 30m hot SLA unless a 429 storm."""
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 4
        ewma["relevant_new"] = 0.0
        ewma["error_rate"] = 0.8
        storm = pa.learned_interval_s(
            ewma,
            floor_s=pa.FLOOR_TIER0_S,
            ceiling_s=pa.TIER0_BACKOFF_MAX_S,
            base_s=30 * 60,
            source_id="linkedin",
            storm=True,
        )
        calm = pa.learned_interval_s(
            ewma,
            floor_s=pa.FLOOR_TIER0_S,
            ceiling_s=pa.TIER0_BACKOFF_MAX_S,
            base_s=30 * 60,
            source_id="linkedin",
            storm=False,
        )
        self.assertGreater(storm, pa.HOT_SLA_MAX_S)
        self.assertLessEqual(calm, pa.HOT_SLA_MAX_S)
        self.assertLessEqual(storm, pa.TIER0_BACKOFF_MAX_S)

    def test_himalayas_drip_empty_stretch_past_hot_sla(self):
        """Himalayas is HOT_TIER0 but a cheap drip — empty may stretch to 2h."""
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 6
        ewma["relevant_new"] = 0.0
        got = pa.learned_interval_s(
            ewma,
            floor_s=20 * 60,
            ceiling_s=pa.DRIP_CEILING_S,
            base_s=20 * 60,
            source_id="himalayas",
            storm=False,
        )
        self.assertGreaterEqual(got, pa.FLOOR_TIER0_S)
        self.assertGreater(got, pa.HOT_SLA_MAX_S)
        self.assertLessEqual(got, pa.DRIP_CEILING_S)

    def test_himalayas_hit_never_faster_than_15m(self):
        ewma = pa.empty_ewma()
        ewma["empty_streak"] = 0
        ewma["relevant_new"] = 4.0
        got = pa.learned_interval_s(
            ewma,
            floor_s=60,
            ceiling_s=pa.DRIP_CEILING_S,
            base_s=20 * 60,
            source_id="himalayas",
        )
        self.assertGreaterEqual(got, pa.FLOOR_TIER0_S)


class NetworkThrottleTests(unittest.TestCase):
    def test_scale_down_then_recover_gradually(self):
        state = {"network_throttle": pa.empty_network_throttle()}
        self.assertEqual(pa.throttle_units_cap(state), 64)

        pa.apply_network_throttle(
            state, tick_ms=90_000, tick_interval_s=60,
            latency_samples=[20_000], http_429=0, emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 48)
        self.assertTrue(pa.prefer_hot_tier(state))

        pa.apply_network_throttle(
            state, tick_ms=90_000, tick_interval_s=60,
            latency_samples=[21_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 32)

        pa.apply_network_throttle(
            state, tick_ms=90_000, tick_interval_s=60,
            latency_samples=[22_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 32)

        pa.apply_network_throttle(
            state, tick_ms=10_000, tick_interval_s=60,
            latency_samples=[1_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 32)

        pa.apply_network_throttle(
            state, tick_ms=10_000, tick_interval_s=60,
            latency_samples=[1_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 48)

        pa.apply_network_throttle(
            state, tick_ms=10_000, tick_interval_s=60,
            latency_samples=[1_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 48)
        pa.apply_network_throttle(
            state, tick_ms=10_000, tick_interval_s=60,
            latency_samples=[1_000], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 64)
        self.assertFalse(pa.prefer_hot_tier(state))

    def test_429_and_connect_stress(self):
        state = {"network_throttle": pa.empty_network_throttle()}
        pa.apply_network_throttle(
            state, tick_ms=5_000, tick_interval_s=60,
            http_429=2, connect_errors=1, emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 48)
        self.assertIn("http_429", state["network_throttle"]["reason"])

    def test_p95_rising(self):
        state = {"network_throttle": pa.empty_network_throttle()}
        state["network_throttle"]["latency_window"] = [1000] * 12
        state["network_throttle"]["p95_latency_ms"] = 1000
        pa.apply_network_throttle(
            state,
            tick_ms=5_000,
            tick_interval_s=60,
            latency_samples=[5000] * 12,
            emit=False,
        )
        self.assertLess(pa.throttle_units_cap(state), 64)
        self.assertIn("p95_rising", state["network_throttle"]["reason"])

    def test_severe_429_storm_flag(self):
        state = {"network_throttle": pa.empty_network_throttle()}
        pa.apply_network_throttle(
            state, tick_ms=5_000, tick_interval_s=60,
            http_429=3, emit=False,
        )
        self.assertTrue(pa.severe_429_storm(state))

    def test_ramp_limit_respects_throttle_cap(self):
        from datetime import datetime, timezone

        now = datetime(2026, 9, 2, 16, 0, tzinfo=timezone.utc)
        state = {
            "started_at": "2026-08-01T00:00:00+00:00",
            "network_throttle": {"units_per_tick": 32},
        }
        self.assertEqual(pu.ramp_limit(state, now), 32)

    def test_imports_existing_backoff(self):
        self.assertIs(pa.exponential_interval_s, pb.exponential_interval_s)

    def test_apply_stamps_updated_at(self):
        state = {"network_throttle": pa.empty_network_throttle()}
        nt = pa.apply_network_throttle(
            state, tick_ms=5_000, tick_interval_s=60, emit=False,
        )
        stamp = nt.get("updated_at")
        self.assertIsInstance(stamp, str)
        self.assertTrue(stamp)
        self.assertNotEqual(stamp, "None")

    def test_prefer_hot_ignores_stale_flag_after_recover(self):
        """Recover to 64 must stop prefer_hot even if the persisted flag is stale."""
        state = {
            "network_throttle": {
                "units_per_tick": 64,
                "prefer_hot": True,
                "healthy_streak": 0,
                "stress_streak": 0,
            }
        }
        self.assertFalse(pa.prefer_hot_tier(state))
        self.assertEqual(pa.throttle_units_cap(state), 64)

    def test_prefer_hot_true_when_throttled_even_if_flag_false(self):
        state = {
            "network_throttle": {
                "units_per_tick": 32,
                "prefer_hot": False,
            }
        }
        self.assertTrue(pa.prefer_hot_tier(state))

    def test_normalize_clamps_legacy_160(self):
        nt = pa.normalize_network_throttle({"units_per_tick": 160, "prefer_hot": False})
        self.assertEqual(nt["units_per_tick"], 64)
        self.assertFalse(nt["prefer_hot"])
        self.assertEqual(pa.throttle_units_cap({"network_throttle": nt}), 64)

    def test_recover_continues_from_persisted_streak(self):
        """healthy_streak must survive a restart so recover stays one step."""
        state = {
            "network_throttle": {
                "units_per_tick": 32,
                "healthy_streak": 1,
                "stress_streak": 0,
                "prefer_hot": True,
                "latency_window": [800],
                "p95_latency_ms": 800,
            }
        }
        pa.apply_network_throttle(
            state, tick_ms=8_000, tick_interval_s=60,
            latency_samples=[700], emit=False,
        )
        self.assertEqual(pa.throttle_units_cap(state), 48)
        self.assertTrue(pa.prefer_hot_tier(state))
        self.assertEqual(state["network_throttle"]["healthy_streak"], 0)


class CoverageAdaptationTests(unittest.TestCase):
    def _lagging_units(self, *, age_h: float, n: int = 40, plat: str = "workable") -> dict:
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        stamp = (now - timedelta(hours=age_h)).isoformat()
        units = {}
        for i in range(n):
            units[f"{plat}:board{i}"] = {
                "tier": "COLD",
                "last_ok_at": stamp,
                "last_checked_at": stamp,
                "interval_s": 4 * 3600,
            }
        return units

    def test_measure_lag_p50_and_pct(self):
        from datetime import datetime, timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        units = self._lagging_units(age_h=60, n=20)
        # Fresh VIP must not pollute coverage lag.
        units["greenhouse:hot"] = {
            "tier": "ACTIVE",
            "last_ok_at": now.isoformat(),
            "last_checked_at": now.isoformat(),
        }
        lag = pa.measure_coverage_lag(units, now=now)
        self.assertEqual(lag["units_sampled"], 20)
        self.assertGreaterEqual(lag["p50_age_h"], 59.0)
        self.assertGreaterEqual(lag["pct_over_48h"], 0.99)
        self.assertGreaterEqual(lag["pct_over_tmax"], 0.99)
        self.assertGreaterEqual(lag["pct_over_2tmax"], 0.99)
        self.assertAlmostEqual(lag["tmax_h"], 4.0)

    def test_measure_lag_skips_open_circuits_and_off_catalog_leftovers(self):
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
        stale = (now - timedelta(hours=48)).isoformat()
        fresh = (now - timedelta(hours=1)).isoformat()
        units = {
            "workable:scheduled": {
                "tier": "WARM",
                "last_ok_at": fresh,
                "last_checked_at": fresh,
            },
            "workable:leftover_week": {
                "tier": "COLD",
                "last_ok_at": stale,
                "last_checked_at": stale,
            },
            "personio:circuited": {
                "tier": "WARM",
                "last_ok_at": stale,
                "last_checked_at": stale,
                "circuit_open_until": (now + timedelta(hours=3)).isoformat(),
                "circuit_reason": "http_429",
            },
        }
        # Catalog overlap → leftovers and open circuits must not pull p50 to 48h.
        lag = pa.measure_coverage_lag(
            units,
            now=now,
            catalog_keys={"workable:scheduled", "personio:circuited"},
        )
        self.assertEqual(lag["units_sampled"], 1)
        self.assertLess(lag["p50_age_h"], 2.0)
        self.assertEqual(lag["pct_over_tmax"], 0.0)
        # No overlap with catalog (unit-test synthetic keys) → keep coverage
        # set minus still-open circuits.
        miss = pa.measure_coverage_lag(
            units, now=now, catalog_keys={"workable:not-in-state"}
        )
        self.assertEqual(miss["units_sampled"], 2)

    def test_desired_level_severe_and_clear(self):
        # Thresholds are fractions of tmax (default 4h): 2 / 3 / 4 / 8h.
        self.assertEqual(
            pa.desired_coverage_level({
                "units_sampled": 100,
                "p50_age_h": 1.0,
                "pct_over_tmax": 0.05,
                "pct_over_2tmax": 0.0,
                "tmax_h": 4.0,
            }),
            0,
        )
        self.assertEqual(
            pa.desired_coverage_level({
                "units_sampled": 100,
                "p50_age_h": 2.0,
                "pct_over_tmax": 0.05,
                "pct_over_2tmax": 0.0,
                "tmax_h": 4.0,
            }),
            1,
        )
        self.assertEqual(
            pa.desired_coverage_level({
                "units_sampled": 100,
                "p50_age_h": 3.1,
                "pct_over_tmax": 0.05,
                "pct_over_2tmax": 0.0,
                "tmax_h": 4.0,
            }),
            2,
        )
        self.assertEqual(
            pa.desired_coverage_level({
                "units_sampled": 100,
                "p50_age_h": 4.0,
                "pct_over_tmax": 0.5,
                "pct_over_2tmax": 0.1,
                "tmax_h": 4.0,
            }),
            3,
        )
        self.assertEqual(
            pa.desired_coverage_level({
                "units_sampled": 100,
                "p50_age_h": 8.0,
                "pct_over_tmax": 0.9,
                "pct_over_2tmax": 0.7,
                "tmax_h": 4.0,
            }),
            3,
        )

    def test_near_tmax_p50_raises_above_level_zero(self):
        """Live failure mode: p50 ~3h under 4h tmax must not stay at level 0."""
        from datetime import datetime, timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        state = {
            "units": self._lagging_units(age_h=3.1, n=50),
            "coverage_adaptation": pa.empty_coverage_adaptation(),
            "network_throttle": pa.empty_network_throttle(),
        }
        # One level per tick (confirm streak); near-tmax desired is severe (=2).
        pa.apply_coverage_adaptation(state, now=now, emit=False)
        self.assertEqual(state["coverage_adaptation"]["level"], 1)
        pa.apply_coverage_adaptation(state, now=now, emit=False)
        self.assertEqual(state["coverage_adaptation"]["level"], 2)
        self.assertEqual(pa.coverage_slots_for(state), 24)
        self.assertAlmostEqual(pa.coverage_interval_scale(state), 0.5)

    def test_adapt_steps_up_then_down(self):
        from datetime import datetime, timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        # Extreme lag (p50 >= 2xtmax) so desired climbs through the full ladder.
        state = {
            "units": self._lagging_units(age_h=10, n=50),
            "coverage_adaptation": pa.empty_coverage_adaptation(),
            "network_throttle": pa.empty_network_throttle(),
        }
        expected = [
            (1, 16, 0.75),
            (2, 24, 0.5),
            (3, 32, 0.25),
        ]
        for level, slots, scale in expected:
            pa.apply_coverage_adaptation(state, now=now, emit=False)
            self.assertEqual(state["coverage_adaptation"]["level"], level)
            self.assertEqual(pa.coverage_slots_for(state), slots)
            self.assertAlmostEqual(pa.coverage_interval_scale(state), scale)

        # Lag clears — need healthy_streak ticks to step down one level at a time.
        fresh = datetime(2026, 9, 14, 11, 30, tzinfo=timezone.utc).isoformat()
        for rec in state["units"].values():
            rec["last_ok_at"] = fresh
            rec["last_checked_at"] = fresh
        for want in (2, 1, 0):
            for _ in range(pa.COVERAGE_HEALTHY_RECOVER_TICKS):
                pa.apply_coverage_adaptation(state, now=now, emit=False)
            self.assertEqual(state["coverage_adaptation"]["level"], want)
        self.assertEqual(pa.coverage_slots_for(state), 12)
        self.assertEqual(pa.coverage_interval_scale(state), 1.0)

    def test_scale_coverage_interval_240m_to_60m(self):
        state = {
            "coverage_adaptation": {
                "level": 4,
                "coverage_slots": 32,
                "interval_scale": 0.25,
            }
        }
        self.assertEqual(pa.scale_coverage_interval_s(240 * 60, state), 60 * 60)
        mid = {
            "coverage_adaptation": {
                "level": 2,
                "coverage_slots": 16,
                "interval_scale": 0.5,
            }
        }
        self.assertEqual(pa.scale_coverage_interval_s(240 * 60, mid), 120 * 60)

    def test_tick_bonus_only_when_throttle_calm(self):
        state = {
            "coverage_adaptation": {
                "level": 4,
                "coverage_slots": 32,
                "interval_scale": 0.25,
            },
            "network_throttle": {"units_per_tick": 32},
        }
        self.assertEqual(pa.coverage_tick_bonus(state), 0)
        state["network_throttle"]["units_per_tick"] = 48
        self.assertEqual(pa.coverage_tick_bonus(state), 20)
        state["network_throttle"]["units_per_tick"] = 64
        self.assertEqual(pa.coverage_tick_bonus(state), 20)

    def test_ats_batch_wall_clock_does_not_overrun_15s_wake(self):
        """Catch-up batch duration vs 15s wake must not slam UNITS_PER_TICK."""
        tick_ms, samples = pa.family_throttle_inputs(
            "ats",
            [{"latency_ms": 50_000, "units": 32, "ok": True}],
        )
        self.assertLess(tick_ms, 15_000)
        self.assertAlmostEqual(samples[0], 50_000 / 32)
        stressed, reasons, _storm = pa.classify_tick_stress(
            tick_ms=tick_ms,
            tick_interval_s=15.0,
            p95_now=float(tick_ms),
            prev_p95=float(tick_ms),
        )
        self.assertFalse(stressed)
        self.assertNotIn("tick_overrun", reasons)

    def test_builtin_crawl_does_not_feed_overrun(self):
        tick_ms, samples = pa.family_throttle_inputs(
            "builtin",
            [{"latency_ms": 43_000, "ok": True}],
        )
        self.assertEqual(tick_ms, 0)
        self.assertEqual(samples, [])

    def test_step_up_held_when_throttle_stressed(self):
        from datetime import datetime, timezone

        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        state = {
            "units": self._lagging_units(age_h=10, n=50),
            "coverage_adaptation": {
                "level": 2,
                "coverage_slots": 16,
                "interval_scale": 0.5,
                "lag_streak": 0,
                "healthy_streak": 0,
            },
            "network_throttle": {
                "units_per_tick": 32,
                "stress_streak": 2,
            },
        }
        pa.apply_coverage_adaptation(state, now=now, emit=False)
        self.assertEqual(state["coverage_adaptation"]["level"], 2)
        self.assertIn("throttle_hold", state["coverage_adaptation"]["reason"])
        # Cap recovered to calm floor — climb resumes even if stress_streak
        # has not fully cleared (throttle already expressed via units_per_tick).
        state["network_throttle"]["units_per_tick"] = 48
        state["network_throttle"]["stress_streak"] = 1
        pa.apply_coverage_adaptation(state, now=now, emit=False)
        self.assertEqual(state["coverage_adaptation"]["level"], 3)
        state["network_throttle"]["units_per_tick"] = 64
        state["network_throttle"]["stress_streak"] = 0
        pa.apply_coverage_adaptation(state, now=now, emit=False)
        # Max level is 3 (12→16→24→32).
        self.assertEqual(state["coverage_adaptation"]["level"], 3)

    def test_ats_slot_split_respects_adapted_slots(self):
        self.assertEqual(pu.ats_slot_split(64, coverage_slots=16), (48, 16))
        self.assertEqual(pu.ats_slot_split(64, coverage_slots=32), (32, 32))
        vip, cov = pu.ats_slot_split(32, coverage_slots=32)
        self.assertEqual(vip + cov, 32)
        self.assertGreaterEqual(cov, 8)
        # Calm tick with bonus budget: VIP keeps the residual share.
        self.assertEqual(pu.ats_slot_split(88, coverage_slots=32), (56, 32))


class SchemaTests(unittest.TestCase):
    def test_network_throttle_schema(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from poll_analyze import SCHEMA_VERSION, validate_record

        row = {
            "schema_version": SCHEMA_VERSION,
            "ts": "2026-09-03T12:00:00+00:00",
            "type": "network_throttle",
            "units_per_tick": 48,
            "reason": "tick_overrun",
            "stressed": True,
        }
        self.assertEqual(validate_record(row, 1), [])

    def test_coverage_adaptation_schema(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from poll_analyze import SCHEMA_VERSION, validate_record

        row = {
            "schema_version": SCHEMA_VERSION,
            "ts": "2026-09-14T12:00:00+00:00",
            "type": "coverage_adaptation",
            "coverage_slots": 32,
            "level": 4,
            "reason": "lag_extreme,step_up",
        }
        self.assertEqual(validate_record(row, 1), [])


if __name__ == "__main__":
    unittest.main()
