#!/usr/bin/env python3
"""Minimal tests for poll_analyze schema validation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "poll_analyze"))

from poll_analyze import SCHEMA_VERSION, validate_record  # noqa: E402


class PollAnalyzeSchemaTests(unittest.TestCase):
    def test_valid_tick(self):
        row = {
            "schema_version": SCHEMA_VERSION,
            "ts": "2026-09-01T12:00:00+00:00",
            "type": "tick",
            "tick_ms": 1200,
            "units_planned": 10,
            "units_run": 8,
            "units_deferred_bucket": 2,
        }
        self.assertEqual(validate_record(row, 1), [])

    def test_missing_schema_version(self):
        row = {
            "ts": "2026-09-01T12:00:00+00:00",
            "type": "tick",
            "tick_ms": 100,
            "units_planned": 1,
            "units_run": 1,
            "units_deferred_bucket": 0,
        }
        errs = validate_record(row, 1)
        self.assertTrue(any("schema_version" in e for e in errs))

    def test_request_missing_was_304(self):
        row = {
            "schema_version": SCHEMA_VERSION,
            "ts": "2026-09-01T12:00:00+00:00",
            "type": "request",
            "url_redacted": "https://example.com/jobs",
            "host": "example.com",
            "status": 200,
            "bytes_wire": 100,
            "bytes_plain": 100,
            "validator_sent": False,
            "error_type": "none",
        }
        errs = validate_record(row, 1)
        self.assertTrue(any("was_304" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
