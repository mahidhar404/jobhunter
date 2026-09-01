#!/usr/bin/env python3
"""Tests for http_cache SQLite store."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import http_cache as hc  # noqa: E402


class HttpCacheTests(unittest.TestCase):
    def test_pending_promote(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            hc.set_pending_fingerprint("https://example.com/jobs", "abc123", path=db)
            hc.promote_fingerprint("https://example.com/jobs", path=db)
            row = hc.get_entry("https://example.com/jobs", path=db)
            self.assertEqual(row["fingerprint"], "abc123")
            self.assertIsNone(row["pending_fingerprint"])


if __name__ == "__main__":
    unittest.main()
