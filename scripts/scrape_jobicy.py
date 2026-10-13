#!/usr/bin/env python3
"""Jobicy public API scraper — https://jobicy.com/api/v2/remote-jobs (no auth).

Jobicy requires attribution: credit Jobicy with a direct link to the source job
URL (see friendlyNotice on the API response).

The public API returns at most ``count=100`` jobs per request and has **no
pagination** and **no recency/date filter**. Default (no count) is a tiny first page, so we always pass
count=100 and union relevant industry slugs (data-science, engineering, …)
so ML/data titles are not drowned by the latest mixed remotes. Title filter
(shared title gate) still drops PM/design/marketing roles.

Usage:
  python3 scrape_jobicy.py [--out PATH]

Writes a JSON array of listings (same schema as scout.py / scrape_ats.py) to
--out (default: ../listings/<date>-jobicy.json).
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

SITE = "jobicy"
API_URL = "https://jobicy.com/api/v2/remote-jobs"
# API max per request; there is no page= / offset=.
COUNT = 100
REQUEST_DELAY_S = 0.35
# Taxonomy slugs from GET ?get=industries (2026-08). Skip marketing/sales/design.
INDUSTRIES = (
    "data-science",
    "engineering",
    "admin",  # DevOps & Infrastructure
    "cybersecurity",
    "qa-testing",
)


def is_relevant(title: str) -> bool:
    """Same title gate as ATS / dedup. See scrape_remoteok.is_relevant."""
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def api_query_url(*, industry: str | None = None) -> str:
    params = {"count": str(COUNT)}
    if industry:
        params["industry"] = industry
    return f"{API_URL}?{urlencode(params)}"


def query_urls(*, poll_mode: bool = False) -> list[str]:
    if poll_mode:
        from poll_units import JOBICY_CONTINUOUS_INDUSTRIES
        return [api_query_url(industry=ind) for ind in JOBICY_CONTINUOUS_INDUSTRIES]
    return [api_query_url()] + [api_query_url(industry=ind) for ind in INDUSTRIES]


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
        title = job.get("jobTitle") or ""
        if not is_relevant(title):
            continue
        url = job.get("url")
        if not url:
            continue
        from discovery_filters import location_matches_regions

        if not location_matches_regions(job.get("jobGeo"), ["us"]):
            continue
        company = job.get("companyName") or ""
        description = clean_html_content(
            job.get("jobDescription") or job.get("jobExcerpt") or ""
        )
        job_type_raw = job.get("jobType")
        if isinstance(job_type_raw, list):
            job_type = (job_type_raw[0] or "fulltime").lower().replace("-", "")
        else:
            job_type = str(job_type_raw or "fulltime").lower().replace("-", "")
        row = {
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": description,
            "date_posted": _parse_date(job.get("pubDate")),
            "job_type": job_type,
            "location": job.get("jobGeo"),
            "search_term": f"us:{SITE}",
        }
        if known and listing_is_known(row, known):
            continue
        out.append(row)
    return out


def _rows_from_payload(data, *, log_notice: bool = False) -> list:
    if not isinstance(data, dict):
        return []
    if log_notice:
        notice = data.get("friendlyNotice")
        if isinstance(notice, str) and notice.strip():
            log(f"  Jobicy API notice: {notice.strip()}")
    rows = data.get("jobs") or []
    return rows if isinstance(rows, list) else []


def scrape(
    *,
    skip_keys: set[str] | None = None,
    poll_mode: bool = False,
) -> tuple[list[dict], int, int]:
    """Return (jobs, fetch_ok, fetch_fail)."""
    raw: list = []
    fetched = fetch_json_many(query_urls(poll_mode=poll_mode))
    # Credit notice on a real jobs array is fine; an error object is not.
    fetch_ok, fetch_fail = count_listing_payloads(fetched, shape="jobs")
    noticed = False
    for _url, data in fetched:
        if not (isinstance(data, dict) and isinstance(data.get("jobs"), list)):
            continue
        raw.extend(_rows_from_payload(data, log_notice=not noticed))
        noticed = True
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
        help="Continuous poll: lean industries (data-science + engineering)",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-jobicy.json"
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
