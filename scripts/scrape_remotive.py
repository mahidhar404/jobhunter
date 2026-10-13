#!/usr/bin/env python3
"""Remotive public API scraper — https://remotive.com/api/remote-jobs (no auth).

Remotive requires attribution: link back to the job URL on Remotive and mention
Remotive as the source (see API legal notice on the endpoint).

Query params (official): category, company_name, search, limit (omit limit =
all matching). Live sha is identical across category feeds (2026-08-31), so
Discover and poll both use one untagged GET, then apply the shared title
gate so PM/design/marketing still drop.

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
    count_listing_payloads,
    dedup_by_url,
    exit_if_all_fetches_failed,
    fetch_json_many,
    log,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)

from scrape_ats import clean_html_content  # noqa: E402

SITE = "remotive"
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
    """Same title gate as ATS / dedup. See scrape_remoteok.is_relevant."""
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def category_url(category: str) -> str:
    return f"{API_URL}?{urlencode({'category': category})}"


def query_urls(*, poll_mode: bool = False) -> list[str]:
    """One untagged GET — category endpoints are byte-identical (coverage-neutral).

    ``poll_mode`` is kept for callers; both paths return the same URL list.
    """
    return [API_URL]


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
        company = job.get("company_name") or ""
        description = clean_html_content(job.get("description") or "")
        row = {
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": description,
            "date_posted": _parse_date(job.get("publication_date")),
            "job_type": (job.get("job_type") or "fulltime").replace("_", ""),
            "location": job.get("candidate_required_location"),
            "search_term": f"us:{SITE}",
        }
        if known and listing_is_known(row, known):
            continue
        out.append(row)
    return out


def scrape(
    *,
    skip_keys: set[str] | None = None,
    poll_mode: bool = False,
) -> tuple[list[dict], int, int]:
    """Return (jobs, fetch_ok, fetch_fail)."""
    log(f"  {ATTRIBUTION}")
    raw: list = []
    fetched = fetch_json_many(query_urls(poll_mode=poll_mode))
    # {"message": ...} without a jobs array is an error body, not an empty feed.
    fetch_ok, fetch_fail = count_listing_payloads(fetched, shape="jobs")
    for _url, data in fetched:
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            raw.extend(data["jobs"])
    jobs = dedup_by_url(normalize_jobs(raw, skip_keys=skip_keys))
    log(
        f"  got {len(jobs)} relevant results from {SITE}/api "
        f"(raw={len(raw)}, fetch_ok={fetch_ok}, fetch_fail={fetch_fail})"
    )
    return jobs, fetch_ok, fetch_fail


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to drop (jobs.json / blocked / prior listing)",
    )
    parser.add_argument(
        "--poll-mode", action="store_true",
        help="Continuous poll: untagged feed only",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-remotive.json"
    )

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    listings, fetch_ok, fetch_fail = scrape(
        skip_keys=skip_keys, poll_mode=args.poll_mode,
    )
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")
    exit_if_all_fetches_failed(
        site=SITE, fetch_ok=fetch_ok, fetch_fail=fetch_fail, wrote=len(listings),
    )


if __name__ == "__main__":
    main()
