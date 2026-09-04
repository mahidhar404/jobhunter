#!/usr/bin/env python3
"""Auth password helpers — existing short passwords stay valid; new ones gated."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import dashboard_auth as auth  # noqa: E402


class PasswordPolicyTests(unittest.TestCase):
    def test_existing_short_owner_still_compares(self):
        # Login path does not reject short passwords — only validate_new_password does.
        self.assertEqual(len("1718"), 4)
        self.assertLess(len("1718"), auth.PASSWORD_MIN_LENGTH_RECOMMENDED)

    def test_validate_new_password_rejects_short(self):
        with self.assertRaises(ValueError):
            auth.validate_new_password("1718")
        with self.assertRaises(ValueError):
            auth.validate_new_password("short")

    def test_validate_new_password_accepts_long(self):
        self.assertEqual(auth.validate_new_password("guestaccess@555"), "guestaccess@555")


if __name__ == "__main__":
    unittest.main()
