"""Stamp-only jobs list helpers for GET /api/jobs.

LAW: never open resumes/<id>/jd_full.txt and never re-parse salary / YOE /
work_mode / clearance from JD text on this path. Persist + background
backfill stamp jobs.json; detail and /api/jobs/search may read jd_full.
"""
from __future__ import annotations

import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
from jd_quality import looks_truncated_jd, preview_points_to_jd_full  # noqa: E402


_jobs_list_cache_lock = threading.Lock()
_jobs_list_build_lock = threading.Lock()
_jobs_list_cache: dict[str, Any] = {
    "mtime": None,
    "revision": None,
    "body_bytes": None,
    "etag": None,
    "fill_hold": None,
}


def invalidate_jobs_list_cache(cache: dict | None = None, lock: threading.Lock | None = None) -> None:
    target = cache if cache is not None else _jobs_list_cache
    with lock or _jobs_list_cache_lock:
        target.update(
            {
                "mtime": None,
                "revision": None,
                "body_bytes": None,
                "etag": None,
                "fill_hold": None,
            }
        )


def slim_job_for_list(
    job: dict,
    *,
    resolve_resume_file: Callable[[dict], Path | None] | None = None,
    conventional_resume_filename: Callable[[dict], str] | None = None,
    root: Path | None = None,
) -> dict:
    """List payloads omit JD bodies — stamps from jobs.json only."""
    out = {
        k: v
        for k, v in job.items()
        if k not in ("job_description", "timeline")
    }
    preview = (job.get("job_description") or "").strip()
    has_desc = bool(preview)
    out["has_description"] = has_desc
    stamped_incomplete = job.get("jd_incomplete")
    if has_desc:
        # Preview is often a 500-char trim of a complete jd_full. Never OR
        # looks_truncated_jd(preview) over a False stamp when the preview
        # points at jd_full — that misclassified nearly every complete JD.
        # Still catch stale False stamps when the *entire* body is a thin intro
        # (no jd_full pointer suffix).
        if isinstance(stamped_incomplete, bool):
            if stamped_incomplete:
                out["jd_incomplete"] = True
            elif preview_points_to_jd_full(preview):
                out["jd_incomplete"] = False
            else:
                out["jd_incomplete"] = looks_truncated_jd(preview)
        else:
            out["jd_incomplete"] = (
                False
                if preview_points_to_jd_full(preview)
                else looks_truncated_jd(preview)
            )
    elif isinstance(stamped_incomplete, bool):
        out["jd_incomplete"] = stamped_incomplete
    else:
        out["jd_incomplete"] = True

    if job.get("resume_on_disk") and resolve_resume_file is not None:
        disk = resolve_resume_file(job)
        resume_on_disk = disk is not None
    else:
        disk = None
        resume_on_disk = False
    out["resume_on_disk"] = resume_on_disk
    out["resume_display_name"] = (
        conventional_resume_filename(job)
        if resume_on_disk and conventional_resume_filename is not None
        else None
    )
    if not resume_on_disk:
        out["resume_path"] = None
    elif disk is not None and root is not None:
        try:
            out["resume_path"] = str(disk.relative_to(root))
        except ValueError:
            out["resume_path"] = str(disk)
    elif job.get("resume_path"):
        out["resume_path"] = job.get("resume_path")
    return out


def jobs_list_response(
    data: dict,
    *,
    fill_hold: bool,
    remember_runtime: Callable[[dict], None] | None = None,
    slim: Callable[[dict], dict] | None = None,
) -> dict:
    jobs = data.get("jobs") or []
    slim_fn = slim or (lambda j: slim_job_for_list(j))
    out_jobs = []
    for job in jobs:
        if remember_runtime is not None:
            remember_runtime(job)
        out_jobs.append(slim_fn(job))
    return {
        "jobs": out_jobs,
        "fill_hold_active": bool(fill_hold),
        "revision": int(data.get("revision") or 0),
    }


def _cache_hit(
    target: dict[str, Any],
    *,
    mtime: int,
    revision: int | None,
    fill_hold: bool,
    use_revision_key: bool,
) -> tuple[bytes, str] | None:
    cached_body = target.get("body_bytes")
    if cached_body is None or target.get("fill_hold") != fill_hold:
        return None
    if use_revision_key:
        if revision is not None and target.get("revision") == revision:
            return cached_body, str(target["etag"])
        return None
    if target.get("mtime") == mtime:
        return cached_body, str(target["etag"])
    return None


def cached_jobs_list_response(
    *,
    jobs_file: Path,
    read_jobs: Callable[[], dict],
    fill_hold_active: Callable[[], bool],
    build_response: Callable[[dict, bool], dict],
    cache: dict | None = None,
    lock: threading.Lock | None = None,
    read_jobs_nonblocking: Callable[[], dict | None] | None = None,
    get_revision: Callable[[], int] | None = None,
) -> tuple[bytes, str]:
    """Build or reuse the slim /api/jobs body. Never takes a global jobs lock.

    Cache key is store ``revision`` + fill-hold verdict (mtime is kept for
    TOCTOU retry and JSON-mode fast hits). SQLite WAL commits often leave
    ``jobs.db`` mtime unchanged, so revision is the reliable stamp for list
    freshness.

    When ``get_revision`` is provided (SQLite), a cache hit avoids
    ``read_jobs()`` entirely — critical for 7k+ job pollers.

    ``read_jobs_nonblocking`` returns None when a writer holds the jobs lock.
    A discovery merge holds that lock for minutes (it fetches a JD per job)
    *and* bumps the store's mtime on every write, so the mtime cache key
    misses on every poll — which used to make the list endpoint block for the
    entire merge. Serving the previous body is strictly better than hanging:
    the next poll after the writer finishes refreshes it.

    ``fill_hold_active()`` runs on every call *before* the cache-hit check.
    Keep that callback cheap (process-snapshot + ~15s memo). Windows CIM
    process listing is multi-second if uncached.
    """
    target = cache if cache is not None else _jobs_list_cache
    cache_lock = lock or _jobs_list_cache_lock
    use_revision_key = get_revision is not None
    last_data: dict | None = None
    last_mtime = -1
    fill_hold = fill_hold_active()

    def _stale_body() -> tuple[bytes, str] | None:
        with cache_lock:
            body = target.get("body_bytes")
            etag = target.get("etag")
        return (body, str(etag)) if body is not None and etag else None

    for _attempt in range(2):
        try:
            mtime = jobs_file.stat().st_mtime_ns
        except OSError:
            mtime = -1

        revision_hint = get_revision() if get_revision is not None else None
        with cache_lock:
            hit = _cache_hit(
                target,
                mtime=mtime,
                revision=revision_hint,
                fill_hold=fill_hold,
                use_revision_key=use_revision_key,
            )
            if hit is not None:
                return hit

        with _jobs_list_build_lock:
            with cache_lock:
                hit = _cache_hit(
                    target,
                    mtime=mtime,
                    revision=revision_hint,
                    fill_hold=fill_hold,
                    use_revision_key=use_revision_key,
                )
                if hit is not None:
                    return hit

            data = None
            if read_jobs_nonblocking is not None:
                data = read_jobs_nonblocking()
                if data is None:
                    # A writer holds the jobs lock. Serve what we already have
                    # rather than blocking the UI for the length of the write.
                    stale = _stale_body()
                    if stale is not None:
                        return stale
            if data is None:
                data = read_jobs()  # cold cache — nothing to serve but a wait
            revision = int(data.get("revision") or 0)
            last_data = data
            last_mtime = mtime
            try:
                mtime_after = jobs_file.stat().st_mtime_ns
            except OSError:
                mtime_after = -1
            if mtime_after != mtime:
                # Writer landed mid-read — retry with a fresh snapshot.
                continue

            body = json.dumps(
                build_response(data, fill_hold), separators=(",", ":")
            ).encode()
            etag = f'"{mtime:x}-{revision:x}-{1 if fill_hold else 0}"'
            with cache_lock:
                hit = _cache_hit(
                    target,
                    mtime=mtime,
                    revision=revision,
                    fill_hold=fill_hold,
                    use_revision_key=use_revision_key,
                )
                if hit is not None:
                    return hit
                target.update(
                    {
                        "mtime": mtime,
                        "revision": revision,
                        "body_bytes": body,
                        "etag": etag,
                        "fill_hold": fill_hold,
                    }
                )
            return body, etag

    # Unstable mtime after retry (a writer is actively landing rows): return a
    # correct body for this request without poisoning the cache under a
    # mismatched key. Prefer the snapshot we already read over another
    # potentially blocking one.
    data = last_data
    if data is None and read_jobs_nonblocking is not None:
        data = read_jobs_nonblocking()
        if data is None:
            stale = _stale_body()
            if stale is not None:
                return stale
    if data is None:
        data = read_jobs()
    revision = int(data.get("revision") or 0)
    body = json.dumps(
        build_response(data, fill_hold), separators=(",", ":")
    ).encode()
    etag = f'"{last_mtime:x}-{revision:x}-{1 if fill_hold else 0}"'
    return body, etag
