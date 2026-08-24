#!/usr/bin/env python3
"""Shared jobs store locking — JSON flock and/or SQLite transactions.

When ``jobs_db.use_jobs_db()`` is true (JOBS_STORE=sqlite, or auto +
populated ``data/jobs.db``), read/write helpers go through SQLite WAL
transactions instead of rewriting monolithic jobs.json.

Legacy JSON path (fcntl.flock on jobs.json.lock) remains the fallback and
is always available for export/backup.

Why this exists: update_job.py and write_discovered_jobs.py each do a
read / mutate / write round trip as a separate OS process. Two of those
overlapping is a real race on a single JSON file. SQLite gives
row-level-friendly short transactions; the flock path still serializes
JSON writers safely.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

JOBS_FILE = Path(__file__).parent.parent / "jobs.json"
LOCK_FILE = JOBS_FILE.with_suffix(".json.lock")
_AUTO_BACKUP_KEEP = 5
# Refuse snapshot writes that empty or halve a non-trivial on-disk list
# unless the caller opts into an intentional purge (empty-deleted).
_COLLAPSE_MIN_ON_DISK = 10
_COLLAPSE_RATIO = 0.5

# Optional JSON export after DB writes (set JOBS_JSON_EXPORT=1).
_EXPORT_ENV = "JOBS_JSON_EXPORT"


class JobsWriteRefused(RuntimeError):
    """Raised when a write would empty or collapse jobs.json unsafely."""


def backup_jobs_file() -> None:
    """Snapshot jobs.json before a destructive write (best-effort)."""
    if not JOBS_FILE.is_file():
        return
    try:
        if JOBS_FILE.stat().st_size <= 0:
            return
    except OSError:
        return
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    bak = JOBS_FILE.with_name(f"jobs.json.bak-auto-{ts}")
    try:
        shutil.copy2(JOBS_FILE, bak)
    except OSError:
        return
    backups = sorted(
        JOBS_FILE.parent.glob("jobs.json.bak-auto-*"),
        key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        reverse=True,
    )
    for old in backups[_AUTO_BACKUP_KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass


def jobs_list_count(data: dict | None) -> int:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return len(jobs) if isinstance(jobs, list) else 0


def refuse_jobs_collapse(
    on_disk_n: int,
    new_n: int,
    *,
    allow_purge: bool = False,
) -> None:
    """Raise JobsWriteRefused when new_n empties or collapses on-disk jobs.

    Corrupt reads that yield [] must not be silently written back over a
    populated jobs.json. Intentional bulk purges (empty-deleted) pass
    allow_purge=True.
    """
    if allow_purge:
        return
    if on_disk_n <= 0:
        return
    if new_n <= 0:
        raise JobsWriteRefused(
            f"refusing to write empty jobs list over {on_disk_n} on-disk job(s); "
            "pass allow_purge=True for an intentional purge"
        )
    if (
        on_disk_n >= _COLLAPSE_MIN_ON_DISK
        and new_n < on_disk_n * _COLLAPSE_RATIO
    ):
        raise JobsWriteRefused(
            f"refusing to collapse jobs {on_disk_n} → {new_n}; "
            "pass allow_purge=True for an intentional purge"
        )


def _read_jobs_unlocked() -> dict:
    if not JOBS_FILE.exists():
        return {"jobs": []}
    try:
        data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise JobsWriteRefused(
            f"refusing to write over unreadable jobs.json ({e})"
        ) from e
    if not isinstance(data, dict):
        raise JobsWriteRefused("refusing to write over non-object jobs.json")
    if not isinstance(data.get("jobs"), list):
        data["jobs"] = []
    return data


def _write_jobs_atomic(data: dict) -> None:
    """Write via temp file + os.replace so readers never see a truncated
    jobs.json (a plain write_text truncates in place; a crash mid-write
    would leave an unparseable file behind)."""
    tmp = JOBS_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(
            json.dumps(data, separators=(",", ":")), encoding="utf-8"
        )
        os.replace(tmp, JOBS_FILE)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _jobs_db():
    """Lazy import so tests can stub either module independently."""
    import jobs_db

    return jobs_db


def use_jobs_db() -> bool:
    return _jobs_db().use_jobs_db()


def maybe_export_jobs_json() -> None:
    """Best-effort export DB → jobs.json when JOBS_JSON_EXPORT is truthy."""
    flag = (os.environ.get(_EXPORT_ENV) or "").strip().lower()
    if flag not in ("1", "true", "yes", "on"):
        return
    try:
        _jobs_db().export_to_jobs_json(JOBS_FILE)
    except OSError:
        pass


@contextmanager
def locked_jobs_for_write(*, allow_purge: bool = False):
    """Exclusive lock for a read-modify-write.

    Yields the parsed {\"jobs\": [...], \"revision\": N} dict — mutate it in
    place; it's written back automatically on a clean exit (not written
    back if the block raises).

    SQLite mode: BEGIN IMMEDIATE + diff upsert/delete (no full JSON rewrite).
    JSON mode: fcntl.flock + atomic jobs.json replace.
    """
    if use_jobs_db():
        jdb = _jobs_db()
        # Ensure schema exists when JOBS_STORE=sqlite with empty file.
        if not jdb.db_file_exists():
            jdb.init_db()
        with jdb.transaction() as conn:
            # Hold SQLite write lock for the whole mutate window so concurrent
            # RMW callers serialize the same way flock did for JSON.
            revision = int(jdb.get_meta(conn, "revision", "0") or 0)
            rows = conn.execute(
                "SELECT payload_json FROM jobs ORDER BY created_at DESC, id ASC"
            ).fetchall()
            jobs = [jdb._payload_from_row(r) for r in rows]
            data = {"jobs": jobs, "revision": revision}
            on_disk_n = len(jobs)
            before = jdb.fingerprint_jobs(jobs)
            yield data
            refuse_jobs_collapse(
                on_disk_n, jobs_list_count(data), allow_purge=allow_purge
            )
            after_jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
            after_fp = jdb.fingerprint_jobs(after_jobs)
            if after_fp == before:
                return
            # Apply diff on the same connection (already in a transaction).
            to_upsert = [
                j
                for j in after_jobs
                if j.get("id") and before.get(str(j["id"])) != after_fp.get(str(j["id"]))
            ]
            to_delete = sorted(set(before) - set(after_fp))
            if to_upsert:
                conn.executemany(
                    jdb._UPSERT_SQL,
                    [jdb._row_tuple(j) for j in to_upsert],
                )
            for i in range(0, len(to_delete), 400):
                chunk = to_delete[i : i + 400]
                if not chunk:
                    continue
                placeholders = ",".join("?" * len(chunk))
                conn.execute(
                    f"DELETE FROM jobs WHERE id IN ({placeholders})",
                    chunk,
                )
            new_rev = jdb.bump_revision(conn)
            data["revision"] = new_rev
        maybe_export_jobs_json()
        return

    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        fcntl.flock(lockfile, fcntl.LOCK_EX)
        try:
            data = _read_jobs_unlocked()
            on_disk_n = jobs_list_count(data)
            before = json.dumps(data, sort_keys=True, separators=(",", ":"))
            yield data
            after = json.dumps(data, sort_keys=True, separators=(",", ":"))
            if after == before:
                return
            refuse_jobs_collapse(
                on_disk_n, jobs_list_count(data), allow_purge=allow_purge
            )
            backup_jobs_file()
            data["revision"] = int(data.get("revision") or 0) + 1
            _write_jobs_atomic(data)
        finally:
            fcntl.flock(lockfile, fcntl.LOCK_UN)


@contextmanager
def locked_jobs_for_read():
    """Shared lock for a read-only pass.

    SQLite mode: snapshot via load_all_as_dict (WAL readers don't block
    writers for long). JSON mode: shared flock so readers never observe
    a half-written file.
    """
    if use_jobs_db():
        yield _jobs_db().load_all_as_dict()
        return

    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        fcntl.flock(lockfile, fcntl.LOCK_SH)
        try:
            if not JOBS_FILE.exists():
                yield {"jobs": []}
            else:
                yield json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        finally:
            fcntl.flock(lockfile, fcntl.LOCK_UN)
