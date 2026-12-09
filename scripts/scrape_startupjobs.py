#!/usr/bin/env python3
"""Startup Jobs public RSS — https://startup.jobs/feeds/jobs (no auth).

Documented feed: the 50 newest jobs per role from the last 14 days.
Credit Startup Jobs and keep the job URL on startup.jobs (their RSS terms).

Role feeds are the AI/ML/DS/DE slugs that returned HTTP 200 on 2026-12-08.
Generic engineering is omitted (about 6 relevant titles per 50). Location is
the short trailing line of the description ("Boston, MA" / "Bengaluru, India").
Undetermined locations stay; clearly non-US locations drop.

Usage:
  python3 scrape_startupjobs.py [--out PATH] [--poll-mode]
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from feed_easy_apply import stamp_easy_apply
from india_scrape_common import (
    ROOT,
    USER_AGENT,
    dedup_by_url,
    exit_if_all_fetches_failed,
    log,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)
from scrape_ats import clean_html_content  # noqa: E402

SITE = "startupjobs"
FEED = "https://startup.jobs/feeds/jobs"
# Live role slugs (2026-12-08). Unknown slugs 404.
ROLES = (
    "data-scientist",
    "data-engineer",
    "machine-learning-engineer",
    "ai-engineer",
    "data-analyst",
    "analytics-engineer",
    "research-scientist",
)
_LOCATION_MAX = 80


def is_relevant(title: str) -> bool:
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def role_feed_url(role: str) -> str:
    return f"{FEED}?{urlencode({'role': role})}"


def query_urls(*, poll_mode: bool = False) -> list[str]:
    """Same role set in poll and Discover. ``poll_mode`` is accepted for the poll CLI."""
    del poll_mode
    return [role_feed_url(role) for role in ROLES]


def canonical_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def split_title(raw: str) -> tuple[str, str]:
    title = (raw or "").strip()
    if " at " in title:
        role, company = title.rsplit(" at ", 1)
        return role.strip(), company.strip()
    return title, ""


def _parse_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    match = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    if match:
        return match.group(1)
    try:
        return parsedate_to_datetime(raw.strip()).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def location_tail(description: str) -> str:
    """Last short line, before a salary separator. Long paragraphs are not a place."""
    text = clean_html_content(description or "") or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    tail = lines[-1].split("·")[0].split("|")[0].strip()
    if len(tail) > _LOCATION_MAX:
        return ""
    return tail


def _item_text(item: ET.Element, tag: str) -> str:
    el = item.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def items_from_feed(root: ET.Element) -> list[dict]:
    out: list[dict] = []
    for item in root.findall(".//item"):
        cats = [
            (el.text or "").strip()
            for el in item.findall("category")
            if el is not None and (el.text or "").strip()
        ]
        out.append({
            "title": _item_text(item, "title"),
            "link": _item_text(item, "link") or _item_text(item, "guid"),
            "pubDate": _item_text(item, "pubDate"),
            "description": _item_text(item, "description"),
            "categories": cats,
        })
    return out


def fetch_rss(url: str) -> ET.Element | None:
    req = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
        "Accept-Encoding": "gzip, deflate",
    })
    try:
        with urlopen(req, timeout=25) as resp:
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return ET.fromstring(raw)
    except Exception as exc:
        log(f"warn: RSS fetch failed for {url}: {exc}", err=True)
        try:
            from poll_log import log_fetch_error

            log_fetch_error(url, exc, url_class="feed_listing", source_id=SITE)
        except Exception:
            pass
        return None


def _us_location(location: str) -> bool:
    from discovery_filters import location_matches_regions

    return bool(location_matches_regions(location, ["us"]))


def normalize_jobs(rows: list, *, skip_keys: set[str] | None = None) -> list[dict]:
    out: list[dict] = []
    known = skip_keys or set()
    for job in rows:
        if not isinstance(job, dict):
            continue
        role, company = split_title(job.get("title") or "")
        if not role or not is_relevant(role):
            continue
        url = canonical_url(job.get("link") or "")
        if not url:
            continue
        description = clean_html_content(job.get("description") or "")
        location = location_tail(job.get("description") or "")
        if not _us_location(location):
            continue
        row = {
            "title": role,
            "company": company,
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": description,
            "date_posted": _parse_date(job.get("pubDate")),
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
    raw: list[dict] = []
    fetch_ok = 0
    fetch_fail = 0
    for url in query_urls(poll_mode=poll_mode):
        root = fetch_rss(url)
        if root is None:
            fetch_fail += 1
            continue
        fetch_ok += 1
        raw.extend(items_from_feed(root))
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
        help="Continuous poll: same role feeds as Discover",
    )
    args = parser.parse_args()
    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-startupjobs.json"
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
