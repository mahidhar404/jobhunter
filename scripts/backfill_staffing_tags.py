#!/usr/bin/env python3
"""Backfill staffing_agency (and related stamp tags) on existing jobs.

Re-runs ``stamp_clearance_us_person_tags`` so company-name and JD heuristics
apply to jobs ingested before detection improved. Idempotent. Uses jobs_lock.

Usage:
  python3 scripts/backfill_staffing_tags.py
  python3 scripts/backfill_staffing_tags.py --dry-run
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import jobs_lock  # noqa: E402
from discovery_filters import stamp_clearance_us_person_tags  # noqa: E402
from jobs_lock import locked_jobs_for_write  # noqa: E402


def _job_description(job: dict) -> str:
    desc = job.get("job_description") or job.get("description") or ""
    if desc:
        return desc
    job_id = job.get("id")
    if not job_id:
        return ""
    jd_path = ROOT / "listings" / f"{job_id}.txt"
    if jd_path.is_file():
        return jd_path.read_text(encoding="utf-8", errors="replace")
    return ""


def backfill_staffing_tags(*, dry_run: bool = False) -> dict[str, int | list[str]]:
    changed = 0
    staffing_new = 0
    examples: list[str] = []
    total = 0
    now = datetime.now(timezone.utc).isoformat()

    with locked_jobs_for_write() as data:
        jobs = data.get("jobs") or []
        total = len(jobs) if isinstance(jobs, list) else 0
        for job in jobs:
            if not isinstance(job, dict):
                continue
            if job.get("status") != "discovered":
                continue
            desc = _job_description(job)
            tags = stamp_clearance_us_person_tags(
                title=job.get("title"),
                company=job.get("company"),
                location=job.get("location"),
                description=desc,
                url=job.get("apply_url") or job.get("job_url"),
                job_type=job.get("job_type"),
            )
            prev_staffing = bool(job.get("staffing_agency"))
            prev = (
                job.get("clearance"),
                job.get("us_person"),
                prev_staffing,
                job.get("c2c"),
                job.get("visa_sponsorship"),
            )
            new = (
                tags["clearance"],
                tags["us_person"],
                tags["staffing_agency"],
                tags["c2c"],
                tags.get("visa_sponsorship"),
            )
            if prev == new:
                continue
            changed += 1
            if tags["staffing_agency"] and not prev_staffing:
                staffing_new += 1
                if len(examples) < 12:
                    examples.append(
                        f"{job.get('company')} — {job.get('title', '')[:60]}"
                    )
            if dry_run:
                continue
            job["clearance"] = tags["clearance"]
            job["us_person"] = tags["us_person"]
            job["staffing_agency"] = tags["staffing_agency"]
            job["c2c"] = tags["c2c"]
            job["visa_sponsorship"] = tags.get("visa_sponsorship")
            job["updated_at"] = now

    return {
        "total": total,
        "changed": changed,
        "staffing_new": staffing_new,
        "examples": examples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report counts without writing jobs.json",
    )
    args = parser.parse_args()
    stats = backfill_staffing_tags(dry_run=args.dry_run)
    mode = "dry-run" if args.dry_run else "write"
    print(
        f"staffing tag backfill ({mode}): scanned={stats['total']} "
        f"changed={stats['changed']} staffing_new={stats['staffing_new']}"
    )
    for line in stats["examples"]:
        print(f"  + {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
