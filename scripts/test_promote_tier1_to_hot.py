#!/usr/bin/env python3
"""Tests for promote_tier1_to_hot.py (tempfile mocks, no network)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_hot_allowlist_promote as promote  # noqa: E402
import promote_tier1_to_hot as pth  # noqa: E402


class PromoteTier1ToHotTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._tier1 = self._td / "ats_cold_tier1.json"
        self._allowlist = self._td / "ats_hot_allowlist.json"
        self._lock = self._allowlist.with_suffix(".json.lock")

        self._patch_tier1 = mock.patch.object(pth, "TIER1_FILE", self._tier1)
        self._patch_hot = mock.patch.object(pth, "HOT_ALLOWLIST", self._allowlist)
        self._patch_allowlist = mock.patch.object(
            promote, "ALLOWLIST_FILE", self._allowlist
        )
        self._patch_lock = mock.patch.object(promote, "LOCK_FILE", self._lock)
        self._patch_logs = mock.patch.object(promote, "LOGS", self._td)
        for p in (
            self._patch_tier1,
            self._patch_hot,
            self._patch_allowlist,
            self._patch_lock,
            self._patch_logs,
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def _write_tier1(self, slugs: dict[str, list[str]]) -> None:
        self._tier1.write_text(
            json.dumps({"created_at": "test", "note": "test", "slugs": slugs})
        )

    def _write_hot(self, slugs: dict[str, list[str]]) -> None:
        self._allowlist.write_text(
            json.dumps({"created_at": "test", "note": "test", "slugs": slugs})
        )

    def test_find_missing_respects_platform_order(self):
        self._write_tier1(
            {
                "greenhouse": ["alpha", "beta"],
                "lever": ["gamma"],
                "ashby": ["delta"],
            }
        )
        self._write_hot({"greenhouse": ["alpha"]})
        tier1 = pth._load_slug_sets(self._tier1)
        hot = pth._load_slug_sets(self._allowlist)
        missing = pth.find_missing_pairs(
            tier1, hot, ["greenhouse", "lever", "ashby"]
        )
        self.assertEqual(
            missing,
            [("greenhouse", "beta"), ("lever", "gamma"), ("ashby", "delta")],
        )

    def test_dry_run_does_not_write_allowlist(self):
        self._write_tier1({"greenhouse": ["newco"]})
        with mock.patch.object(sys, "argv", ["promote_tier1_to_hot.py", "--dry-run"]):
            rc = pth.main()
        self.assertEqual(rc, 0)
        self.assertFalse(self._allowlist.exists())

    def test_promotes_missing_slugs(self):
        self._write_tier1({"greenhouse": ["newco"], "lever": ["other"]})
        self._write_hot({"greenhouse": ["existing"]})
        with mock.patch.object(
            sys,
            "argv",
            ["promote_tier1_to_hot.py", "--max-slugs", "10"],
        ):
            rc = pth.main()
        self.assertEqual(rc, 0)
        data = json.loads(self._allowlist.read_text())
        self.assertIn("newco", data["slugs"]["greenhouse"])
        self.assertIn("other", data["slugs"]["lever"])

    def test_max_slugs_limits_batch(self):
        slugs = {f"co{i}" for i in range(20)}
        self._write_tier1({"greenhouse": sorted(slugs)})
        with mock.patch.object(
            sys,
            "argv",
            ["promote_tier1_to_hot.py", "--max-slugs", "5"],
        ):
            pth.main()
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(len(data["slugs"]["greenhouse"]), 5)

    def test_platform_filter_excludes_unlisted(self):
        self._write_tier1({"greenhouse": ["gh"], "jazzhr": ["jz"]})
        with mock.patch.object(
            sys,
            "argv",
            ["promote_tier1_to_hot.py", "--platforms", "greenhouse"],
        ):
            pth.main()
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(data["slugs"]["greenhouse"], ["gh"])
        self.assertEqual(data["slugs"].get("jazzhr") or [], [])


if __name__ == "__main__":
    unittest.main()
