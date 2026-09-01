#!/usr/bin/env python3
"""Tests for http_client helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import http_client as hc  # noqa: E402
import http_decode as hd  # noqa: E402


class HttpDecodeTests(unittest.TestCase):
    def test_gzip_roundtrip(self):
        import gzip

        plain = b'{"jobs":[1,2,3]}'
        raw = gzip.compress(plain)
        self.assertEqual(hd.decode_http_body(raw, "gzip"), plain)
        self.assertEqual(hd.decode_http_body(plain, None), plain)
        self.assertEqual(hd.decode_http_body(raw, "gzip, deflate"), plain)

    def test_deflate_roundtrip(self):
        import zlib

        plain = b"<rss></rss>"
        raw = zlib.compress(plain)
        self.assertEqual(hd.decode_http_body(raw, "deflate"), plain)

    def test_accept_encoding_constant(self):
        self.assertEqual(hd.ACCEPT_ENCODING, "gzip, deflate")


class HttpClientTests(unittest.TestCase):
    def test_etld1_personio_tenant(self):
        a = hc.etld1("acme.jobs.personio.de")
        b = hc.etld1("other.jobs.personio.de")
        self.assertEqual(a, b)
        self.assertEqual(a, "personio.de")

    def test_bucket_shared_across_tenants(self):
        bucket = hc.get_bucket()
        key = hc.etld1("foo.jobs.personio.de")
        self.assertTrue(bucket.try_acquire(key))


if __name__ == "__main__":
    unittest.main()
