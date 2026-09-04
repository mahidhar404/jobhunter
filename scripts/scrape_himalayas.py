#!/usr/bin/env python3
"""Himalayas public API scraper — https://himalayas.app/jobs/api (no auth).

Himalayas exposes a JSON feed of remote jobs. Credit Himalayas and link back
to the job URL on himalayas.app when surfacing listings.

We fetch the latest page(s) via cursor pagination, keep US-eligible rows
(locationRestrictions includes United States), then apply RELEVANT_KEYWORDS on
title so PM/design/marketing still drop.

Usage:
  python3 scrape_himalayas.py [--out PATH]
"""
from __future__ import annotations

import argparse
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from india_scrape_common import (
    ROOT,
    dedup_by_url,
    fetch_json,
    log,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    load_skip_urls_file,
    url_is_known,
)
from incremental_scrape import (  # noqa: E402
    DEFAULT_CONSECUTIVE_NO_NEW_STOP,
    should_early_stop_no_new,
    update_no_new_streak,
)

from scrape_ats import RELEVANT_KEYWORDS, clean_html_content  # noqa: E402

SITE = "himalayas"
API_URL = "https://himalayas.app/jobs/api"
ATTRIBUTION = (
    "Himalayas API: link jobs to himalayas.app and credit Himalayas as the source."
)
REQUEST_DELAY_S = 0.35
PAGE_LIMIT = 100
MAX_PAGES = 2
# Untagged latest feed is mostly non-ML. ``q=`` actually ranks relevant titles
# (verified 2026-08: "AI Pipeline Engineer", "Lead Data Analyst").
SEARCH_QUERIES = (
    "machine learning",
    "data scientist",
    "data engineer",
    "mlops",
    "ai engineer",
    "llm",
    "analytics engineer",
)
# API returns latest-first via cursor; safe to stop after consecutive
# pages whose raw URLs are all already known.
CONSECUTIVE_NO_NEW_STOP = DEFAULT_CONSECUTIVE_NO_NEW_STOP


def is_relevant(title: str) -> bool:
    t = (title or "").lower()
    return any(kw in t for kw in RELEVANT_KEYWORDS)


def _us_eligible(job: dict) -> bool:
    locs = job.get("locationRestrictions") or []
    if not isinstance(locs, list):
        return False
    joined = " ".join(str(x) for x in locs).lower()
    return "united states" in joined or joined.strip() in ("us", "usa", "u.s.")


def _parse_date(raw) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        try:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc).strftime(
                "%Y-%m-%d"
            )
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(raw, str):
        m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
        return m.group(1) if m else None
    return None


def _location_string(job: dict) -> str:
    locs = job.get("locationRestrictions") or []
    if not isinstance(locs, list) or not locs:
        return "Remote"
    parts = [str(x).strip() for x in locs if str(x).strip()]
    if len(parts) == 1 and parts[0].lower() in ("united states", "us", "usa"):
        return "Remote, US"
    return ", ".join(parts)


def _job_type(raw: str | None) -> str:
    s = re.sub(r"[\s_\-]+", "", str(raw or "").lower())
    if s in ("fulltime", "full", "permanent"):
        return "fulltime"
    if s in ("contractor", "contract", "temporary", "temp"):
        return "contract"
    return "fulltime"


def normalize_jobs(rows: list) -> list[dict]:
    out: list[dict] = []
    for job in rows:
        if not isinstance(job, dict):
            continue
        guid = job.get("guid") or job.get("applicationLink")
        if not guid:
            continue
        if not _us_eligible(job):
            continue
        title = job.get("title") or ""
        if not is_relevant(title):
            continue
        url = job.get("applicationLink") or job.get("guid")
        if not url:
            continue
        company = job.get("companyName") or ""
        description = clean_html_content(job.get("description") or job.get("excerpt") or "")
        out.append({
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": description,
            "date_posted": _parse_date(job.get("pubDate")),
            "job_type": _job_type(job.get("employmentType")),
            "location": _location_string(job),
            "search_term": f"us:{SITE}",
        })
    return out


def _fetch_cursor_pages(
    *,
    q: str | None = None,
    skip_keys: set[str] | None = None,
    early_stop: bool = True,
) -> list[dict]:
    """One cursor walk (latest or ``q=`` search)."""
    rows: list[dict] = []
    cursor: str | None = None
    known = skip_keys or set()
    no_new_streak = 0
    for _ in range(MAX_PAGES):
        params: dict[str, str] = {"limit": str(PAGE_LIMIT)}
        if q:
            params["q"] = q
        if cursor:
            params["cursor"] = cursor
        url = f"{API_URL}?{urlencode(params)}"
        data = fetch_json(url)
        try:
            from poll_log import emit_metrics

            emit_metrics({
                "type": "request",
                "url_class": "aggregator_list",
                "source_id": "himalayas",
                "platform": "himalayas",
                "query": q if q else "latest",
                "status": 200 if data else 0,
                "error_type": "none" if data else "other",
            })
        except Exception:
            pass
        if not isinstance(data, dict):
            break
        batch = data.get("jobs") or []
        if not isinstance(batch, list):
            batch = []
        if early_stop and known and batch:
            page_fresh = False
            for job in batch:
                if not isinstance(job, dict):
                    continue
                link = job.get("applicationLink") or job.get("guid")
                if link and not url_is_known(link, known):
                    page_fresh = True
                    break
            no_new_streak = update_no_new_streak(no_new_streak, page_had_fresh=page_fresh)
            rows.extend(batch)
            if should_early_stop_no_new(no_new_streak, threshold=CONSECUTIVE_NO_NEW_STOP):
                label = f"q={q!r}" if q else "latest"
                log(
                    f"  {SITE}: early-stop ({label}) after {no_new_streak} consecutive "
                    "pages with no new URLs"
                )
                break
        else:
            rows.extend(batch)
        cursor = data.get("nextCursor")
        if not cursor or not batch:
            break
    return rows


def fetch_pages(*, skip_keys: set[str] | None = None, poll_mode: bool = False) -> list[dict]:
    """Latest pages plus targeted ``q=`` searches, then union.

    Untagged latest is newest-first — early-stop on consecutive all-known
    pages is safe. ``q=`` walks are relevance-ranked historically, but live
    2026-08-31 probes showed ``q=`` ignored (identical guids to latest) —
    continuous ``--poll-mode`` therefore skips ``q=`` walks.
    """
    rows: list[dict] = []
    rows.extend(_fetch_cursor_pages(skip_keys=skip_keys, early_stop=True))
    if poll_mode:
        return rows
    for q in SEARCH_QUERIES:
        rows.extend(_fetch_cursor_pages(q=q, skip_keys=skip_keys, early_stop=False))
    return rows


def scrape(*, skip_keys: set[str] | None = None, poll_mode: bool = False) -> list[dict]:
    log(f"  {ATTRIBUTION}")
    raw = fetch_pages(skip_keys=skip_keys, poll_mode=poll_mode)
    jobs = dedup_by_url(normalize_jobs(raw))
    if skip_keys:
        jobs, skipped = filter_out_known_listings(jobs, skip_keys)
        if skipped:
            log(f"  skipped {skipped} already-known URL(s) mid-scrape")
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
        "--poll-mode",
        action="store_true",
        help="Lean continuous poll: latest+cursor only (skip redundant q= walks)",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-himalayas.json"
    )

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    listings = scrape(skip_keys=skip_keys, poll_mode=args.poll_mode)
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")


if __name__ == "__main__":
    main()
