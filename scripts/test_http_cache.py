#!/usr/bin/env python3
"""Tests for http_cache SQLite store (validators + detail-404 circuit)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import http_cache as hc  # noqa: E402


class HttpCacheFingerprintTests(unittest.TestCase):
    def test_pending_promote(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            hc.set_pending_fingerprint("https://example.com/jobs", "abc123", path=db)
            hc.promote_fingerprint("https://example.com/jobs", path=db)
            row = hc.get_entry("https://example.com/jobs", path=db)
            self.assertEqual(row["fingerprint"], "abc123")
            self.assertIsNone(row["pending_fingerprint"])

    def test_update_validators_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            hc.update_validators(
                "https://boards.greenhouse.io/acme/jobs",
                etag='"v1"',
                last_modified="Wed, 01 Jan 2026 00:00:00 GMT",
                body_hash_val="deadbeef",
                path=db,
            )
            row = hc.get_entry("https://boards.greenhouse.io/acme/jobs", path=db)
            self.assertEqual(row["etag"], '"v1"')
            self.assertEqual(row["last_modified"], "Wed, 01 Jan 2026 00:00:00 GMT")
            self.assertEqual(row["body_hash"], "deadbeef")

    def test_normalize_strips_fragment(self):
        self.assertEqual(
            hc.normalize_url("https://example.com/x#frag"),
            "https://example.com/x",
        )


class Detail404CircuitTests(unittest.TestCase):
    def test_record_opens_cooldown_at_threshold(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            url = "https://api.lever.co/v0/postings/acme/dead-id"
            t0 = 1_700_000_000.0
            r1 = hc.record_detail_404(url, path=db, now=t0, threshold=2, cooldown_s=100)
            self.assertEqual(r1["hits"], 1)
            self.assertFalse(r1["skipped"])
            self.assertFalse(hc.should_skip_detail_404(url, path=db, now=t0 + 1))

            r2 = hc.record_detail_404(url, path=db, now=t0 + 5, threshold=2, cooldown_s=100)
            self.assertEqual(r2["hits"], 2)
            self.assertTrue(r2["skipped"])
            self.assertTrue(hc.should_skip_detail_404(url, path=db, now=t0 + 10))
            # After cooldown expires, skip clears.
            self.assertFalse(hc.should_skip_detail_404(url, path=db, now=t0 + 200))

    def test_clear_detail_404(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            url = "https://example.com/job/1"
            hc.record_detail_404(url, path=db, now=10.0, threshold=1, cooldown_s=50)
            self.assertTrue(hc.should_skip_detail_404(url, path=db, now=11.0))
            hc.clear_detail_404(url, path=db)
            self.assertFalse(hc.should_skip_detail_404(url, path=db, now=11.0))

    def test_detail_400_opens_circuit_on_first_hit(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            url = "https://api.smartrecruiters.com/v1/companies/Acme/postings/REF123"
            t0 = 1_700_000_100.0
            r1 = hc.record_detail_404(url, path=db, now=t0, status=400, cooldown_s=100)
            self.assertEqual(r1["hits"], 1)
            self.assertTrue(r1["skipped"])
            self.assertTrue(hc.should_skip_detail_404(url, path=db, now=t0 + 1))


class SmartRecruitersApiIdTests(unittest.TestCase):
    def test_strips_seo_slug_and_rejects_ref(self):
        import scrape_ats as sa

        self.assertEqual(
            sa.smartrecruiters_api_posting_id(
                "744000146623344-data-analyst-fraud-risk-platform"
            ),
            "744000146623344",
        )
        self.assertEqual(sa.smartrecruiters_api_posting_id("744000146623344"), "744000146623344")
        self.assertIsNone(sa.smartrecruiters_api_posting_id("REF87520Q"))
        self.assertIsNone(sa.smartrecruiters_api_posting_id(""))


class FetchJson400CircuitTests(unittest.TestCase):
    def test_fetch_json_400_circuits_and_skips(self):
        import scrape_ats as sa
        import time
        from unittest import mock
        from urllib.error import HTTPError

        url = "https://api.smartrecruiters.com/v1/companies/Acme/postings/REF1"
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "cache.db"
            err = HTTPError(url, 400, "Bad Request", hdrs={}, fp=None)
            t0 = time.time()
            with mock.patch.object(hc, "DEFAULT_DB_PATH", db), \
                 mock.patch.object(sa, "urlopen", side_effect=err), \
                 mock.patch("poll_log.log_fetch_error"):
                first = sa.fetch_json(url, enable_404_circuit=True)
                second = sa.fetch_json(url, enable_404_circuit=True)
            self.assertIsNone(first)
            self.assertIsNone(second)
            self.assertTrue(hc.should_skip_detail_404(url, path=db, now=t0 + 1))


if __name__ == "__main__":
    unittest.main()
