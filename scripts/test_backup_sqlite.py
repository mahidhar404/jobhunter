"""Online SQLite backup uses Connection.backup() and temp databases only."""

from __future__ import annotations

import sqlite3
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import backup_sqlite  # noqa: E402


def _live_wal(path: Path) -> sqlite3.Connection:
    """Leave one committed row in the WAL, with the writer connection open."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE rows (id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO rows VALUES (1, 'base')")
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("INSERT INTO rows VALUES (2, 'wal-only')")
    conn.commit()
    wal = Path(str(path) + "-wal")
    if not wal.exists() or wal.stat().st_size == 0:
        raise AssertionError("fixture did not leave a WAL file")
    return conn


def _values(path: Path) -> list[str]:
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return [row[0] for row in conn.execute("SELECT v FROM rows ORDER BY id")]
    finally:
        conn.close()


class BackupSqliteTests(unittest.TestCase):
    def test_wal_snapshot_keeps_uncheckpointed_row_and_source_bytes(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source = base / "jobs.db"
            holder = _live_wal(source)
            try:
                db_before = source.read_bytes()
                wal_before = Path(str(source) + "-wal").read_bytes()
                dest = base / "out" / "jobs-backup.db"
                status = backup_sqlite.backup_database(source, dest, pages=-1, sleep_s=0)
                self.assertEqual(status, "ok")
                self.assertEqual(_values(dest), ["base", "wal-only"])
                self.assertEqual(backup_sqlite.quick_check(dest), "ok")
                self.assertEqual(source.read_bytes(), db_before)
                self.assertEqual(Path(str(source) + "-wal").read_bytes(), wal_before)
                self.assertFalse(Path(str(dest) + "-wal").exists())
                self.assertFalse(Path(str(dest) + "-shm").exists())
                copied = base / "filecopy.db"
                copied.write_bytes(db_before)
                self.assertEqual(_values(copied), ["base"])
            finally:
                holder.close()

    def test_refuses_sidecar_sources_and_data_directory(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            source = base / "user_portal.db"
            holder = _live_wal(source)
            holder.close()
            wal = Path(str(source) + "-wal")
            dest = base / "backups" / "nope.db"
            with self.assertRaises(backup_sqlite.BackupRefused):
                backup_sqlite.backup_database(wal, dest)
            self.assertFalse(dest.exists())
            inside = base / "data" / "user_portal-copy.db"
            with self.assertRaises(backup_sqlite.BackupRefused):
                backup_sqlite.backup_database(source, inside)
            self.assertFalse(inside.exists())
            allowed = backup_sqlite.backup_database(
                source, inside, allow_data_dest=True, pages=-1, sleep_s=0
            )
            self.assertEqual(allowed, "ok")
            self.assertEqual(_values(inside), ["base", "wal-only"])

    def test_cli_timestamped_pair_and_nonzero_on_failed_check(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            jobs = base / "jobs.db"
            portal = base / "user_portal.db"
            for path, marker in ((jobs, "jobs-row"), (portal, "portal-row")):
                conn = sqlite3.connect(path)
                conn.execute("CREATE TABLE rows (id INTEGER PRIMARY KEY, v TEXT)")
                conn.execute("INSERT INTO rows VALUES (1, ?)", (marker,))
                conn.commit()
                conn.close()
            out = base / "backups"
            when = datetime(2026, 12, 1, 17, 21, tzinfo=timezone.utc)
            code = backup_sqlite.main(
                ["--dest-dir", str(out), str(jobs), str(portal), "--when", when.strftime("%Y%m%dT%H%M%SZ")]
            )
            self.assertEqual(code, 0)
            jobs_out = out / "jobs-20261201T172100Z.db"
            portal_out = out / "user_portal-20261201T172100Z.db"
            self.assertTrue(jobs_out.is_file())
            self.assertTrue(portal_out.is_file())
            self.assertEqual(_values(jobs_out), ["jobs-row"])
            self.assertEqual(_values(portal_out), ["portal-row"])
            self.assertFalse(list(out.glob("*-wal")))
            self.assertFalse(list(out.glob("*-shm")))

            explicit = base / "one.db"
            self.assertEqual(
                backup_sqlite.main(["--dest", str(explicit), str(jobs)]),
                0,
            )
            self.assertEqual(_values(explicit), ["jobs-row"])

            refused = backup_sqlite.main(
                ["--dest", str(base / "data" / "x.db"), str(jobs)]
            )
            self.assertNotEqual(refused, 0)
            self.assertFalse((base / "data" / "x.db").exists())

            sidecar = backup_sqlite.main(
                ["--dest", str(base / "sidecar.db"), str(Path(str(jobs) + "-wal"))]
            )
            self.assertNotEqual(sidecar, 0)

            real = backup_sqlite.quick_check

            def _not_ok(path: Path) -> str:
                return "Page 1 is never used"

            backup_sqlite.quick_check = _not_ok
            try:
                bad_dest = base / "bad.db"
                failed = backup_sqlite.main(["--dest", str(bad_dest), str(jobs)])
            finally:
                backup_sqlite.quick_check = real
            self.assertEqual(failed, 1)
            self.assertFalse(bad_dest.exists())
            self.assertFalse(Path(str(bad_dest) + ".partial").exists())

    def test_timestamp_name_and_source_has_no_filesystem_copy(self) -> None:
        when = datetime(2026, 12, 1, 17, 21, tzinfo=timezone.utc)
        name = backup_sqlite.timestamped_name(Path("jobs.db"), when)
        self.assertEqual(name, "jobs-20261201T172100Z.db")
        text = Path(backup_sqlite.__file__).read_text(encoding="utf-8")
        for banned in ("shutil", "rsync", "os.system", "subprocess", "Popen"):
            self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
