#!/usr/bin/env python3
"""PartyRock URL resolver: production default is Ultron Resume v3."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from partyrock_config import (
    _DEFAULTS,
    main,
    partyrock_url,
    test_mode_from_env,
)

REAL = _DEFAULTS["real"]
TEST = _DEFAULTS["test"]


class PartyRockUrlTests(unittest.TestCase):
    def setUp(self) -> None:
        for key in ("PARTYROCK_TEST_MODE", "TEST_MODE"):
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key in ("PARTYROCK_TEST_MODE", "TEST_MODE"):
            os.environ.pop(key, None)

    def test_production_default_is_ultron_v3(self) -> None:
        self.assertEqual(partyrock_url(), REAL)
        self.assertEqual(partyrock_url(test_mode=False), REAL)
        self.assertTrue(REAL.endswith("/Ultron-Resume-v3"))
        self.assertIn("VLnKjx0N6", REAL)

    def test_test_mode_uses_fixture_testing_url(self) -> None:
        self.assertEqual(partyrock_url(test_mode=True), TEST)
        self.assertIn("Ultron-Resume-v3-Testing", TEST)
        self.assertIn("qmkzfuEtp", TEST)

    def test_env_unset_is_real(self) -> None:
        self.assertFalse(test_mode_from_env())
        self.assertEqual(main([]), 0)

    def test_test_mode_env_selects_testing_url(self) -> None:
        os.environ["TEST_MODE"] = "1"
        self.assertTrue(test_mode_from_env())
        self.assertEqual(partyrock_url(test_mode=test_mode_from_env()), TEST)

    def test_test_mode_off_env_selects_real(self) -> None:
        os.environ["TEST_MODE"] = "0"
        self.assertFalse(test_mode_from_env())
        self.assertEqual(partyrock_url(test_mode=test_mode_from_env()), REAL)

    def test_partyrock_test_mode_overrides_test_mode(self) -> None:
        os.environ["TEST_MODE"] = "1"
        os.environ["PARTYROCK_TEST_MODE"] = "0"
        self.assertFalse(test_mode_from_env())
        os.environ["PARTYROCK_TEST_MODE"] = "real"
        self.assertFalse(test_mode_from_env())

    def test_cli_no_args_prints_real(self) -> None:
        from io import StringIO

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(main([]), 0)
        self.assertEqual(buf.getvalue().strip(), REAL)

    def test_cli_test_mode_prints_testing(self) -> None:
        from io import StringIO

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(main(["--test-mode"]), 0)
        self.assertEqual(buf.getvalue().strip(), TEST)


if __name__ == "__main__":
    unittest.main()
