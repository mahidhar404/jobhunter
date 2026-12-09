#!/usr/bin/env python3
"""4dayweek.io public JSON API — GET /api/v2/jobs (no auth).

Documented at https://4dayweek.io/developers. New listings can lag up to 48
hours. Fair use is a few polls per hour (their edge cache is 60s). Link back
to 4dayweek.io. Country filter is the office or a remote-allowed country.

Poll and Discover both ask for 14 days (data category is two pages). Titles still
pass the shared relevance gate, then the US location gate.

Usage:
  python3 scrape_4dayweek.py [--out PATH] [--poll-mode]
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from feed_easy_apply import stamp_easy_apply
from india_scrape_common import (
    ROOT,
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

SITE = "fourdayweek"
API_URL = "https://4dayweek.io/api/v2/jobs"
COUNTRY = "United States"


def is_relevant(title: str) -> bool:
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def api_url(**params: object) -> str:
    clean = {key: str(value) for key, value in params.items() if value is not None}
    return f"{API_URL}?{urlencode(clean)}"


def query_urls(*, poll_mode: bool = False) -> list[str]:
    """14-day window in both modes. The API is a few GETs; a 3-day poll dropped the open backlog.

    ``poll_mode`` is accepted for the poll CLI and uses the same URLs.
    """
    del poll_mode
    days = 14
    return [
        api_url(category="data", country=COUNTRY, limit=100, posted_after=days, page=1),
        api_url(category="data", country=COUNTRY, limit=100, posted_after=days, page=2),
        api_url(q="machine learning", country=COUNTRY, limit=100, posted_after=days, page=1),
        api_url(q="data scientist", country=COUNTRY, limit=100, posted_after=days, page=1),
        api_url(q="data engineer", country=COUNTRY, limit=100, posted_after=days, page=1),
        api_url(q="ai engineer", country=COUNTRY, limit=100, posted_after=days, page=1),
    ]


def _parse_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    return raw[:10] if len(raw) >= 10 and raw[4] == "-" else None


def format_location(job: dict) -> str:
    locs = job.get("locations") or []
    if not isinstance(locs, list):
        return ""
    bits: list[str] = []
    for loc in locs:
        if not isinstance(loc, dict):
            continue
        parts = [loc.get("city"), loc.get("state"), loc.get("country")]
        text = ", ".join(str(part).strip() for part in parts if part)
        if text:
            bits.append(text)
    return " | ".join(bits)


def _us_location(location: str) -> bool:
    from discovery_filters import location_matches_regions

    return bool(location_matches_regions(location, ["us"]))


def _company_name(job: dict) -> str:
    company = job.get("company")
    if isinstance(company, dict):
        return str(company.get("name") or "").strip()
    if isinstance(company, str):
        return company.strip()
    return ""


def normalize_jobs(rows: list, *, skip_keys: set[str] | None = None) -> list[dict]:
    out: list[dict] = []
    known = skip_keys or set()
    for job in rows:
        if not isinstance(job, dict):
            continue
        title = str(job.get("title") or "").strip()
        if not title or not is_relevant(title):
            continue
        url = str(job.get("url") or "").strip()
        if not url:
            continue
        location = format_location(job)
        if not _us_location(location):
            continue
        row = {
            "title": title,
            "company": _company_name(job),
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": clean_html_content(job.get("description") or ""),
            "date_posted": _parse_date(job.get("posted_at")),
            "job_type": "fulltime",
            "location": location or None,
            "search_term": f"us:{SITE}",
        }
        stamp_easy_apply(row, job)
        if known and listing_is_known(row, known):
            continue
        out.append(row)
    return out


def _payload_rows(data: object) -> list:
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return data["data"]
    return []


def scrape(
    *,
    skip_keys: set[str] | None = None,
    poll_mode: bool = False,
) -> tuple[list[dict], int, int]:
    raw: list = []
    fetch_ok = 0
    fetch_fail = 0
    for url, data in fetch_json_many(query_urls(poll_mode=poll_mode)):
        rows = _payload_rows(data)
        if rows or (isinstance(data, dict) and isinstance(data.get("data"), list)):
            fetch_ok += 1
            raw.extend(rows)
        else:
            fetch_fail += 1
            log(f"warn: 4dayweek payload missing data[] for {url}", err=True)
    jobs = dedup_by_url(normalize_jobs(raw, skip_keys=skip_keys))
    log(
        f"  got {len(jobs)} relevant results from {SITE}/api "
        f"(raw={len(raw)}, fetch_ok={fetch_ok}, fetch_fail={fetch_fail})"
    )
    return jobs, fetch_ok, fetch_fail


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--skip-urls", default=None)
    parser.add_argument(
        "--poll-mode",
        action="store_true",
        help="Continuous poll: same 14-day queries as Discover",
    )
    args = parser.parse_args()
    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-fourdayweek.json"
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
