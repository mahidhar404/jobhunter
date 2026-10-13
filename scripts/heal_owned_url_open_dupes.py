#!/usr/bin/env python3
"""One-shot fold of Open jobs that share an owned URL.

Uses ``owned_job_urls`` so polluted foreign ATS sibling alternates do not
merge distinct requisitions. Soft-deletes losers as ``duplicate``, never
``repost``, and does not write blocked_urls.

Usage:
  .venv-win\\Scripts\\python.exe scripts/heal_owned_url_open_dupes.py [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_urls import normalize_url  # noqa: E402
from dedup_jobs import (  # noqa: E402
    _is_merged_away,
    fold_urls_into_winner,
    mark_loser_merged,
    now_iso,
    pick_winner,
)
from posting_identity import owned_job_urls  # noqa: E402

_OPENISH = frozenset({"discovered", "open", "new", "pending"})


def _is_openish(job: dict) -> bool:
    if not isinstance(job, dict) or _is_merged_away(job):
        return False
    return str(job.get("status") or "").strip().lower() in _OPENISH


def heal_owned_url_open_dupes(jobs: list[dict], *, dry_run: bool = False) -> int:
    """Fold Open-like jobs that share an owned normalized URL. Returns fold count."""
    groups: dict[str, list[dict]] = {}
    for job in jobs:
        if not _is_openish(job):
            continue
        seen: set[str] = set()
        primary = {
            normalize_url(job.get(field) or "")
            for field in ("apply_url", "job_url")
            if normalize_url(job.get(field) or "")
        }
        for url in owned_job_urls(job):
            key = normalize_url(url)
            if not key or key in seen:
                continue
            seen.add(key)
            groups.setdefault(key, []).append((job, key in primary))

    folded = 0
    consumed: set[int] = set()
    for key, peers in groups.items():
        uniq: list[dict] = []
        seen_ids: set[str] = set()
        for job, _is_primary in peers:
            if id(job) in consumed or _is_merged_away(job) or not _is_openish(job):
                continue
            jid = str(job.get("id") or "")
            if jid and jid in seen_ids:
                continue
            if jid:
                seen_ids.add(jid)
            uniq.append(job)
        if len(uniq) < 2:
            continue
        if sum(
            any(normalize_url(job.get(field) or "") == key for field in ("apply_url", "job_url"))
            for job in uniq
        ) < 2:
            continue
        winner = uniq[0]
        for other in uniq[1:]:
            if _is_merged_away(winner) or _is_merged_away(other):
                continue
            if not _is_openish(winner) or not _is_openish(other):
                continue
            keep, loser = pick_winner(winner, other)
            if dry_run:
                consumed.add(id(loser))
                winner = keep
                folded += 1
                continue
            fold_urls_into_winner(keep, loser)
            mark_loser_merged(
                loser, keep, why="owned url", deleted_reason="duplicate"
            )
            keep["updated_at"] = now_iso()
            consumed.add(id(loser))
            winner = keep
            folded += 1
    return folded


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    from jobs_lock import locked_jobs_for_read, locked_jobs_for_write

    if args.dry_run:
        with locked_jobs_for_read() as data:
            jobs = list(data.get("jobs") or [])
            n = heal_owned_url_open_dupes(jobs, dry_run=True)
        print(f"dry-run fold={n}")
        return 0
    with locked_jobs_for_write() as data:
        jobs = data.get("jobs") or []
        n = heal_owned_url_open_dupes(jobs, dry_run=False)
    print(f"folded={n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
