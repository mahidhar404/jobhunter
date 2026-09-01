#!/usr/bin/env python3
"""Unit tests for continuous_poll due-source selection + state persistence."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import continuous_poll as cp  # noqa: E402


class StatePersistenceTests(unittest.TestCase):
    def test_roundtrip_last_checked_at(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "continuous_poll_state.json"
            state = cp.default_state()
            now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
            cp.mark_checked(
                state, "adzuna_us", ok=True, exit_code=0,
                listings_path="/tmp/x.json", now=now,
            )
            cp.save_state(state, path)
            loaded = cp.load_state(path)
            rec = loaded["sources"]["adzuna_us"]
            self.assertEqual(rec["last_checked_at"], cp._iso(now))
            self.assertEqual(rec["last_ok_at"], cp._iso(now))
            self.assertEqual(rec["runs"], 1)
            self.assertIsNone(rec["fingerprint"])

    def test_state_v2_preserves_units(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            raw = {
                "version": 2,
                "units": {"greenhouse:okta": {"interval_s": 900}},
                "sources": {},
            }
            path.write_text(json.dumps(raw), encoding="utf-8")
            loaded = cp.load_state(path)
            self.assertEqual(loaded["version"], cp.STATE_VERSION)
            self.assertIn("greenhouse:okta", loaded["units"])

    def test_mark_checked_outcome(self):
        state = cp.default_state()
        cp.mark_checked(state, "builtin", ok=True, outcome="unchanged")
        self.assertEqual(state["sources"]["builtin"]["outcome"], "unchanged")

    def test_mark_checked_failure_keeps_last_ok(self):
        state = cp.default_state()
        t0 = datetime(2026, 8, 31, 10, 0, tzinfo=timezone.utc)
        t1 = datetime(2026, 8, 31, 11, 0, tzinfo=timezone.utc)
        cp.mark_checked(state, "himalayas", ok=True, now=t0)
        cp.mark_checked(
            state, "himalayas", ok=False, exit_code=1, error="boom", now=t1,
        )
        rec = state["sources"]["himalayas"]
        self.assertEqual(rec["last_checked_at"], cp._iso(t1))
        self.assertEqual(rec["last_ok_at"], cp._iso(t0))
        self.assertEqual(rec["last_error"], "boom")
        self.assertEqual(rec["runs"], 2)


class DueSelectionTests(unittest.TestCase):
    def test_never_checked_is_due(self):
        state = cp.default_state()
        self.assertTrue(cp.is_due("remoteok", state))

    def test_recent_check_not_due(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        cp.mark_checked(state, "remoteok", ok=True, now=now - timedelta(minutes=30))
        intervals = {"remoteok": 4 * 3600}
        self.assertFalse(cp.is_due("remoteok", state, now=now, intervals=intervals))

    def test_stale_check_is_due(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        cp.mark_checked(state, "remoteok", ok=True, now=now - timedelta(hours=5))
        intervals = {"remoteok": 4 * 3600}
        self.assertTrue(cp.is_due("remoteok", state, now=now, intervals=intervals))

    def test_due_sources_oldest_first(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        intervals = {"a": 60, "b": 60, "c": 60}
        cp.mark_checked(state, "a", ok=True, now=now - timedelta(hours=3))
        cp.mark_checked(state, "b", ok=True, now=now - timedelta(hours=1))
        # c never checked → sorts as epoch → first
        due = cp.due_sources(
            state, now=now, intervals=intervals, enabled=["a", "b", "c"],
        )
        self.assertEqual(due, ["c", "a", "b"])

    def test_lookback_clamped(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        # Never checked → cap
        self.assertEqual(
            cp.lookback_days_for_source("adzuna_us", state, now=now),
            cp.POLL_LOOKBACK_DAYS_CAP,
        )
        cp.mark_checked(state, "adzuna_us", ok=True, now=now - timedelta(hours=2))
        self.assertEqual(
            cp.lookback_days_for_source("adzuna_us", state, now=now),
            1,
        )


class CatalogGatingTests(unittest.TestCase):
    def test_always_skips_hirist_cutshort(self):
        ids = cp.catalog_source_ids(india=True, scout=True)
        self.assertNotIn("hirist", ids)
        self.assertNotIn("cutshort", ids)

    def test_india_sources_gated(self):
        us_only = cp.catalog_source_ids(india=False)
        self.assertNotIn("adzuna", us_only)
        with_india = cp.catalog_source_ids(india=True)
        self.assertIn("adzuna", with_india)

    def test_enabled_respects_poll_sources_and_scout_default(self):
        poll = {
            "adzuna_us": True,
            "remoteok": False,
            "greenhouse": True,
            "indeed": True,
        }
        with mock.patch.object(cp, "adzuna_api_keys_present", return_value=True):
            enabled = cp.enabled_poll_sources(
                india=False, poll_sources=poll,
            )
        self.assertIn("adzuna_us", enabled)
        self.assertIn("greenhouse", enabled)
        self.assertNotIn("remoteok", enabled)
        self.assertIn("indeed", enabled)  # explicit ON opts scout in
        self.assertNotIn("linkedin", enabled)  # missing key uses default OFF

    def test_poll_sources_persist_and_skip_when_off(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "continuous_poll_sources.json"
            saved = cp.save_poll_sources_map({"remoteok": False, "greenhouse": True}, path)
            self.assertFalse(saved["remoteok"])
            self.assertTrue(saved["greenhouse"])
            loaded = cp.load_poll_sources_map(path)
            self.assertEqual(loaded["remoteok"], False)
            self.assertEqual(loaded["greenhouse"], True)
            self.assertTrue(loaded["lever"])  # default ON
            self.assertFalse(loaded["indeed"])  # scout default OFF
            now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
            state = cp.default_state()
            due = cp.due_sources(
                state, now=now, intervals={"remoteok": 60, "greenhouse": 60},
                enabled=cp.enabled_poll_sources(
                    india=False, poll_sources=loaded,
                ),
            )
            self.assertNotIn("remoteok", due)
            self.assertIn("greenhouse", due)

    def test_disabled_ats_does_not_consume_unit_slots(self):
        import poll_units as pu
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        state = cp.default_state()
        slugs = [("greenhouse", "acme"), ("lever", "okta")]
        with mock.patch.object(pu, "load_hot_slugs", return_value=slugs), \
             mock.patch.object(pu, "_active_set", return_value=set()), \
             mock.patch.object(pu, "is_circuit_open", return_value=False), \
             mock.patch.object(pu, "compute_tier", return_value="HOT"), \
             mock.patch.object(pu, "floor_for_tier", return_value=60):
            due = cp._due_ats_units(
                state, now, limit=10, enabled=["lever"],
            )
        self.assertEqual(due, [("lever", "okta")])
        self.assertNotIn("greenhouse", [p for p, _ in due])

    def test_discovery_running_gate(self):
        with tempfile.TemporaryDirectory() as td:
            ck = Path(td) / "discovery_checkpoint.json"
            ck.write_text(json.dumps({"status": "running"}), encoding="utf-8")
            self.assertEqual(cp.discovery_is_running(ck), "running")
            ck.write_text(json.dumps({"status": "completing"}), encoding="utf-8")
            self.assertEqual(cp.discovery_is_running(ck), "completing")
            ck.write_text(json.dumps({"status": "incomplete"}), encoding="utf-8")
            self.assertEqual(cp.discovery_is_running(ck), "incomplete")
            ck.write_text(json.dumps({"status": "done"}), encoding="utf-8")
            self.assertIsNone(cp.discovery_is_running(ck))


class BuildCmdTests(unittest.TestCase):
    def test_adzuna_cmd_has_max_days_and_skip(self):
        listing = Path("/tmp/adzuna-poll.json")
        skip = Path("/tmp/skip.json")
        cmd = cp.build_scrape_cmd(
            "adzuna_us", listing, lookback_days=2, skip_urls=skip,
            adzuna_term="machine learning engineer",
        )
        self.assertIn("--max-days", cmd)
        self.assertIn("1", cmd)
        self.assertIn("--terms", cmd)
        self.assertIn("--country", cmd)
        self.assertIn("us", cmd)
        self.assertIn("--skip-urls", cmd)

    def test_ats_cmd_no_guess(self):
        cmd = cp.build_scrape_cmd(
            "greenhouse", Path("/tmp/gh.json"), lookback_days=1, skip_urls=None,
        )
        self.assertIn("--no-guess", cmd)
        self.assertIn("--platforms", cmd)
        self.assertIn("greenhouse", cmd)

    def test_builtin_days_since_updated(self):
        cmd = cp.build_scrape_cmd(
            "builtin", Path("/tmp/bi.json"), lookback_days=2, skip_urls=None,
        )
        self.assertIn("--days-since-updated", cmd)
        self.assertIn("1", cmd)
        self.assertIn("--terms", cmd)


class PollOnceDryRunTests(unittest.TestCase):

    def test_ats_batch_does_not_starve_non_ats_slots(self):
        """ATS due must not zero aggregator slots when max_sources=1."""
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_is_running", return_value=None), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(
                     cp, "_due_ats_units", return_value=[("ashby", "meter")]
                 ), \
                 mock.patch.object(
                     cp, "run_ats_batch",
                     return_value={"source_id": "ats_batch", "ok": True},
                 ) as batch, \
                 mock.patch.object(
                     cp, "enabled_poll_sources",
                     return_value=["himalayas", "ashby"],
                 ), \
                 mock.patch.object(
                     cp, "due_sources", return_value=["himalayas", "ashby"]
                 ), \
                 mock.patch.object(
                     cp, "build_scrape_cmd",
                     return_value=["echo", "himalayas"],
                 ) as build_cmd:
                results = cp.poll_once(
                    dry_run=True, max_sources=1, state_path=state_path,
                    force_enabled=True,
                )
            batch.assert_called_once()
            build_cmd.assert_called()
            source_ids = [r.get("source_id") for r in results]
            self.assertIn("ats_batch", source_ids)
            self.assertTrue(any(r.get("source_id") == "himalayas" for r in results))

    def test_dry_run_returns_cmds(self):
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_is_running", return_value=None), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(cp, "_due_ats_units", return_value=[]), \
                 mock.patch.object(
                     cp, "enabled_poll_sources", return_value=["himalayas"]
                 ), \
                 mock.patch.object(cp, "due_sources", return_value=["himalayas"]):
                results = cp.poll_once(
                    dry_run=True, max_sources=1, state_path=state_path,
                    force_enabled=True,
                )
            self.assertGreaterEqual(len(results), 1)
            self.assertTrue(any(r.get("dry_run") for r in results))


if __name__ == "__main__":
    unittest.main()
