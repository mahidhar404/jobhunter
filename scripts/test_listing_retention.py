"""Old poll listings go away; young files and the WAL stay."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import listing_retention as retention  # noqa: E402


class PruneOldListingsTests(unittest.TestCase):
    def test_deletes_files_older_than_two_days_only(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old = root / "2020-01-01-ats-acme-poll.json"
            young = root / "today-ats-acme-poll.json"
            chunk = root / "nested"
            chunk.mkdir()
            old_chunk = chunk / "old-chunk0.json"
            keep = root / "in-flight.json"
            old.write_text("[]")
            young.write_text("[]")
            old_chunk.write_text("[]")
            keep.write_text("[]")
            old_ts = now - (3 * 86400)
            os.utime(old, (old_ts, old_ts))
            os.utime(old_chunk, (old_ts, old_ts))
            os.utime(keep, (old_ts, old_ts))
            stats = retention.prune_old_poll_listings(
                root,
                now=now,
                keep_s=2 * 86400,
                protect={str(keep)},
            )
            self.assertFalse(old.exists())
            self.assertFalse(old_chunk.exists())
            self.assertTrue(young.exists())
            self.assertTrue(keep.exists())
            self.assertEqual(stats["deleted"], 2)
            self.assertFalse(stats["capped"])

    def test_descend_false_leaves_poll_subdirectory(self) -> None:
        now = time.time()
        old_ts = now - (3 * 86400)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old_root = root / "2026-07-29-qualified.json"
            poll = root / "poll"
            poll.mkdir()
            old_poll = poll / "old-batch.json"
            young = root / "today-qualified.json"
            old_root.write_text("[]")
            old_poll.write_text("[]")
            young.write_text("[]")
            os.utime(old_root, (old_ts, old_ts))
            os.utime(old_poll, (old_ts, old_ts))
            stats = retention.prune_old_poll_listings(
                root,
                now=now,
                keep_s=2 * 86400,
                descend=False,
            )
            self.assertFalse(old_root.exists())
            self.assertTrue(old_poll.exists())
            self.assertTrue(young.exists())
            self.assertEqual(stats["deleted"], 1)
            self.assertGreater(stats["bytes"], 0)

    def test_skips_stat_for_today_and_yesterday_poll_names(self) -> None:
        now = time.time()
        today = datetime.fromtimestamp(now).date()
        yday = today - timedelta(days=1)
        old_day = today - timedelta(days=2)
        old_ts = now - (3 * 86400)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for day, n in ((old_day, 3), (yday, 2), (today, 4)):
                for i in range(n):
                    p = root / f"{day.isoformat()}-ats-src{i}.json"
                    p.write_text("[]")
                    if day == old_day:
                        os.utime(p, (old_ts, old_ts))
            stats = retention.prune_old_poll_listings(
                root, now=now, keep_s=2 * 86400,
            )
            self.assertEqual(stats["skipped_young_names"], 6)
            self.assertEqual(stats["stats"], 3)
            self.assertEqual(stats["deleted"], 3)
            self.assertEqual(len(list(root.glob(f"{today.isoformat()}-*"))), 4)
            self.assertEqual(len(list(root.glob(f"{yday.isoformat()}-*"))), 2)
            self.assertFalse(any(root.glob(f"{old_day.isoformat()}-*")))

    def test_batch_cap_reports_more_remain(self) -> None:
        now = time.time()
        old_ts = now - (3 * 86400)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for i in range(3):
                path = root / f"old-{i}.json"
                path.write_text("x")
                os.utime(path, (old_ts, old_ts))
            stats = retention.prune_old_poll_listings(
                root, now=now, keep_s=2 * 86400, max_files=2
            )
            self.assertEqual(stats["deleted"], 2)
            self.assertTrue(stats["capped"])
            self.assertEqual(len(list(root.glob("*.json"))), 1)

    def test_passive_checkpoint_shrinks_wal_above_cap(self) -> None:
        import jobs_db

        prev = os.environ.get("JOBHUNTER_WAL_SIZE_LIMIT")
        try:
            os.environ["JOBHUNTER_WAL_SIZE_LIMIT"] = "8388608"
            with tempfile.TemporaryDirectory() as td:
                db = Path(td) / "t.db"
                conn = jobs_db.connect(db)
                try:
                    conn.execute("CREATE TABLE t(x)")
                    conn.execute("BEGIN")
                    blob = "y" * 200
                    for _ in range(1500):
                        conn.execute("INSERT INTO t VALUES (?)", (blob,))
                    conn.execute("COMMIT")
                    grown = (Path(str(db) + "-wal")).stat().st_size
                    self.assertGreater(grown, 32768)
                    os.environ["JOBHUNTER_WAL_SIZE_LIMIT"] = "32768"
                    ck = retention.passive_checkpoint_jobs_db(db)
                finally:
                    conn.close()
            self.assertTrue(ck.get("ok"), ck)
            self.assertGreater(int(ck.get("wal_before") or 0), 32768)
            self.assertLessEqual(int(ck.get("wal_after") or 0), 32768)
        finally:
            if prev is None:
                os.environ.pop("JOBHUNTER_WAL_SIZE_LIMIT", None)
            else:
                os.environ["JOBHUNTER_WAL_SIZE_LIMIT"] = prev


if __name__ == "__main__":
    unittest.main()
