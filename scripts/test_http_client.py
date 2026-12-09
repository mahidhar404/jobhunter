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

    def test_listing_conditional_env(self):
        import os

        prev = os.environ.get("JOBHUNTER_LISTING_CONDITIONAL")
        try:
            os.environ["JOBHUNTER_LISTING_CONDITIONAL"] = "1"
            self.assertTrue(hc.listing_conditional_enabled())
            os.environ["JOBHUNTER_LISTING_CONDITIONAL"] = "0"
            self.assertFalse(hc.listing_conditional_enabled())
        finally:
            if prev is None:
                os.environ.pop("JOBHUNTER_LISTING_CONDITIONAL", None)
            else:
                os.environ["JOBHUNTER_LISTING_CONDITIONAL"] = prev


class Conditional304Tests(unittest.TestCase):
    def test_fetch_conditional_returns_was_304_with_etag(self):
        from unittest import mock
        from urllib.error import HTTPError

        url = "https://boards.greenhouse.io/acme/jobs"
        err = HTTPError(url, 304, "Not Modified", hdrs={}, fp=None)
        with mock.patch.object(hc, "get_entry", return_value={"etag": '"abc"'}), \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "urlopen", side_effect=err):
            result = hc.fetch_conditional(url, platform="greenhouse")
        self.assertTrue(result.was_304)
        self.assertEqual(result.status, 304)
        self.assertIsNone(result.body)
        self.assertTrue(result.validator_sent)
        self.assertEqual(result.validator_type, "etag")

    def test_fetch_listing_json_not_modified_marker(self):
        from unittest import mock

        url = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        fake = hc.FetchResult(
            status=304, body=None, was_304=True,
            validator_sent=True, validator_type="etag",
        )
        with mock.patch.dict("os.environ", {"JOBHUNTER_LISTING_CONDITIONAL": "1"}), \
             mock.patch.object(hc, "fetch_conditional", return_value=fake):
            data = hc.fetch_listing_json(url, platform="greenhouse", unit_id="acme")
        self.assertEqual(data, {"__not_modified__": True})

    def test_fetch_conditional_sends_if_none_match_header(self):
        from unittest import mock
        from urllib.error import HTTPError

        url = "https://api.lever.co/v0/postings/acme?mode=json"
        captured = {}

        def fake_urlopen(req, timeout=25):
            captured["headers"] = dict(req.headers)
            raise HTTPError(url, 304, "Not Modified", hdrs={}, fp=None)

        with mock.patch.object(hc, "get_entry", return_value={"etag": 'W/"xyz"'}), \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "update_validators"), \
             mock.patch.object(hc, "urlopen", side_effect=fake_urlopen):
            result = hc.fetch_conditional(url, platform="lever")
        self.assertTrue(result.was_304)
        # urllib Request lower-cases header names
        headers = {k.lower(): v for k, v in captured["headers"].items()}
        self.assertEqual(headers.get("if-none-match"), 'W/"xyz"')



class GreenhouseForceBodyTests(unittest.TestCase):
    def test_greenhouse_304_bumps_streak(self):
        from unittest import mock
        from urllib.error import HTTPError

        url = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        err = HTTPError(url, 304, "Not Modified", hdrs={}, fp=None)
        with mock.patch.object(hc, "get_entry", return_value={"etag": '"abc"', "etag_useless_streak": 2}), \
             mock.patch.object(hc, "update_validators") as upd, \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "urlopen", side_effect=err):
            result = hc.fetch_conditional(url, platform="greenhouse")
        self.assertTrue(result.was_304)
        upd.assert_called()
        self.assertEqual(upd.call_args.kwargs.get("etag_useless_streak"), 3)

    def test_greenhouse_force_skips_if_none_match(self):
        from unittest import mock

        url = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        captured = {}

        class FakeResp:
            status = 200
            headers = {"ETag": 'W/"new"', "Content-Encoding": None}

            def read(self):
                return b'{"jobs":[]}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=25):
            captured["headers"] = dict(req.headers)
            return FakeResp()

        entry = {
            "etag": 'W/"old"',
            "etag_useless_streak": 6,
            "fingerprint": "fp1",
            "pending_fingerprint": "fp1",
        }
        with mock.patch.object(hc, "get_entry", return_value=entry), \
             mock.patch.object(hc, "update_validators"), \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "urlopen", side_effect=fake_urlopen):
            result = hc.fetch_conditional(url, platform="greenhouse")
        self.assertFalse(result.was_304)
        headers = {k.lower(): v for k, v in captured["headers"].items()}
        self.assertNotIn("if-none-match", headers)

    def test_any_platform_304_streak_forces_body(self):
        from unittest import mock

        url = "https://cfc.pinpointhq.com/postings.json"
        captured = {}

        class FakeResp:
            status = 200
            headers = {"ETag": 'W/"new"', "Content-Type": "application/json"}

            def read(self):
                return b'{"data":[]}'

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=25):
            captured["headers"] = dict(req.headers)
            return FakeResp()

        entry = {
            "etag": 'W/"old"',
            "etag_useless_streak": 6,
            "fingerprint": "fp1",
            "pending_fingerprint": "fp1",
        }
        with mock.patch.object(hc, "get_entry", return_value=entry), \
             mock.patch.object(hc, "update_validators"), \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "urlopen", side_effect=fake_urlopen):
            result = hc.fetch_conditional(url, platform="pinpoint")
        self.assertFalse(result.was_304)
        headers = {k.lower(): v for k, v in captured["headers"].items()}
        self.assertNotIn("if-none-match", headers)

    def test_html_shell_disables_etag(self):
        from unittest import mock

        url = "https://thrivepass.na.teamtailor.com/jobs.json"

        class FakeResp:
            status = 200
            headers = {
                "ETag": 'W/"html"',
                "Content-Type": "text/html; charset=utf-8",
            }

            def read(self):
                return b"<!DOCTYPE html><html><body>Webflow</body></html>"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.object(hc, "get_entry", return_value={}), \
             mock.patch.object(hc, "update_validators") as upd, \
             mock.patch.object(hc, "_log_request"), \
             mock.patch.object(hc, "urlopen", return_value=FakeResp()):
            result = hc.fetch_conditional(url, platform="teamtailor")
        self.assertFalse(result.was_304)
        self.assertIn(b"Webflow", result.body or b"")
        self.assertTrue(upd.call_args.kwargs.get("disable_etag"))

    def test_listing_json_html_does_not_refetch(self):
        from unittest import mock

        url = "https://thrivepass.na.teamtailor.com/jobs.json"
        fake = hc.FetchResult(
            status=200,
            body=b"<!DOCTYPE html><html></html>",
            was_304=False,
        )
        with mock.patch.dict("os.environ", {"JOBHUNTER_LISTING_CONDITIONAL": "1"}), \
             mock.patch.object(hc, "fetch_conditional", return_value=fake), \
             mock.patch("scrape_ats.fetch_json") as refetch:
            data = hc.fetch_listing_json(url, platform="teamtailor", unit_id="thrivepass")
        self.assertIsNone(data)
        refetch.assert_not_called()

if __name__ == "__main__":
    unittest.main()
