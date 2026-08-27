#!/usr/bin/env python3
"""Backfill salary + region stamps from jd_full via discovery_filters.

Finds jobs with resumes/<id>/jd_full.txt (or .md) where salary_min is
missing or region is empty/unknown, then re-stamps from full JD text.

Usage:
  .venv/bin/python scripts/backfill_salary_location_stamps.py [--dry-run] [--limit N]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESUMES_DIR = ROOT / "resumes"

sys.path.insert(0, str(ROOT / "scripts"))
from jobs_lock import locked_jobs_for_write  # noqa: E402
from discovery_filters import (  # noqa: E402
    detect_work_mode,
    detect_work_mode_fallback,
    extract_salary,
    extract_salary_fallback,
    extract_salary_with_source,
    region_for_job,
)


def _has_jd_full(job_id: str) -> bool:
    if not job_id:
        return False
    return any(
        (RESUMES_DIR / job_id / name).is_file()
        for name in ("jd_full.txt", "jd_full.md")
    )


def _jd_full_text(job_id: str) -> str:
    for name in ("jd_full.txt", "jd_full.md"):
        path = RESUMES_DIR / job_id / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                if text.strip():
                    return text
            except OSError:
                pass
    return ""


def needs_stamp(job: dict) -> bool:
    job_id = str(job.get("id") or "")
    if not _has_jd_full(job_id):
        return False
    region = str(job.get("region") or "").strip().lower()
    if job.get("salary_min") is None or region in ("", "unknown"):
        return True
    return False


def stamp_job(job: dict, full_text: str) -> dict[str, object]:
    title = job.get("title") or ""
    location = job.get("location") or ""
    changes: dict[str, object] = {}

    sal, _src = extract_salary_with_source(title=title, description=full_text)
    if job.get("salary_min") is None:
        if sal:
            changes["salary_min"] = sal.get("min")
            changes["salary_max"] = sal.get("max")
        elif job.get("salary_min_fallback") is None:
            sal_fb = extract_salary_fallback(title=title, description=full_text)
            if sal_fb:
                changes["salary_min_fallback"] = sal_fb.get("min")
                changes["salary_max_fallback"] = sal_fb.get("max")

    region = str(job.get("region") or "").strip().lower()
    if region in ("", "unknown"):
        new_region = region_for_job(
            title=title,
            location=location,
            description=full_text,
        )
        if new_region and new_region != "unknown":
            changes["region"] = new_region

    work_mode = detect_work_mode(
        title=title, location=location, description=full_text
    )
    wm_fb = detect_work_mode_fallback(
        title=title, location=location, description=full_text
    )
    if job.get("work_mode") in (None, "", "unknown") and work_mode != "unknown":
        changes["work_mode"] = work_mode
    if (
        job.get("work_mode_fallback") is None
        and work_mode == "unknown"
        and wm_fb != "unknown"
    ):
        changes["work_mode_fallback"] = wm_fb

    return changes


def run(*, dry_run: bool = False, limit: int | None = None) -> dict[str, int]:
    stats = {"scanned": 0, "candidates": 0, "updated": 0, "skipped": 0}
    with locked_jobs_for_write() as data:
        jobs = data.get("jobs") or []
        for job in jobs:
            if limit is not None and stats["updated"] >= limit:
                break
            stats["scanned"] += 1
            if not needs_stamp(job):
                continue
            stats["candidates"] += 1
            job_id = str(job.get("id") or "")
            full_text = _jd_full_text(job_id)
            if not full_text.strip():
                stats["skipped"] += 1
                continue
            changes = stamp_job(job, full_text)
            if not changes:
                stats["skipped"] += 1
                continue
            if dry_run:
                stats["updated"] += 1
                continue
            job.update(changes)
            job["updated_at"] = datetime.now(timezone.utc).isoformat()
            stats["updated"] += 1
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    stats = run(dry_run=args.dry_run, limit=args.limit)
    mode = "dry-run" if args.dry_run else "write"
    print(
        f"backfill_salary_location_stamps ({mode}): "
        f"scanned={stats['scanned']} candidates={stats['candidates']} "
        f"updated={stats['updated']} skipped={stats['skipped']}"
    )


if __name__ == "__main__":
    main()
