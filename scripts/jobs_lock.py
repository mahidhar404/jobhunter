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

import json
import os
import shutil
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from jobhunter.platform.lock import (  # noqa: E402
    LOCK_EX,
    LOCK_SH,
    LOCK_UN,
    _ensure_lock_byte,
    flock,
)

JOBS_FILE = Path(__file__).parent.parent / "jobs.json"
LOCK_FILE = JOBS_FILE.with_suffix(".json.lock")


def _jobs_lock_path() -> Path:
    """Lock beside the current ``JOBS_FILE`` (tests may rebind the global)."""
    return Path(JOBS_FILE).with_suffix(".json.lock")
_AUTO_BACKUP_KEEP = 5
# Refuse snapshot writes that empty or halve a non-trivial on-disk list
# unless the caller opts into an intentional purge (empty-deleted).
_COLLAPSE_MIN_ON_DISK = 10
_COLLAPSE_RATIO = 0.5

# Optional JSON export after DB writes (set JOBS_JSON_EXPORT=1).
# Leave OFF in prod WSL (HOT Discover/poll) — dual-write thrash; use CLI export.
_EXPORT_ENV = "JOBS_JSON_EXPORT"
_export_warned = False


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
    """Best-effort export DB → jobs.json when JOBS_JSON_EXPORT is truthy.

    Prod WSL dashboard must leave this OFF (dual-write thrash during HOT).
    Use ``jobs_db export`` CLI for intentional backups.
    """
    global _export_warned
    flag = (os.environ.get(_EXPORT_ENV) or "").strip().lower()
    if flag not in ("1", "true", "yes", "on"):
        return
    if not _export_warned:
        print(
            "warn: JOBS_JSON_EXPORT is on — DB writes also rewrite jobs.json "
            "(avoid during HOT Discover/poll; prefer jobs_db export CLI)",
            flush=True,
        )
        _export_warned = True
    try:
        _jobs_db().export_to_jobs_json(JOBS_FILE)
    except OSError:
        pass


def _release_full_store_rmw(data: dict | None) -> None:
    """Drop the in-memory 5k-job list ASAP so Discover/write peaks can fall back.

    ``locked_jobs_for_write`` must hydrate once for identity-aware batch
    ingest, but callers (and the dashboard snapshot pin) must not keep that
    graph alive after the write commits.
    """
    if isinstance(data, dict):
        jobs = data.get("jobs")
        if isinstance(jobs, list):
            jobs.clear()
        data.pop("jobs", None)
    try:
        import sys

        # Prefer the live dashboard process (adopted helpers share server globals).
        for mod_name in ("__main__", "dashboard.server", "server"):
            mod = sys.modules.get(mod_name)
            drop = getattr(mod, "_drop_jobs_snapshot", None) if mod else None
            if callable(drop):
                drop(collect=True)
                return
    except Exception:
        pass
    try:
        import gc

        gc.collect()
    except Exception:
        pass


@contextmanager
def locked_job_for_write(job_id: str):
    """Single-row RMW — SQLite never hydrates the full store.

    Yields the job dict (or ``None`` if missing). Mutate in place; upserts on
    clean exit when the payload changed. JSON-store fallback uses the full
    ``locked_jobs_for_write`` path (tests / non-prod only).
    """
    jid = str(job_id or "").strip()
    if not jid:
        yield None
        return
    if use_jobs_db():
        jdb = _jobs_db()
        if not jdb.db_file_exists():
            jdb.init_db()
        with jdb.write_serial():
            job = jdb.get_job(jid)
            if job is None:
                yield None
                return
            before = jdb.fingerprint_jobs([job]).get(jid)
            yield job
            if not isinstance(job, dict):
                return
            # Guard against callers swapping the id mid-yield.
            if str(job.get("id") or "").strip() != jid:
                job["id"] = jid
            after = jdb.fingerprint_jobs([job]).get(jid)
            if after != before:
                jdb.upsert_job(job)
        maybe_export_jobs_json()
        return

    with locked_jobs_for_write() as data:
        job = next(
            (
                j
                for j in (data.get("jobs") or [])
                if isinstance(j, dict) and str(j.get("id") or "") == jid
            ),
            None,
        )
        yield job


@contextmanager
def locked_jobs_for_write(*, allow_purge: bool = False):
    """Exclusive lock for a read-modify-write.

    Yields the parsed {\"jobs\": [...], \"revision\": N} dict — mutate it in
    place; it's written back automatically on a clean exit (not written
    back if the block raises).

    SQLite mode: BEGIN IMMEDIATE + diff upsert/delete (no full JSON rewrite).
    JSON mode: fcntl.flock + atomic jobs.json replace.

    Prefer ``locked_job_for_write(job_id)`` for per-job Discover/tag/prune
    steps so the dashboard does not keep a 5.7k-job snapshot in RAM.
    """
    data: dict | None = None
    if use_jobs_db():
        jdb = _jobs_db()
        # Ensure schema exists when JOBS_STORE=sqlite with empty file.
        if not jdb.db_file_exists():
            jdb.init_db()
        # Read + mutate outside BEGIN IMMEDIATE; apply_rmw_diff holds the write
        # lock only for the short upsert/delete window (avoids blocking GET /
        # delete pollers for the whole caller yield, including subprocess gaps).
        try:
            with jdb.write_serial():
                data = jdb.load_all_as_dict()
                on_disk_n = len(data.get("jobs") or [])
                before = jdb.fingerprint_jobs(data["jobs"])
                yield data
                refuse_jobs_collapse(
                    on_disk_n, jobs_list_count(data), allow_purge=allow_purge
                )
                after_jobs = (
                    data.get("jobs") if isinstance(data.get("jobs"), list) else []
                )
                after_fp = jdb.fingerprint_jobs(after_jobs)
                if after_fp != before:
                    result = jdb.apply_rmw_diff(
                        before, after_jobs, allow_purge=allow_purge
                    )
                    data["revision"] = result["revision"]
            maybe_export_jobs_json()
        finally:
            _release_full_store_rmw(data)
        return

    lock_path = _jobs_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)
    with open(lock_path, "r+") as lockfile:
        _ensure_lock_byte(lockfile)
        flock(lockfile, LOCK_EX)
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
            flock(lockfile, LOCK_UN)
            _release_full_store_rmw(data)


@contextmanager
def locked_jobs_for_read():
    """Shared lock for a read-only pass.

    SQLite mode: snapshot via load_all_as_dict (WAL readers don't block
    writers for long). JSON mode: shared flock so readers never observe
    a half-written file.
    """
    if use_jobs_db():
        yield _jobs_db().load_all_as_dict(readonly=True)
        return

    lock_path = _jobs_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)
    with open(lock_path, "r+") as lockfile:
        _ensure_lock_byte(lockfile)
        flock(lockfile, LOCK_SH)
        try:
            if not JOBS_FILE.exists():
                yield {"jobs": []}
            else:
                yield json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        finally:
            flock(lockfile, LOCK_UN)
