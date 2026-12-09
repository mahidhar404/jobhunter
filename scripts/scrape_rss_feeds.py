#!/usr/bin/env python3
"""RSS bundle scraper — We Work Remotely, Authentic Jobs, Jobspresso (optional).

Sign-in-free public RSS feeds only. Maps items to the standard listing schema.
Feeds have no days-back query param — keep every item in the current XML.
WWR: programming + devops + back-end (not sales/marketing/design). Authentic
Jobs: split keyword queries (ML / data / mlops / applied scientist / AI
engineer) so WP search is not one giant AND. Jobspresso: site feed, still
title-filtered.

Continuous poll ``--poll-mode`` fetches WWR + Authentic Jobs (Jobspresso
stays Discover-only — chronic empty/hash_skip). Discover keeps the full
FEEDS set.

Usage:
  python3 scrape_rss_feeds.py [--out PATH] [--poll-mode]

Writes a JSON array of listings to --out (default: ../listings/<date>-rss_feeds.json).
"""
from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

from india_scrape_common import ROOT, dedup_by_url, log, write_listings
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)

from scrape_ats import clean_html_content  # noqa: E402

SITE = "rss_feeds"
AJ_NS = "https://authenticjobs.com"
AJ_BASE = (
    "https://authenticjobs.com/?feed=job_feed&search_location=remote"
    "&search_keywords="
)

# (parser_id, url, log_label)
FEEDS: list[tuple[str, str, str]] = [
    (
        "weworkremotely",
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "weworkremotely-programming",
    ),
    (
        "weworkremotely",
        "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
        "weworkremotely-devops",
    ),
    (
        "weworkremotely",
        "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
        "weworkremotely-backend",
    ),
    (
        "authenticjobs",
        AJ_BASE + "machine+learning",
        "authenticjobs-ml",
    ),
    (
        "authenticjobs",
        AJ_BASE + "data+scientist",
        "authenticjobs-data-scientist",
    ),
    (
        "authenticjobs",
        AJ_BASE + "data+engineer",
        "authenticjobs-data-engineer",
    ),
    (
        "authenticjobs",
        AJ_BASE + "mlops",
        "authenticjobs-mlops",
    ),
    (
        "authenticjobs",
        AJ_BASE + "analytics+engineer",
        "authenticjobs-analytics",
    ),
    (
        "authenticjobs",
        AJ_BASE + "applied+scientist",
        "authenticjobs-applied-scientist",
    ),
    (
        "authenticjobs",
        AJ_BASE + "ai+engineer",
        "authenticjobs-ai-engineer",
    ),
    (
        "jobspresso",
        "https://jobspresso.co/feed/",
        "jobspresso",
    ),
]

# Poll cruise: WWR + Authentic Jobs. Jobspresso stays Discover-only.
POLL_FEED_PARSER_IDS = frozenset({"weworkremotely", "authenticjobs"})


def feeds_for_mode(*, poll_mode: bool = False) -> list[tuple[str, str, str]]:
    if poll_mode:
        return [row for row in FEEDS if row[0] in POLL_FEED_PARSER_IDS]
    return list(FEEDS)


def is_relevant(title: str) -> bool:
    """Same title gate as ATS / dedup. See scrape_remoteok.is_relevant."""
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


def _parse_date(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", raw)
    if m:
        return m.group(1)
    # RFC822 e.g. "Mon, 01 Sep 2026 12:00:00 GMT"
    from email.utils import parsedate_to_datetime

    try:
        dt = parsedate_to_datetime(raw.strip())
        return dt.date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_rss(url: str) -> ET.Element | None:
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)",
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

            log_fetch_error(url, exc, url_class="feed_listing", source_id="rss_feeds")
        except Exception:
            pass
        return None


def _item_text(item: ET.Element, tag: str) -> str:
    el = item.find(tag)
    return (el.text or "").strip() if el is not None and el.text else ""


def _aj_field(item: ET.Element, local: str) -> str:
    el = item.find(f"{{{AJ_NS}}}{local}")
    return (el.text or "").strip() if el is not None and el.text else ""


def _content_encoded(item: ET.Element) -> str:
    for tag in ("{http://purl.org/rss/1.0/modules/content/}encoded", "description"):
        el = item.find(tag)
        if el is not None and (el.text or "").strip():
            return el.text or ""
    return _item_text(item, "description")


def _split_company_title(raw_title: str) -> tuple[str, str]:
    title = (raw_title or "").strip()
    if ":" in title:
        company, role = title.split(":", 1)
        return company.strip(), role.strip()
    return "", title


def _split_role_at_company(raw_title: str) -> tuple[str, str]:
    """Authentic Jobs titles are now ``Role at Company`` (no company element)."""
    raw = (raw_title or "").strip()
    idx = raw.lower().rfind(" at ")
    if idx <= 0:
        return "", raw
    role = raw[:idx].strip()
    company = raw[idx + 4 :].strip()
    if " - " in company:
        company = company.split(" - ", 1)[0].strip()
    if not role or not company:
        return "", raw
    return company, role


def parse_weworkremotely(root: ET.Element) -> list[dict]:
    out: list[dict] = []
    for item in root.findall(".//item"):
        raw_title = _item_text(item, "title")
        company, title = _split_company_title(raw_title)
        if not title:
            continue
        if not is_relevant(title):
            continue
        job_url = _item_text(item, "link")
        if not job_url:
            continue
        region = _item_text(item, "region")
        description = clean_html_content(_content_encoded(item))
        out.append({
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": _parse_date(_item_text(item, "pubDate")),
            "job_type": "fulltime",
            "location": region or None,
            "search_term": "us:rss:weworkremotely",
        })
    return out


def parse_authenticjobs(root: ET.Element) -> list[dict]:
    out: list[dict] = []
    for item in root.findall(".//item"):
        title = _item_text(item, "title")
        company = _aj_field(item, "company")
        if not company:
            company, title = _split_role_at_company(title)
        if not title or not is_relevant(title):
            continue
        job_url = _item_text(item, "link")
        if not job_url:
            continue
        location = _aj_field(item, "location")
        description = clean_html_content(_content_encoded(item))
        out.append({
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": _parse_date(_item_text(item, "pubDate")),
            "job_type": (_aj_field(item, "job_type") or "fulltime").lower(),
            "location": location or None,
            "search_term": "us:rss:authenticjobs",
        })
    return out


def parse_jobspresso(root: ET.Element) -> list[dict]:
    out: list[dict] = []
    for item in root.findall(".//item"):
        raw_title = _item_text(item, "title")
        company, title = _split_company_title(raw_title)
        if not title:
            title = raw_title
        if not is_relevant(title):
            continue
        job_url = _item_text(item, "link")
        if not job_url:
            continue
        description = clean_html_content(_content_encoded(item))
        out.append({
            "title": title,
            "company": company,
            "site": SITE,
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": _parse_date(_item_text(item, "pubDate")),
            "job_type": "fulltime",
            "location": None,
            "search_term": "us:rss:jobspresso",
        })
    return out


PARSERS = {
    "weworkremotely": parse_weworkremotely,
    "authenticjobs": parse_authenticjobs,
    "jobspresso": parse_jobspresso,
}


def scrape(*, skip_keys: set[str] | None = None, poll_mode: bool = False) -> list[dict]:
    """Fetch each RSS feed once; drop known URLs while parsing.

    Feeds are single-shot XML (no pagination). Early-stop across feeds is
    unsafe (independent sources). Within a feed, items are usually newest
    first but we still keep every relevant unknown — CPU cost is tiny vs
    the network fetch already paid.

    ``poll_mode`` keeps WWR + Authentic Jobs; drops Jobspresso.
    Discover (``poll_mode=False``) keeps the full FEEDS set.
    """
    known = skip_keys or set()
    all_jobs: list[dict] = []
    fetch_ok = 0
    fetch_fail = 0
    for feed_id, url, label in feeds_for_mode(poll_mode=poll_mode):
        root = fetch_rss(url)
        if root is None:
            fetch_fail += 1
            continue
        fetch_ok += 1
        parser = PARSERS.get(feed_id)
        if not parser:
            continue
        jobs = parser(root)
        if known:
            fresh = [j for j in jobs if not listing_is_known(j, known)]
            skipped_here = len(jobs) - len(fresh)
            log(
                f"  got {len(jobs)} relevant from rss:{label}"
                f" ({len(fresh)} new, {skipped_here} known)"
            )
            all_jobs.extend(fresh)
        else:
            log(f"  got {len(jobs)} relevant results from rss:{label}")
            all_jobs.extend(jobs)
    all_jobs = dedup_by_url(all_jobs)
    log(
        f"  got {len(all_jobs)} relevant results from rss-feeds/all "
        f"(fetch_ok={fetch_ok}, fetch_fail={fetch_fail})"
    )
    # Stash for main() soft-fail — keep scrape() return type stable for tests.
    scrape.last_fetch_ok = fetch_ok  # type: ignore[attr-defined]
    scrape.last_fetch_fail = fetch_fail  # type: ignore[attr-defined]
    return all_jobs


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
        help="Lean continuous poll (WWR + Authentic Jobs; skip Jobspresso)",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-rss_feeds.json"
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
    fetch_ok = int(getattr(scrape, "last_fetch_ok", 0) or 0)
    fetch_fail = int(getattr(scrape, "last_fetch_fail", 0) or 0)
    if not listings and fetch_fail > 0 and fetch_ok == 0:
        log(
            f"soft-fail: 0 listings from rss_feeds after {fetch_fail} RSS fetch failed",
            err=True,
        )
        raise SystemExit(2)


if __name__ == "__main__":
    main()
