#!/usr/bin/env python3
"""Tests for scout yield sidecar + metrics emission."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scout_yield as sy  # noqa: E402


class ScoutYieldTests(unittest.TestCase):
    def test_sidecar_roundtrip_and_emit(self):
        with tempfile.TemporaryDirectory() as td:
            listing = Path(td) / "2026-11-24-indeed.json"
            listing.write_text("[]", encoding="utf-8")
            sy.write_scout_yield_summary(
                listing,
                {
                    "terms_run": ["ai engineer", "data scientist"],
                    "term_stats": {
                        "ai engineer": {
                            "listing_new": 3,
                            "skipped_known": 10,
                            "jobspy_rows": 40,
                        },
                        "data scientist": {
                            "listing_new": 0,
                            "skipped_known": 5,
                            "jobspy_rows": 38,
                        },
                    },
                    "total_listing_rows": 3,
                    "skipped_known_total": 15,
                    "hours_old": 24,
                },
            )
            self.assertTrue(sy.scout_yield_path(listing).is_file())

            metrics = Path(td) / "metrics.jsonl"
            sy.emit_scout_yield_metrics(
                source_id="indeed",
                listing=listing,
                scout_terms=["ai engineer", "data scientist"],
                merge_relevant_new=2,
                outcome="changed",
                latency_ms=1200,
                metrics_path=metrics,
            )
            lines = [json.loads(ln) for ln in metrics.read_text().strip().splitlines()]
            self.assertEqual(len(lines), 3)
            term_rows = [r for r in lines if r.get("yield_kind") == "scout_term"]
            self.assertEqual(len(term_rows), 2)
            self.assertEqual(term_rows[0]["listing_new"], 3)
            self.assertEqual(term_rows[0]["relevant_new"], 0)
            run_row = next(r for r in lines if r.get("yield_kind") == "scout_run")
            self.assertEqual(run_row["relevant_new"], 2)
            self.assertEqual(run_row["listing_rows"], 3)


if __name__ == "__main__":
    unittest.main()