"""Excess poll_metrics rotated shards can be unlinked."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import poll_log  # noqa: E402


class PollMetricsPruneTests(unittest.TestCase):
    def test_prune_drops_shards_above_keep(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for i in (1, 7, 12, 13, 20):
                p = base / f"poll_metrics.jsonl.{i}"
                p.write_text("x" * 100)
            stats = poll_log.prune_excess_rotated_metrics(base, keep=4)
            self.assertEqual(stats["deleted"], 4)
            self.assertFalse((base / "poll_metrics.jsonl.7").exists())
            self.assertFalse((base / "poll_metrics.jsonl.12").exists())
            self.assertFalse((base / "poll_metrics.jsonl.13").exists())
            self.assertFalse((base / "poll_metrics.jsonl.20").exists())
            self.assertTrue((base / "poll_metrics.jsonl.1").exists())


if __name__ == "__main__":
    unittest.main()