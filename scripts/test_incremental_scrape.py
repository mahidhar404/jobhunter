#!/usr/bin/env python3
"""Unit tests for incremental_scrape helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from incremental_scrape import (  # noqa: E402
    listings_fingerprint,
    partition_fresh,
    should_early_stop_no_new,
    update_no_new_streak,
)
from known_job_urls import add_url_keys  # noqa: E402


class IncrementalHelpersTests(unittest.TestCase):
    def test_fingerprint_order_independent(self):
        a = listings_fingerprint(["2", "1", "3"])
        b = listings_fingerprint([3, 1, 2])
        self.assertEqual(a, b)
        self.assertEqual(len(a), 32)

    def test_partition_keeps_unknown(self):
        known: set[str] = set()
        add_url_keys(known, "https://example.com/old")
        rows = [
            {"job_url": "https://example.com/old", "title": "Old"},
            {"job_url": "https://example.com/new", "title": "New"},
        ]
        fresh, skipped = partition_fresh(rows, known)
        self.assertEqual(skipped, 1)
        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]["title"], "New")

    def test_early_stop_streak(self):
        streak = 0
        streak = update_no_new_streak(streak, page_had_fresh=False)
        self.assertFalse(should_early_stop_no_new(streak, threshold=2))
        streak = update_no_new_streak(streak, page_had_fresh=False)
        self.assertTrue(should_early_stop_no_new(streak, threshold=2))
        streak = update_no_new_streak(streak, page_had_fresh=True)
        self.assertEqual(streak, 0)


if __name__ == "__main__":
    unittest.main()
