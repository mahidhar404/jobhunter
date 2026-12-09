#!/usr/bin/env python3
"""Clear unresolved_apply_url stamps when a concrete employer/ATS URL is present.

Display already hides the chip via job_has_concrete_listing_url, but stale
DB stamps still inflate unresolved counts and confuse audits. Default is
dry-run. --apply writes via jobs_db.upsert_jobs_batch (never hand-edit).

Usage:
  .venv/bin/python3 scripts/clear_stale_unresolved_stamps.py
  .venv/bin/python3 scripts/clear_stale_unresolved_stamps.py --apply
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_urls import job_has_concrete_listing_url  # noqa: E402
from jobs_db import now_iso, sqlite_readonly_uri, upsert_jobs_batch  # noqa: E402

DB = ROOT / "data" / "jobs.db"
OPEN = (
    "discovered",
    "active",
    "open",
    "new",
    "pending",
    "applied",
)


def _load_flagged() -> list[dict]:
    if not DB.is_file():
        raise SystemExit(f"missing {DB}")
    conn = sqlite3.connect(sqlite_readonly_uri(DB), uri=True)
    conn.row_factory = sqlite3.Row
    marks = ",".join("?" * len(OPEN))
    try:
        rows = conn.execute(
            f"""
            SELECT id, payload_json
            FROM jobs
            WHERE lower(COALESCE(status, '')) IN ({marks})
              AND (
                json_extract(payload_json, '$.unresolved_apply_url') IN (1, '1', true, 'true')
                OR lower(COALESCE(json_extract(payload_json, '$.unresolved_apply_url'), ''))
                   IN ('true', '1')
              )
            """,
            OPEN,
        ).fetchall()
    finally:
        conn.close()
    out: list[dict] = []
    for row in rows:
        try:
            job = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            continue
        if not isinstance(job, dict):
            continue
        job.setdefault("id", row["id"])
        out.append(job)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    flagged = _load_flagged()
    clearable: list[dict] = []
    keep = 0
    for job in flagged:
        if job_has_concrete_listing_url(job):
            clearable.append(job)
        else:
            keep += 1
    mode = "apply" if args.apply else "dry-run"
    print(f"mode={mode}")
    print(f"flagged={len(flagged)} clearable={len(clearable)} keep_aggregator={keep}")
    for job in clearable[:12]:
        href = str(job.get("apply_url") or job.get("job_url") or "")[:120]
        print(f"  clear {job.get('id')}\t{href}")
    if not args.apply:
        return 0
    changed: list[dict] = []
    for job in clearable:
        job.pop("unresolved_apply_url", None)
        job["updated_at"] = now_iso()
        changed.append(job)
    written = upsert_jobs_batch(changed) if changed else 0
    print(f"cleared={len(changed)} upserted={written}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
