#!/usr/bin/env python3
"""Tests for ats_board_activity persistence."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_board_activity as aba  # noqa: E402


class BoardActivityTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory(
            dir=ROOT.parent / "logs",
            ignore_cleanup_errors=True,
        )
        self._td = Path(self._tmpdir.name)
        self._activity = self._td / "ats_board_activity.json"
        self._lock = self._activity.with_suffix(".json.lock")
        self._patch_activity = mock.patch.object(aba, "ACTIVITY_FILE", self._activity)
        self._patch_lock = mock.patch.object(aba, "LOCK_FILE", self._lock)
        self._patch_logs = mock.patch.object(aba, "LOGS", self._td)
        for p in (self._patch_activity, self._patch_lock, self._patch_logs):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmpdir.cleanup)

    def test_record_fetch_zero_increments_streak(self):
        rec = aba.record_fetch("Greenhouse", "Acme", 0)
        self.assertEqual(rec["last_relevant_count"], 0)
        self.assertEqual(rec["consecutive_zero_hits"], 1)
        self.assertIsNotNone(rec["last_ghost_at"])

        rec2 = aba.record_fetch("greenhouse", "acme", 0)
        self.assertEqual(rec2["consecutive_zero_hits"], 2)

    def test_record_fetch_hit_resets_streak(self):
        aba.record_fetch("lever", "foo", 0)
        aba.record_fetch("lever", "foo", 0)
        rec = aba.record_fetch("lever", "foo", 3)
        self.assertEqual(rec["consecutive_zero_hits"], 0)
        self.assertEqual(rec["last_relevant_count"], 3)

    def test_get_activity_defaults(self):
        rec = aba.get_activity("ashby", "missing")
        self.assertEqual(rec["consecutive_zero_hits"], 0)
        self.assertIsNone(rec["last_fetch_at"])

    def test_should_skip_cold_after_three_zeros(self):
        for _ in range(3):
            aba.record_fetch("workable", "bar", 0)
        self.assertTrue(aba.should_skip_cold("workable", "bar", max_zero_hits=3))
        self.assertFalse(aba.should_skip_cold("workable", "bar", max_zero_hits=4))

    def test_persists_to_json(self):
        aba.record_fetch("personio", "co", 1)
        data = json.loads(self._activity.read_text())
        self.assertIn("personio", data)
        self.assertEqual(data["personio"]["co"]["last_relevant_count"], 1)

    def test_listings_fingerprint_roundtrip(self):
        aba.record_listings_fingerprint("greenhouse", "Acme", "abc123")
        self.assertTrue(aba.board_listings_unchanged("greenhouse", "acme", "ABC123"))
        self.assertFalse(aba.board_listings_unchanged("greenhouse", "acme", "other"))
        rec = aba.get_activity("greenhouse", "acme")
        self.assertEqual(rec["listings_fingerprint"], "abc123")
        self.assertIsNotNone(rec["listings_fingerprint_at"])

    def test_batch_coalesces_many_updates_into_single_atomic_write(self):
        write_calls = 0
        orig_write = aba._write_atomic

        def spy_write(data: dict) -> None:
            nonlocal write_calls
            write_calls += 1
            orig_write(data)

        with mock.patch.object(aba, "_write_atomic", side_effect=spy_write):
            with aba.batch_activity(flush_interval_s=60.0):
                for i in range(10):
                    slug = f"board-{i}"
                    aba.record_listings_fingerprint("greenhouse", slug, f"fp{i}")
                    aba.record_fetch("greenhouse", slug, i % 3)
                # Still buffered before batch exit.
                self.assertEqual(write_calls, 0)
                # In-process reads see uncommitted updates immediately.
                self.assertTrue(aba.board_listings_unchanged("greenhouse", "board-4", "fp4"))
                self.assertEqual(aba.get_activity("greenhouse", "board-0")["consecutive_zero_hits"], 1)
                self.assertEqual(aba.get_activity("greenhouse", "board-2")["last_relevant_count"], 2)

            # Exactly one atomic disk write for all 20 operations across 10 boards.
            self.assertEqual(write_calls, 1)

        data = json.loads(self._activity.read_text(encoding="utf-8"))
        self.assertEqual(len(data["greenhouse"]), 10)
        for i in range(10):
            rec = data["greenhouse"][f"board-{i}"]
            self.assertEqual(rec["listings_fingerprint"], f"fp{i}")
            self.assertIsNotNone(rec["listings_fingerprint_at"])
            self.assertEqual(rec["last_relevant_count"], i % 3)
            self.assertIsNotNone(rec["last_fetch_at"])
            self.assertEqual(rec["consecutive_zero_hits"], 1 if (i % 3 == 0) else 0)

    def test_batch_preserves_concurrent_external_writes_on_flush(self):
        # Seed initial board on disk.
        aba.record_fetch("lever", "existing", 2)

        with aba.batch_activity(flush_interval_s=60.0):
            aba.record_fetch("greenhouse", "batched-a", 1)
            # Simulate another process writing a different board directly to disk.
            external = json.loads(self._activity.read_text(encoding="utf-8"))
            external.setdefault("ashby", {})["other-proc"] = {
                "last_fetch_at": "2026-12-01T00:00:00+00:00",
                "last_relevant_count": 5,
                "last_ghost_at": None,
                "consecutive_zero_hits": 0,
                "listings_fingerprint": "extfp",
                "listings_fingerprint_at": "2026-12-01T00:00:00+00:00",
            }
            self._activity.write_text(json.dumps(external), encoding="utf-8")
            aba.record_listings_fingerprint("greenhouse", "batched-a", "fp-a")

        data = json.loads(self._activity.read_text(encoding="utf-8"))
        self.assertEqual(data["lever"]["existing"]["last_relevant_count"], 2)
        self.assertEqual(data["ashby"]["other-proc"]["last_relevant_count"], 5)
        self.assertEqual(data["greenhouse"]["batched-a"]["last_relevant_count"], 1)
        self.assertEqual(data["greenhouse"]["batched-a"]["listings_fingerprint"], "fp-a")

    def test_batch_flushes_on_exception(self):
        with self.assertRaises(RuntimeError):
            with aba.batch_activity(flush_interval_s=60.0):
                aba.record_fetch("workable", "partial-board", 0)
                aba.record_fetch("workable", "partial-board", 0)
                raise RuntimeError("boom")

        data = json.loads(self._activity.read_text(encoding="utf-8"))
        self.assertEqual(data["workable"]["partial-board"]["consecutive_zero_hits"], 2)

    def test_batch_periodic_flush_interval(self):
        write_calls = 0
        orig_write = aba._write_atomic

        def spy_write(data: dict) -> None:
            nonlocal write_calls
            write_calls += 1
            orig_write(data)

        fake_now = [100.0]

        with mock.patch.object(aba, "_write_atomic", side_effect=spy_write), \
             mock.patch.object(aba.time, "monotonic", side_effect=lambda: fake_now[0]):
            with aba.batch_activity(flush_interval_s=30.0):
                aba.record_fetch("greenhouse", "b1", 1)
                self.assertEqual(write_calls, 0)
                fake_now[0] = 131.0
                aba.record_fetch("greenhouse", "b2", 2)
                self.assertEqual(write_calls, 1)
                fake_now[0] = 140.0
                aba.record_fetch("greenhouse", "b3", 3)
                self.assertEqual(write_calls, 1)
            # Final flush on exit writes b3.
            self.assertEqual(write_calls, 2)

        data = json.loads(self._activity.read_text(encoding="utf-8"))
        self.assertEqual(set(data["greenhouse"].keys()), {"b1", "b2", "b3"})

    def test_scrape_ats_fetch_board_listings_coalesces_activity_writes(self):
        import scrape_ats as sa

        write_calls = 0
        orig_write = aba._write_atomic

        def spy_write(data: dict) -> None:
            nonlocal write_calls
            write_calls += 1
            orig_write(data)

        def fake_scraper(slug: str) -> list[dict]:
            aba.record_listings_fingerprint("greenhouse", slug, f"fp-{slug}")
            return [{"job_url": f"https://example.com/{slug}/1", "title": "ML Engineer"}]

        tasks = [("greenhouse", f"co-{i}") for i in range(6)]
        seen: dict[str, dict] = {}
        out_path = self._td / "out.json"

        with mock.patch.object(aba, "_write_atomic", side_effect=spy_write), \
             mock.patch.dict(sa.SCRAPERS, {"greenhouse": fake_scraper}), \
             mock.patch.object(sa, "_is_known_job_url", return_value=False):
            outcomes = sa.fetch_board_listings(tasks, seen, out_path)

        # 6 boards * 2 ops/board = 12 updates coalesced into 1 atomic write.
        self.assertEqual(write_calls, 1)
        self.assertEqual(len(outcomes), 6)
        data = json.loads(self._activity.read_text(encoding="utf-8"))
        self.assertEqual(len(data["greenhouse"]), 6)
        for i in range(6):
            rec = data["greenhouse"][f"co-{i}"]
            self.assertEqual(rec["last_relevant_count"], 1)
            self.assertEqual(rec["listings_fingerprint"], f"fp-co-{i}")


if __name__ == "__main__":
    unittest.main()
