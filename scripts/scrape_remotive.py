#!/usr/bin/env python3
"""Remotive public API scraper — https://remotive.com/api/remote-jobs (no auth).

Remotive requires attribution: link back to the job URL on Remotive and mention
Remotive as the source (see API legal notice on the endpoint).

Query params (official): category, company_name, search, limit (omit limit =
all matching). No date/max_days param — keep the full category dump. We fetch relevant categories (software-development, data, AI,
devops, …) with no limit, union them, then apply ``RELEVANT_KEYWORDS`` on
title so PM/design/marketing still drop.

Usage:
  python3 scrape_remotive.py [--out PATH]

Writes a JSON array of listings (same schema as scout.py / scrape_ats.py) to
--out (default: ../listings/<date>-remotive.json).
"""
from __future__ import annotations

import argparse
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from india_scrape_common import (
    ROOT,
    dedup_by_url,
    fetch_json,
    is_within_days,
    fetch_json_many,
    log,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)

from extract_job_posting import RELEVANT_KEYWORDS, clean_html_content  # noqa: E402

SITE = "remotive"
# Recency window. These boards keep ads live for weeks, so the old
# hardcoded 10 days silently discarded most of what they returned
# (RemoteOK: 38 relevant roles found, 1 inside 10 days).
DEFAULT_MAX_DAYS = 21
_MAX_DAYS = DEFAULT_MAX_DAYS

API_URL = "https://remotive.com/api/remote-jobs"
ATTRIBUTION = (
    "Remotive API: link jobs to remotive.com and credit Remotive as the source."
)
REQUEST_DELAY_S = 0.35
# Live slugs from GET /api/remote-jobs/categories (not the older software-dev docs).
CATEGORIES = (
    "software-development",
    "data",
    "devops",
    "artificial-intelligence",
    "engineering",
    "information-technology",
    "research",
    "qa",
)


def is_relevant(title: str) -> bool:
    t = (title or "").lower()
    return any(kw in t for kw in RELEVANT_KEYWORDS)


def category_url(category: str) -> str:
    return f"{API_URL}?{urlencode({'category': category})}"


def query_urls() -> list[str]:
    """All jobs (no limit) plus relevant category feeds if the full dump is truncated."""
    return [API_URL, *[category_url(cat) for cat in CATEGORIES]]


def _parse_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    return m.group(1) if m else None


def normalize_jobs(rows: list, *, skip_keys: set[str] | None = None) -> list[dict]:
    out: list[dict] = []
    known = skip_keys or set()
    for job in rows:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        title = job.get("title") or ""
        if not is_relevant(title):
            continue
        url = job.get("url")
        if not url:
            continue
        posted = _parse_date(job.get("publication_date"))
        if posted and not is_within_days(posted, max_days=_MAX_DAYS):
            continue
        company = job.get("company_name") or ""
        description = clean_html_content(job.get("description") or "")
        row = {
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": description,
            "date_posted": posted,
            "job_type": (job.get("job_type") or "fulltime").replace("_", ""),
            "location": job.get("candidate_required_location"),
            "search_term": f"ww:{SITE}",
        }
        if known and listing_is_known(row, known):
            continue
        out.append(row)
    return out


def scrape(*, skip_keys: set[str] | None = None) -> list[dict]:
    log(f"  {ATTRIBUTION}")
    raw: list = []
    for _url, data in fetch_json_many(query_urls()):
        if isinstance(data, dict):
            rows = data.get("jobs") or []
            if isinstance(rows, list):
                raw.extend(rows)
    jobs = dedup_by_url(normalize_jobs(raw, skip_keys=skip_keys))
    log(f"  got {len(jobs)} relevant results from {SITE}/api")
    return jobs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to drop (jobs.json / blocked / prior listing)",
    )
    parser.add_argument(
        "--max-days", type=int, default=DEFAULT_MAX_DAYS,
        help=f"Recency window in days (default {DEFAULT_MAX_DAYS})")
    args = parser.parse_args()

    global _MAX_DAYS
    _MAX_DAYS = max(1, int(args.max_days))

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-remotive.json"
    )

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    listings = scrape(skip_keys=skip_keys)
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")


if __name__ == "__main__":
    main()
