"""Online backup of live WAL databases (jobs.db and user_portal.db).

Copies with sqlite3.Connection.backup() only. Refuses WAL and SHM sidecar
sources, refuses a destination inside a data/ directory unless
--allow-data-dest is set, and refuses to overwrite an existing file. After
the copy, PRAGMA quick_check must be ok or the process exits non-zero and
the partial file is removed.

Yogesh:

    .venv/bin/python scripts/backup_sqlite.py --dest-dir /home/yoges/backups data/jobs.db data/user_portal.db
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


class BackupRefused(Exception):
    """The requested backup must not run."""


class QuickCheckFailed(Exception):
    """PRAGMA quick_check did not return ok."""

    def __init__(self, status: str) -> None:
        super().__init__(f"PRAGMA quick_check: {status}")
        self.status = status


def timestamped_name(source: Path, when: datetime) -> str:
    """UTC file name ``<stem>-YYYYMMDDTHHMMSSZ.db``."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    stamp = when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{Path(source).stem}-{stamp}.db"


def quick_check(path: Path) -> str:
    """Return ``ok`` or the quick_check / open error text."""
    try:
        conn = sqlite3.connect(_uri(Path(path), ro=True), uri=True)
    except sqlite3.Error as exc:
        return str(exc)
    try:
        try:
            rows = conn.execute("PRAGMA quick_check").fetchall()
        except sqlite3.Error as exc:
            return str(exc)
    finally:
        conn.close()
    messages = [str(row[0]) for row in rows if row]
    if messages == ["ok"]:
        return "ok"
    return "; ".join(messages) if messages else "not ok"


def backup_database(
    source: Path,
    dest: Path,
    *,
    pages: int = 200,
    sleep_s: float = 0.02,
    allow_data_dest: bool = False,
    busy_timeout_ms: int = 5000,
) -> str:
    """Copy ``source`` to ``dest`` with the online backup API. Returns ``ok``."""
    source = Path(source)
    dest = Path(dest)
    _reject(source, dest, allow_data_dest=allow_data_dest)
    partial = dest.with_name(dest.name + ".partial")
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial.unlink(missing_ok=True)
    try:
        _backup_into(source, partial, pages=pages, sleep_s=sleep_s, busy_timeout_ms=busy_timeout_ms)
        status = quick_check(partial)
        if status != "ok":
            raise QuickCheckFailed(status)
        partial.replace(dest)
        return status
    except Exception:
        partial.unlink(missing_ok=True)
        for suffix in ("-wal", "-shm"):
            Path(str(partial) + suffix).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("sources", nargs="+", type=Path, help="SQLite database files")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--dest-dir",
        type=Path,
        help="Directory for timestamped <stem>-YYYYMMDDTHHMMSSZ.db files",
    )
    group.add_argument("--dest", type=Path, help="Exact output path for one source")
    parser.add_argument(
        "--allow-data-dest",
        action="store_true",
        help="Permit a destination inside a data/ directory",
    )
    parser.add_argument("--pages", type=int, default=200, help="Pages copied per backup step")
    parser.add_argument("--sleep", type=float, default=0.02, help="Seconds to yield between steps")
    parser.add_argument("--when", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    when = _parse_when(args.when)
    try:
        if args.dest is not None:
            if len(args.sources) != 1:
                raise BackupRefused("--dest accepts exactly one source database")
            backup_database(
                args.sources[0],
                args.dest,
                pages=args.pages,
                sleep_s=args.sleep,
                allow_data_dest=args.allow_data_dest,
            )
            print(args.dest)
        else:
            for source in args.sources:
                dest = Path(args.dest_dir) / timestamped_name(source, when)
                backup_database(
                    source,
                    dest,
                    pages=args.pages,
                    sleep_s=args.sleep,
                    allow_data_dest=args.allow_data_dest,
                )
                print(dest)
    except BackupRefused as exc:
        print(exc, file=sys.stderr)
        return 2
    except (QuickCheckFailed, sqlite3.Error) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


def _uri(path: Path, *, ro: bool) -> str:
    quoted = quote(path.resolve().as_posix(), safe="/:")
    if ro:
        return f"file:{quoted}?mode=ro"
    return f"file:{quoted}"


def _is_sidecar(path: Path) -> bool:
    name = path.name
    return name.endswith("-wal") or name.endswith("-shm")


def _inside_data(path: Path) -> bool:
    return "data" in path.resolve().parts


def _reject(source: Path, dest: Path, *, allow_data_dest: bool) -> None:
    if _is_sidecar(source) or _is_sidecar(dest):
        raise BackupRefused(f"refusing WAL or SHM sidecar: {source}")
    if not allow_data_dest and _inside_data(dest):
        raise BackupRefused(
            f"refusing destination inside data/ ({dest}); pass --allow-data-dest to override"
        )
    if source.resolve() == dest.resolve():
        raise BackupRefused("source and destination are the same file")
    if not source.is_file():
        raise BackupRefused(f"source database does not exist: {source}")
    if dest.exists():
        raise BackupRefused(f"refusing to overwrite existing backup: {dest}")


def _backup_into(
    source: Path,
    partial: Path,
    *,
    pages: int,
    sleep_s: float,
    busy_timeout_ms: int,
) -> None:
    src = sqlite3.connect(_uri(source, ro=True), uri=True)
    dst = sqlite3.connect(partial)
    try:
        src.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
        src.backup(dst, pages=int(pages), sleep=float(sleep_s))
        dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
        dst.commit()
    finally:
        dst.close()
        src.close()
    if not mode or str(mode[0]).lower() != "delete":
        raise QuickCheckFailed(f"destination journal_mode={mode}")
    for suffix in ("-wal", "-shm"):
        Path(str(partial) + suffix).unlink(missing_ok=True)


def _parse_when(text: str | None) -> datetime:
    if not text:
        return datetime.now(timezone.utc)
    return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


if __name__ == "__main__":
    sys.exit(main())
