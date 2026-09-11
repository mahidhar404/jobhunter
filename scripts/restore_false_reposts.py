#!/usr/bin/env python3
"""Restore jobs deleted as aggregator-board false reposts.

Only undeletes ``deleted_reason=repost`` rows whose winner is a *different
company* and not the same ATS org (ashby:acme stays a real repost).
Does not touch user-deleted, recovered-no-url stubs, or permanent-prune
tombstones. Does not write blocked_urls for restored rows.

Usage:
  .venv-win\\Scripts\\python.exe scripts/restore_false_reposts.py [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_urls import collect_all_urls, normalize_url  # noqa: E402
from blocked_urls import load_blocked_id_set  # noqa: E402
from jobs_lock import locked_jobs_for_read, locked_jobs_for_write  # noqa: E402
from posting_identity import same_ats_org  # noqa: E402
from text_normalize import normalize_company  # noqa: E402
from write_discovered_jobs import is_recovered_stub  # noqa: E402


def _same_company(a: dict, b: dict) -> bool:
    na = normalize_company(a.get("company"))
    nb = normalize_company(b.get("company"))
    return bool(na and nb and na == nb)


def is_false_repost_victim(job: dict, winner: dict | None) -> bool:
    """True when a repost delete merged different companies (not same ATS org)."""
    if not isinstance(job, dict) or not isinstance(winner, dict):
        return False
    if str(job.get("status") or "").strip().lower() != "deleted":
        return False
    if str(job.get("deleted_reason") or "").strip().lower() != "repost":
        return False
    if is_recovered_stub(job):
        return False
    if _same_company(job, winner):
        return False
    if same_ats_org(job, winner):
        return False
    return True


def strip_folded_urls(winner: dict, loser: dict) -> None:
    """Remove loser-only URLs from winner so URL-overlap dedup cannot re-merge."""
    loser_keys = {
        normalize_url(u) for u in collect_all_urls(loser) if normalize_url(u)
    }
    if not loser_keys:
        return

    def _is_loser(u) -> bool:
        return bool(u) and normalize_url(u) in loser_keys

    for field in ("apply_url", "job_url", "source_url"):
        if _is_loser(winner.get(field)):
            winner[field] = None
    alts = [u for u in (winner.get("alternate_urls") or []) if not _is_loser(u)]
    winner["alternate_urls"] = alts
    if not winner.get("apply_url"):
        winner["apply_url"] = (
            winner.get("job_url")
            or (alts[0] if alts else "")
            or winner.get("source_url")
            or ""
        )


def restore_job(job: dict) -> None:
    job["status"] = "discovered"
    job.pop("deleted_reason", None)
    job.pop("deleted_at", None)
    job.pop("duplicate_of", None)
    job.pop("merged_from", None)
    job["status_detail"] = "Restored: false aggregator-board repost (different companies)."
    from datetime import datetime, timezone

    job["updated_at"] = datetime.now(timezone.utc).isoformat()


def classify_repost_jobs(jobs: list[dict], *, blocked_ids: set[str]) -> dict:
    by_id = {str(j.get("id")): j for j in jobs if isinstance(j, dict) and j.get("id")}
    restore: list[dict] = []
    leave: list[tuple[dict, str]] = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if str(job.get("status") or "").strip().lower() != "deleted":
            continue
        if str(job.get("deleted_reason") or "").strip().lower() != "repost":
            continue
        jid = str(job.get("id") or "")
        if jid and jid in blocked_ids:
            leave.append((job, "user_deleted_id"))
            continue
        if is_recovered_stub(job):
            leave.append((job, "recovered_no_url"))
            continue
        wid = str(job.get("duplicate_of") or job.get("merged_from") or "")
        winner = by_id.get(wid) if wid else None
        if winner is None:
            leave.append((job, "winner_missing"))
            continue
        if is_false_repost_victim(job, winner):
            restore.append(job)
        else:
            leave.append((job, "same_company_or_ats_org"))
    return {"restore": restore, "leave": leave, "by_id": by_id}


def apply_restores(jobs: list[dict], *, blocked_ids: set[str]) -> dict:
    classified = classify_repost_jobs(jobs, blocked_ids=blocked_ids)
    by_id = classified["by_id"]
    restored = 0
    for job in classified["restore"]:
        wid = str(job.get("duplicate_of") or job.get("merged_from") or "")
        winner = by_id.get(wid)
        if winner is not None:
            strip_folded_urls(winner, job)
        restore_job(job)
        restored += 1
    return {
        "restored": restored,
        "left_deleted": len(classified["leave"]),
        "leave_reasons": _count_reasons(classified["leave"]),
    }


def _count_reasons(leave: list[tuple[dict, str]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for _job, reason in leave:
        out[reason] = out.get(reason, 0) + 1
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    blocked_ids = load_blocked_id_set()
    if args.dry_run:
        with locked_jobs_for_read() as data:
            jobs = data.get("jobs") or []
            classified = classify_repost_jobs(jobs, blocked_ids=blocked_ids)
        print(
            f"dry-run restore={len(classified['restore'])} "
            f"left_deleted={len(classified['leave'])} "
            f"leave_reasons={_count_reasons(classified['leave'])}"
        )
        return 0
    with locked_jobs_for_write() as data:
        jobs = data.get("jobs") or []
        summary = apply_restores(jobs, blocked_ids=blocked_ids)
    print(
        f"restored={summary['restored']} left_deleted={summary['left_deleted']} "
        f"leave_reasons={summary['leave_reasons']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
