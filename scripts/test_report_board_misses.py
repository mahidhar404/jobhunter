#!/usr/bin/env python3
"""Tests for report_board_misses with synthetic data."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_board_activity as aba  # noqa: E402
import report_board_misses as rbm  # noqa: E402


class ReportBoardMissesTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._tier1 = self._td / "tier1.json"
        self._activity = self._td / "activity.json"
        self._registry = {
            "greenhouse": ["hitco", "missco"],
            "lever": ["staleco"],
        }

        now = datetime.now(timezone.utc)
        recent = (now - timedelta(days=2)).isoformat()
        old = (now - timedelta(days=40)).isoformat()

        activity_data = {
            "greenhouse": {
                "hitco": {
                    "last_fetch_at": recent,
                    "last_relevant_count": 2,
                    "last_ghost_at": None,
                    "consecutive_zero_hits": 0,
                },
                "missco": {
                    "last_fetch_at": recent,
                    "last_relevant_count": 0,
                    "last_ghost_at": recent,
                    "consecutive_zero_hits": 1,
                },
            },
            "lever": {
                "staleco": {
                    "last_fetch_at": old,
                    "last_relevant_count": 0,
                    "last_ghost_at": old,
                    "consecutive_zero_hits": 5,
                },
            },
        }
        self._activity.write_text(json.dumps(activity_data))

        tier1_data = {
            "slugs": {
                "greenhouse": ["hitco", "missco", "never"],
                "lever": ["staleco"],
            }
        }
        self._tier1.write_text(json.dumps(tier1_data))

        self._patch_tier1 = mock.patch.object(rbm.tier1_mod, "COLD_TIER1_FILE", self._tier1)
        self._patch_activity_file = mock.patch.object(aba, "ACTIVITY_FILE", self._activity)
        self._patch_registry = mock.patch.object(rbm.sa, "load_registry", return_value=self._registry)
        for p in (self._patch_tier1, self._patch_activity_file, self._patch_registry):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def test_build_miss_report_classifies_reasons(self):
        report = rbm.build_miss_report(lookback_days=30)
        by_slug = {(m["platform"], m["slug"]): m["reason"] for m in report["misses"]}
        self.assertNotIn(("greenhouse", "hitco"), by_slug)
        self.assertEqual(by_slug[("greenhouse", "missco")], "zero_relevant")
        self.assertEqual(by_slug[("lever", "staleco")], "stale_fetch")
        self.assertEqual(by_slug[("greenhouse", "never")], "never_fetched")
        self.assertEqual(report["miss_count"], 3)


if __name__ == "__main__":
    unittest.main()
