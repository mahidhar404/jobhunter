#!/usr/bin/env python3
"""Hacker News job stories — official Firebase API, no auth.

https://github.com/HackerNews/API
  GET /v0/jobstories.json  -> up to 200 newest job item ids
  GET /v0/item/{id}.json   -> title, text, url, time

These are the paid "Jobs" posts (mostly YC startups), not the monthly
Who's Hiring thread. Volume is small. Titles that name a place are passed
through the US location gate; posts with no place stay.

Usage:
  python3 scrape_hackernews.py [--out PATH] [--poll-mode]
"""
from __future__ import annotations

import argparse
import html
import re
from datetime import date, datetime, timezone
from pathlib import Path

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

SITE = "hackernews"
INDEX_URL = "https://hacker-news.firebaseio.com/v0/jobstories.json"
_YC_PAREN_RE = re.compile(r"^YC\b", re.I)
_PAREN_RE = re.compile(r"\(([^)]+)\)")
_IN_PLACE_RE = re.compile(r"\b(?:in|at)\s+([A-Z][^()]{2,60})\s*$")
_COMPANY_RE = re.compile(
    r"^(.+?)\s+(?:\(YC\b|[Ii]s [Hh]iring\b|is hiring\b)",
)


def is_relevant(title: str) -> bool:
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def item_url(item_id: int) -> str:
    return f"https://hacker-news.firebaseio.com/v0/item/{int(item_id)}.json"


def hn_item_page(item_id: int) -> str:
    return f"https://news.ycombinator.com/item?id={int(item_id)}"


def query_urls(*, poll_mode: bool = False) -> list[str]:
    """Index only. Item URLs come from that array. ``poll_mode`` fetches the same list."""
    del poll_mode
    return [INDEX_URL]


def place_from_title(title: str) -> str:
    places: list[str] = []
    for match in _PAREN_RE.finditer(title or ""):
        inner = match.group(1).strip()
        if not inner or _YC_PAREN_RE.match(inner):
            continue
        places.append(inner)
    tail = _IN_PLACE_RE.search(title or "")
    if tail:
        places.append(tail.group(1).strip().rstrip("."))
    return " / ".join(places)


def company_from_title(title: str) -> str:
    match = _COMPANY_RE.match(title or "")
    return match.group(1).strip() if match else ""


def _parse_time(raw: object) -> str | None:
    try:
        stamp = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()


def _external_url(raw: object) -> str:
    url = str(raw or "").strip()
    if not url.startswith("http"):
        return ""
    host = url.lower()
    if "news.ycombinator.com" in host or "ycombinator.com" in host:
        return ""
    return url


def _us_location(location: str) -> bool:
    from discovery_filters import location_matches_regions

    return bool(location_matches_regions(location, ["us"]))


def normalize_jobs(rows: list, *, skip_keys: set[str] | None = None) -> list[dict]:
    out: list[dict] = []
    known = skip_keys or set()
    for job in rows:
        if not isinstance(job, dict) or job.get("deleted") or job.get("dead"):
            continue
        if job.get("type") not in (None, "", "job"):
            continue
        item_id = job.get("id")
        if not isinstance(item_id, int):
            continue
        title = html.unescape(str(job.get("title") or "")).strip()
        if not title or not is_relevant(title):
            continue
        location = place_from_title(title)
        if not _us_location(location):
            continue
        page = hn_item_page(item_id)
        direct = _external_url(job.get("url")) or page
        description = clean_html_content(str(job.get("text") or ""))
        row = {
            "title": title,
            "company": company_from_title(title),
            "site": SITE,
            "job_url": page,
            "job_url_direct": direct,
            "description": description,
            "date_posted": _parse_time(job.get("time")),
            "job_type": "fulltime",
            "location": location or None,
            "search_term": f"us:{SITE}",
        }
        stamp_easy_apply(row, job)
        if known and listing_is_known(row, known):
            continue
        out.append(row)
    return out


def scrape(
    *,
    skip_keys: set[str] | None = None,
    poll_mode: bool = False,
) -> tuple[list[dict], int, int]:
    fetched = fetch_json_many(query_urls(poll_mode=poll_mode))
    index = fetched[0][1] if fetched else None
    if not isinstance(index, list):
        log(f"  got 0 relevant results from {SITE}/api (fetch_ok=0, fetch_fail=1)")
        return [], 0, 1
    ids = [item_id for item_id in index if isinstance(item_id, int)]
    raw: list = []
    fetch_ok = 1
    fetch_fail = 0
    if ids:
        for _url, data in fetch_json_many([item_url(item_id) for item_id in ids]):
            if isinstance(data, dict) and data.get("id"):
                fetch_ok += 1
                raw.append(data)
            else:
                fetch_fail += 1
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
        help="Continuous poll: same jobstories index as Discover",
    )
    args = parser.parse_args()
    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-hackernews.json"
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
