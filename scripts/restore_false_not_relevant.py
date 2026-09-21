#!/usr/bin/env python3
"""Restore jobs falsely pruned as ``not_relevant`` (Not AI/ML/data).

Re-evaluates deleted ``not_relevant`` rows with current
``listing_relevance.is_relevant_listing`` (title + JD). Restores keepers via
``locked_job_for_write`` + ``unblock_job`` — same shape as dashboard Restore.

Usage:
  .venv-win\\Scripts\\python.exe scripts/restore_false_not_relevant.py [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from blocked_urls import unblock_job  # noqa: E402
from jobs_lock import locked_job_for_write, locked_jobs_for_read  # noqa: E402
from listing_relevance import is_relevant_listing  # noqa: E402

RESUMES_DIR = ROOT / "resumes"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _job_description(job: dict) -> str:
    """Prefer jd_full.txt (canonical), then jobs preview — mirrors prune path."""
    job_id = str(job.get("id") or "")
    if job_id:
        for name in ("jd_full.txt", "jd_full.md"):
            path = RESUMES_DIR / job_id / name
            if path.is_file():
                try:
                    full = path.read_text(encoding="utf-8", errors="replace")
                    if full.strip():
                        return full
                except OSError:
                    pass
    return str(job.get("job_description") or job.get("description") or "")


def should_restore_not_relevant(job: dict) -> bool:
    if str(job.get("status") or "").strip().lower() != "deleted":
        return False
    if str(job.get("deleted_reason") or "").strip().lower() != "not_relevant":
        return False
    return is_relevant_listing(job.get("title"), _job_description(job))


def restore_job(job: dict) -> None:
    job["status"] = "discovered"
    job["status_detail"] = "Restored: false not_relevant prune (data/analytics title/JD)."
    job["updated_at"] = _now_iso()
    job.pop("deleted_at", None)
    job.pop("deleted_reason", None)
    job.pop("duplicate_of", None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List would-be restores without writing",
    )
    args = parser.parse_args(argv)

    candidates: list[tuple[str, str, str]] = []
    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            if not should_restore_not_relevant(job):
                continue
            candidates.append(
                (
                    str(job.get("id") or ""),
                    str(job.get("company") or ""),
                    str(job.get("title") or ""),
                )
            )

    restored: list[tuple[str, str, str]] = []
    to_unblock: list[dict] = []

    if args.dry_run:
        restored = candidates
    else:
        for jid, company, title in candidates:
            if not jid:
                continue
            with locked_job_for_write(jid) as job:
                if job is None or not should_restore_not_relevant(job):
                    continue
                restore_job(job)
                to_unblock.append(
                    {
                        "id": job.get("id"),
                        "apply_url": job.get("apply_url"),
                        "job_url": job.get("job_url"),
                        "alternate_urls": list(job.get("alternate_urls") or []),
                    }
                )
                restored.append((jid, company, title))

        for snap in to_unblock:
            try:
                unblock_job(snap)
            except Exception as e:
                print(f"warn: unblock_job failed for {snap.get('id')}: {e}")

    mode = "dry-run" if args.dry_run else "restored"
    print(f"{mode}={len(restored)}")
    for jid, company, title in restored:
        print(f"  - [{jid}] {company} | {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
