#!/usr/bin/env python3
"""Easy Apply keep-and-tag helper."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from feed_easy_apply import stamp_easy_apply  # noqa: E402


class EasyApplyStampTests(unittest.TestCase):
    def test_absent_flag_does_not_stamp(self):
        row = {"title": "Data Scientist"}
        stamp_easy_apply(row, {"title": "Data Scientist"})
        self.assertNotIn("easy_apply", row)

    def test_true_flag_stamps_and_keeps_other_fields(self):
        row = {"title": "Data Scientist", "job_url": "https://example.com/1"}
        stamp_easy_apply(row, {"easy_apply": True})
        self.assertEqual(row["title"], "Data Scientist")
        self.assertTrue(row["easy_apply"])
        self.assertEqual(row["apply_kind"], "easy_apply")

    def test_false_and_noise_do_not_stamp(self):
        row = {}
        stamp_easy_apply(row, {"easy_apply": False})
        stamp_easy_apply(row, {"easyApply": "no"})
        self.assertNotIn("easy_apply", row)

    def test_category_label(self):
        row = {}
        stamp_easy_apply(row, {"categories": ["Engineering", "Easy Apply"]})
        self.assertEqual(row["apply_kind"], "easy_apply")


if __name__ == "__main__":
    unittest.main()
