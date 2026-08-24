#!/usr/bin/env python3
"""One-shot backfill: missing posted dates ← discovery day.

For every job with no ``date_posted`` / ``date_posted_fallback`` but a usable
``discovered_at`` or ``created_at``, set ``date_posted_fallback`` to that
day (``date_posted_source=discovered_at``). Matches the discovery-ingest
rule in ``write_discovered_jobs`` / ``posted_date.apply_discovered_posted_fallback``.

Does not live-scrape. Stored ``jd_full.txt`` is description-only and does not
carry Built In "Reposted N Days Ago" chrome, so discovery-day fallback is the
mass fill. Future Built In scrapes still extract exact/relative dates from
the live page via ``scrape_builtin`` / ``posted_date.extract_date_posted``.

Usage:
  .venv/bin/python scripts/backfill_missing_posted_dates.py --dry-run
  .venv/bin/python scripts/backfill_missing_posted_dates.py
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT / "logs"
MARKER = LOGS_DIR / "missing_posted_date_backfill_v1.done"

sys.path.insert(0, str(ROOT / "scripts"))
from jobs_lock import locked_jobs_for_read, locked_jobs_for_write  # noqa: E402
from posted_date import apply_discovered_posted_fallback  # noqa: E402

SKIP_STATUSES = {"deleted", "tombstoned"}


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def needs_posted_date(job: dict) -> bool:
    if job.get("status") in SKIP_STATUSES:
        return False
    if str(job.get("date_posted") or "").strip():
        return False
    if str(job.get("date_posted_fallback") or "").strip():
        return False
    return bool(job.get("discovered_at") or job.get("created_at"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="Max jobs to fill (0=all)")
    args = parser.parse_args()

    if args.dry_run:
        with locked_jobs_for_read() as data:
            jobs = data.get("jobs") or []
            lacking = [j for j in jobs if needs_posted_date(j)]
            if args.limit:
                lacking = lacking[: args.limit]
            by_source: Counter[str] = Counter(
                str(j.get("source") or j.get("site") or "?") for j in lacking
            )
            samples = []
            for job in lacking[:5]:
                day = (job.get("discovered_at") or job.get("created_at") or "")[:10]
                samples.append(
                    {
                        "id": job.get("id"),
                        "source": job.get("source") or job.get("site"),
                        "created_at": job.get("created_at"),
                        "would_set_date_posted_fallback": day,
                    }
                )
            summary = {
                "dry_run": True,
                "would_backfill": len(lacking),
                "by_source": by_source.most_common(20),
                "samples": samples,
            }
            log(f"DRY-RUN: would backfill {len(lacking)} jobs")
            print(json.dumps(summary, indent=2))
        return

    samples: list[dict] = []
    filled = 0
    skipped = 0
    by_source = Counter()
    total_lacking = 0
    remaining = 0

    with locked_jobs_for_write() as data:
        jobs = data.get("jobs") or []
        lacking = [j for j in jobs if needs_posted_date(j)]
        total_lacking = len(lacking)
        log(f"jobs lacking posted date (with discovery ts): {total_lacking}")
        for job in lacking:
            if args.limit and filled >= args.limit:
                break
            before = {
                "id": job.get("id"),
                "source": job.get("source") or job.get("site"),
                "date_posted": job.get("date_posted"),
                "date_posted_fallback": job.get("date_posted_fallback"),
                "created_at": (job.get("created_at") or "")[:19],
            }
            if apply_discovered_posted_fallback(job):
                filled += 1
                by_source[str(before["source"] or "?")] += 1
                if len(samples) < 5:
                    samples.append(
                        {
                            **before,
                            "after_fallback": job.get("date_posted_fallback"),
                            "after_source": job.get("date_posted_source"),
                        }
                    )
            else:
                skipped += 1
        remaining = sum(1 for j in (data.get("jobs") or []) if needs_posted_date(j))

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    summary = {
        "done_at": datetime.now(timezone.utc).isoformat(),
        "lacked_before": total_lacking,
        "filled": filled,
        "skipped": skipped,
        "remaining_missing": remaining,
        "by_source": by_source.most_common(),
        "samples": samples,
    }
    MARKER.write_text(json.dumps(summary, indent=2) + "\n")
    log(f"filled={filled} skipped={skipped} remaining_missing={remaining}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
