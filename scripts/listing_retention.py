"""Drop poll listing files older than two days, and checkpoint WAL when idle.

Poll JSON under ``listings/poll/`` is scratch. After a successful merge the
rows live in ``jobs.db``. Keeping every file fills the SD card. Two days of
raw files stay for debugging. A passive checkpoint does not wait on readers
or other writers; a busy database is left alone.
"""

from __future__ import annotations

import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

_POLL_DATE_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})-")


def _poll_name_day(name: str) -> date | None:
    m = _POLL_DATE_PREFIX.match(name)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _skip_stat_for_young_poll_name(name: str, *, today: date) -> bool:
    """True when filename embeds today or yesterday — no stat/delete by retention."""
    file_day = _poll_name_day(name)
    if file_day is None:
        return False
    return file_day >= today - timedelta(days=1)

_DEFAULT_KEEP_S = 2 * 24 * 3600
_DEFAULT_BATCH = 4000


def listing_keep_s(explicit: float | None = None) -> float:
    if explicit is not None:
        return max(0.0, float(explicit))
    raw = (os.environ.get("JOBHUNTER_LISTING_KEEP_S") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return float(_DEFAULT_KEEP_S)


def prune_old_poll_listings(
    root: Path,
    *,
    now: float | None = None,
    keep_s: float | None = None,
    max_files: int = _DEFAULT_BATCH,
    protect: set[str] | None = None,
    descend: bool = True,
) -> dict[str, Any]:
    """Unlink regular files under ``root`` with mtime older than ``keep_s``.

    Stops after ``max_files`` so one idle tick cannot pin the SD card.
    ``capped`` is true when more old files may remain. In-flight paths in
    ``protect`` are skipped. Young files (the current poll day) stay.
    ``descend=False`` unlinks only files directly in ``root`` (not ``poll/``).
    """
    now_ts = time.time() if now is None else float(now)
    cutoff = now_ts - listing_keep_s(keep_s)
    keep_paths = {str(p) for p in (protect or set())}
    try:
        batch = max(1, int(max_files))
    except (TypeError, ValueError):
        batch = _DEFAULT_BATCH
    deleted = 0
    bytes_freed = 0
    scanned = 0
    skipped_young_names = 0
    root = Path(root)
    today = datetime.fromtimestamp(now_ts).date()
    summary: dict[str, Any] = {
        "deleted": 0,
        "bytes": 0,
        "scanned": 0,
        "skipped_young_names": 0,
        "stats": 0,
        "capped": False,
        "root": str(root),
    }
    if not root.is_dir():
        return summary
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            iterator = os.scandir(current)
        except OSError:
            continue
        with iterator:
            for entry in iterator:
                scanned += 1
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if descend:
                            stack.append(Path(entry.path))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    if entry.path in keep_paths:
                        continue
                    if _skip_stat_for_young_poll_name(entry.name, today=today):
                        skipped_young_names += 1
                        continue
                    summary["stats"] = int(summary.get("stats") or 0) + 1
                    st = entry.stat(follow_symlinks=False)
                    if st.st_mtime >= cutoff:
                        continue
                    os.unlink(entry.path)
                    deleted += 1
                    bytes_freed += int(st.st_size)
                    if deleted >= batch:
                        summary.update(
                            {
                                "deleted": deleted,
                                "bytes": bytes_freed,
                                "scanned": scanned,
                                "skipped_young_names": skipped_young_names,
                                "capped": True,
                            }
                        )
                        return summary
                except OSError:
                    continue
    summary.update(
        {
            "deleted": deleted,
            "bytes": bytes_freed,
            "scanned": scanned,
            "skipped_young_names": skipped_young_names,
            "capped": False,
        }
    )
    return summary


def _wal_file_bytes(db: Path) -> int:
    wal = Path(str(db) + "-wal")
    try:
        return int(wal.stat().st_size)
    except OSError:
        return 0


def passive_checkpoint_jobs_db(path: Path | None = None) -> dict[str, Any]:
    """``PRAGMA wal_checkpoint(PASSIVE)`` with a short busy timeout.

    Passive mode checkpoints frames it can without blocking other connections.
    Returns ``busy=1`` when a writer holds the database; that is not a failure.

    ``journal_size_limit`` on the write connection truncates the file after a
    reset. If the file is still over that cap and nobody holds the database,
    one ``TRUNCATE`` checkpoint reclaims the high-water mark. A 400ms busy
    timeout gives up instead of stalling poll.
    """
    try:
        import jobs_db
    except ImportError:
        return {"ok": False, "error": "jobs_db unavailable"}
    db = Path(path) if path is not None else jobs_db.get_db_path()
    before = _wal_file_bytes(db)
    try:
        limit = int(jobs_db.wal_journal_size_limit())
        with jobs_db.connect(db) as conn:
            conn.execute("PRAGMA busy_timeout=400")
            row = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            after = _wal_file_bytes(db)
            busy = 0
            if row is not None:
                try:
                    busy = int(row[0])
                except (TypeError, ValueError, IndexError):
                    busy = 0
            if after > limit and busy == 0:
                row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                after = _wal_file_bytes(db)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200], "wal_before": before}
    if row is None:
        return {"ok": True, "wal_before": before, "wal_after": after}
    try:
        busy, log_frames, checkpointed = int(row[0]), int(row[1]), int(row[2])
    except (TypeError, ValueError, IndexError):
        return {
            "ok": True,
            "raw": str(row)[:120],
            "wal_before": before,
            "wal_after": after,
        }
    return {
        "ok": True,
        "busy": busy,
        "log": log_frames,
        "checkpointed": checkpointed,
        "wal_before": before,
        "wal_after": after,
    }
