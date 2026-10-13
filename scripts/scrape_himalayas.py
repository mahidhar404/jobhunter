#!/usr/bin/env python3
"""Himalayas public API scraper — https://himalayas.app/jobs/api (no auth).

Himalayas exposes a JSON feed of remote jobs. Credit Himalayas and link back
to the job URL on himalayas.app when surfacing listings.

We fetch the latest page(s) via cursor pagination, keep US-eligible rows
(locationRestrictions includes United States), then apply the shared title
gate so PM/design/marketing still drop.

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

from scrape_ats import clean_html_content  # noqa: E402

SITE = "himalayas"
API_URL = "https://himalayas.app/jobs/api"
ATTRIBUTION = (
    "Himalayas API: link jobs to himalayas.app and credit Himalayas as the source."
)
REQUEST_DELAY_S = 0.35
PAGE_LIMIT = 100
# Dig a bit deeper when page-1 has mixed fresh; early-stop still caps quiet cost.
MAX_PAGES = 3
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


class HimalayasFetchError(RuntimeError):
    """Raised when the public API is blocked or totally unreachable."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


def is_relevant(title: str) -> bool:
    """Same title gate as ATS / dedup. See scrape_remoteok.is_relevant."""
    from listing_relevance import is_relevant as _lr_relevant

    return bool(_lr_relevant(title))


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


def _fetch_api_page(url: str, *, query: str) -> tuple[dict | None, int | None, str | None]:
    """Himalayas-local GET so 429/5xx surface as blockers (not silent empty)."""
    import json
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    from india_scrape_common import USER_AGENT

    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        },
    )
    status: int | None = None
    err_type = "none"
    data: dict | None = None
    err_msg: str | None = None
    try:
        with urlopen(req, timeout=20) as resp:
            status = int(getattr(resp, "status", None) or resp.getcode() or 200)
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("jobs"), list):
                data = parsed
            else:
                err_type = "parse"
                err_msg = "missing jobs array"
    except HTTPError as exc:
        status = int(exc.code)
        err_type = (
            "http_429" if status == 429
            else "http_5xx" if 500 <= status < 600
            else "http_404" if status in (404, 410)
            else "other"
        )
        err_msg = f"HTTP {status}"
        log(f"warn: himalayas fetch failed for {url}: {exc}", err=True)
    except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        status = 0
        err_type = "timeout" if isinstance(exc, TimeoutError) else "other"
        err_msg = str(exc)[:200]
        log(f"warn: himalayas fetch failed for {url}: {exc}", err=True)
    try:
        from poll_log import emit_metrics

        emit_metrics({
            "type": "request",
            "url_class": "aggregator_list",
            "source_id": "himalayas",
            "platform": "himalayas",
            "query": query,
            "status": status or 0,
            "error_type": err_type,
        })
    except Exception:
        pass
    return data, status, err_msg


def _fetch_cursor_pages(
    *,
    q: str | None = None,
    skip_keys: set[str] | None = None,
    early_stop: bool = True,
) -> tuple[list[dict], int | None, str | None]:
    """One cursor walk (latest or ``q=`` search)."""
    rows: list[dict] = []
    cursor: str | None = None
    known = skip_keys or set()
    no_new_streak = 0
    first_status: int | None = None
    first_err: str | None = None
    query = q if q else "latest"
    for _ in range(MAX_PAGES):
        params: dict[str, str] = {"limit": str(PAGE_LIMIT)}
        if q:
            params["q"] = q
        if cursor:
            params["cursor"] = cursor
        url = f"{API_URL}?{urlencode(params)}"
        data, status, err_msg = _fetch_api_page(url, query=query)
        if not isinstance(data, dict):
            if not rows:
                first_status = status
                first_err = err_msg or "fetch_failed"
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
    return rows, first_status, first_err


def fetch_pages(*, skip_keys: set[str] | None = None, poll_mode: bool = False) -> list[dict]:
    """Latest pages plus targeted ``q=`` searches, then union.

    Untagged latest is newest-first — early-stop on consecutive all-known
    pages is safe. ``q=`` walks are relevance-ranked (not chrono), so
    early-stop is unsafe there; always walk ``SEARCH_QUERIES`` with
    ``early_stop=False`` (still capped by ``MAX_PAGES``).

    ``poll_mode`` is retained for CLI / continuous_poll compatibility. A
    2026-09-15 live probe showed ``q=`` guids disjoint from latest (e.g. US
    DataOps Engineer only via ``q=``), so drip must keep the same ``q=``
    coverage as Discover — do not short-circuit after latest.
    """
    del poll_mode  # signature stable; behavior matches Discover for q=
    rows: list[dict] = []
    latest, status, err = _fetch_cursor_pages(skip_keys=skip_keys, early_stop=True)
    if err and not latest:
        raise HimalayasFetchError(
            err if status is None else f"{err} (status={status})",
            status=status,
        )
    rows.extend(latest)
    for q in SEARCH_QUERIES:
        more, _, _ = _fetch_cursor_pages(q=q, skip_keys=skip_keys, early_stop=False)
        rows.extend(more)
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
        help="Continuous-poll flag (retained); still runs latest+q= SEARCH_QUERIES",
    )
    args = parser.parse_args()

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-himalayas.json"
    )

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    try:
        listings = scrape(skip_keys=skip_keys, poll_mode=args.poll_mode)
    except HimalayasFetchError as exc:
        log(f"  {SITE}: blocked/failed — {exc}", err=True)
        raise SystemExit(2) from exc
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")


if __name__ == "__main__":
    main()
