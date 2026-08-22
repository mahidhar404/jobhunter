#!/usr/bin/env python3
"""Unit tests for NordVPN SERP batch smart rotation (mocked — no real VPN)."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent))

import nordvpn_rotate  # noqa: E402
import serp_batch_smart as sbs  # noqa: E402


class TestNordvpnRotate(unittest.TestCase):
    def test_disabled_when_env_off(self):
        with patch.dict(os.environ, {"NORDVPN_ENABLED": "0"}, clear=False):
            self.assertFalse(nordvpn_rotate.nordvpn_enabled())
            self.assertFalse(nordvpn_rotate.connect_country("United_States"))

    def test_skip_rotate_mode(self):
        with patch.dict(os.environ, {"NORDVPN_SKIP_ROTATE": "1"}, clear=False):
            self.assertEqual(nordvpn_rotate.rotation_mode(), "manual_skip")
            self.assertTrue(nordvpn_rotate.skip_rotate())
            rot = nordvpn_rotate.CountryRotator(["United_States"])
            with patch.object(nordvpn_rotate, "cli_available", return_value=True), patch.object(
                nordvpn_rotate, "connect_country"
            ) as connect:
                self.assertIsNone(rot.rotate())
            connect.assert_not_called()

    def test_connect_retries_on_transient_ssl(self):
        proc_fail = MagicMock(returncode=1, stdout="", stderr="Failed to fetch servers: handshake timed out")
        proc_ok = MagicMock(returncode=0, stdout="Connected", stderr="")
        with patch.dict(
            os.environ,
            {"NORDVPN_CONNECT_RETRIES": "2", "NORDVPN_CONNECT_RETRY_DELAY_S": "0"},
            clear=False,
        ), patch.object(nordvpn_rotate, "cli_available", return_value=True), patch.object(
            nordvpn_rotate, "_run", side_effect=[proc_fail, proc_ok]
        ) as run, patch.object(nordvpn_rotate, "time") as t:
            t.sleep = MagicMock()
            ok = nordvpn_rotate.connect_country("United_States")
        self.assertTrue(ok)
        self.assertEqual(run.call_count, 2)

    def test_parse_countries_dedupes(self):
        raw = "United_States,Canada,United_States,Germany"
        got = nordvpn_rotate.parse_countries(raw)
        self.assertEqual(got, ["United_States", "Canada", "Germany"])

    def test_normalize_country_for_cli(self):
        self.assertEqual(nordvpn_rotate.normalize_country_for_cli("United_States"), "US")
        self.assertEqual(nordvpn_rotate.normalize_country_for_cli("United_Kingdom"), "UK")
        self.assertEqual(nordvpn_rotate.normalize_country_for_cli("de"), "DE")

    def test_cli_path_finds_pipx_install(self):
        path = nordvpn_rotate.cli_path()
        if path:
            self.assertTrue(path.endswith("nordvpn"))

    def test_rotate_skips_without_cli(self):
        rot = nordvpn_rotate.CountryRotator(["United_States", "Canada"])
        with patch.object(nordvpn_rotate, "cli_available", return_value=False):
            self.assertIsNone(rot.rotate())

    def test_rotate_advances_index(self):
        rot = nordvpn_rotate.CountryRotator(["United_States", "Canada"], start_index=0)
        with patch.object(nordvpn_rotate, "cli_available", return_value=True), patch.object(
            nordvpn_rotate, "connect_country", side_effect=[True, True]
        ) as connect:
            c1 = rot.rotate()
            c2 = rot.rotate()
        self.assertEqual(c1, "United_States")
        self.assertEqual(c2, "Canada")
        self.assertEqual(connect.call_count, 2)


class TestBlockDetect(unittest.TestCase):
    def test_google_sorry_is_block(self):
        html = "<html>Sorry...</html>"
        reason = sbs.detect_serp_block(
            html,
            final_url="https://www.google.com/sorry/index",
            backend="google_html",
        )
        self.assertEqual(reason, "google_sorry")

    def test_http_429_is_block(self):
        self.assertEqual(
            sbs.detect_serp_block("", http_status=429, backend="bing"),
            "http_429",
        )

    def test_clean_html_not_blocked(self):
        html = "<html><body>results with links</body></html>" + ("x" * 200)
        self.assertIsNone(sbs.detect_serp_block(html, backend="bing"))


class TestGoogleCooldown(unittest.TestCase):
    def test_cooldown_after_threshold(self):
        state: dict = {"google_consecutive_blocks": 0}
        with patch.dict(
            os.environ,
            {"GOOGLE_COOLDOWN_BLOCKS": "2", "GOOGLE_COOLDOWN_MINUTES": "30"},
            clear=False,
        ):
            sbs.record_google_block(state)
            self.assertFalse(sbs.google_in_cooldown(state))
            sbs.record_google_block(state)
            self.assertTrue(sbs.google_in_cooldown(state))
            self.assertIsNotNone(state.get("google_cooldown_until"))

    def test_success_resets_counter(self):
        state = {"google_consecutive_blocks": 2}
        sbs.record_google_success(state)
        self.assertEqual(state["google_consecutive_blocks"], 0)

    def test_smart_order_skips_google_in_cooldown(self):
        until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        state = {"google_cooldown_until": until}
        order = sbs.smart_backend_order(html_only=True, include_google=True, state=state)
        self.assertNotIn("google_html", order)
        self.assertNotIn("google_cse", order)
        self.assertIn("brave_html", order)


class TestSmartRotation(unittest.TestCase):
    def test_rotates_vpn_on_block_then_succeeds(self):
        state: dict = {}
        rot = MagicMock()
        rot.rotate.side_effect = ["Canada", "Germany"]
        calls = {"n": 0}

        def fake_fetch(query: str) -> sbs.SerpAttempt:
            calls["n"] += 1
            if calls["n"] == 1:
                return sbs.SerpAttempt(blocked=True, block_reason="http_429")
            return sbs.SerpAttempt(urls=["https://boards.greenhouse.io/acme/jobs/1"])

        with patch.dict(
            os.environ,
            {"NORDVPN_MAX_ROTATIONS": "2", "GOOGLE_COOLDOWN_BLOCKS": "5"},
            clear=False,
        ), patch.dict(
            sbs.BACKEND_FETCHERS,
            {"brave_html": fake_fetch, "bing": lambda q: sbs.SerpAttempt(blocked=True)},
            clear=False,
        ):
            search = sbs.make_smart_rotating_search(
                html_only=True,
                include_google=False,
                state=state,
                rotator=rot,
                meta={},
            )
            urls = search("acme software engineer greenhouse")

        self.assertTrue(urls)
        self.assertEqual(rot.rotate.call_count, 1)

    def test_google_cooldown_after_repeated_blocks(self):
        state: dict = {}
        rot = MagicMock()
        rot.rotate.return_value = None

        def google_block(_query: str) -> sbs.SerpAttempt:
            return sbs.SerpAttempt(blocked=True, block_reason="google_sorry")

        def brave_ok(_query: str) -> sbs.SerpAttempt:
            return sbs.SerpAttempt(urls=["https://jobs.lever.co/acme/abc"])

        with patch.dict(
            os.environ,
            {"GOOGLE_COOLDOWN_BLOCKS": "1", "GOOGLE_COOLDOWN_MINUTES": "45"},
            clear=False,
        ), patch.dict(
            sbs.BACKEND_FETCHERS,
            {
                "google_html": google_block,
                "brave_html": brave_ok,
                "bing": lambda q: sbs.SerpAttempt(blocked=True),
                "duckduckgo": lambda q: sbs.SerpAttempt(blocked=True),
            },
            clear=False,
        ):
            search = sbs.make_smart_rotating_search(
                html_only=True,
                include_google=True,
                state=state,
                rotator=rot,
                meta={},
            )
            urls = search("acme engineer lever")

        self.assertTrue(urls)
        self.assertTrue(sbs.google_in_cooldown(state))

    def test_respects_max_rotations(self):
        state: dict = {}
        rot = MagicMock()
        rot.rotate.side_effect = ["US", "CA", "DE", "NL"]

        with patch.dict(os.environ, {"NORDVPN_MAX_ROTATIONS": "2"}, clear=False), patch.dict(
            sbs.BACKEND_FETCHERS,
            {
                "brave_html": lambda q: sbs.SerpAttempt(blocked=True, block_reason="captcha"),
                "bing": lambda q: sbs.SerpAttempt(urls=["https://jobs.ashbyhq.com/x/y"]),
            },
            clear=False,
        ):
            search = sbs.make_smart_rotating_search(
                html_only=True,
                include_google=False,
                state=state,
                rotator=rot,
                meta={},
            )
            urls = search("test query")

        self.assertTrue(urls)
        self.assertEqual(rot.rotate.call_count, 2)


class TestBatchFlag(unittest.TestCase):
    def test_nordvpn_serp_env(self):
        import batch_reresolve_serp as brs  # noqa: E402

        with patch.dict(os.environ, {"NORDVPN_SERP": "1"}, clear=False):
            self.assertTrue(brs.nordvpn_serp_enabled())
        with patch.dict(os.environ, {"NORDVPN_SERP": "0"}, clear=False):
            self.assertFalse(brs.nordvpn_serp_enabled(flag=False))


if __name__ == "__main__":
    unittest.main()
