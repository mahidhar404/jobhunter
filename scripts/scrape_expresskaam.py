#!/usr/bin/env python3
"""Expresskaam (expresskaam.com) job scraper — wired into Discover (PRE_ATS phase).

The public SPA at https://www.expresskaam.com/ is a thin shell; job rows come
from a JSON API at https://api.expresskaam.com (reverse-engineered from the
bundled client, 2026-08-24). Plain urllib is enough — no Scrapling/Playwright
unless the API starts blocking bots.

Filters (mirrors the site UI):
  - ``postedAfter`` / ``postedBefore`` — last N days (default 7)
  - ``country`` — API value (default USA; CLI accepts US / United States)
  - ``jobCategory`` — job type (default Technology)
  - Pagination via ``page`` + ``pageSize``

Relevance: ``listing_relevance.is_relevant_listing`` (title + JD head).

Usage:
  python3 scrape_expresskaam.py [--country USA] [--job-category Technology] [--days 7]

Writes JSON to ``listings/expresskaam-<date>.json`` (or ``--out``).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))

from india_scrape_common import (  # noqa: E402
    ROOT,
    USER_AGENT,
    dedup_by_url,
    fetch_json,
    log,
    polite_sleep,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)
from listing_relevance import is_relevant_listing  # noqa: E402
from scrape_ats import clean_html_content  # noqa: E402

SITE = "expresskaam"
API_BASE = "https://api.expresskaam.com"
JOBS_API = f"{API_BASE}/api/jobs"
FILTERS_API = f"{API_BASE}/api/jobs/filters"
DEFAULT_COUNTRY = "USA"
DEFAULT_JOB_CATEGORY = "Technology"
DEFAULT_DAYS = 7
# Healthy continuous poll passes --days 2 (today+yesterday only). A
# 2026-09-21 probe found keepable US Technology rows posted the day
# before that window, which is why the newest stored row sat ~1d stale.
# Floor at the poll cap (3). Discover's default 7 is unchanged.
POLL_DAYS_FLOOR = 3
PAGE_SIZE = 100
REQUEST_DELAY_S = 1.0
CONSECUTIVE_EMPTY_PAGES_STOP = 3

# Site/API uses "USA" for United States (not "US" or "United States").
COUNTRY_ALIASES: dict[str, str] = {
    "us": "USA",
    "usa": "USA",
    "u.s.": "USA",
    "u.s.a.": "USA",
    "united states": "USA",
    "united states of america": "USA",
    "in": "India",
    "india": "India",
}


def _parse_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    return m.group(1) if m else None


def effective_lookback_days(days: int) -> int:
    """At least ``POLL_DAYS_FLOOR`` so a healthy 2-day poll does not skip D-2."""
    try:
        n = int(days)
    except (TypeError, ValueError):
        n = POLL_DAYS_FLOOR
    return max(POLL_DAYS_FLOOR, n)


def date_range(days: int) -> tuple[str, str]:
    """Inclusive window matching the site's ``7d`` preset (today .. today-(days-1))."""
    end = date.today()
    start = end - timedelta(days=max(1, days) - 1)
    return start.isoformat(), end.isoformat()


def resolve_job_category(raw: str, *, known: list[str] | None = None) -> str:
    """Map CLI text to the API's jobCategory string."""
    text = (raw or DEFAULT_JOB_CATEGORY).strip()
    if not text:
        text = DEFAULT_JOB_CATEGORY
    if known:
        lower_map = {c.lower(): c for c in known}
        hit = lower_map.get(text.lower())
        if hit:
            return hit
    return text


def resolve_country(raw: str, *, known: list[str] | None = None) -> str:
    """Map CLI / friendly names to the API's country string."""
    text = (raw or DEFAULT_COUNTRY).strip()
    if not text:
        text = DEFAULT_COUNTRY
    alias = COUNTRY_ALIASES.get(text.lower())
    if alias:
        return alias
    if known:
        lower_map = {c.lower(): c for c in known}
        hit = lower_map.get(text.lower())
        if hit:
            return hit
        # partial match (e.g. "United" won't match — keep strict)
    return text


def fetch_filters() -> dict:
    data = fetch_json(FILTERS_API, headers={"User-Agent": USER_AGENT})
    return data if isinstance(data, dict) else {}


def jobs_url(
    *,
    page: int,
    page_size: int,
    posted_after: str,
    posted_before: str,
    country: str | None,
    job_category: str | None = None,
) -> str:
    params: dict[str, str | int] = {
        "page": page,
        "pageSize": page_size,
        "postedAfter": posted_after,
        "postedBefore": posted_before,
    }
    if country:
        params["country"] = country
    if job_category:
        params["jobCategory"] = job_category
    return f"{JOBS_API}?{urlencode(params)}"


def normalize_job(job: dict, *, country: str | None = None) -> dict | None:
    title = (job.get("title") or "").strip()
    apply_url = (job.get("url") or "").strip()
    if not title or not apply_url:
        return None
    description = clean_html_content(job.get("description") or "")
    if not is_relevant_listing(title, description):
        return None
    locations = job.get("locations") or []
    if isinstance(locations, list):
        location = " / ".join(str(x) for x in locations if x)
    else:
        location = str(locations or "")
    remote = job.get("remote_type") or ""
    if remote and location:
        location = f"{location} ({remote})"
    elif remote:
        location = remote
    effective_country = (country or job.get("country") or "").strip()
    is_india = effective_country.lower() == "india"
    if not location:
        location = effective_country or ("India" if is_india else "")
    elif is_india and "india" not in location.lower() and location.lower() in ("remote", "work from home", "wfh", "hybrid", "onsite", "on-site"):
        location = f"{location}, India"
    company = job.get("source_name") or ""
    posted = _parse_date(job.get("posted_date"))
    return {
        "title": title,
        "company": company,
        "site": SITE,
        "job_url": apply_url,
        "job_url_direct": apply_url,
        "apply_url": apply_url,
        "description": description,
        "date_posted": posted,
        "job_type": "fulltime",
        "location": location,
        "search_term": f"{'india' if is_india else 'us'}:{SITE}",
        "expresskaam_id": job.get("id"),
    }


def scrape(
    *,
    country: str,
    days: int,
    max_pages: int | None,
    job_category: str | None = None,
    skip_keys: set[str] | None = None,
) -> tuple[list[dict], dict]:
    """Paginate Expresskaam jobs API; drop known URLs as pages arrive.

    Early-stop on consecutive all-known pages is **unsafe** here: the API
    has no date-sort param (window is ``postedAfter``/``postedBefore`` only),
    so a newer unknown can appear on a later page. We only stop on empty
    pages / max_pages / api totalPages.
    """
    days = effective_lookback_days(days)
    posted_after, posted_before = date_range(days)
    known = skip_keys or set()
    stats = {
        "country": country,
        "job_category": job_category,
        "posted_after": posted_after,
        "posted_before": posted_before,
        "days": days,
        "pages_fetched": 0,
        "rows_seen": 0,
        "relevant": 0,
        "skipped_known": 0,
        "api_total": None,
        "api_total_pages": None,
        "fetch_failed": False,
    }
    listings: list[dict] = []
    consecutive_empty = 0
    page = 1
    total_pages: int | None = None

    while True:
        if max_pages is not None and page > max_pages:
            break
        if total_pages is not None and page > total_pages:
            break

        url = jobs_url(
            page=page,
            page_size=PAGE_SIZE,
            posted_after=posted_after,
            posted_before=posted_before,
            country=country,
            job_category=job_category,
        )
        data = fetch_json(url, headers={"User-Agent": USER_AGENT})
        jobs = data.get("jobs") if isinstance(data, dict) else None
        # None, HTML, or {"message": ...} is a dead fetch — not an empty page.
        # A real empty window is {"jobs": [], "total": 0} and must stay success.
        if not isinstance(jobs, list):
            stats["fetch_failed"] = True
            log(f"  page {page}: no jobs payload — stopping", err=True)
            break
        stats["pages_fetched"] += 1
        stats["rows_seen"] += len(jobs)
        if stats["api_total"] is None:
            stats["api_total"] = data.get("total")
            stats["api_total_pages"] = data.get("totalPages")
            total_pages = data.get("totalPages")
            log(
                f"  API reports {stats['api_total']} jobs in window "
                f"({stats['api_total_pages']} pages @ {PAGE_SIZE}/page)"
            )

        page_relevant = 0
        page_skipped = 0
        for job in jobs:
            if not isinstance(job, dict):
                continue
            row = normalize_job(job, country=country)
            if not row:
                continue
            if known and listing_is_known(row, known):
                page_skipped += 1
                continue
            listings.append(row)
            page_relevant += 1
        stats["relevant"] += page_relevant
        stats["skipped_known"] += page_skipped
        if known:
            log(
                f"  page {page}: {len(jobs)} rows, {page_relevant} new, "
                f"{page_skipped} known"
            )
        else:
            log(f"  page {page}: {len(jobs)} rows, {page_relevant} relevant")

        if not jobs:
            consecutive_empty += 1
            if consecutive_empty >= CONSECUTIVE_EMPTY_PAGES_STOP:
                break
        else:
            consecutive_empty = 0

        page += 1
        polite_sleep(REQUEST_DELAY_S)

    return dedup_by_url(listings), stats


def print_summary(stats: dict, written: int, out_path: Path) -> None:
    print(
        json.dumps(
            {
                "site": SITE,
                "country": stats.get("country"),
                "job_category": stats.get("job_category"),
                "date_window": {
                    "posted_after": stats.get("posted_after"),
                    "posted_before": stats.get("posted_before"),
                    "days": stats.get("days"),
                },
                "api_total_in_window": stats.get("api_total"),
                "pages_fetched": stats.get("pages_fetched"),
                "rows_seen": stats.get("rows_seen"),
                "relevant_after_filter": stats.get("relevant"),
                "written_deduped": written,
                "out": str(out_path),
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape expresskaam.com jobs API")
    parser.add_argument(
        "--country",
        default=DEFAULT_COUNTRY,
        help="Country filter (default: USA). Accepts US, United States, or exact API name.",
    )
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Lookback days (default: 7)")
    parser.add_argument("--max-pages", type=int, default=None, help="Safety cap on pages")
    parser.add_argument(
        "--job-category",
        default=DEFAULT_JOB_CATEGORY,
        help="Job type filter (default: Technology). Pass empty string to disable.",
    )
    parser.add_argument("--out", default=None, help="Output JSON path")
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to drop (jobs.json / blocked / prior listing)",
    )
    args = parser.parse_args()

    filters = fetch_filters()
    known_countries = filters.get("countries") or []
    known_categories = filters.get("jobCategories") or []
    country = resolve_country(args.country, known=known_countries)
    job_category = resolve_job_category(args.job_category, known=known_categories)
    if not (args.job_category or "").strip():
        job_category = None
    if known_countries and country not in known_countries:
        log(
            f"warn: country {country!r} not in API list "
            f"({len(known_countries)} known) — request may return 0 rows",
            err=True,
        )
    if job_category and known_categories and job_category not in known_categories:
        log(
            f"warn: job_category {job_category!r} not in API list "
            f"({known_categories}) — request may return 0 rows",
            err=True,
        )

    out_path = (
        Path(args.out)
        if args.out
        else ROOT / "listings" / f"expresskaam-{date.today().isoformat()}.json"
    )
    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")

    log(
        f"scraping {SITE}: country={country}, job_category={job_category or 'all'}, "
        f"days={args.days}, max_pages={args.max_pages or 'all'}"
    )
    listings, stats = scrape(
        country=country,
        days=max(1, args.days),
        max_pages=args.max_pages,
        job_category=job_category,
        skip_keys=skip_keys,
    )
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    skipped += int(stats.get("skipped_known") or 0)
    # Mid-scrape already dropped known rows; end filter is belt-and-suspenders.
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")
    print_summary(stats, len(listings), out_path)
    if stats.get("fetch_failed") and int(stats.get("pages_fetched") or 0) == 0:
        log(
            "soft-fail: expresskaam returned no jobs payload "
            "(error body or fetch failure, not an empty window)",
            err=True,
        )
        raise SystemExit(2)


if __name__ == "__main__":
    main()
