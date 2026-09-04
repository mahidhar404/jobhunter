#!/usr/bin/env python3
"""Unit tests for platform_detect extraction + fingerprint gate default."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))

from platform_detect import PACK_PLATFORMS, detect_platform  # noqa: E402
import scrape_ats as sa  # noqa: E402


class PlatformDetectTests(unittest.TestCase):
    def test_known_hosts(self):
        self.assertEqual(
            detect_platform("https://job-boards.greenhouse.io/acme/jobs/1"),
            "greenhouse",
        )
        self.assertEqual(
            detect_platform("https://acme.myworkdayjobs.com/en-US/careers"),
            "workday",
        )
        self.assertEqual(
            detect_platform("https://jobs.lever.co/acme/abc"),
            "lever",
        )
        self.assertEqual(
            detect_platform("https://jobs.ashbyhq.com/acme"),
            "ashby",
        )

    def test_unknown_career_page(self):
        self.assertEqual(detect_platform("https://careers.example.com/jobs/1"), "unknown")

    def test_pack_platforms_nonempty(self):
        self.assertIn("greenhouse", PACK_PLATFORMS)
        self.assertIn("phenom", PACK_PLATFORMS)


class FingerprintGateTests(unittest.TestCase):
    def test_default_off(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_FINGERPRINT_GATE", None)
            self.assertFalse(sa.fingerprint_gate_enabled())

    def test_explicit_on(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_FINGERPRINT_GATE": "1"}):
            self.assertTrue(sa.fingerprint_gate_enabled())
        with mock.patch.dict(os.environ, {"JOBHUNTER_FINGERPRINT_GATE": "0"}):
            self.assertFalse(sa.fingerprint_gate_enabled())


if __name__ == "__main__":
    unittest.main()
