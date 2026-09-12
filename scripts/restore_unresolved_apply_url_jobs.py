#!/usr/bin/env python3
"""Undo deletions caused by the unresolved-apply-URL prune.

A job was tombstoned as ``unresolved_apply_url`` when its apply_url still
pointed at a host in ``AGGREGATOR_HOST_HINTS``. That list included this fork's
own India boards (naukri, internshala, cutshort, freshersworld, hirist,
foundit, shine) and several worldwide boards (remoteok, remotive, wellfound,
weworkremotely, himalayas, jobicy …), whose listing URL *is* the apply route.
So a perfectly good board-native posting looked "unresolved" and was deleted —
and ``block_deleted_job`` tombstoned its URL, so re-discovery skipped it
forever.

An unresolved apply URL is a reason to show a chip and offer "Resolve ATS",
never a reason to delete. ``unresolved_apply_url`` is out of
``DEFAULT_PRUNE_REASONS`` and the startup sweep is gated, so nothing re-prunes
these once restored.

Each candidate is re-checked against the content filters (management track,
clearance, excessive YOE, …) evaluated over every valid lane; anything that
fails for a real reason stays deleted. The ``unresolved_apply_url`` chip is
preserved so these remain easy to find and resolve by hand.

Usage:
  python3 restore_unresolved_apply_url_jobs.py [--dry-run]
"""
from __future__ import annotations

import argparse
import collections
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from discovery_filters import auto_delete_reason  # noqa: E402
from jobs_lock import locked_jobs_for_write  # noqa: E402

VALID_LANES = ("india", "worldwide")
TARGET_REASON = "unresolved_apply_url"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _host(job: dict) -> str:
    url = job.get("apply_url") or job.get("job_url") or ""
    try:
        return (urlparse(url).hostname or "").replace("www.", "")
    except Exception:  # noqa: BLE001
        return ""


def restore(*, dry_run: bool = False) -> dict:
    restored: list[dict] = []
    kept: collections.Counter = collections.Counter()
    hosts: collections.Counter = collections.Counter()

    with locked_jobs_for_write() as data:
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            if job.get("status") != "deleted":
                continue
            if job.get("deleted_reason") != TARGET_REASON:
                continue
            reason = auto_delete_reason(
                title=job.get("title"),
                location=job.get("location"),
                company=job.get("company"),
                description=job.get("job_description") or "",
                url=job.get("apply_url") or job.get("job_url"),
                job_type=job.get("job_type"),
                work_mode=job.get("work_mode"),
                regions=VALID_LANES,
            )
            if reason:
                kept[reason] += 1      # fails for a real reason — leave deleted
                continue
            hosts[_host(job) or "(none)"] += 1
            restored.append({
                "id": job.get("id"),
                "apply_url": job.get("apply_url"),
                "job_url": job.get("job_url"),
                "alternate_urls": list(job.get("alternate_urls") or []),
            })
            if dry_run:
                continue
            job["status"] = "discovered"
            job["status_detail"] = (
                "Restored — deleted only because its apply URL was still the "
                "board's own listing URL. Use Resolve ATS to upgrade it."
            )
            job["updated_at"] = _now()
            # Keep the chip: the apply URL genuinely is still unresolved.
            job["unresolved_apply_url"] = True
            for field in ("deleted_at", "deleted_reason"):
                job.pop(field, None)
        # On a dry run nothing was mutated, so the fingerprint is unchanged and
        # locked_jobs_for_write skips the write on its own.

    unblocked = 0
    if not dry_run:
        from blocked_urls import unblock_job
        for snap in restored:
            try:
                res = unblock_job(snap)
                if res.get("urls") or res.get("ids") or res.get("tombstones_removed"):
                    unblocked += 1
            except Exception as e:  # noqa: BLE001
                print(f"warn: unblock {snap.get('id')}: {e}")

    return {
        "restored": len(restored),
        "kept_deleted": dict(kept),
        "unblocked": unblocked,
        "by_host": hosts.most_common(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    res = restore(dry_run=args.dry_run)
    prefix = "would restore" if args.dry_run else "restored"
    print(f"{prefix} {res['restored']} job(s) deleted as {TARGET_REASON}")
    if res["kept_deleted"]:
        print("  staying deleted for a real reason:")
        for reason, n in sorted(res["kept_deleted"].items(), key=lambda kv: -kv[1]):
            print(f"    {reason:28s} {n}")
    if res["by_host"]:
        print("  by host:")
        for host, n in res["by_host"][:20]:
            print(f"    {host:28s} {n}")
    if not args.dry_run:
        print(f"  {res['unblocked']} URL tombstone(s) lifted")


if __name__ == "__main__":
    main()
