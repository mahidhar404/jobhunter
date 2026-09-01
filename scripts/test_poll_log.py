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
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "m.jsonl"
            pl.MAX_BYTES = 200
            for i in range(20):
                pl.emit_metrics({"type": "tick", "i": i, "pad": "x" * 50}, path=path)
            rotated = path.with_suffix(path.suffix + ".1")
            self.assertTrue(path.is_file() or rotated.is_file())

    def test_classify_http_error(self):
        from urllib.error import HTTPError

        exc = HTTPError("u", 429, "rate", {}, None)
        self.assertEqual(pl.classify_http_error(exc), "http_429")


if __name__ == "__main__":
    unittest.main()
