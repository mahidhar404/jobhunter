#!/usr/bin/env python3
"""Internshala (India) job scraper — software / data categories.

Internshala is the easiest India HTML source (early-career + tech roles). We
fetch its public keyword job-search pages at a polite rate and parse the
server-rendered job cards. No login, no CAPTCHA, low volume (see PLAYBOOK).

Live DOM selectors on internshala.com can change; the parse is deliberately
defensive (multiple selector fallbacks) and the fetch never raises. If the
markup drifts the source yields zero rows rather than crashing discovery —
re-check selectors against a saved page if counts drop to zero unexpectedly.

Card pages omit JD/date; we optionally enrich from public detail pages
(JobPosting ld+json / text containers). Challenge/block walls are skipped —
never solved.

Usage:
  python3 scrape_internshala.py [--out PATH] [--max-pages N] [--max-detail N]

Writes a JSON array of listings (shared schema) to --out
(default: ../listings/<date>-internshala.json).
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from block_page import classify_page_content
from india_scrape_common import (
    ROOT,
    dedup_by_url,
    fetch_html,
    log,
    polite_sleep,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)
from scrape_ats import (  # noqa: E402
    clean_html_content,
    description_from_job_html,
    jobposting_fields_from_html,
)

SITE = "internshala"
BASE = "https://internshala.com"
# Category keyword slugs Internshala understands in /jobs/keywords-<slug>/.
CATEGORY_SLUGS = [
    "data-science",
    "machine-learning",
    "data-engineering",
    "data-analytics",
    "software-development",
    "python-development",
    "backend-development",
    "artificial-intelligence",
]
REQUEST_DELAY_S = 1.5
DETAIL_DELAY_S = 0.8
DEFAULT_MAX_DETAIL = 80


def _first_text(node, selectors: list[str]) -> str:
    for sel in selectors:
        el = node.select_one(sel)
        if el and el.get_text(strip=True):
            return el.get_text(strip=True)
    return ""


def _abs_url(href: str) -> str:
    if not href:
        return ""
    if href.startswith("http"):
        return href
    return f"{BASE}{href}" if href.startswith("/") else f"{BASE}/{href}"


def _normalize_india_location(raw: str) -> str:
    loc = (raw or "").strip()
    if not loc:
        return "India"
    if "india" in loc.lower():
        return loc
    if loc.lower() in ("work from home", "wfh", "remote", "hybrid", "anywhere"):
        return f"{loc}, India"
    return loc


def parse_html(html: str, *, search_term: str = "") -> list[dict]:
    """Parse an Internshala job-search page into shared-shape listings.

    Cards live in ``div.individual_internship``; title/company/location use a
    few selector fallbacks so a minor class rename doesn't zero the source.
    """
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    out: list[dict] = []
    cards = soup.select("div.individual_internship") or soup.select("[data-href*='/job/detail']")
    for card in cards:
        title = _first_text(card, [
            ".job-internship-name", ".job-title-href", "h3.job-internship-name",
            ".profile", "h3",
        ])
        company = _first_text(card, [
            ".company-name", "p.company-name", ".company_name", ".company h4",
        ])
        location = _first_text(card, [
            ".locations a", ".location_link", ".locations span", ".row-1-item .location_link",
        ])
        # Detail link: an anchor to /job/detail/... or the card's data-href.
        href = ""
        link = card.select_one("a.job-title-href") or card.select_one("a[href*='/job/detail']")
        if link and link.get("href"):
            href = link["href"]
        if not href:
            href = card.get("data-href") or ""
        url = _abs_url(href)
        if not (title and url):
            continue
        out.append({
            "title": title,
            "company": company or "",
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": "",
            "date_posted": None,
            "job_type": "fulltime",
            "location": _normalize_india_location(location),
            "search_term": f"india:{SITE}:{search_term}" if search_term else f"india:{SITE}",
        })
    return out


def _detail_description(html: str) -> str:
    """Prefer JobPosting / #job-description, then Internshala text containers."""
    text = (description_from_job_html(html) or "").strip()
    if len(text) >= 40:
        return text
    soup = BeautifulSoup(html, "html.parser")
    for sel in (".text-container", ".internship_details", ".detail_view"):
        node = soup.select_one(sel)
        if not node:
            continue
        cleaned = clean_html_content(str(node)).strip()
        if len(cleaned) > len(text):
            text = cleaned
    return text


def enrich_listing_from_detail(job: dict) -> dict:
    """Fill empty description/date from the public detail page (no CAPTCHA solve)."""
    url = job.get("job_url") or ""
    if not url:
        return job
    if (job.get("description") or "").strip() and job.get("date_posted"):
        return job
    html = fetch_html(url)
    if not html:
        return job
    kind = classify_page_content(html)
    if kind in ("challenge", "blocked"):
        log(f"  skip detail (block={kind}): {url[:80]}", err=True)
        return job
    meta = jobposting_fields_from_html(html)
    desc = _detail_description(html)
    if desc and not (job.get("description") or "").strip():
        job["description"] = desc
    if meta.get("date_posted") and not job.get("date_posted"):
        job["date_posted"] = meta["date_posted"]
    if meta.get("location") and not (job.get("location") or "").strip():
        job["location"] = meta["location"]
    return job


def enrich_listings(listings: list[dict], *, max_detail: int) -> list[dict]:
    """Fetch detail pages for stubs missing JD/date (polite cap)."""
    if max_detail <= 0:
        return listings
    enriched = 0
    for job in listings:
        if enriched >= max_detail:
            break
        need = not (job.get("description") or "").strip() or not job.get("date_posted")
        if not need:
            continue
        enrich_listing_from_detail(job)
        enriched += 1
        polite_sleep(DETAIL_DELAY_S)
    if enriched:
        log(f"  enriched {enriched} listing(s) from detail pages")
    return listings


def scrape(*, max_pages: int, skip_keys: set[str] | None = None) -> list[dict]:
    """Paginate Internshala category pages; drop known URLs as pages arrive.

    No early-stop on all-known: category pages are not proven date-sorted.
    """
    listings: list[dict] = []
    known = skip_keys or set()
    for slug in CATEGORY_SLUGS:
        for page in range(1, max_pages + 1):
            url = f"{BASE}/jobs/keywords-{slug}/page-{page}/" if page > 1 \
                else f"{BASE}/jobs/keywords-{slug}/"
            html = fetch_html(url)
            rows = parse_html(html or "", search_term=slug.replace("-", " "))
            if not rows:
                break
            if known:
                fresh = [r for r in rows if not listing_is_known(r, known)]
                skipped_here = len(rows) - len(fresh)
                listings.extend(fresh)
                log(
                    f"  got {len(rows)} results from {SITE}/{slug} p{page}"
                    f" ({len(fresh)} new, {skipped_here} known)"
                )
            else:
                listings.extend(rows)
                log(f"  got {len(rows)} results from {SITE}/{slug} p{page}")
            polite_sleep(REQUEST_DELAY_S)
    return dedup_by_url(listings)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--max-pages", type=int, default=2)
    parser.add_argument(
        "--max-detail",
        type=int,
        default=DEFAULT_MAX_DETAIL,
        help="Max detail-page fetches for empty JD/date (0=skip).",
    )
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to drop (jobs.json / blocked / prior listing)",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-internshala.json"
    )
    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    listings = scrape(max_pages=max(1, args.max_pages), skip_keys=skip_keys)
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    listings = enrich_listings(listings, max_detail=max(0, args.max_detail))
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")


if __name__ == "__main__":
    main()
