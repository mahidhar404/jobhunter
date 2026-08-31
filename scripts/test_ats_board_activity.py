#!/usr/bin/env python3
"""Tests for ats_board_activity persistence."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_board_activity as aba  # noqa: E402


class BoardActivityTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._activity = self._td / "ats_board_activity.json"
        self._lock = self._activity.with_suffix(".json.lock")
        self._patch_activity = mock.patch.object(aba, "ACTIVITY_FILE", self._activity)
        self._patch_lock = mock.patch.object(aba, "LOCK_FILE", self._lock)
        self._patch_logs = mock.patch.object(aba, "LOGS", self._td)
        for p in (self._patch_activity, self._patch_lock, self._patch_logs):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def test_record_fetch_zero_increments_streak(self):
        rec = aba.record_fetch("Greenhouse", "Acme", 0)
        self.assertEqual(rec["last_relevant_count"], 0)
        self.assertEqual(rec["consecutive_zero_hits"], 1)
        self.assertIsNotNone(rec["last_ghost_at"])

        rec2 = aba.record_fetch("greenhouse", "acme", 0)
        self.assertEqual(rec2["consecutive_zero_hits"], 2)

    def test_record_fetch_hit_resets_streak(self):
        aba.record_fetch("lever", "foo", 0)
        aba.record_fetch("lever", "foo", 0)
        rec = aba.record_fetch("lever", "foo", 3)
        self.assertEqual(rec["consecutive_zero_hits"], 0)
        self.assertEqual(rec["last_relevant_count"], 3)

    def test_get_activity_defaults(self):
        rec = aba.get_activity("ashby", "missing")
        self.assertEqual(rec["consecutive_zero_hits"], 0)
        self.assertIsNone(rec["last_fetch_at"])

    def test_should_skip_cold_after_three_zeros(self):
        for _ in range(3):
            aba.record_fetch("workable", "bar", 0)
        self.assertTrue(aba.should_skip_cold("workable", "bar", max_zero_hits=3))
        self.assertFalse(aba.should_skip_cold("workable", "bar", max_zero_hits=4))

    def test_persists_to_json(self):
        aba.record_fetch("personio", "co", 1)
        data = json.loads(self._activity.read_text())
        self.assertIn("personio", data)
        self.assertEqual(data["personio"]["co"]["last_relevant_count"], 1)

    def test_listings_fingerprint_roundtrip(self):
        aba.record_listings_fingerprint("greenhouse", "Acme", "abc123")
        self.assertTrue(aba.board_listings_unchanged("greenhouse", "acme", "ABC123"))
        self.assertFalse(aba.board_listings_unchanged("greenhouse", "acme", "other"))
        rec = aba.get_activity("greenhouse", "acme")
        self.assertEqual(rec["listings_fingerprint"], "abc123")
        self.assertIsNotNone(rec["listings_fingerprint_at"])


if __name__ == "__main__":
    unittest.main()
