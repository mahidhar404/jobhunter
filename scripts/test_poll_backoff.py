#!/usr/bin/env python3
"""Tests for poll_backoff exponential scheduling + HTTP retry helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import poll_backoff as pb  # noqa: E402
import poll_units as pu  # noqa: E402


class ExponentialIntervalTests(unittest.TestCase):
    def test_doubles_until_cap(self):
        self.assertEqual(pb.exponential_interval_s(3600, 0, max_s=86400), 3600)
        self.assertEqual(pb.exponential_interval_s(3600, 1, max_s=86400), 7200)
        self.assertEqual(pb.exponential_interval_s(3600, 2, max_s=86400), 14400)
        self.assertEqual(pb.exponential_interval_s(3600, 3, max_s=86400), 28800)

    def test_respects_floor_and_ceiling(self):
        self.assertEqual(
            pb.exponential_interval_s(3600, 10, max_s=24 * 3600, floor_s=3600),
            24 * 3600,
        )
        self.assertEqual(
            pb.exponential_interval_s(100, 0, max_s=1000, floor_s=500),
            500,
        )

    def test_jitter_bounded(self):
        j = pb.jitter_seconds(3600, seed="ashby:slug")
        self.assertGreaterEqual(j, 0.0)
        self.assertLessEqual(j, 3600 * pb.JITTER_FRACTION + 0.01)

    def test_vip_ashby_zero_yield_sequence(self):
        base = pu.unit_backoff_base_s("WARM", "ashby")
        self.assertEqual(base, 20 * 60)
        i1 = pu.next_interval(base, "unchanged", "WARM", streak=1, platform="ashby")
        i2 = pu.next_interval(base, "unchanged", "WARM", streak=2, platform="ashby")
        self.assertEqual(i1, 2400)
        self.assertEqual(i2, 4800)
        high = pu.next_interval(base, "unchanged", "WARM", streak=20, platform="ashby")
        self.assertEqual(high, pu.VIP_BACKOFF_MAX_S)

    def test_hot_source_floor(self):
        self.assertEqual(pu.source_floor_interval_s("linkedin"), pu.FLOOR_TIER0_S)
        self.assertEqual(pu.source_floor_interval_s("builtin"), pu.FLOOR_TIER0_S)
        self.assertEqual(pu.source_floor_interval_s("rss_feeds"), pu.FLOOR_TIER0_S)
        self.assertEqual(pu.source_backoff_max_s("himalayas", pu.FLOOR_TIER0_S), pu.DRIP_CEILING_S)
        self.assertEqual(pu.source_backoff_max_s("rss_feeds", 25 * 60), pu.DRIP_CEILING_S)
        self.assertEqual(pu.source_backoff_max_s("jobicy", 3600), pu.SHALLOW_FEED_CEILING_S)
        self.assertLess(pu.source_backoff_max_s("jobicy", 3600), pu.source_tmax_s("jobicy"))
        self.assertLess(pu.source_backoff_max_s("rss_feeds", 25 * 60), 24 * 3600)

    def test_permanent_http_not_retried(self):
        self.assertFalse(pb.http_should_retry(404, 0))
        self.assertFalse(pb.http_should_retry(410, 0))
        self.assertTrue(pb.http_should_retry(429, 0))
        self.assertTrue(pb.http_should_retry(503, 0))

    def test_zero_yield_skip_uses_backoff_not_delete(self):
        """Zero-yield skip is deferral via should_skip_cold — never drops the source."""
        self.assertEqual(pu.ZERO_YIELD_SKIP_COLD, 5)
        self.assertEqual(pu.ZERO_YIELD_SKIP_WARM, 10)
        self.assertEqual(pu.zero_yield_skip_threshold("ACTIVE"), 0)
        self.assertEqual(pu.zero_yield_skip_threshold("WARM"), 10)
        self.assertEqual(pu.zero_yield_skip_threshold("COLD"), 5)

    def test_retry_after_numeric(self):
        class H:
            def get(self, key):
                return "30" if key == "Retry-After" else None

        wait = pb.parse_retry_after(H(), 0)
        self.assertGreaterEqual(wait, 30.0)


if __name__ == "__main__":
    unittest.main()
