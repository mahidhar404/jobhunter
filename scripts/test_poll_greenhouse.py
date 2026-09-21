#!/usr/bin/env python3
"""Greenhouse-owned poll freshness / circuit helpers."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import continuous_poll as cp  # noqa: E402
import poll_greenhouse as gh  # noqa: E402
import poll_lever as lv  # noqa: E402
import poll_units as pu  # noqa: E402


class GreenhouseBaseIntervalTests(unittest.TestCase):
    def test_active_tighter_than_warm_and_ashby(self):
        self.assertEqual(pu.unit_backoff_base_s("ACTIVE", "greenhouse"), 15 * 60)
        self.assertEqual(pu.unit_backoff_base_s("WARM", "greenhouse"), 20 * 60)
        # Ashby stays on shared VIP 20m (GH-owned change must not pull Ashby).
        self.assertEqual(pu.unit_backoff_base_s("ACTIVE", "ashby"), 20 * 60)

    def test_source_mean_stays_warm_20m(self):
        self.assertEqual(pu.source_mean_s("greenhouse"), 20 * 60)
        self.assertEqual(pu.source_mean_s("lever"), 20 * 60)


class Greenhouse304StretchTests(unittest.TestCase):
    def test_warm_stretches_after_consecutive_304(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="greenhouse"
        )
        self.assertEqual(rec["interval_s"], 1200)
        self.assertEqual(rec.get("consecutive_304"), 1)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="greenhouse"
        )
        # streak=2 -> stretch starts (1.5Ã—)
        self.assertEqual(rec.get("consecutive_304"), 2)
        self.assertEqual(rec["interval_s"], 1800)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="greenhouse"
        )
        self.assertGreaterEqual(rec["interval_s"], 1800)
        self.assertLessEqual(rec["interval_s"], gh.GH_304_MAX_S)

    def test_active_304_stays_tight(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=900)
        for _ in range(5):
            pu.update_unit_after_check(
                rec,
                outcome="skipped_304",
                tier="ACTIVE",
                now=now,
                platform="greenhouse",
            )
        self.assertEqual(rec["interval_s"], 15 * 60)

    def test_lever_304_dispatches_to_lever_stretch(self):
        """GH helpers must not swallow Lever's owned WARM 304 stretch."""
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="lever"
        )
        self.assertEqual(rec["interval_s"], 20 * 60)
        pu.update_unit_after_check(
            rec, outcome="skipped_304", tier="WARM", now=now, platform="lever"
        )
        self.assertEqual(rec.get("consecutive_304"), 2)
        self.assertEqual(rec["interval_s"], 30 * 60)
        self.assertLessEqual(rec["interval_s"], lv.LEVER_304_MAX_S)


class GreenhouseCircuitTests(unittest.TestCase):
    def test_fail_opens_unit_circuit_faster(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        for i in range(gh.GH_CIRCUIT_FAILURES - 1):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="WARM", now=now, platform="greenhouse"
            )
            self.assertFalse(pu.is_circuit_open(rec, now), i)
        pu.update_unit_after_check(
            rec, outcome="failed", tier="WARM", now=now, platform="greenhouse"
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "gh_unit_failures")

    def test_http_429_opens_immediately(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        pu.update_unit_after_check(
            rec, outcome="http_429", tier="ACTIVE", now=now, platform="greenhouse"
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "http_429")

    def test_lever_circuit_uses_lever_threshold(self):
        """GH fail-faster must not override Lever's owned circuit count."""
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        rec = pu.empty_unit_state(interval_s=1200)
        need = lv.circuit_failures()
        self.assertEqual(need, 3)
        for i in range(need - 1):
            pu.update_unit_after_check(
                rec, outcome="failed", tier="ACTIVE", now=now, platform="lever"
            )
            self.assertFalse(pu.is_circuit_open(rec, now), i)
        pu.update_unit_after_check(
            rec, outcome="failed", tier="ACTIVE", now=now, platform="lever"
        )
        self.assertTrue(pu.is_circuit_open(rec, now))
        self.assertEqual(rec.get("circuit_reason"), "lever_unit_failures")


class GreenhouseVipBudgetTests(unittest.TestCase):
    def test_caps_warm_gh_not_active(self):
        epoch = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        # 5 ACTIVE GH + 40 WARM GH + 10 Lever WARM
        for i in range(5):
            rows.append((0, epoch, "greenhouse", f"a{i}"))
        for i in range(40):
            rows.append((1, epoch, "greenhouse", f"w{i}"))
        for i in range(10):
            rows.append((1, epoch, "lever", f"l{i}"))
        sel = gh.select_vip_interval_due(rows, vip_slots=30)
        plats = [r[2] for r in sel]
        self.assertEqual(plats.count("greenhouse") + plats.count("lever"), len(sel))
        # All ACTIVE GH kept.
        active_gh = [r for r in sel if r[2] == "greenhouse" and r[0] == 0]
        self.assertEqual(len(active_gh), 5)
        warm_gh = [r for r in sel if r[2] == "greenhouse" and r[0] > 0]
        self.assertLessEqual(len(warm_gh), max(8, int(round(30 * gh.GH_VIP_WARM_SHARE))))
        # Lever still gets room.
        self.assertGreaterEqual(plats.count("lever"), 1)

    def test_due_ats_uses_gh_budget(self):
        now = datetime(2026, 9, 14, 15, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        slugs = []
        for i in range(40):
            key = f"warm{i}"
            slugs.append(("greenhouse", key))
            state["units"][f"greenhouse:{key}"] = {
                "interval_s": 60,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
            }
        for i in range(10):
            key = f"lv{i}"
            slugs.append(("lever", key))
            state["units"][f"lever:{key}"] = {
                "interval_s": 60,
                "last_checked_at": "2020-01-01T00:00:00+00:00",
            }
        with mock.patch("poll_units.load_poll_ats_slugs", return_value=slugs), mock.patch(
            "poll_units.compute_tier",
            side_effect=lambda plat, slug, active=None: "WARM",
        ), mock.patch("poll_units._active_set", return_value=set()):
            due, _deferred = cp._due_ats_units(state, now, limit=30)
        gh_n = sum(1 for p, _ in due if p == "greenhouse")
        lever_n = sum(1 for p, _ in due if p == "lever")
        self.assertGreater(lever_n, 0)
        self.assertLessEqual(gh_n, max(8, int(round(22 * gh.GH_VIP_WARM_SHARE))) + 8)



class ForceListingBodyTests(unittest.TestCase):
    def test_pending_mismatch_forces(self):
        self.assertTrue(
            gh.should_force_listing_body(
                {"fingerprint": "aaa", "pending_fingerprint": "bbb"}
            )
        )

    def test_304_streak_forces(self):
        self.assertFalse(
            gh.should_force_listing_body({"etag_useless_streak": 5})
        )
        self.assertTrue(
            gh.should_force_listing_body({"etag_useless_streak": 6})
        )

    def test_disable_etag_forces(self):
        self.assertTrue(gh.should_force_listing_body({"disable_etag": 1}))

    def test_empty_does_not_force(self):
        self.assertFalse(gh.should_force_listing_body({}))
        self.assertFalse(gh.should_force_listing_body(None))


class GreenhouseLightFallbackTests(unittest.TestCase):
    def test_content_timeout_falls_back_to_light_rows(self):
        from unittest import mock
        import scrape_ats as sa

        light = {
            "jobs": [
                {
                    "id": 1,
                    "title": "Senior Machine Learning Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                    "updated_at": "2026-09-15T00:00:00Z",
                    "location": {"name": "Remote"},
                }
            ]
        }

        with mock.patch.object(sa, "_listing_fetch_json", return_value=light), \
             mock.patch.object(sa, "_record_board_listing_fingerprint", return_value=("fp", False)), \
             mock.patch.object(sa, "fingerprint_gate_enabled", return_value=False), \
             mock.patch.object(sa, "_skip_if_known", return_value=False), \
             mock.patch.object(sa, "is_relevant", return_value=True), \
             mock.patch.object(sa, "fetch_json", side_effect=TimeoutError("read timed out")):
            rows = sa.scrape_greenhouse("acme")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Senior Machine Learning Engineer")
        self.assertEqual(rows[0].get("description"), "")

if __name__ == "__main__":
    unittest.main()
