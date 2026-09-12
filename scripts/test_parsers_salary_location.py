#!/usr/bin/env python3
"""Unit tests for salary_parser and location_parser."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from parsers.location_parser import parse as parse_location  # noqa: E402
from parsers.salary_parser import parse as parse_salary  # noqa: E402
from discovery_filters import (  # noqa: E402
    extract_salary_with_source,
    region_for_location,
)


class SalaryParserTests(unittest.TestCase):
    def test_k_range(self):
        hit = parse_salary("Compensation: $120k-$150k per year")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit["min"], 120_000)
        self.assertEqual(hit["max"], 150_000)

    def test_plain_annual_range(self):
        hit = parse_salary("Pay band 120000-150000 annually for this role.")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit["min"], 120_000)
        self.assertEqual(hit["max"], 150_000)

    def test_single_k(self):
        hit = parse_salary("Salary: $100k")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit["min"], 100_000)
        self.assertIsNone(hit["max"])

    def test_wired_into_extract_salary_with_source(self):
        sal, src = extract_salary_with_source(
            description="We offer $95k-$110k annually."
        )
        self.assertIsNotNone(sal)
        self.assertIn(src, ("strict", "fallback", "parser"))


class LocationParserTests(unittest.TestCase):
    def test_state_abbrev(self):
        self.assertEqual(parse_location("Austin, TX"), "us")

    def test_remote_us(self):
        self.assertEqual(parse_location("Remote, US"), "us")

    def test_city_state(self):
        self.assertEqual(parse_location("San Francisco, CA"), "us")

    def test_wired_into_region_for_location(self):
        # This fork has india + worldwide lanes only; US locations resolve to
        # worldwide, and US onsite/hybrid is excluded later by lane_for_job's
        # work_mode gate rather than by the location itself.
        self.assertEqual(region_for_location("Remote, US"), "worldwide")
        self.assertEqual(region_for_location("Denver, CO"), "worldwide")


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
