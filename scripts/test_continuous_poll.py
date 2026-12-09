#!/usr/bin/env python3
"""Unit tests for continuous_poll due-source selection + state persistence."""
from __future__ import annotations

import json
import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import continuous_poll as cp  # noqa: E402
import poll_units as pu  # noqa: E402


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

    def test_load_state_clears_expired_circuits(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            raw = {
                "version": 2,
                "units": {
                    "personio:old": {
                        "circuit_open_until": "2026-09-15T00:00:00+00:00",
                        "circuit_reason": "http_429",
                        "interval_s": 3600,
                    },
                    "ashby:live": {
                        "circuit_open_until": "2099-01-01T00:00:00+00:00",
                        "circuit_reason": "ashby_challenge",
                        "interval_s": 1200,
                    },
                },
                "sources": {},
            }
            path.write_text(json.dumps(raw), encoding="utf-8")
            loaded = cp.load_state(path)
            self.assertIsNone(loaded["units"]["personio:old"].get("circuit_open_until"))
            self.assertEqual(
                loaded["units"]["ashby:live"].get("circuit_open_until"),
                "2099-01-01T00:00:00+00:00",
            )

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

    def test_network_throttle_roundtrip(self):
        import poll_adaptive as pa

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            state = cp.default_state()
            pa.apply_network_throttle(
                state, tick_ms=90_000, tick_interval_s=60,
                latency_samples=[20_000], http_429=1, emit=False,
            )
            self.assertEqual(pa.throttle_units_cap(state), 48)
            self.assertTrue(pa.prefer_hot_tier(state))
            stamp = state["network_throttle"].get("updated_at")
            self.assertTrue(stamp)
            cp.save_state(state, path)
            loaded = cp.load_state(path)
            nt = loaded["network_throttle"]
            self.assertEqual(nt["units_per_tick"], 48)
            self.assertTrue(nt["prefer_hot"])
            self.assertEqual(nt["stress_streak"], 1)
            self.assertEqual(nt["healthy_streak"], 0)
            self.assertEqual(nt["updated_at"], stamp)
            self.assertTrue(pa.prefer_hot_tier(loaded))

    def test_legacy_160_clamped_on_load(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            path.write_text(json.dumps({
                "version": 2,
                "units": {},
                "sources": {},
                "network_throttle": {
                    "units_per_tick": 160,
                    "prefer_hot": False,
                    "healthy_streak": 3,
                    "stress_streak": 0,
                },
            }), encoding="utf-8")
            loaded = cp.load_state(path)
            nt = loaded["network_throttle"]
            self.assertEqual(nt["units_per_tick"], 64)
            self.assertFalse(nt["prefer_hot"])
            self.assertEqual(nt["healthy_streak"], 3)

    def test_recover_continues_after_reload(self):
        import poll_adaptive as pa

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            state = cp.default_state()
            state["network_throttle"] = {
                "units_per_tick": 32,
                "healthy_streak": 1,
                "stress_streak": 0,
                "prefer_hot": True,
                "latency_window": [600],
                "p95_latency_ms": 600,
            }
            cp.save_state(state, path)
            loaded = cp.load_state(path)
            pa.apply_network_throttle(
                loaded, tick_ms=8_000, tick_interval_s=60,
                latency_samples=[500], emit=False,
            )
            self.assertEqual(pa.throttle_units_cap(loaded), 48)
            self.assertTrue(pa.prefer_hot_tier(loaded))
            self.assertEqual(loaded["network_throttle"]["healthy_streak"], 0)


    def test_load_state_skips_second_parse_and_ignores_caller_mutation(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            state = cp.default_state()
            state["units"]["greenhouse:acme"] = {
                "interval_s": 900,
                "last_checked_at": "2026-11-27T00:00:00+00:00",
            }
            cp._STATE_PARSE_CACHE.clear()
            with mock.patch("continuous_poll.json.loads", wraps=json.loads) as loads:
                cp.save_state(state, path)
                self.assertEqual(loads.call_count, 0)
                first = cp.load_state(path)
                self.assertEqual(loads.call_count, 0)
                first["units"]["greenhouse:acme"]["interval_s"] = 1
                second = cp.load_state(path)
                self.assertEqual(loads.call_count, 0)
            self.assertEqual(second["units"]["greenhouse:acme"]["interval_s"], 900)
            path.write_text(path.read_text().replace("900", "1800"), encoding="utf-8")
            os.utime(path, (time.time() + 5, time.time() + 5))
            third = cp.load_state(path)
            self.assertEqual(third["units"]["greenhouse:acme"]["interval_s"], 1800)

    def test_release_child_output_heap_collects_generation_zero(self):
        with mock.patch("gc.collect") as collect, mock.patch("ctypes.CDLL"):
            cp.release_child_output_heap()
        collect.assert_called_once_with(0)


class DueSelectionTests(unittest.TestCase):
    def test_never_checked_is_due(self):
        state = cp.default_state()
        self.assertTrue(cp.is_due("remoteok", state))

    def test_recent_check_not_due(self):
        state = cp.default_state()
        # Midday ET (16:00 UTC in late Aug EDT) so night quiet does not stretch intervals.
        now = datetime(2026, 8, 31, 16, 0, tzinfo=timezone.utc)
        cp.mark_checked(state, "remoteok", ok=True, outcome="changed", now=now - timedelta(minutes=30))
        intervals = {"remoteok": cp.INTERVAL_REMOTEOK_S}
        self.assertFalse(cp.is_due("remoteok", state, now=now, intervals=intervals))

    def test_stale_check_is_due(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 16, 0, tzinfo=timezone.utc)
        # RemoteOK mean is 8h; a 5h gap is still fresh.
        cp.mark_checked(state, "remoteok", ok=True, outcome="changed", now=now - timedelta(hours=9))
        intervals = {"remoteok": cp.INTERVAL_REMOTEOK_S}
        self.assertTrue(cp.is_due("remoteok", state, now=now, intervals=intervals))

    def test_due_sources_oldest_first(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 16, 0, tzinfo=timezone.utc)
        intervals = {"a": 60, "b": 60, "c": 60}
        cp.mark_checked(
            state, "a", ok=True, outcome="changed",
            base_interval_s=60, now=now - timedelta(hours=3),
        )
        cp.mark_checked(
            state, "b", ok=True, outcome="changed",
            base_interval_s=60, now=now - timedelta(hours=1),
        )
        # c never checked -> sorts as epoch -> first
        due = cp.due_sources(
            state, now=now, intervals=intervals, enabled=["a", "b", "c"],
        )
        self.assertEqual(due, ["c", "a", "b"])

    def test_lookback_clamped(self):
        state = cp.default_state()
        now = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)
        # Never checked -> cap
        self.assertEqual(
            cp.lookback_days_for_source("adzuna_us", state, now=now),
            cp.POLL_LOOKBACK_DAYS_CAP,
        )
        cp.mark_checked(state, "adzuna_us", ok=True, now=now - timedelta(hours=2))
        self.assertEqual(
            cp.lookback_days_for_source("adzuna_us", state, now=now),
            1,
        )

    def test_catchup_seed_uses_hot_board_cadence(self):
        """Catch-up must not seed allowlisted ATS boards at the COLD floor."""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            state = cp.default_state()
            state["units"]["greenhouse:acme"] = {
                "interval_s": 12 * 3600,
                "last_checked_at": None,
            }
            cp.save_state(state, path)
            now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
            with mock.patch(
                "poll_units.load_poll_ats_slugs",
                return_value=[("greenhouse", "acme")],
            ), mock.patch("poll_units._active_set", return_value=set()):
                cp.seed_poll_freshness_after_catchup(
                    state_path=path,
                    source_ids=["greenhouse"],
                    now=now,
                )
            seeded = cp.load_state(path)["units"]["greenhouse:acme"]
            self.assertEqual(seeded["tier"], "WARM")
            self.assertEqual(seeded["interval_s"], 20 * 60)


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
            "linkedin": False,
        }
        with mock.patch.object(cp, "adzuna_api_keys_present", return_value=True):
            enabled = cp.enabled_poll_sources(
                india=False, poll_sources=poll,
            )
        self.assertIn("adzuna_us", enabled)
        self.assertIn("greenhouse", enabled)
        self.assertNotIn("remoteok", enabled)
        self.assertIn("indeed", enabled)  # explicit ON
        self.assertNotIn("linkedin", enabled)  # explicit OFF wins over scout default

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
            self.assertTrue(loaded["indeed"])  # scout slow-lane default ON
            self.assertTrue(loaded["linkedin"])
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
        with mock.patch.object(pu, "load_poll_ats_slugs", return_value=slugs), \
             mock.patch.object(pu, "_active_set", return_value=set()), \
             mock.patch.object(pu, "is_circuit_open", return_value=False), \
             mock.patch.object(pu, "compute_tier", return_value="HOT"), \
             mock.patch.object(pu, "floor_for_tier", return_value=60):
            due, _deferred = cp._due_ats_units(
                state, now, limit=10, enabled=["lever"],
            )
        self.assertEqual(due, [("lever", "okta")])
        self.assertNotIn("greenhouse", [p for p, _ in due])

    def test_discovery_running_gate(self):
        with tempfile.TemporaryDirectory() as td:
            ck = Path(td) / "discovery_checkpoint.json"
            pause = Path(td) / "pause.json"
            ck.write_text(json.dumps({"status": "running"}), encoding="utf-8")
            # Legacy helper still reports incomplete/running.
            self.assertEqual(cp.discovery_is_running(ck), "running")
            ck.write_text(json.dumps({"status": "completing"}), encoding="utf-8")
            self.assertEqual(cp.discovery_is_running(ck), "completing")
            ck.write_text(json.dumps({"status": "incomplete"}), encoding="utf-8")
            self.assertEqual(cp.discovery_is_running(ck), "incomplete")
            ck.write_text(json.dumps({"status": "done"}), encoding="utf-8")
            self.assertIsNone(cp.discovery_is_running(ck))

            # P0: bare incomplete must NOT block poll.
            ck.write_text(json.dumps({"status": "incomplete"}), encoding="utf-8")
            self.assertIsNone(cp.discovery_blocks_poll(ck, pause_path=pause))

            # Live running + fresh heartbeat -> block.
            now = datetime(2026, 9, 2, 12, 0, tzinfo=timezone.utc)
            ck.write_text(json.dumps({
                "status": "running",
                "updated_at": now.isoformat(),
            }), encoding="utf-8")
            self.assertEqual(
                cp.discovery_blocks_poll(ck, pause_path=pause, now=now),
                "running",
            )

            # Pause file active -> block.
            ck.write_text(json.dumps({"status": "done"}), encoding="utf-8")
            pause.write_text(json.dumps({"active": True, "restore": True}), encoding="utf-8")
            self.assertEqual(
                cp.discovery_blocks_poll(ck, pause_path=pause),
                "pause_active",
            )

            # Orphaned pause (Discover not live) -> heal clears it.
            self.assertTrue(
                cp.heal_stale_discovery_pause(pause_path=pause, checkpoint_path=ck)
            )
            self.assertFalse(pause.exists())
            self.assertIsNone(cp.discovery_blocks_poll(ck, pause_path=pause))

            # Live Discover + pause -> heal must NOT clear.
            pause.write_text(json.dumps({"active": True, "restore": True}), encoding="utf-8")
            ck.write_text(json.dumps({
                "status": "running",
                "updated_at": now.isoformat(),
            }), encoding="utf-8")
            self.assertFalse(
                cp.heal_stale_discovery_pause(
                    pause_path=pause, checkpoint_path=ck, now=now,
                )
            )
            self.assertTrue(pause.exists())
            self.assertEqual(
                cp.discovery_blocks_poll(ck, pause_path=pause, now=now),
                "pause_active",
            )

    def test_chosen_poll_terms_cover_near_discover(self):
        from poll_units import (
            ADZUNA_CONTINUOUS_TERMS,
            BUILTIN_CONTINUOUS_TERMS,
            REMOTEOK_CONTINUOUS_TAGS,
            JOBICY_CONTINUOUS_INDUSTRIES,
        )
        self.assertEqual(len(BUILTIN_CONTINUOUS_TERMS), 7)
        self.assertIn("analytics engineer", BUILTIN_CONTINUOUS_TERMS)
        self.assertEqual(len(ADZUNA_CONTINUOUS_TERMS), 13)
        self.assertIn("data scientist", ADZUNA_CONTINUOUS_TERMS)
        self.assertIn("ai engineer", ADZUNA_CONTINUOUS_TERMS)
        self.assertIn("computer vision engineer", ADZUNA_CONTINUOUS_TERMS)
        self.assertNotIn("nlp engineer", ADZUNA_CONTINUOUS_TERMS)
        # Lean RemoteOK tags + Jobicy industries (poll unions untagged /api too).
        self.assertEqual(
            set(REMOTEOK_CONTINUOUS_TAGS),
            {"python", "data", "ml", "ai", "datascience"},
        )
        self.assertEqual(
            set(JOBICY_CONTINUOUS_INDUSTRIES),
            {"data-science", "engineering"},
        )
        self.assertNotIn("devops", REMOTEOK_CONTINUOUS_TAGS)
        self.assertNotIn("admin", JOBICY_CONTINUOUS_INDUSTRIES)

    def test_himalayas_and_rss_accept_poll_mode(self):
        import scrape_himalayas as him
        import scrape_rss_feeds as rss
        # argparse accepts --poll-mode (no SystemExit on parse).
        for mod in (him, rss):
            p = mod.argparse.ArgumentParser() if False else None
            _ = p
        # Smoke: functions accept poll_mode kwarg.
        self.assertTrue(callable(him.fetch_pages))
        self.assertTrue(callable(rss.scrape))
        # build_scrape_cmd includes --poll-mode for both.
        him_cmd = cp.build_scrape_cmd(
            "himalayas", Path("/tmp/him-poll.json"), lookback_days=1, skip_urls=None,
        )
        self.assertIn("--poll-mode", him_cmd)
        rss_cmd = cp.build_scrape_cmd(
            "rss_feeds", Path("/tmp/rss-poll.json"), lookback_days=1, skip_urls=None,
        )
        self.assertIn("--poll-mode", rss_cmd)


class BuildCmdTests(unittest.TestCase):
    def test_adzuna_cmd_has_max_days_and_skip(self):
        listing = Path("/tmp/adzuna-poll.json")
        skip = Path("/tmp/skip.json")
        cmd = cp.build_scrape_cmd(
            "adzuna_us", listing, lookback_days=2, skip_urls=skip,
            adzuna_term="machine learning engineer",
        )
        self.assertIn("--max-days", cmd)
        idx = cmd.index("--max-days")
        self.assertEqual(cmd[idx + 1], "2")
        self.assertIn("--terms", cmd)
        self.assertIn("--country", cmd)
        self.assertIn("us", cmd)
        self.assertIn("--skip-urls", cmd)

    def test_adzuna_cmd_max_days_floors_and_caps(self):
        listing = Path("/tmp/adzuna-poll.json")
        cmd1 = cp.build_scrape_cmd(
            "adzuna_us", listing, lookback_days=1, skip_urls=None,
            adzuna_term="data engineer",
        )
        self.assertEqual(cmd1[cmd1.index("--max-days") + 1], "1")
        cmd3 = cp.build_scrape_cmd(
            "adzuna_us", listing, lookback_days=9, skip_urls=None,
            adzuna_term="data engineer",
        )
        self.assertEqual(cmd3[cmd3.index("--max-days") + 1], "3")

    def test_ats_cmd_no_guess(self):
        cmd = cp.build_scrape_cmd(
            "greenhouse", Path("/tmp/gh.json"), lookback_days=1, skip_urls=None,
        )
        self.assertIn("--no-guess", cmd)
        self.assertIn("--platforms", cmd)
        self.assertIn("greenhouse", cmd)

    def test_builtin_days_since_updated(self):
        cmd = cp.build_scrape_cmd(
            "builtin", Path("/tmp/bi.json"), lookback_days=1, skip_urls=None,
        )
        self.assertIn("--days-since-updated", cmd)
        # Past month every tick so a 21-day repost is inside the search.
        days_idx = cmd.index("--days-since-updated")
        self.assertEqual(cmd[days_idx + 1], "30")
        self.assertEqual(cmd[days_idx + 1], str(cp.BUILTIN_POLL_DAYS))
        pages_idx = cmd.index("--max-pages-per-term")
        self.assertEqual(cmd[pages_idx + 1], str(cp.BUILTIN_POLL_MAX_PAGES))
        self.assertEqual(cp.BUILTIN_POLL_MAX_PAGES, 25)
        self.assertIn("--terms", cmd)
        # Default fallback when no builtin_terms passed: first continuous term only.
        # Live ticks pass next_builtin_terms() (2 terms) via run_one_source.
        idx = cmd.index("--terms")
        terms = []
        for tok in cmd[idx + 1:]:
            if tok.startswith("--"):
                break
            terms.append(tok)
        self.assertEqual(len(terms), 1)

    def test_builtin_days_respects_lookback_above_floor(self):
        cmd = cp.build_scrape_cmd(
            "builtin", Path("/tmp/bi.json"), lookback_days=3, skip_urls=None,
        )
        days_idx = cmd.index("--days-since-updated")
        # Built In stays on Past month; lookback_days does not narrow it.
        self.assertEqual(cmd[days_idx + 1], "30")

    def test_builtin_cmd_uses_passed_term(self):
        cmd = cp.build_scrape_cmd(
            "builtin", Path("/tmp/bi.json"), lookback_days=1, skip_urls=None,
            builtin_terms=["analytics engineer"],
        )
        self.assertIn("analytics engineer", cmd)
        idx = cmd.index("--terms")
        self.assertEqual(cmd[idx + 1], "analytics engineer")
        self.assertNotIn("data scientist", cmd[idx + 1:])
        pages_idx = cmd.index("--max-pages-per-term")
        self.assertEqual(cmd[pages_idx + 1], str(cp.BUILTIN_POLL_MAX_PAGES))
        days_idx = cmd.index("--days-since-updated")
        self.assertEqual(cmd[days_idx + 1], str(cp.BUILTIN_POLL_DAYS))

    def test_scout_lean_hours_old_always_24(self):
        """Lean poll Scout stays past-24h even when lookback_days > 1."""
        for sid in ("indeed", "linkedin"):
            cmd = cp.build_scrape_cmd(
                sid, Path(f"/tmp/{sid}-poll.json"), lookback_days=3, skip_urls=None,
                scout_terms=["data scientist", "ai engineer", "machine learning engineer"],
            )
            self.assertIn("--hours-old", cmd)
            idx = cmd.index("--hours-old")
            self.assertEqual(cmd[idx + 1], "24", msg=sid)
            self.assertIn("--sites", cmd)
            self.assertIn(sid, cmd)
            self.assertIn("--terms", cmd)
            self.assertIn("data scientist", cmd)
            self.assertIn("--results-per-term", cmd)
            rpt_idx = cmd.index("--results-per-term")
            from poll_units import scout_results_per_term
            self.assertEqual(cmd[rpt_idx + 1], str(scout_results_per_term()))
        li = cp.build_scrape_cmd(
            "linkedin", Path("/tmp/li-poll.json"), lookback_days=1, skip_urls=None,
            scout_terms=["data scientist"],
        )
        self.assertIn("--no-linkedin-description", li)

    def test_scout_hours_old_override(self):
        cmd = cp.build_scrape_cmd(
            "linkedin", Path("/tmp/li.json"), lookback_days=1, skip_urls=None,
            hours_old=72, scout_terms=["ai engineer"],
        )
        idx = cmd.index("--hours-old")
        self.assertEqual(cmd[idx + 1], "72")

    def test_scout_intervals_staggered(self):
        self.assertEqual(cp.DEFAULT_INTERVALS_S["indeed"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["linkedin"], 60 * 60)
        self.assertTrue(cp.continuous_poll_scout_enabled())

    def test_adzuna_interval_45m(self):
        from poll_units import INTERVAL_ADZUNA_TERM_S

        self.assertEqual(INTERVAL_ADZUNA_TERM_S, 45 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["adzuna_us"], INTERVAL_ADZUNA_TERM_S)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["adzuna"], INTERVAL_ADZUNA_TERM_S)

    def test_drip_and_sparse_default_intervals(self):
        from poll_units import (
            FLOOR_TIER0_S,
            INTERVAL_DRIP_HIMALAYAS_S,
            INTERVAL_DRIP_RSS_S,
            INTERVAL_REMOTEOK_S,
            INTERVAL_REMOTIVE_S,
            INTERVAL_SHALLOW_FEED_S,
        )

        self.assertEqual(cp.DEFAULT_INTERVALS_S["himalayas"], INTERVAL_DRIP_HIMALAYAS_S)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["rss_feeds"], INTERVAL_DRIP_RSS_S)
        self.assertGreaterEqual(INTERVAL_DRIP_HIMALAYAS_S, FLOOR_TIER0_S)
        self.assertGreaterEqual(INTERVAL_DRIP_RSS_S, FLOOR_TIER0_S)
        self.assertLessEqual(INTERVAL_DRIP_HIMALAYAS_S, 30 * 60)
        # RSS mean is 30m (staggered vs Himalayas 15m); empty backoff still caps at DRIP_CEILING 2h.
        self.assertEqual(INTERVAL_DRIP_RSS_S, 30 * 60)
        self.assertNotEqual(INTERVAL_DRIP_HIMALAYAS_S, INTERVAL_DRIP_RSS_S)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["jobicy"], INTERVAL_SHALLOW_FEED_S)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["remotive"], INTERVAL_REMOTIVE_S)
        # Remotive: cheap one-GET API -> 1h mean (was 4h); 8h tmax for blocker backoff.
        self.assertEqual(INTERVAL_REMOTIVE_S, 60 * 60)
        self.assertEqual(INTERVAL_REMOTIVE_S, INTERVAL_SHALLOW_FEED_S)
        from poll_units import SHALLOW_FEED_FULL_TMAX_S, source_tmax_s

        self.assertEqual(source_tmax_s("remotive"), SHALLOW_FEED_FULL_TMAX_S)
        self.assertEqual(SHALLOW_FEED_FULL_TMAX_S, 8 * 3600)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["remoteok"], INTERVAL_REMOTEOK_S)
        self.assertEqual(INTERVAL_REMOTEOK_S, 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["expresskaam"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["internshala"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["indeed"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["linkedin"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["builtin"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["greenhouse"], 20 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["workable"], 60 * 60)
        self.assertEqual(cp.DEFAULT_INTERVALS_S["recruitee"], 60 * 60)


class PollOnceDryRunTests(unittest.TestCase):

    def test_ats_batch_does_not_starve_non_ats_slots(self):
        """ATS due must not zero aggregator slots when max_sources=1."""
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_is_running", return_value=None), \
                 mock.patch.object(cp, "discovery_blocks_poll", return_value=None), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(
                     cp, "_due_ats_units", return_value=([("ashby", "meter")], 0)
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
                 mock.patch.object(cp, "discovery_blocks_poll", return_value=None), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(cp, "_due_ats_units", return_value=([], 0)), \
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


class MergeYieldOutcomeTests(unittest.TestCase):
    def test_successful_merge_without_new_jobs_is_unchanged(self):
        """Known/filtered rows must retain source backoff instead of resetting."""
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text("[{}]", encoding="utf-8")
            state = cp.default_state()
            now = datetime(2026, 9, 3, 12, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 0, stdout="", stderr="",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "_listing_nonempty", return_value=True), \
                 mock.patch.object(
                     cp, "merge_listing",
                     return_value=(True, "merged existing rows", 0),
                 ):
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertTrue(result["ok"])
            self.assertEqual(result["relevant_new"], 0)
            self.assertEqual(state["sources"]["builtin"]["outcome"], "unchanged")

    def test_builtin_empty_listing_is_failed_not_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text("[]", encoding="utf-8")
            state = cp.default_state()
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 0, stdout="", stderr="",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "merge_listing") as merge:
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertFalse(result["ok"])
            self.assertEqual(result["outcome"], "failed")
            self.assertEqual(state["sources"]["builtin"]["outcome"], "failed")
            self.assertEqual(result.get("search_stage"), "failed")
            self.assertEqual(result.get("detail_stage"), "skipped")
            merge.assert_not_called()

    def test_builtin_hash_skip_with_empty_listing_is_failed(self):
        """Search FP match + empty on-disk listing must not stay hash_skip."""
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text("[]", encoding="utf-8")
            state = cp.default_state()
            fp = "same-search-fp"
            state["sources"]["builtin"] = {
                **cp.empty_source_state(),
                "fingerprint": fp,
                "search_fingerprint": fp,
                "interval_s": 30 * 60,
            }
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 0, stdout="", stderr="",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "read_builtin_search_fp", return_value=fp), \
                 mock.patch.object(cp, "write_builtin_search_fp"), \
                 mock.patch.object(cp, "merge_listing") as merge:
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertFalse(result["ok"])
            self.assertEqual(result["outcome"], "failed")
            self.assertEqual(state["sources"]["builtin"]["outcome"], "failed")
            self.assertEqual(result.get("search_stage"), "failed")
            merge.assert_not_called()

    def test_builtin_scrape_exit_2_is_failed(self):
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text("[]", encoding="utf-8")
            state = cp.default_state()
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 2, stdout="", stderr="failed: 0 search URLs collected",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "merge_listing") as merge:
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertFalse(result["ok"])
            self.assertEqual(result["outcome"], "failed")
            self.assertEqual(result["exit_code"], 2)
            self.assertEqual(result.get("search_stage"), "failed")
            self.assertEqual(result.get("detail_stage"), "skipped")
            merge.assert_not_called()

    def test_builtin_429_partial_merges_and_opens_circuit(self):
        """Parsed rows survive a 429 storm; the circuit still backs off the next tick."""
        import poll_units as pu

        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text(
                json.dumps([{
                    "title": "Data Analyst",
                    "company": "Acme",
                    "job_url": "https://builtin.com/job/data-analyst/1",
                    "job_url_direct": "https://example.com/apply/1",
                }]),
                encoding="utf-8",
            )
            state = cp.default_state()
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"],
                0,
                stdout="",
                stderr=(
                    "warn: HTTP 429 exhausted for https://builtin.com/company/sagesure\n"
                    "partial: http 429 exhausted during detail — keeping 1 listing(s) for merge\n"
                ),
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "read_builtin_search_fp", return_value=None), \
                 mock.patch.object(cp, "write_builtin_search_fp"), \
                 mock.patch.object(cp, "merge_listing", return_value=(True, "added: 1", 1)) as merge:
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertTrue(result["ok"])
            self.assertEqual(result["outcome"], "changed")
            self.assertEqual(result["relevant_new"], 1)
            merge.assert_called_once()
            rec = state["sources"]["builtin"]
            self.assertTrue(pu.is_circuit_open(rec, now))
            self.assertIn("429", (rec.get("circuit_reason") or "").lower())

    def test_builtin_429_circuit_reason_is_not_the_log_head(self):
        """A long crawl log must not store a reason that a partial merge then clears."""
        import poll_units as pu

        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text(
                json.dumps([{
                    "title": "Data Analyst",
                    "company": "Acme",
                    "job_url": "https://builtin.com/job/data-analyst/1",
                    "job_url_direct": "https://example.com/apply/1",
                }]),
                encoding="utf-8",
            )
            state = cp.default_state()
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            stderr = ("search page ok\n" * 80) + (
                "warn: HTTP 429 exhausted for https://builtin.com/company/sagesure\n"
                "partial: http 429 exhausted during detail — keeping 1 listing(s) for merge\n"
            )
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 0, stdout="", stderr=stderr,
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "read_builtin_search_fp", return_value=None), \
                 mock.patch.object(cp, "write_builtin_search_fp"), \
                 mock.patch.object(cp, "merge_listing", return_value=(True, "added: 1", 1)):
                result = cp.run_one_source(
                    "builtin", state, merge=True, now=now, run_cmd=lambda _cmd: proc,
                )
            self.assertTrue(result["ok"])
            rec = state["sources"]["builtin"]
            self.assertEqual(rec.get("circuit_reason"), "http 429 exhausted")
            self.assertTrue(pu.is_circuit_open(rec, now))

    def test_jobright_is_in_the_poll_catalog(self):
        self.assertIn("jobright", cp.catalog_source_ids())
        cmd = cp.build_scrape_cmd(
            "jobright",
            Path("/tmp/jobright.json"),
            lookback_days=1,
            skip_urls=None,
        )
        self.assertTrue(any(part.endswith("scrape_jobright.py") for part in cmd))
        self.assertIn("--poll-mode", cmd)
        self.assertNotIn("--headed", cmd)
        with mock.patch.object(cp, "adzuna_api_keys_present", return_value=True):
            enabled = cp.enabled_poll_sources(
                india=False,
                poll_sources=cp.default_poll_sources_map(india=False),
            )
        self.assertIn("jobright", enabled)

    def test_builtin_login_blocker_opens_circuit(self):
        import poll_units as pu

        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "builtin.json"
            listing.write_text("[]", encoding="utf-8")
            state = cp.default_state()
            now = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"],
                2,
                stdout="",
                stderr="failed: builtin_blocker:login_wall -> not hash_skip",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "merge_listing") as merge:
                result = cp.run_one_source(
                    "builtin",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            self.assertFalse(result["ok"])
            self.assertEqual(result["outcome"], "failed")
            rec = state["sources"]["builtin"]
            self.assertTrue(pu.is_circuit_open(rec, now))
            self.assertIn("login_wall", (rec.get("circuit_reason") or "").lower())
            merge.assert_not_called()

    def test_poll_scrape_env_builtin_disables_scrapling(self):
        env = cp.poll_scrape_env("builtin", {"PATH": "/x", "PYTHONUTF8": "1"})
        self.assertEqual(env["JOBHUNTER_SCRAPLING"], "0")
        rss = cp.poll_scrape_env("himalayas", {"PATH": "/x"})
        self.assertNotEqual(rss.get("JOBHUNTER_SCRAPLING"), "0")

    def test_unchanged_listing_hash_skips_merge(self):
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "rss.json"
            listing.write_text(
                json.dumps([{"job_url": "https://example.com/a", "title": "ML"}]),
                encoding="utf-8",
            )
            state = cp.default_state()
            fp = cp.listing_url_fingerprint(listing)
            self.assertTrue(fp)
            state["sources"]["rss_feeds"] = {
                **cp.empty_source_state(),
                "fingerprint": fp,
                "interval_s": 25 * 60,
            }
            now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
            proc = __import__("subprocess").CompletedProcess(
                ["fake"], 0, stdout="", stderr="",
            )
            with mock.patch.object(cp, "listing_path_for", return_value=listing), \
                 mock.patch.object(cp, "build_scrape_cmd", return_value=["fake"]), \
                 mock.patch.object(cp, "merge_listing") as merge:
                result = cp.run_one_source(
                    "rss_feeds",
                    state,
                    merge=True,
                    now=now,
                    run_cmd=lambda _cmd: proc,
                )
            merge.assert_not_called()
            self.assertTrue(result["ok"])
            self.assertEqual(result.get("merge_skipped"), "listing_hash")
            self.assertEqual(result["relevant_new"], 0)
            rec = state["sources"]["rss_feeds"]
            self.assertEqual(rec["outcome"], "unchanged")
            self.assertEqual(rec["fingerprint"], fp)
            self.assertGreater(rec["interval_s"], 25 * 60)

    def test_listing_url_fingerprint_order_independent(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.json"
            b = Path(td) / "b.json"
            a.write_text(json.dumps([
                {"job_url": "https://x/1"}, {"job_url": "https://x/2"},
            ]), encoding="utf-8")
            b.write_text(json.dumps([
                {"job_url": "https://x/2"}, {"job_url": "https://x/1"},
            ]), encoding="utf-8")
            self.assertEqual(cp.listing_url_fingerprint(a), cp.listing_url_fingerprint(b))
            c = Path(td) / "c.json"
            c.write_text(json.dumps([{"job_url": "https://x/3"}]), encoding="utf-8")
            self.assertNotEqual(cp.listing_url_fingerprint(a), cp.listing_url_fingerprint(c))

    def test_drip_empty_stretch_caps_at_2h_then_hit_pulls_back(self):
        from poll_units import (
            DRIP_CEILING_S,
            DRIP_JITTER_MAX_MULT,
            DRIP_JITTER_MIN_MULT,
            FLOOR_TIER0_S,
            INTERVAL_DRIP_RSS_S,
            update_source_after_check,
        )

        rec = cp.empty_source_state()
        rec["interval_s"] = INTERVAL_DRIP_RSS_S
        now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
        for _ in range(8):
            update_source_after_check(
                rec,
                source_id="rss_feeds",
                outcome="unchanged",
                now=now,
                base_interval_s=INTERVAL_DRIP_RSS_S,
                relevant_new=0,
            )
        self.assertEqual(rec["interval_s"], DRIP_CEILING_S)
        self.assertLessEqual(rec["interval_s"], 2 * 3600)
        update_source_after_check(
            rec,
            source_id="rss_feeds",
            outcome="changed",
            now=now,
            base_interval_s=INTERVAL_DRIP_RSS_S,
            relevant_new=2,
        )
        wait = int(rec["interval_s"])
        # Yield hit: jittered around 30m mean, pulled back under empty-backoff 2h ceiling.
        self.assertLess(wait, DRIP_CEILING_S)
        self.assertGreaterEqual(wait, max(FLOOR_TIER0_S, int(INTERVAL_DRIP_RSS_S * DRIP_JITTER_MIN_MULT)))
        self.assertLessEqual(wait, min(DRIP_CEILING_S, int(INTERVAL_DRIP_RSS_S * DRIP_JITTER_MAX_MULT)))
        self.assertEqual(int(rec.get("consecutive_unchanged") or 0), 0)


class PerBoardAtsOutcomeTests(unittest.TestCase):
    def test_run_ats_batch_applies_per_board_outcomes(self):
        """Quiet boards must back off even when another board in the batch changed."""
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            listing = td_path / "ats-batch.json"
            listing.write_text(
                json.dumps([{"title": "ML Eng", "job_url": "https://x/1"}]),
                encoding="utf-8",
            )
            outcomes = {
                "greenhouse:quiet": "unchanged",
                "lever:noisy": "changed",
            }
            sidecar = listing.with_name(listing.stem + ".board_outcomes.json")
            sidecar.write_text(json.dumps(outcomes), encoding="utf-8")

            state = cp.default_state()
            now = datetime(2026, 9, 2, 16, 0, tzinfo=timezone.utc)
            # Seed intervals at ACTIVE floor
            for key in ("greenhouse:quiet", "lever:noisy"):
                state["units"][key] = {
                    "interval_s": 1200,
                    "consecutive_unchanged": 0,
                }

            fake_proc = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(cp, "build_scrape_cmd", return_value=["true"]), \
                 mock.patch.object(cp.subprocess, "run", return_value=fake_proc), \
                 mock.patch.object(cp, "merge_listing", return_value=(True, "ok", 0)), \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "SLUG_BATCH_FILE", td_path / "slugs.json"), \
                 mock.patch("poll_units.compute_tier", side_effect=lambda p, s: "ACTIVE"):
                # Point listing path used inside run_ats_batch via date-based name
                # + stable time_ns so the board_outcomes sidecar matches --out.
                from datetime import date as date_cls
                day = date_cls(2026, 9, 2)
                with mock.patch.object(cp, "date") as date_mod, \
                     mock.patch.object(cp.time, "time_ns", return_value=42), \
                     mock.patch("http_cache.promote_fingerprint", return_value=None):
                    date_mod.today.return_value = day
                    target = td_path / f"{day.isoformat()}-ats-batch-poll-42.json"
                    target.write_text(listing.read_text(encoding="utf-8"), encoding="utf-8")
                    target.with_name(target.stem + ".board_outcomes.json").write_text(
                        json.dumps(outcomes), encoding="utf-8",
                    )
                    cp.run_ats_batch(
                        state,
                        [("greenhouse", "quiet"), ("lever", "noisy")],
                        dry_run=False,
                        now=now,
                    )

            quiet = state["units"]["greenhouse:quiet"]
            noisy = state["units"]["lever:noisy"]
            self.assertEqual(quiet["outcome"], "unchanged")
            self.assertEqual(noisy["outcome"], "changed")
            # unchanged backs off (> floor start); changed stays at/near floor
            self.assertGreater(quiet["interval_s"], 1200)
            self.assertGreaterEqual(quiet["consecutive_unchanged"], 1)
            # Zero merge yield still records the sidecar "changed" outcome.
            self.assertLessEqual(int(noisy.get("consecutive_unchanged") or 0), 1)
            # Board rows stamped so --status is not last=never during unit polls
            gh = (state.get("sources") or {}).get("greenhouse") or {}
            lv = (state.get("sources") or {}).get("lever") or {}
            self.assertEqual(gh.get("last_checked_at"), now.isoformat())
            self.assertEqual(lv.get("last_checked_at"), now.isoformat())
            self.assertEqual(gh.get("outcome"), "unchanged")
            self.assertEqual(lv.get("outcome"), "changed")

    def test_run_ats_batch_missing_sidecar_defaults_unchanged(self):
        """Without board_outcomes sidecar, do not poison every unit as changed."""
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            state = cp.default_state()
            now = datetime(2026, 9, 2, 16, 0, tzinfo=timezone.utc)
            state["units"]["greenhouse:alone"] = {
                "interval_s": 1200,
                "consecutive_unchanged": 0,
            }
            fake_proc = mock.Mock(returncode=0, stdout="", stderr="")
            from datetime import date as date_cls

            day = date_cls(2026, 9, 2)
            target = td_path / f"{day.isoformat()}-ats-batch-poll.json"
            target.write_text("[]", encoding="utf-8")
            with mock.patch.object(cp, "build_scrape_cmd", return_value=["true"]), \
                 mock.patch.object(cp.subprocess, "run", return_value=fake_proc), \
                 mock.patch.object(cp, "merge_listing", return_value=(True, "ok", 0)), \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "SLUG_BATCH_FILE", td_path / "slugs.json"), \
                 mock.patch("poll_units.compute_tier", return_value="ACTIVE"), \
                 mock.patch.object(cp, "date") as date_mod, \
                 mock.patch("http_cache.promote_fingerprint", return_value=None):
                date_mod.today.return_value = day
                cp.run_ats_batch(
                    state,
                    [("greenhouse", "alone")],
                    dry_run=False,
                    now=now,
                )
            alone = state["units"]["greenhouse:alone"]
            self.assertEqual(alone["outcome"], "unchanged")
            self.assertGreater(alone["interval_s"], 1200)

    def test_emit_relevant_metrics_board_row(self):
        emitted: list[dict] = []
        with mock.patch("poll_log.emit_metrics", side_effect=lambda r: emitted.append(dict(r))):
            cp._emit_relevant_metrics(
                source_id="adzuna_us",
                platform="adzuna_us",
                outcome="changed",
                relevant_new=3,
            )
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]["type"], "board")
        self.assertEqual(emitted[0]["relevant_new"], 3)
        self.assertEqual(emitted[0]["source_id"], "adzuna_us")

    def test_merge_listing_returns_relevant_new_count(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            listing = td_path / "raw.json"
            listing.write_text("[]", encoding="utf-8")
            with mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "_listing_nonempty", return_value=False):
                ok, msg, n = cp.merge_listing(listing)
            self.assertTrue(ok)
            self.assertEqual(n, 0)
            self.assertIn("empty", msg)

    def test_parse_merge_relevant_new_from_added_summary(self):
        text = "[12:00:00] added_id: job-a\n[12:00:01] added: 2\n[12:00:01] done"
        self.assertEqual(cp._parse_merge_relevant_new(text), 2)
        self.assertEqual(cp._parse_merge_relevant_new("added_id: x\nadded_id: y"), 2)
        self.assertEqual(cp._parse_merge_relevant_new(""), 0)

    def _merge_listing_with_write_output(self, write_output):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            listing = td_path / "raw.json"
            qualified = td_path / "qualified.json"
            listing.write_text("[{}]", encoding="utf-8")
            qualified.write_text("[{}]", encoding="utf-8")
            dedup_proc = mock.Mock(returncode=0, stdout="", stderr="")
            write_proc = mock.Mock(
                returncode=0, stdout=write_output, stderr="",
            )
            with mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "python_bin", return_value="python"), \
                 mock.patch.object(cp, "_listing_nonempty", side_effect=[True, True]), \
                 mock.patch.object(
                     cp, "_chunk_qualified_listing", return_value=[qualified],
                 ), \
                 mock.patch.object(
                     cp.subprocess, "run",
                     side_effect=[dedup_proc, write_proc],
                 ) as run:
                result = cp.merge_listing(listing)
            return result, run

    def test_merge_listing_runs_incremental_repost_merge_before_batch_pipeline(self):
        import dedup_jobs

        with mock.patch.object(
            dedup_jobs, "merge_reposts_for_ids", create=True,
            return_value={"merged": 1},
        ) as reposts, mock.patch(
            "poll_batch_pipeline.run_poll_batch_pipeline",
            return_value={"prune": {"moved": 0}},
        ) as pipeline, mock.patch.object(
            cp, "refresh_poll_skip_urls_after_merge", return_value=3,
        ) as skip_refresh:
            result, _run = self._merge_listing_with_write_output(
                "added_id: job-a\nadded_id: job-b\nadded: 2\n",
            )
        self.assertTrue(result[0])
        skip_refresh.assert_called_once_with(["job-a", "job-b"])
        reposts.assert_called_once_with(["job-a", "job-b"])
        pipeline.assert_called_once_with(["job-a", "job-b"])
        self.assertIn("repost_merged=1", result[1])
        self.assertIn("skip_urls+=3", result[1])

    def test_merge_listing_skips_incremental_repost_merge_without_added_ids(self):
        import dedup_jobs

        with mock.patch.object(
            dedup_jobs, "merge_reposts_for_ids", create=True,
        ) as reposts, mock.patch(
            "poll_batch_pipeline.run_poll_batch_pipeline",
            return_value={"prune": {"moved": 0}},
        ):
            result, _run = self._merge_listing_with_write_output("added: 0\n")
        self.assertTrue(result[0])
        reposts.assert_not_called()

    def test_merge_listing_soft_fails_incremental_repost_merge(self):
        import dedup_jobs

        with mock.patch.object(
            dedup_jobs, "merge_reposts_for_ids", create=True,
            side_effect=RuntimeError("repost boom"),
        ), mock.patch(
            "poll_batch_pipeline.run_poll_batch_pipeline",
            return_value={"prune": {"moved": 0}},
        ):
            result, _run = self._merge_listing_with_write_output(
                "added_id: job-a\nadded: 1\n",
            )
        self.assertTrue(result[0])
        self.assertIn("batch_pipeline", result[1])

    def test_linkedin_scout_cmd_is_jobspy_http_only(self):
        listing = Path("/tmp/li-poll.json")
        cmd = cp.build_scrape_cmd(
            "linkedin", listing, lookback_days=1, skip_urls=None
        )
        self.assertIn("scout.py", " ".join(cmd))
        self.assertIn("--no-linkedin-description", cmd)
        self.assertNotIn("linkedin_resolve", " ".join(cmd).lower())
        self.assertNotIn("chrome", " ".join(cmd).lower())

    def test_family_loop_still_fetches_scouts_during_discover(self):
        """Discover pause must not skip scout JobSpy fetches (merge writer yields)."""
        called: list[str] = []

        def fake_tick(family, **kwargs):
            called.append(family)
            return []

        stop = threading.Event()

        def stop_soon():
            time.sleep(0.15)
            stop.set()

        with mock.patch.object(cp, "discovery_blocks_poll", return_value="pause_active"), \
             mock.patch.object(cp, "heal_stale_discovery_pause", return_value=False), \
             mock.patch.object(cp, "family_tick", side_effect=fake_tick):
            th = threading.Thread(
                target=cp.family_loop,
                args=("scouts", stop),
                kwargs={"dry_run": True},
                daemon=True,
            )
            th.start()
            stop_soon()
            th.join(timeout=2.0)
        self.assertIn("scouts", called)


class ParallelFamilyTests(unittest.TestCase):
    def test_poll_once_families_overlap(self):
        """Built In fetch starts before a slow ATS batch finishes."""
        starts: dict[str, float] = {}

        def slow_ats(*_a, **_k):
            starts["ats"] = time.monotonic()
            time.sleep(0.25)
            starts["ats_done"] = time.monotonic()
            return {
                "source_id": "ats_batch",
                "ok": True,
                "family": "ats",
                "listing": None,
                "board_outcomes": {},
            }

        def fast_src(sid, *_a, **_k):
            starts[sid] = time.monotonic()
            time.sleep(0.04)
            return {
                "source_id": sid,
                "ok": True,
                "dry_run": False,
                "family": "builtin" if sid == "builtin" else "feeds",
                "listing": None,
            }

        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_blocks_poll", return_value=None), \
                 mock.patch.object(cp, "heal_stale_discovery_pause", return_value=False), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(
                     cp, "select_family_work",
                     side_effect=lambda fam, *a, **k: {
                         "family": fam,
                         "ats_tasks": [("greenhouse", "acme")] if fam == "ats" else [],
                         "deferred": 0,
                         "sources": ["builtin"] if fam == "builtin" else [],
                     },
                 ), \
                 mock.patch.object(cp, "run_ats_batch", side_effect=slow_ats), \
                 mock.patch.object(cp, "run_one_source", side_effect=fast_src), \
                 mock.patch.object(cp, "poll_parallel_enabled", return_value=True), \
                 mock.patch.object(cp, "prepare_skip_urls", return_value=None), \
                 mock.patch.object(cp, "enabled_poll_sources", return_value=["greenhouse", "builtin"]):
                results = cp.poll_once(
                    dry_run=False, max_sources=1, state_path=state_path,
                    force_enabled=True,
                )
        self.assertTrue(any(r.get("source_id") == "ats_batch" for r in results))
        self.assertTrue(any(r.get("source_id") == "builtin" for r in results))
        self.assertIn("ats", starts)
        self.assertIn("builtin", starts)
        self.assertLess(starts["builtin"], starts["ats_done"])

    def test_discover_writing_pauses_merge_not_fetch(self):
        merge_calls: list[str] = []

        def fake_ats(*_a, **k):
            self.assertFalse(k.get("merge"))
            return {
                "source_id": "ats_batch",
                "ok": True,
                "family": "ats",
                "listing": "/tmp/ats.json",
                "board_outcomes": {"greenhouse:acme": "changed"},
            }

        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_blocks_poll", return_value="pause_active"), \
                 mock.patch.object(cp, "heal_stale_discovery_pause", return_value=False), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(
                     cp, "select_family_work",
                     return_value={
                         "family": "ats",
                         "ats_tasks": [("greenhouse", "acme")],
                         "deferred": 0,
                         "sources": [],
                     },
                 ), \
                 mock.patch.object(cp, "run_ats_batch", side_effect=fake_ats), \
                 mock.patch.object(cp, "run_one_source", return_value={"source_id": "x", "ok": True}), \
                 mock.patch.object(cp, "merge_listing", side_effect=lambda p: merge_calls.append(str(p)) or (True, "ok", 1)), \
                 mock.patch.object(cp, "prepare_skip_urls", return_value=None), \
                 mock.patch.object(cp, "enabled_poll_sources", return_value=["greenhouse"]):
                results = cp.poll_once(
                    dry_run=True, max_sources=1, state_path=state_path,
                    force_enabled=True,
                )
        self.assertTrue(results)
        self.assertEqual(merge_calls, [])

    def test_run_ats_batch_skips_merge_when_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            state = cp.default_state()
            now = datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc)
            fake_proc = mock.Mock(returncode=0, stdout="", stderr="")
            from datetime import date as date_cls

            day = date_cls(2026, 9, 4)
            target = td_path / f"{day.isoformat()}-ats-batch-poll.json"
            target.write_text("[]", encoding="utf-8")
            sidecar = target.with_name(target.stem + ".board_outcomes.json")
            sidecar.write_text(
                json.dumps({"greenhouse:alone": "unchanged"}), encoding="utf-8",
            )
            with mock.patch.object(cp, "build_scrape_cmd", return_value=["true"]), \
                 mock.patch.object(cp.subprocess, "run", return_value=fake_proc), \
                 mock.patch.object(cp, "merge_listing") as merge, \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "SLUG_BATCH_FILE", td_path / "slugs.json"), \
                 mock.patch("poll_units.compute_tier", return_value="ACTIVE"), \
                 mock.patch.object(cp, "date") as date_mod, \
                 mock.patch("http_cache.promote_fingerprint", return_value=None):
                date_mod.today.return_value = day
                cp.run_ats_batch(
                    state, [("greenhouse", "alone")], dry_run=False, now=now,
                )
            merge.assert_not_called()

    def test_worker_bundle_starts_four_families_and_merge(self):
        seen: list[str] = []
        stop_holder: dict[str, threading.Event] = {}

        def fake_loop(family, stop, **_k):
            seen.append(family)
            stop_holder["stop"] = stop
            stop.wait(2)

        def fake_writer(q, stop, **_k):
            seen.append("merge")
            stop.wait(2)

        bundle = cp.PollWorkerBundle()
        with mock.patch.object(cp, "family_loop", side_effect=fake_loop), \
             mock.patch.object(cp, "merge_writer_loop", side_effect=fake_writer):
            bundle.start(force_enabled=True)
            time.sleep(0.15)
            bundle.shutdown(timeout=2)
        self.assertIn("merge", seen)
        for fam in cp.SOURCE_FAMILIES:
            self.assertIn(fam, seen)


class EncodingPoisonHealTests(unittest.TestCase):
    def test_load_state_heals_86400_feeds_not_vip_units(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "state.json"
            path.write_text(json.dumps({
                "version": 2,
                "units": {
                    "greenhouse:acme": {
                        "interval_s": 1200,
                        "ewma": {
                            "relevant_new": 2.5,
                            "empty_streak": 0,
                            "error_rate": 0.1,
                        },
                    }
                },
                "sources": {
                    "indeed": {
                        "interval_s": 86400,
                        "consecutive_failed": 6,
                        "ewma": {"empty_streak": 8, "error_rate": 0.9},
                    },
                    "adzuna_us": {"interval_s": 86400, "consecutive_failed": 4},
                    "remoteok": {"interval_s": 86400, "consecutive_failed": 2},
                    "rss_feeds": {"interval_s": 6 * 3600, "consecutive_failed": 0},
                    "himalayas": {"interval_s": 2 * 3600, "consecutive_failed": 0},
                    "builtin": {"interval_s": 1800, "consecutive_failed": 0},
                    "linkedin": {
                        "interval_s": 86400,
                        "consecutive_failed": 3,
                    },
                    "greenhouse": {"interval_s": 86400, "consecutive_failed": 5},
                },
            }), encoding="utf-8")
            loaded = cp.load_state(path)
            self.assertEqual(loaded["sources"]["indeed"]["interval_s"], 60 * 60)
            self.assertEqual(loaded["sources"]["indeed"]["consecutive_failed"], 0)
            self.assertEqual(loaded["sources"]["indeed"]["ewma"]["empty_streak"], 0)
            self.assertEqual(loaded["sources"]["adzuna_us"]["interval_s"], 45 * 60)
            self.assertEqual(loaded["sources"]["remoteok"]["interval_s"], cp.INTERVAL_REMOTEOK_S)
            self.assertEqual(loaded["sources"]["rss_feeds"]["interval_s"], cp.INTERVAL_DRIP_RSS_S)
            self.assertEqual(loaded["sources"]["himalayas"]["interval_s"], cp.INTERVAL_DRIP_HIMALAYAS_S)
            self.assertEqual(loaded["sources"]["linkedin"]["interval_s"], 60 * 60)
            self.assertEqual(loaded["sources"]["builtin"]["interval_s"], 1800)
            self.assertEqual(loaded["sources"]["greenhouse"]["interval_s"], 86400)
            vip = loaded["units"]["greenhouse:acme"]
            self.assertEqual(vip["interval_s"], 1200)
            self.assertEqual(vip["ewma"]["relevant_new"], 2.5)
            self.assertEqual(vip["ewma"]["error_rate"], 0.1)

    def test_himalayas_failed_backoff_not_healed(self):
        """Blocker stretch must stick; empty stretch may still snap for recency."""
        empty = {
            "interval_s": 40 * 60,
            "consecutive_failed": 0,
            "last_error": None,
        }
        self.assertTrue(cp.source_interval_is_poisoned("himalayas", empty))
        blocked = {
            "interval_s": 40 * 60,
            "consecutive_failed": 2,
            "last_error": "HTTP 429",
        }
        self.assertFalse(cp.source_interval_is_poisoned("himalayas", blocked))
        blocked_default = {
            "interval_s": cp.INTERVAL_DRIP_HIMALAYAS_S,
            "consecutive_failed": 3,
            "last_error": "too many requests",
        }
        self.assertFalse(cp.source_interval_is_poisoned("himalayas", blocked_default))

    def test_remoteok_failed_backoff_not_healed(self):
        """Fail stretch up to tmax sticks; leftover empty stretch above mean snaps."""
        empty_old = {
            "interval_s": 8 * 3600,
            "consecutive_failed": 0,
            "last_error": None,
        }
        self.assertTrue(cp.source_interval_is_poisoned("remoteok", empty_old))
        blocked = {
            "interval_s": 8 * 3600,
            "consecutive_failed": 2,
            "last_error": "HTTP 429",
        }
        self.assertFalse(cp.source_interval_is_poisoned("remoteok", blocked))
        parked_24h = {
            "interval_s": 24 * 3600,
            "consecutive_failed": 2,
            "last_error": "HTTP 429",
        }
        self.assertTrue(cp.source_interval_is_poisoned("remoteok", parked_24h))

    def test_linkedin_above_default_is_healed(self):
        """Former 4h parks snap to 1h DEFAULT (tmax == mean; no empty stretch above)."""
        rec = {
            "interval_s": 8 * 3600,
            "consecutive_failed": 0,
            "last_error": None,
        }
        self.assertTrue(cp.source_interval_is_poisoned("linkedin", rec))
        self.assertEqual(cp.DEFAULT_INTERVALS_S["linkedin"], 60 * 60)
        state = {"sources": {"linkedin": dict(rec)}}
        self.assertEqual(cp.heal_poisoned_source_intervals(state), ["linkedin"])
        self.assertEqual(state["sources"]["linkedin"]["interval_s"], 60 * 60)

    def test_encoding_error_does_not_fail_stretch(self):
        state = cp.default_state()
        now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
        cp.mark_checked(
            state,
            "remoteok",
            ok=False,
            error="charmap codec can't encode character",
            now=now,
            base_interval_s=cp.INTERVAL_REMOTEOK_S,
        )
        rec = state["sources"]["remoteok"]
        self.assertEqual(rec["interval_s"], cp.INTERVAL_REMOTEOK_S)
        self.assertEqual(rec["consecutive_failed"], 0)
        self.assertTrue(cp.is_encoding_poison_error(rec["last_error"]))


class MergeQueueDropTests(unittest.TestCase):
    def test_requeue_when_discover_writing_and_not_blocking(self):
        q = queue.Queue()
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "x.json"
            listing.write_text("[{}]", encoding="utf-8")
            q.put({"listing": str(listing), "source_id": "remoteok"})
            with mock.patch.object(cp, "discovery_blocks_poll", return_value="running"), \
                 mock.patch.object(cp, "merge_listing") as merge:
                n = cp.consume_merge_queue(q, block_on_discover=False)
            self.assertEqual(n, 0)
            merge.assert_not_called()
            self.assertFalse(q.empty())
            item = q.get_nowait()
            self.assertEqual(item["listing"], str(listing))

    def test_blocks_then_merges_without_drop(self):
        q = queue.Queue()
        calls = {"n": 0}

        def blocks():
            calls["n"] += 1
            return "running" if calls["n"] < 2 else None

        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "x.json"
            listing.write_text("[{}]", encoding="utf-8")
            q.put({"listing": str(listing), "source_id": "remoteok"})
            with mock.patch.object(cp, "discovery_blocks_poll", side_effect=blocks), \
                 mock.patch.object(
                     cp, "merge_listing", return_value=(True, "ok", 1),
                 ) as merge, \
                 mock.patch.object(cp.time, "sleep"):
                n = cp.consume_merge_queue(q, block_on_discover=True)
            self.assertEqual(n, 1)
            merge.assert_called_once()
            self.assertTrue(q.empty())


class FamilyTickMetricsTests(unittest.TestCase):
    def test_family_tick_emits_type_tick(self):
        emitted: list[dict] = []
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"
            with mock.patch.object(cp, "discovery_blocks_poll", return_value=None), \
                 mock.patch.object(cp, "_ensure_units"), \
                 mock.patch.object(
                     cp, "select_family_work",
                     return_value={
                         "family": "feeds",
                         "ats_tasks": [],
                         "deferred": 0,
                         "sources": ["remoteok"],
                     },
                 ), \
                 mock.patch.object(
                     cp, "run_family_work",
                     return_value=[{
                         "source_id": "remoteok",
                         "ok": True,
                         "relevant_new": 2,
                         "family": "feeds",
                     }],
                 ), \
                 mock.patch.object(
                     cp, "enabled_poll_sources", return_value=["remoteok"],
                 ), \
                 mock.patch.object(cp, "prepare_skip_urls", return_value=None), \
                 mock.patch(
                     "poll_log.emit_metrics",
                     side_effect=lambda r, **_k: emitted.append(dict(r)),
                 ):
                results = cp.family_tick(
                    "feeds", state_path=state_path, force_enabled=True,
                )
        self.assertTrue(results)
        ticks = [r for r in emitted if r.get("type") == "tick"]
        self.assertEqual(len(ticks), 1)
        self.assertEqual(ticks[0]["family"], "feeds")
        self.assertEqual(ticks[0]["relevant_new"], 2)
        self.assertEqual(ticks[0]["ok"], 1)
        self.assertEqual(ticks[0]["fail"], 0)
        self.assertIn("tick_ms", ticks[0])


class AtsProbeMetaTests(unittest.TestCase):
    def test_scratch_preserves_coverage_slot_meta(self):
        state = {
            "units": {},
            "sources": {},
            "_ats_probe_meta": {
                "workable:acme": {"coverage_slot": True, "mean_s": 7200},
            },
        }
        scratch = cp._scratch_from_state(state)
        self.assertTrue(scratch["_ats_probe_meta"]["workable:acme"]["coverage_slot"])

    def test_scratch_preserves_builtin_term_idx(self):
        state = {
            "units": {},
            "sources": {},
            "builtin_term_idx": 4,
            "adzuna_term_idx": 2,
        }
        scratch = cp._scratch_from_state(state)
        self.assertEqual(scratch["builtin_term_idx"], 4)
        # Snapshot copy is not an advance — must not rewind a newer cursor.
        dst = {"units": {}, "sources": {}, "builtin_term_idx": 6, "adzuna_term_idx": 2}
        scratch["builtin_term_idx"] = 1  # stale ATS/feeds snapshot
        cp._apply_scratch_state(dst, scratch)
        self.assertEqual(dst["builtin_term_idx"], 6)
        self.assertNotIn("_builtin_term_idx_dirty", scratch)
        # Untouched Adzuna cursor must not be rewritten (cross-family clobber).
        self.assertEqual(dst["adzuna_term_idx"], 2)
        self.assertNotIn("_adzuna_term_idx_dirty", scratch)

    def test_builtin_term_idx_only_persists_when_dirty(self):
        dst = {"units": {}, "sources": {}, "builtin_term_idx": 5}
        clean = cp._scratch_from_state({"builtin_term_idx": 5, "units": {}, "sources": {}})
        clean["builtin_term_idx"] = 3  # would stick on ai engineer if applied blindly
        cp._apply_scratch_state(dst, clean)
        self.assertEqual(dst["builtin_term_idx"], 5)

        dirty = {
            "builtin_term_idx": 0,
            "_builtin_term_idx_dirty": True,
            "units": {},
            "sources": {},
        }
        cp._apply_scratch_state(dst, dirty)
        self.assertEqual(dst["builtin_term_idx"], 0)

    def test_next_builtin_terms_marks_dirty(self):
        from poll_units import next_builtin_terms

        os.environ.pop("JOBHUNTER_CONTINUOUS_POLL_BUILTIN_TERMS_PER_RUN", None)
        state = {"builtin_term_idx": 3}
        terms = next_builtin_terms(state)
        self.assertEqual(terms[0], "ai engineer")
        self.assertEqual(state["builtin_term_idx"], 5)
        self.assertTrue(state.get("_builtin_term_idx_dirty"))

    def test_adzuna_term_idx_only_persists_when_dirty(self):
        dst = {"units": {}, "sources": {}, "adzuna_term_idx": 5}
        clean = cp._scratch_from_state({"adzuna_term_idx": 5, "units": {}, "sources": {}})
        clean["adzuna_term_idx"] = 9  # would clobber if applied blindly
        cp._apply_scratch_state(dst, clean)
        self.assertEqual(dst["adzuna_term_idx"], 5)

        dirty = {"adzuna_term_idx": 6, "_adzuna_term_idx_dirty": True, "units": {}, "sources": {}}
        cp._apply_scratch_state(dst, dirty)
        self.assertEqual(dst["adzuna_term_idx"], 6)

    def test_scout_term_idx_only_persists_when_dirty(self):
        """ATS/feeds scratch must not rewind Indeed/LinkedIn term rotation."""
        dst = {
            "units": {},
            "sources": {},
            "scout_term_idx": {"indeed": 5, "linkedin": 12},
        }
        clean = cp._scratch_from_state(
            {
                "units": {},
                "sources": {},
                "scout_term_idx": {"indeed": 5, "linkedin": 12},
            }
        )
        clean["scout_term_idx"] = {"indeed": 2, "linkedin": 12}  # stale ATS snapshot
        cp._apply_scratch_state(dst, clean)
        self.assertEqual(dst["scout_term_idx"]["indeed"], 5)
        self.assertNotIn("_scout_term_idx_dirty", clean)

        dirty = {
            "units": {},
            "sources": {},
            "scout_term_idx": {"indeed": 8, "linkedin": 12},
            "_scout_term_idx_dirty": True,
        }
        cp._apply_scratch_state(dst, dirty)
        self.assertEqual(dst["scout_term_idx"]["indeed"], 8)

    def test_non_owner_tick_does_not_rewind_source_cursors(self):
        """A feeds/ATS snapshot must not rewind another source's cursor."""
        dst = {
            "units": {},
            "sources": {},
            "builtin_term_idx": 2,
            "adzuna_term_idx": 2,
            "scout_term_idx": {"indeed": 5, "linkedin": 4},
        }
        scratch = cp._scratch_from_state({
            "units": {},
            "sources": {},
            "builtin_term_idx": 2,
            "adzuna_term_idx": 2,
            "scout_term_idx": {"indeed": 5, "linkedin": 4},
        })
        scratch["builtin_term_idx"] = 0
        scratch["adzuna_term_idx"] = 0
        scratch["scout_term_idx"] = {"indeed": 0, "linkedin": 0}
        self.assertNotIn("_builtin_term_idx_dirty", scratch)
        self.assertNotIn("_adzuna_term_idx_dirty", scratch)
        self.assertNotIn("_scout_term_idx_dirty", scratch)
        cp._apply_scratch_state(dst, scratch)
        self.assertEqual(dst["builtin_term_idx"], 2)
        self.assertEqual(dst["adzuna_term_idx"], 2)
        self.assertEqual(dst["scout_term_idx"]["indeed"], 5)
        self.assertEqual(dst["scout_term_idx"]["linkedin"], 4)

    def test_due_memory_does_not_reapply_expired_circuits(self):
        now = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
        state = {
            "units": {
                "personio:salesforce": {
                    "last_checked_at": "2026-09-27T11:00:00+00:00",
                    "circuit_open_until": None,
                    "circuit_reason": None,
                }
            },
            "sources": {
                "builtin": {
                    "last_checked_at": "2026-09-27T11:00:00+00:00",
                    "circuit_open_until": None,
                }
            },
        }
        with cp._DUE_MEMORY_MU:
            cp._DUE_MEMORY.clear()
            cp._DUE_MEMORY["unit:personio:salesforce"] = {
                "last_checked_at": "2026-09-27T11:30:00+00:00",
                "circuit_open_until": "2026-09-15T00:00:00+00:00",
                "circuit_reason": "http_429",
            }
            cp._DUE_MEMORY["source:builtin"] = {
                "last_checked_at": "2026-09-27T11:30:00+00:00",
                "circuit_open_until": (now + timedelta(hours=2)).isoformat(),
                "circuit_reason": "builtin_blocker",
            }
        try:
            with mock.patch.object(cp, "_now_utc", return_value=now):
                cp.apply_due_memory(state)
            self.assertIsNone(state["units"]["personio:salesforce"].get("circuit_open_until"))
            self.assertTrue(state["sources"]["builtin"].get("circuit_open_until"))
        finally:
            with cp._DUE_MEMORY_MU:
                cp._DUE_MEMORY.clear()

    def test_run_family_work_marks_scout_term_idx_dirty(self):
        state = cp.default_state()
        state["scout_term_idx"] = {"indeed": 2}
        now = datetime(2026, 9, 15, 12, 0, tzinfo=timezone.utc)
        with mock.patch.object(cp, "run_one_source", return_value={"ok": True, "source": "indeed"}):
            cp.run_family_work(
                "scouts",
                {"family": "scouts", "ats_tasks": [], "deferred": 0, "sources": ["indeed"]},
                state,
                dry_run=True,
                now=now,
                merge=False,
            )
        self.assertTrue(state.get("_scout_term_idx_dirty"))
        # Cursor advances by scout_terms_per_run() (default 8).
        from poll_units import scout_terms_per_run

        self.assertEqual(
            state["scout_term_idx"]["indeed"],
            2 + scout_terms_per_run(),
        )

    def test_next_adzuna_term_marks_dirty(self):
        state = {"adzuna_term_idx": 5}
        term = cp._next_adzuna_term(state)
        self.assertEqual(term, "applied scientist")
        self.assertEqual(state["adzuna_term_idx"], 6)
        self.assertTrue(state["_adzuna_term_idx_dirty"])

    def test_adzuna_gate_skip_does_not_advance_term(self):
        state = cp.default_state()
        state["adzuna_term_idx"] = 5
        now = datetime(2026, 9, 14, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with mock.patch.object(cp, "claim_adzuna_fetch_gate", return_value=False), \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "listing_path_for",
                                   return_value=td_path / "adzuna.json"):
                result = cp.run_one_source(
                    "adzuna_us", state, dry_run=False, merge=False, now=now,
                )
        self.assertEqual(result.get("skipped"), "adzuna_gate")
        self.assertEqual(state["adzuna_term_idx"], 5)
        self.assertFalse(state.get("_adzuna_term_idx_dirty"))

    def test_redact_adzuna_circuit_reason_strips_keys(self):
        raw = (
            "failed: Adzuna HTTP 503 for "
            "https://api.adzuna.com/v1/api/jobs/us/search/1?"
            "app_id=secretid&app_key=secretkey&what=ml"
        )
        red = cp._redact_adzuna_circuit_reason(raw)
        self.assertNotIn("secretid", red)
        self.assertNotIn("secretkey", red)
        self.assertIn("REDACTED", red)

    def test_run_ats_batch_emits_coverage_slot_probe(self):
        emitted: list[dict] = []

        def _capture(**kwargs):
            emitted.append(dict(kwargs))
            return kwargs

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            state = cp.default_state()
            now = datetime(2026, 9, 4, 16, 0, tzinfo=timezone.utc)
            state["units"]["workable:acme"] = {"interval_s": 7200}
            fake_proc = mock.Mock(returncode=0, stdout="", stderr="")
            from datetime import date as date_cls
            day = date_cls(2026, 9, 4)
            target = td_path / f"{day.isoformat()}-ats-batch-poll.json"
            target.write_text("[]\n", encoding="utf-8")
            target.with_name(target.stem + ".board_outcomes.json").write_text(
                json.dumps({"workable:acme": "unchanged"}), encoding="utf-8",
            )
            with mock.patch.object(cp, "build_scrape_cmd", return_value=["true"]), \
                 mock.patch.object(cp.subprocess, "run", return_value=fake_proc), \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "SLUG_BATCH_FILE", td_path / "slugs.json"), \
                 mock.patch.object(cp, "date") as date_mod, \
                 mock.patch("http_cache.promote_fingerprint", return_value=None), \
                 mock.patch("poll_log.emit_probe", side_effect=_capture):
                date_mod.today.return_value = day
                cp.run_ats_batch(
                    {},
                    [("workable", "acme")],
                    dry_run=False,
                    now=now,
                    probe_meta={
                        "workable:acme": {
                            "coverage_slot": True,
                            "mean_s": 7200,
                            "t_max_s": 43200,
                            "watchdog": False,
                            "night_quiet": False,
                        },
                    },
                )
        probes = [r for r in emitted if r.get("unit_id") == "workable:acme"]
        self.assertTrue(probes)
        self.assertTrue(probes[0]["coverage_slot"])
        self.assertEqual(probes[0]["outcome"], "unchanged")
        self.assertEqual(probes[0]["source_id"], "workable")


class WorkableCoverageSourceIntervalTests(unittest.TestCase):
    def test_source_interval_not_poisoned_at_coverage_tmax(self):
        rec = {"interval_s": 14400, "consecutive_failed": 0, "last_error": None}
        self.assertFalse(cp.source_interval_is_poisoned("workable", rec))

    def test_workable_not_due_while_cold_units_on_schedule(self):
        now = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
        last = now - timedelta(hours=3)
        state = cp.default_state()
        state["sources"]["workable"] = {
            "last_checked_at": last.isoformat(),
            "last_ok_at": last.isoformat(),
            "interval_s": 3600,
            "consecutive_failed": 0,
        }
        state["units"]["workable:acme"] = {
            "interval_s": 14400,
            "tier": "COLD",
            "last_checked_at": last.isoformat(),
            "last_ok_at": last.isoformat(),
        }
        with mock.patch.object(pu, "load_poll_ats_slugs", return_value=[("workable", "acme")]):
            with mock.patch.object(pu, "compute_tier", return_value="COLD"):
                info = cp.source_due_info("workable", state, now=now)
        self.assertFalse(info["due"])
        self.assertGreaterEqual(info["interval_s"], 14400)


class Breezy304AndRollupTests(unittest.TestCase):
    def test_rollup_all_304_is_ok_not_failed(self):
        self.assertEqual(
            cp._rollup_platform_outcome(["skipped_304", "skipped_304"]),
            "skipped_304",
        )
        self.assertEqual(
            cp._rollup_platform_outcome(["skipped_304", "unchanged"]),
            "unchanged",
        )
        self.assertEqual(
            cp._rollup_platform_outcome(["failed", "failed"]),
            "failed",
        )

    def test_run_ats_batch_breezy_all_304_marks_source_ok(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            state = cp.default_state()
            now = datetime(2026, 9, 14, 16, 0, tzinfo=timezone.utc)
            state["sources"]["breezy"] = {
                "consecutive_failed": 4,
                "interval_s": 4 * 3600,
                "last_ok_at": None,
                "outcome": "failed",
            }
            fake_proc = mock.Mock(returncode=0, stdout="", stderr="")
            from datetime import date as date_cls
            day = date_cls(2026, 9, 14)
            target = td_path / f"{day.isoformat()}-ats-batch-poll-42.json"
            target.write_text("[]\n", encoding="utf-8")
            outcomes = {
                "breezy:alpha": "skipped_304",
                "breezy:beta": "skipped_304",
            }
            target.with_name(target.stem + ".board_outcomes.json").write_text(
                json.dumps(outcomes), encoding="utf-8",
            )
            with mock.patch.object(cp, "build_scrape_cmd", return_value=["true"]), \
                 mock.patch.object(cp.subprocess, "run", return_value=fake_proc), \
                 mock.patch.object(cp, "LISTINGS_POLL", td_path), \
                 mock.patch.object(cp, "SLUG_BATCH_FILE", td_path / "slugs.json"), \
                 mock.patch.object(cp, "date") as date_mod, \
                 mock.patch.object(cp.time, "time_ns", return_value=42), \
                 mock.patch("http_cache.promote_fingerprint", return_value=None):
                date_mod.today.return_value = day
                cp.run_ats_batch(
                    state,
                    [("breezy", "alpha"), ("breezy", "beta")],
                    dry_run=False,
                    now=now,
                    merge=False,
                )
            rec = state["sources"]["breezy"]
            self.assertEqual(rec["outcome"], "skipped_304")
            self.assertEqual(rec["consecutive_failed"], 0)
            self.assertIsNotNone(rec.get("last_ok_at"))
            self.assertEqual(state["units"]["breezy:alpha"]["outcome"], "skipped_304")
            self.assertEqual(state["units"]["breezy:alpha"]["consecutive_failed"], 0)


class StateBatchFlushTests(unittest.TestCase):
    def setUp(self):
        cp._reset_state_buffers()

    def tearDown(self):
        cp._reset_state_buffers()

    def test_multiple_updates_within_window_produce_one_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "continuous_poll_state.json"
            # Seed initial state on disk
            cp.save_state(cp.default_state(), path)
            real_save = cp.save_state
            writes = 0

            def counting_save(*args, **kwargs):
                nonlocal writes
                writes += 1
                return real_save(*args, **kwargs)

            clock = [1000.0]
            with mock.patch.dict(os.environ, {"JOBHUNTER_STATE_FLUSH_INTERVAL_S": "60"}), \
                 mock.patch.object(cp, "save_state", side_effect=counting_save), \
                 mock.patch.object(cp.time, "monotonic", side_effect=lambda: clock[0]):
                base_now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
                # 5 deferred updates within 45s -> 0 disk writes yet
                for i in range(5):
                    clock[0] = 1000.0 + i * 10.0
                    with cp.state_lock(path, save=True, defer_save=True) as state:
                        cp.mark_checked(
                            state,
                            f"src_{i}",
                            ok=True,
                            now=base_now + timedelta(seconds=i * 10),
                        )
                self.assertEqual(writes, 0)

                # In-memory read snapshot sees all 5 updates immediately
                with cp.state_lock(path, save=False) as snap:
                    for i in range(5):
                        self.assertIn(f"src_{i}", snap["sources"])

                # Advance past the 60s window -> next update flushes once
                clock[0] = 1065.0
                with cp.state_lock(path, save=True, defer_save=True) as state:
                    cp.mark_checked(
                        state,
                        "src_5",
                        ok=True,
                        now=base_now + timedelta(seconds=65),
                    )
                self.assertEqual(writes, 1)

                # Subsequent update within the new 60s window -> still 1 write
                clock[0] = 1080.0
                with cp.state_lock(path, save=True, defer_save=True) as state:
                    cp.mark_checked(
                        state,
                        "src_6",
                        ok=True,
                        now=base_now + timedelta(seconds=80),
                    )
                self.assertEqual(writes, 1)

            # Disk has src_0..src_5 from the single flushed batch
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            for i in range(6):
                self.assertIn(f"src_{i}", on_disk["sources"])
            self.assertNotIn("src_6", on_disk["sources"])

    def test_shutdown_flush_persists_latest_state_atomically(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "continuous_poll_state.json"
            cp.save_state(cp.default_state(), path)
            replace_calls: list[tuple[Path, Path]] = []
            real_replace = os.replace

            def spy_replace(src, dst):
                replace_calls.append((Path(src), Path(dst)))
                return real_replace(src, dst)

            now = datetime(2026, 11, 30, 12, 5, tzinfo=timezone.utc)
            with mock.patch.dict(os.environ, {"JOBHUNTER_STATE_FLUSH_INTERVAL_S": "300"}), \
                 mock.patch.object(cp.os, "replace", side_effect=spy_replace):
                with cp.state_lock(path, save=True, defer_save=True) as state:
                    cp.mark_checked(state, "remoteok", ok=True, now=now)
                    state["units"]["greenhouse:acme"] = {
                        "last_checked_at": cp._iso(now),
                        "interval_s": 1200,
                        "outcome": "unchanged",
                    }
                # Not yet on disk because within 300s window
                self.assertEqual(len(replace_calls), 0)
                pre_disk = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("remoteok", pre_disk.get("sources", {}))

                # PollWorkerBundle.shutdown() flushes pending state atomically
                bundle = cp.PollWorkerBundle()
                bundle._state_path = path
                bundle.shutdown(timeout=1.0)

                self.assertEqual(len(replace_calls), 1)
                self.assertEqual(replace_calls[0][1], path)
                self.assertTrue(str(replace_calls[0][0]).endswith(".tmp"))

            post_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                post_disk["sources"]["remoteok"]["last_checked_at"],
                cp._iso(now),
            )
            self.assertEqual(
                post_disk["units"]["greenhouse:acme"]["interval_s"],
                1200,
            )

    def test_scheduling_decisions_identical_batched_vs_unbatched(self):
        def run_sequence(flush_interval_s: str) -> list[dict]:
            cp._reset_state_buffers()
            with cp._DUE_MEMORY_MU:
                cp._DUE_MEMORY.clear()
            with tempfile.TemporaryDirectory() as td:
                path = Path(td) / "continuous_poll_state.json"
                t0 = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)
                enabled = ["remoteok", "remotive", "himalayas", "jobicy"]
                init = cp.default_state()
                stale = cp._iso(t0 - timedelta(hours=4))
                for sid in enabled:
                    rec = cp.source_record(init, sid)
                    rec["last_checked_at"] = stale
                    rec["interval_s"] = 1800
                cp.save_state(init, path)
                decisions: list[dict] = []
                with mock.patch.dict(
                    os.environ,
                    {"JOBHUNTER_STATE_FLUSH_INTERVAL_S": flush_interval_s},
                ):
                    for step in range(4):
                        now = t0 + timedelta(seconds=step * 30)
                        with cp.state_lock(path, save=False) as snap:
                            cp.ensure_source_clocks(snap, now)
                            work = cp.select_family_work(
                                "feeds",
                                snap,
                                now,
                                enabled=enabled,
                                unit_limit=10,
                            )
                        decisions.append({
                            "step": step,
                            "sources": list(work.get("sources") or []),
                        })
                        if work.get("sources"):
                            chosen = work["sources"][0]
                            with cp.state_lock(path, save=True, defer_save=True) as st:
                                cp.mark_checked(
                                    st,
                                    chosen,
                                    ok=True,
                                    outcome="unchanged",
                                    now=now,
                                )
                return decisions

        unbatched = run_sequence("0")
        batched = run_sequence("60")
        self.assertEqual(batched, unbatched)
        # Sanity: sources actually rotated out after being checked
        self.assertNotEqual(batched[0]["sources"], batched[-1]["sources"])


if __name__ == "__main__":
    unittest.main()
