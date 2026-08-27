#!/usr/bin/env python3
"""Unit tests for COLD shard / tier1 filtering (no network)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ats_cold_tier1 as act  # noqa: E402
import scrape_ats as sa  # noqa: E402


class ColdShardEnvTests(unittest.TestCase):
    def test_cold_shard_from_env_valid(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_COLD_SHARD": "2/5"}):
            self.assertEqual(sa.cold_shard_from_env(), (2, 5))

    def test_cold_shard_from_env_invalid(self):
        for val in ("", "bad", "5/0", "5/5", "-1/3"):
            with self.subTest(val=val):
                with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_COLD_SHARD": val}, clear=False):
                    self.assertIsNone(sa.cold_shard_from_env())


class ColdShardFilterTests(unittest.TestCase):
    def setUp(self):
        self._tier1_path = ROOT / "logs" / "ats_cold_tier1.json"
        self._had_tier1 = self._tier1_path.exists()
        self._tier1_backup = self._tier1_path.read_text() if self._had_tier1 else None

    def tearDown(self):
        if self._had_tier1:
            self._tier1_path.write_text(self._tier1_backup or "")
        elif self._tier1_path.exists():
            self._tier1_path.unlink()

    def _write_tier1(self, slugs: dict[str, list[str]]) -> None:
        self._tier1_path.parent.mkdir(parents=True, exist_ok=True)
        self._tier1_path.write_text(
            json.dumps({"created_at": "test", "note": "test", "slugs": slugs})
        )

    def test_shard_partition_is_stable_and_disjoint(self):
        tasks = [(f"greenhouse", f"co{i}") for i in range(200)]
        shards: list[set[tuple[str, str]]] = []
        for i in range(5):
            with mock.patch.dict(
                os.environ,
                {"JOBHUNTER_ATS_COLD_SHARD": f"{i}/5", "JOBHUNTER_ATS_COLD_TIER1_ONLY": ""},
                clear=False,
            ):
                shards.append(set(sa.filter_cold_tasks(tasks)))
        union = set().union(*shards)
        self.assertEqual(union, set(tasks))
        for a in shards:
            for b in shards:
                if a is not b:
                    self.assertFalse(a & b)

    def test_shard_deterministic_across_calls(self):
        tasks = [("lever", "acme"), ("ashby", "beta"), ("greenhouse", "gamma")]
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_COLD_SHARD": "1/4"}):
            first = sa.filter_cold_tasks(tasks)
            second = sa.filter_cold_tasks(tasks)
        self.assertEqual(first, second)

    def test_tier1_only_filters(self):
        self._write_tier1({"greenhouse": ["alpha"], "lever": ["beta"]})
        tasks = [
            ("greenhouse", "alpha"),
            ("greenhouse", "other"),
            ("lever", "beta"),
            ("ashby", "gamma"),
        ]
        with mock.patch.dict(
            os.environ,
            {"JOBHUNTER_ATS_COLD_TIER1_ONLY": "1", "JOBHUNTER_ATS_COLD_SHARD": ""},
            clear=False,
        ):
            out = sa.filter_cold_tasks(tasks)
        self.assertEqual(set(out), {("greenhouse", "alpha"), ("lever", "beta")})

    def test_tier1_first_ordering_without_tier1_only(self):
        self._write_tier1({"greenhouse": ["tier"]})
        tasks = [
            ("lever", "zulu"),
            ("greenhouse", "tier"),
            ("ashby", "other"),
        ]
        with mock.patch.dict(os.environ, {}, clear=True):
            out = sa.filter_cold_tasks(tasks)
        self.assertEqual(out[0], ("greenhouse", "tier"))
        self.assertEqual(len(out), 3)


class ColdTier1WriterTests(unittest.TestCase):
    def test_slugs_from_csv_supported_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "scout.csv"
            csv_path.write_text(
                "platform,slug\n"
                "greenhouse,Acme\n"
                "workday,ghostco\n"
                "lever,beta\n"
            )
            slugs = act.slugs_from_slugscout_csv(csv_path)
        self.assertEqual(slugs.get("greenhouse"), ["acme"])
        self.assertEqual(slugs.get("lever"), ["beta"])
        self.assertNotIn("workday", slugs)

    def test_ensure_writes_empty_when_no_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            tier_path = Path(tmp) / "tier1.json"
            missing_csv = Path(tmp) / "missing.csv"
            act.ensure_cold_tier1_file(csv_path=missing_csv, path=tier_path)
            data = json.loads(tier_path.read_text())
            self.assertEqual(data["slugs"], {})
            self.assertIn("Scout AI/ML/DS USA", data["note"])


if __name__ == "__main__":
    unittest.main()
