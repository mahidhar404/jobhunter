#!/usr/bin/env python3
"""Unit tests for discovery_normalize + poll_discovery_pause extractions."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import discovery_normalize as dn  # noqa: E402
import poll_discovery_pause as pdp  # noqa: E402


class DiscoveryNormalizeTests(unittest.TestCase):
    def test_normalize_source_days_range(self):
        for n in range(1, 11):
            self.assertEqual(dn.normalize_source_days(n), n)
        with self.assertRaises(ValueError):
            dn.normalize_source_days(0)
        with self.assertRaises(ValueError):
            dn.normalize_source_days(11)

    def test_normalize_default_days_auto(self):
        self.assertIsNone(dn.normalize_default_days(None))
        self.assertIsNone(dn.normalize_default_days("auto"))
        self.assertEqual(dn.normalize_default_days(4), 4)

    def test_clamp_and_load_legacy_builtin(self):
        self.assertEqual(dn.clamp_source_days(30), 10)
        self.assertEqual(dn.clamp_source_days("x", default=7), 7)
        self.assertEqual(dn.clamp_builtin_days(30), 30)
        self.assertEqual(dn.clamp_builtin_days(45), 30)
        raw = {"builtin_days_since_updated": 30}
        out = dn.load_source_days_from_raw(raw)
        self.assertEqual(out["builtin"], 30)

    def test_coerce_bool_and_ats_mode(self):
        self.assertTrue(dn.coerce_bool("yes", False))
        self.assertFalse(dn.coerce_bool(None, False))
        self.assertEqual(dn.normalize_ats_fetch_mode("cold"), "full")
        self.assertEqual(dn.normalize_ats_fetch_mode("delta"), "hot")


class PollDiscoveryPauseTests(unittest.TestCase):
    def test_write_read_clear(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "pause.json"
            stamped = {"n": 0}

            def now_iso():
                stamped["n"] += 1
                return f"t{stamped['n']}"

            written = pdp.write_pause_file(
                path, active=True, restore=True, now_iso=now_iso
            )
            self.assertTrue(written["active"])
            self.assertTrue(written["restore"])
            self.assertEqual(written["paused_at"], "t1")
            loaded = pdp.read_pause_file(path)
            self.assertEqual(loaded["active"], True)
            self.assertEqual(loaded["restore"], True)
            cleared = pdp.write_pause_file(
                path, active=False, restore=False, now_iso=now_iso
            )
            self.assertFalse(cleared["active"])
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
