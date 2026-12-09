#!/usr/bin/env python3
"""Count Open rows the hard catalog prune would soft-delete. Optional --apply.

Reads jobs.db read-only for the count. --apply calls the dashboard stale sweep
(status=deleted / stale_listing, missing_url, missing_jd). It does not wipe rows.
No applicant PII is printed.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

from discovery_filters import (  # noqa: E402
    has_plain_job_description,
    is_stale_listing_dates,
    usable_http_url,
)


def _db_path() -> Path:
    import jobs_db

    return Path(jobs_db._db_path)


def _connect_ro(path: Path) -> sqlite3.Connection:
    uri = f"file:{path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _jd_text(job_id: str, inline: str, resumes: Path) -> str:
    if has_plain_job_description(inline):
        return inline
    for name in ("jd_full.txt", "jd_full.md"):
        path = resumes / job_id / name
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return inline or ""


def count_open(path: Path, *, resumes: Path) -> dict:
    conn = _connect_ro(path)
    try:
        rows = conn.execute(
            """
            SELECT id, status, date_posted,
              json_extract(payload_json, '$.date_posted_fallback') AS date_posted_fallback,
              json_extract(payload_json, '$.apply_url') AS apply_url,
              json_extract(payload_json, '$.job_url') AS job_url,
              json_extract(payload_json, '$.job_url_direct') AS job_url_direct,
              json_extract(payload_json, '$.source_url') AS source_url,
              substr(COALESCE(json_extract(payload_json, '$.job_description'), ''), 1, 80)
                AS jd_head
            FROM jobs
            WHERE lower(COALESCE(status, '')) = 'discovered'
            """
        ).fetchall()
        open_n = conn.execute(
            """
            SELECT COUNT(*) FROM jobs
            WHERE lower(COALESCE(status, '')) NOT IN
              ('deleted', 'skipped_manual', 'skipped_duplicate', 'skipped_contract',
               'skipped_easy_apply', 'cancelled')
            """
        ).fetchone()[0]
    finally:
        conn.close()
    now = datetime.now().astimezone()
    stale = fallback_only = missing_url = missing_jd = 0
    for row in rows:
        posted = row["date_posted"]
        fallback = row["date_posted_fallback"]
        if is_stale_listing_dates(posted, fallback, now=now):
            stale += 1
            if not str(posted or "").strip():
                fallback_only += 1
            continue
        if not usable_http_url(
            row["apply_url"], row["job_url"], row["job_url_direct"], row["source_url"]
        ):
            missing_url += 1
            continue
        text = _jd_text(str(row["id"] or ""), row["jd_head"] or "", resumes)
        if not has_plain_job_description(text):
            missing_jd += 1
    return {
        "catalog_openish": int(open_n or 0),
        "discovered": len(rows),
        "would_stale": stale,
        "would_stale_fallback_only": fallback_only,
        "would_missing_url": missing_url,
        "would_missing_jd": missing_jd,
        "would_move": stale + missing_url + missing_jd,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    path = _db_path()
    resumes = ROOT / "resumes"
    before = count_open(path, resumes=resumes)
    print("dry-run", before)
    if not args.apply:
        return 0
    sys.path.insert(0, str(ROOT / "dashboard"))
    import server as srv

    summary = srv._run_daily_stale_prune_once()
    after = count_open(path, resumes=resumes)
    print("applied", summary)
    print("after", after)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
