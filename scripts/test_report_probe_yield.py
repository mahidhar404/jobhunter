#!/usr/bin/env python3
"""Tests for report_probe_yield aggregation."""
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
import report_probe_yield as rpy  # noqa: E402


class ReportProbeYieldTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._import_log = self._td / "import.json"
        self._activity = self._td / "activity.json"

        self._import_log.write_text(
            json.dumps(
                {
                    "finished_at": "2026-08-26T00:00:00+00:00",
                    "probed": True,
                    "candidates": 100,
                    "committed": 12,
                    "ghosts": 5,
                    "transient": 2,
                }
            )
        )
        self._activity.write_text(
            json.dumps(
                {
                    "greenhouse": {
                        "a": {"last_relevant_count": 3, "consecutive_zero_hits": 0},
                        "b": {"last_relevant_count": 0, "consecutive_zero_hits": 3},
                    },
                    "lever": {
                        "c": {"last_relevant_count": 1, "consecutive_zero_hits": 0},
                    },
                }
            )
        )

        self._patch_import = mock.patch.object(rpy, "IMPORT_LOG", self._import_log)
        self._patch_activity = mock.patch.object(aba, "ACTIVITY_FILE", self._activity)
        for p in (self._patch_import, self._patch_activity):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def test_build_probe_yield_report(self):
        report = rpy.build_probe_yield_report()
        self.assertEqual(report["import_log"]["ghosts"], 5)
        self.assertEqual(report["import_log"]["transient"], 2)
        self.assertEqual(report["activity_boards"], 3)
        gh = report["per_platform"]["greenhouse"]
        self.assertEqual(gh["boards_tracked"], 2)
        self.assertEqual(gh["boards_with_relevant_hits"], 1)
        self.assertEqual(gh["yield_pct"], 50.0)
        self.assertEqual(gh["cold_skip_candidates"], 1)


if __name__ == "__main__":
    unittest.main()
