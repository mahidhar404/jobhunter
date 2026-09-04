#!/usr/bin/env python3
"""Tests for poll_log JSONL helper."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import poll_log as pl  # noqa: E402


class PollLogTests(unittest.TestCase):
    def test_redact_app_key(self):
        url = "https://api.adzuna.com/v1/api/jobs/us/search/1?app_id=abc&app_key=secret123&what=ml"
        red = pl.redact_url(url)
        self.assertNotIn("secret123", red)
        self.assertIn("REDACTED", red)
        self.assertIn("what=ml", red)

    def test_emit_schema_version(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "metrics.jsonl"
            pl.emit_metrics({"type": "tick", "tick_ms": 100}, path=path)
            row = json.loads(path.read_text().strip())
            self.assertEqual(row["schema_version"], 1)
            self.assertEqual(row["type"], "tick")
            self.assertIn("ts", row)

    def test_quota_routing(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "quota.jsonl"
            pl.emit({"type": "quota", "calls_today": 5, "term": "ml"}, path=path)
            row = json.loads(path.read_text().strip())
            self.assertEqual(row["type"], "quota")
            self.assertEqual(row["term"], "ml")

    def test_rotate_on_size(self):
        prev = pl.MAX_BYTES
        try:
            with tempfile.TemporaryDirectory() as td:
                path = Path(td) / "m.jsonl"
                pl.MAX_BYTES = 200
                for i in range(20):
                    pl.emit_metrics({"type": "tick", "i": i, "pad": "x" * 50}, path=path)
                rotated = path.with_suffix(path.suffix + ".1")
                self.assertTrue(path.is_file() or rotated.is_file())
        finally:
            pl.MAX_BYTES = prev

    def test_classify_http_error(self):
        from urllib.error import HTTPError

        exc = HTTPError("u", 429, "rate", {}, None)
        self.assertEqual(pl.classify_http_error(exc), "http_429")


class ProbeAndDailyRollupTests(unittest.TestCase):
    def test_emit_probe_durable_fields(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "metrics.jsonl"
            row = pl.emit_probe(
                family="feeds",
                source_id="himalayas",
                outcome="hash_skip",
                relevant_new=0,
                latency_ms=120,
                was_304=False,
                interval_s=1400,
                mean_s=1200,
                t_max_s=7200,
                jitter_s=200,
                anchor=None,
                coverage_slot=False,
                watchdog=True,
                night_quiet=False,
                merge_queued=False,
                merge_ok=True,
                path=path,
            )
            written = json.loads(path.read_text(encoding="utf-8").strip())
            for key in (
                "ts", "family", "source_id", "outcome", "relevant_new",
                "latency_ms", "was_304", "interval_s", "mean_s", "t_max_s",
                "jitter_s", "coverage_slot", "watchdog", "night_quiet",
                "merge_queued", "merge_ok",
            ):
                self.assertIn(key, written, key)
            self.assertEqual(written["type"], "probe")
            self.assertEqual(written["outcome"], "hash_skip")
            self.assertTrue(written["watchdog"])
            self.assertNotIn("url", written)
            self.assertEqual(row["source_id"], "himalayas")

    def test_daily_rollup_per_source_counts(self):
        with tempfile.TemporaryDirectory() as td:
            logs = Path(td)
            metrics = logs / "poll_metrics.jsonl"
            pl.emit_probe(
                family="ats", source_id="greenhouse", unit_id="greenhouse:acme",
                outcome="changed", relevant_new=2, coverage_slot=True,
                path=metrics,
            )
            pl.emit_probe(
                family="feeds", source_id="himalayas", outcome="hash_skip",
                relevant_new=0, path=metrics,
            )
            rows = [json.loads(ln) for ln in metrics.read_text().splitlines() if ln.strip()]
            day = pl.et_calendar_day()
            summary = pl.build_daily_rollup(day, rows)
            self.assertEqual(summary["tz"], "America/New_York")
            self.assertEqual(summary["sources"]["greenhouse"]["changed"], 1)
            self.assertEqual(summary["sources"]["greenhouse"]["relevant_new"], 2)
            self.assertEqual(summary["sources"]["greenhouse"]["coverage_slot"], 1)
            self.assertEqual(summary["sources"]["himalayas"]["hash_skip"], 1)
            out = pl.write_daily_rollup(
                day, rows, logs_dir=logs, jsonl_path=logs / "poll_daily_summary.jsonl",
            )
            self.assertTrue(out.is_file())
            self.assertTrue((logs / "poll_daily_summary.jsonl").is_file())

    def test_maybe_rollup_writes_after_midnight(self):
        with tempfile.TemporaryDirectory() as td:
            logs = Path(td)
            metrics = logs / "m.jsonl"
            state = logs / "st.json"
            state.write_text('{"last_rolled_et_day": "2026-09-03"}\n', encoding="utf-8")
            pl.emit_probe(source_id="rss_feeds", outcome="unchanged", path=metrics)
            from datetime import datetime, timezone
            now = datetime(2026, 9, 4, 8, 0, tzinfo=timezone.utc)  # 04:00 ET Sep 4
            written = pl.maybe_write_daily_rollup(
                now,
                metrics_path=metrics,
                state_path=state,
                logs_dir=logs,
                jsonl_path=logs / "sum.jsonl",
            )
            self.assertIsNotNone(written)


if __name__ == "__main__":
    unittest.main()
