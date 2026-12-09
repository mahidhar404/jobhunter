#!/usr/bin/env python3
"""Restore personal-fit tombstones that are not also a hard catalog prune.

Clearance, YOE, and citizenship deletes are filters. This sets those rows
back to ``discovered`` when age, URL, JD, easy-apply, closed, and relevance
checks still say the row belongs in Open. Rows stay in ``jobs.db``.

Default is a dry-run. ``--apply`` writes.

Usage:
  .venv/bin/python3 scripts/restore_personal_fit_open.py
  .venv/bin/python3 scripts/restore_personal_fit_open.py --apply
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from blocked_urls import unblock_jobs_batch  # noqa: E402
from discovery_filters import (  # noqa: E402
    has_plain_job_description,
    is_stale_listing_dates,
    not_relevant_prune_reason,
    usable_http_url,
)
from jobs_db import now_iso, sqlite_readonly_uri, upsert_jobs_batch  # noqa: E402

PERSONAL_REASONS = (
    "excessive_yoe",
    "clearance_or_intel",
    "citizenship_or_greencard",
    "management_track",
    "non_us_location",
    "contract",
)
DB = ROOT / "data" / "jobs.db"


def _skip_reason(row: dict) -> str | None:
    """None means the row should return to discovered."""
    if str(row.get("status") or "").strip().lower() != "deleted":
        return "not_deleted"
    reason = str(row.get("deleted_reason") or "").strip().lower()
    if reason not in PERSONAL_REASONS:
        return "not_personal"
    if row.get("easy_apply") in (True, 1, "1", "true"):
        return "easy_apply"
    if row.get("closed_posting") in (True, 1, "1", "true"):
        return "closed_posting"
    if is_stale_listing_dates(row.get("date_posted"), row.get("date_posted_fallback")):
        return "stale_listing"
    if not usable_http_url(row.get("apply_url"), row.get("job_url")):
        return "missing_url"
    description = row.get("job_description") or ""
    if not has_plain_job_description(description):
        return "missing_jd"
    if not_relevant_prune_reason(row.get("title"), description) == "not_relevant":
        return "not_relevant"
    return None


def _load_candidates() -> list[dict]:
    if not DB.is_file():
        raise SystemExit(f"missing {DB}")
    conn = sqlite3.connect(sqlite_readonly_uri(DB), uri=True)
    conn.row_factory = sqlite3.Row
    marks = ",".join("?" * len(PERSONAL_REASONS))
    try:
        rows = conn.execute(
            f"""
            SELECT id, company, title, status, date_posted, date_posted_fallback,
                   apply_url, job_url,
                   json_extract(payload_json, '$.deleted_reason') AS deleted_reason,
                   json_extract(payload_json, '$.easy_apply') AS easy_apply,
                   json_extract(payload_json, '$.closed_posting') AS closed_posting,
                   json_extract(payload_json, '$.job_description') AS job_description
            FROM jobs
            WHERE lower(COALESCE(status, '')) = 'deleted'
              AND json_extract(payload_json, '$.deleted_reason') IN ({marks})
            """,
            PERSONAL_REASONS,
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _restore(job: dict) -> None:
    job["status"] = "discovered"
    job["status_detail"] = (
        "Restored: personal-fit prune is a filter "
        f"({job.get('deleted_reason') or 'personal'})."
    )
    job["updated_at"] = now_iso()
    job.pop("deleted_at", None)
    job.pop("deleted_reason", None)
    job.pop("duplicate_of", None)
    job.pop("merged_from", None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write discovered status. Default is dry-run.",
    )
    args = parser.parse_args(argv)
    rows = _load_candidates()
    by_reason = Counter(str(r.get("deleted_reason") or "") for r in rows)
    skip = Counter()
    keepers: list[dict] = []
    for row in rows:
        why = _skip_reason(row)
        if why:
            skip[why] += 1
            continue
        keepers.append(row)
    mode = "apply" if args.apply else "dry-run"
    print(f"mode={mode}")
    print(f"personal_deleted={len(rows)}")
    print("by_reason", json.dumps(dict(by_reason), sort_keys=True))
    print("skip", json.dumps(dict(skip), sort_keys=True))
    print(f"restore={len(keepers)}")
    for row in keepers[:12]:
        print(
            f"  {row.get('deleted_reason')}\t{(row.get('company') or '')[:28]}\t"
            f"{(row.get('title') or '')[:48]}"
        )
    if len(keepers) > 12:
        print(f"  ... {len(keepers) - 12} more")
    if not args.apply:
        return 0
    ids = [str(row.get("id") or "") for row in keepers if row.get("id")]
    jobs = _load_payloads(ids)
    snaps = []
    restored_jobs = []
    for job in jobs:
        live = {
            "status": job.get("status"),
            "deleted_reason": job.get("deleted_reason"),
            "easy_apply": job.get("easy_apply"),
            "closed_posting": job.get("closed_posting"),
            "date_posted": job.get("date_posted"),
            "date_posted_fallback": job.get("date_posted_fallback"),
            "apply_url": job.get("apply_url"),
            "job_url": job.get("job_url"),
            "job_description": job.get("job_description"),
            "title": job.get("title"),
        }
        if _skip_reason(live):
            continue
        _restore(job)
        restored_jobs.append(job)
        snaps.append(
            {
                "id": job.get("id"),
                "company": job.get("company"),
                "title": job.get("title"),
                "apply_url": job.get("apply_url"),
                "job_url": job.get("job_url"),
                "alternate_urls": list(job.get("alternate_urls") or []),
            }
        )
    written = upsert_jobs_batch(restored_jobs)
    print(f"upserted={written}", flush=True)
    try:
        unblocked = unblock_jobs_batch(snaps)
    except Exception as exc:
        print(f"warn: unblock batch: {exc}", flush=True)
        unblocked = {}
    print(
        f"restored={written} unblocked_urls={len(unblocked.get('urls') or [])}",
        flush=True,
    )
    return 0


def _load_payloads(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    conn = sqlite3.connect(sqlite_readonly_uri(DB), uri=True)
    out: list[dict] = []
    try:
        for i in range(0, len(ids), 200):
            chunk = ids[i : i + 200]
            marks = ",".join("?" * len(chunk))
            for (raw,) in conn.execute(
                f"SELECT payload_json FROM jobs WHERE id IN ({marks})",
                chunk,
            ):
                job = json.loads(raw)
                if isinstance(job, dict):
                    out.append(job)
    finally:
        conn.close()
    return out


if __name__ == "__main__":
    raise SystemExit(main())
