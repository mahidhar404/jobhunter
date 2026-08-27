#!/usr/bin/env python3
"""Tests for append-only HOT allowlist promotion."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_hot_allowlist_promote as promote  # noqa: E402


class HotAllowlistPromoteTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._allowlist = self._td / "ats_hot_allowlist.json"
        self._lock = self._allowlist.with_suffix(".json.lock")
        self._logs = self._td
        self._patch_allowlist = mock.patch.object(
            promote, "ALLOWLIST_FILE", self._allowlist
        )
        self._patch_lock = mock.patch.object(promote, "LOCK_FILE", self._lock)
        self._patch_logs = mock.patch.object(promote, "LOGS", self._logs)
        self._patch_env = mock.patch.dict(
            os.environ, {"JOBHUNTER_ATS_PROMOTE_ON_HIT": "1"}
        )
        for p in (
            self._patch_allowlist,
            self._patch_lock,
            self._patch_logs,
            self._patch_env,
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def test_promote_slug_appends_to_missing_file(self):
        self.assertTrue(promote.promote_slug("greenhouse", "Acme"))
        data = json.loads(self._allowlist.read_text())
        self.assertIn("created_at", data)
        self.assertIn("note", data)
        self.assertIn("updated_at", data)
        self.assertEqual(data["slugs"]["greenhouse"], ["acme"])

    def test_promote_slug_idempotent(self):
        self.assertTrue(promote.promote_slug("lever", "foo"))
        self.assertFalse(promote.promote_slug("lever", "FOO"))
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(data["slugs"]["lever"], ["foo"])

    def test_preserves_existing_metadata_on_append(self):
        baseline = {
            "created_at": "2026-01-01T00:00:00+00:00",
            "note": "baseline snapshot",
            "slugs": {"greenhouse": ["existing"]},
        }
        self._allowlist.write_text(json.dumps(baseline))
        self.assertTrue(promote.promote_slug("greenhouse", "newco"))
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(data["created_at"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(data["note"], "baseline snapshot")
        self.assertIn("updated_at", data)
        self.assertEqual(sorted(data["slugs"]["greenhouse"]), ["existing", "newco"])

    def test_promote_from_listing_extracts_apply_url(self):
        item = {
            "apply_url": "https://boards.greenhouse.io/newco/jobs/123",
            "job_url": "https://example.com/redirect",
        }
        added = promote.promote_from_listing(item)
        self.assertEqual(added, [("greenhouse", "newco")])
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(data["slugs"]["greenhouse"], ["newco"])

    def test_promote_on_hit_disabled_by_env(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_PROMOTE_ON_HIT": "0"}):
            self.assertFalse(promote.promote_on_hit_enabled())
            item = {"apply_url": "https://jobs.lever.co/offco/role"}
            self.assertEqual(promote.promote_listing_on_hit(item), [])
        self.assertFalse(self._allowlist.exists())

    def test_promote_on_hit_default_on_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("JOBHUNTER_ATS_PROMOTE_ON_HIT", None)
            self.assertTrue(promote.promote_on_hit_enabled())

    def test_promote_slugs_batch_single_lock(self):
        pairs = [
            ("greenhouse", "batch-a"),
            ("lever", "batch-b"),
            ("greenhouse", "batch-a"),
            ("greenhouse", "batch-c"),
        ]
        added = promote.promote_slugs(pairs)
        self.assertEqual(
            sorted(added),
            [("greenhouse", "batch-a"), ("greenhouse", "batch-c"), ("lever", "batch-b")],
        )
        data = json.loads(self._allowlist.read_text())
        self.assertEqual(sorted(data["slugs"]["greenhouse"]), ["batch-a", "batch-c"])
        self.assertEqual(data["slugs"]["lever"], ["batch-b"])
        self.assertEqual(promote.promote_slugs(pairs), [])


if __name__ == "__main__":
    unittest.main()
