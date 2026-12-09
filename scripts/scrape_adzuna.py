#!/usr/bin/env python3
"""Adzuna job scraper via the official Adzuna Jobs API (India `in` or US `us`).

Register a free app at https://developer.adzuna.com/ to get an APP_ID +
APP_KEY, then provide them via either:

  * env vars ADZUNA_APP_ID / ADZUNA_APP_KEY (take precedence), or
  * an ignored secrets file web_keys.json at the workspace root:
        {"adzuna_app_id": "...", "adzuna_app_key": "..."}

If neither is present the source SKIPS cleanly: it writes an empty listings
file, prints a UI-visible "disabled/skipped (no Adzuna API keys)" line, and
exits 0 (never crashes discovery). **US yield is 0 without keys** — this
script never invents or requires committed secrets.

Pagination: Adzuna caps ``results_per_page`` at 50. US defaults to 3 pages
per search term (150/term, ~1s delay between requests, 14 US terms ≈ 42
calls). India stays 1 page unless ``--max-pages`` is set. Hard cap is 5
pages so a CLI typo cannot hammer the API.

Transient failures (429/5xx, timeouts, URL errors) are retried with
backoff and exit 2 on exhaustion — they must never look like an empty
successful page (that used to early-break pagination and drop jobs).

JD quality: the search API returns a truncated ``description`` (~500 chars,
often ending in ``…``). There is no fuller detail endpoint; ``/land/ad/{id}``
is a click-tracker (often Appcast) and ``/details/{id}`` is frequently 404.
This scraper stores the cleaned API snippet as best-available text and sets
``adzuna_id`` for identity. Full JDs come from ATS apply-URL resolve +
``backfill_missing_jds`` (not from extra Adzuna API calls).

Incremental Discover runs:
  * ``--max-days`` → Adzuna ``max_days_old`` (recency window)
  * ``sort_by=date`` so pages are newest-first
  * ``--skip-urls`` drops already-known listings and early-stops a term after
    consecutive pages that add no unknown URLs (avoids full 42-call crawls)

Usage:
  python3 scrape_adzuna.py [--country in|us] [--out PATH]
                           [--results-per-term N] [--max-pages N]
                           [--max-days N] [--skip-urls PATH]

Writes a JSON array of listings (same schema as the other scrapers) to --out
(default: ../listings/<date>-adzuna-in.json or -adzuna-us.json).
"""
from __future__ import annotations

import argparse
import html as html_module
import os
import re
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from india_scrape_common import (
    ROOT,
    SEARCH_TERMS,
    dedup_by_url,
    fetch_json,
    load_web_keys,
    log,
    polite_sleep,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)

SITE = "adzuna"
REQUEST_DELAY_S = 1.0
ADZUNA_FETCH_ATTEMPTS = 3  # 2 retries after the first transient failure
ADZUNA_BACKOFF_BASE_S = 1.0  # exponential: 1s, 2s, 4s between transient retries
# Do not treat these as "empty page" — silent break would drop remaining pages.
ADZUNA_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})


class AdzunaTransientError(Exception):
    """Adzuna origin/network failure after retries — not an empty-success scrape."""

    def __init__(self, status: int, url: str, *, detail: str | None = None):
        self.status = int(status)
        self.url = url
        self.detail = detail
        if detail:
            super().__init__(f"Adzuna transient {self.status} for {url}: {detail}")
        else:
            super().__init__(f"Adzuna HTTP {self.status} for {url}")


def adzuna_retry_backoff_s(attempt: int) -> float:
    """Sleep before retry attempt ``attempt`` (0-based after a transient failure)."""
    return ADZUNA_BACKOFF_BASE_S * (2 ** max(0, int(attempt)))


def fetch_adzuna_json(url: str):
    """One Adzuna GET.

    Raises ``HTTPError`` for retryable statuses (429/5xx), and
    ``URLError`` / ``TimeoutError`` / ``ValueError`` for network or decode
    failures. Hard 4xx is logged and returns None (caller must not treat that
    like a successful empty results page without checking).
    """
    hdrs = {
        "User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)",
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate",
    }
    req = Request(url, method="GET", headers=hdrs)
    try:
        with urlopen(req, timeout=20) as resp:
            from http_decode import decode_http_body
            import json as _json

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return _json.loads(raw)
    except HTTPError as exc:
        if exc.code in ADZUNA_RETRYABLE_HTTP:
            raise
        log(f"warn: fetch_adzuna_json failed for {url}: {exc}", err=True)
        return None
    except (URLError, TimeoutError, ValueError):
        # Let scrape() retry; do not map timeouts to empty pages.
        raise


ADZUNA_MAX_RESULTS_PER_PAGE = 50
ADZUNA_MAX_PAGES_CAP = 5
US_DEFAULT_MAX_PAGES = 3
IN_DEFAULT_MAX_PAGES = 1
# With sort_by=date, one all-known page usually means deeper pages are older
# known inventory; require two consecutive no-new pages to avoid a mixed page.
CONSECUTIVE_NO_NEW_STOP = 2

# US terms mirror scout.py's JobSpy queries; India uses india_scrape_common.
US_SEARCH_TERMS = [
    "machine learning engineer",
    "ai engineer",
    "data scientist",
    "data engineer",
    "mlops engineer",
    "applied scientist",
    "computer vision engineer",
    "nlp engineer",
    "research engineer",
    "generative ai engineer",
    "llm engineer",
    "analytics engineer",
    "ai research scientist",
    "ml platform engineer",
]

COUNTRY_CONFIG = {
    "in": {
        "api_base": "https://api.adzuna.com/v1/api/jobs/in/search",
        "out_suffix": "adzuna-in",
        "search_term_prefix": "india:adzuna",
        "log_label": "adzuna",
    },
    "us": {
        "api_base": "https://api.adzuna.com/v1/api/jobs/us/search",
        "out_suffix": "adzuna-us",
        "search_term_prefix": "us:adzuna",
        "log_label": "adzuna-us",
    },
}


def _resolve_keys() -> tuple[str | None, str | None]:
    """Env vars win; fall back to web_keys.json. Missing → (None, None)."""
    app_id = os.environ.get("ADZUNA_APP_ID")
    app_key = os.environ.get("ADZUNA_APP_KEY")
    if app_id and app_key:
        return app_id, app_key
    keys = load_web_keys()
    app_id = app_id or keys.get("adzuna_app_id") or keys.get("ADZUNA_APP_ID")
    app_key = app_key or keys.get("adzuna_app_key") or keys.get("ADZUNA_APP_KEY")
    return (app_id or None), (app_key or None)


def normalize_adzuna_description(raw: str | None) -> str:
    """Clean Adzuna API description (HTML entities / tags → plain text).

    The Jobs search API truncates descriptions at ~500 characters with a
    trailing ellipsis. There is no official fuller-text field or detail
    endpoint — callers must upgrade via ATS apply URL / extract.
    """
    text = html_module.unescape(raw or "")
    text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_results(
    data: dict | None, *, search_term: str = "", country: str = "in",
) -> list[dict]:
    """Map an Adzuna search-response dict to the shared listing shape."""
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    for job in data.get("results") or []:
        if not isinstance(job, dict):
            continue
        url = job.get("redirect_url")
        if not url:
            continue
        company = ((job.get("company") or {}) if isinstance(job.get("company"), dict) else {}).get(
            "display_name"
        )
        location = ((job.get("location") or {}) if isinstance(job.get("location"), dict) else {}).get(
            "display_name"
        )
        if country == "in":
            loc_str = (location or "").strip()
            if not loc_str:
                location = "India"
            elif "india" not in loc_str.lower() and loc_str.lower() in ("remote", "work from home", "wfh", "hybrid"):
                location = f"{loc_str}, India"
        created = job.get("created") or ""
        prefix = COUNTRY_CONFIG[country]["search_term_prefix"]
        adzuna_id = job.get("id")
        row = {
            "title": job.get("title") or "",
            "company": company or "",
            "site": SITE,
            "job_url": url,
            "job_url_direct": url,
            "description": normalize_adzuna_description(job.get("description")),
            "date_posted": created[:10] if isinstance(created, str) and created else None,
            "job_type": "fulltime",
            "location": location,
            "search_term": f"{prefix}:{search_term}" if search_term else prefix,
        }
        if adzuna_id is not None and str(adzuna_id).strip():
            row["adzuna_id"] = str(adzuna_id).strip()
        out.append(row)
    return out


def resolve_max_pages(country: str, max_pages_arg: int | None) -> int:
    """US defaults to 3 pages/term; India 1. Hard-cap 5. None = use default."""
    default = US_DEFAULT_MAX_PAGES if country == "us" else IN_DEFAULT_MAX_PAGES
    raw = default if max_pages_arg is None else max_pages_arg
    return max(1, min(int(raw), ADZUNA_MAX_PAGES_CAP))


def scrape(
    app_id: str,
    app_key: str,
    *,
    country: str,
    results_per_term: int,
    max_pages: int,
    max_days: int | None = None,
    skip_keys: set[str] | None = None,
    terms: list[str] | None = None,
) -> list[dict]:
    """Fetch Adzuna search pages; optionally skip known URLs and early-stop.

    When ``skip_keys`` is set, known listings are dropped as pages arrive and
    a term stops after ``CONSECUTIVE_NO_NEW_STOP`` pages that add nothing new
    (empty or all-known). Without skip keys, behavior matches the historical
    full-page crawl (still bounded by ``max_pages`` + ``max_days_old``).
    """
    cfg = COUNTRY_CONFIG[country]
    api_base = cfg["api_base"]
    log_label = cfg["log_label"]
    terms = terms or (SEARCH_TERMS if country == "in" else US_SEARCH_TERMS)
    known = skip_keys or set()
    listings: list[dict] = []
    for term in terms:
        consecutive_no_new = 0
        for page in range(1, max_pages + 1):
            params = (
                f"app_id={app_id}&app_key={app_key}"
                f"&results_per_page={results_per_term}"
                f"&what={term.replace(' ', '%20')}"
                f"&sort_by=date"
                f"&content-type=application/json"
            )
            if max_days:
                params += f"&max_days_old={int(max_days)}"
            url = f"{api_base}/{page}?{params}"
            data = None
            last_exc: BaseException | None = None
            for attempt in range(ADZUNA_FETCH_ATTEMPTS):
                try:
                    data = fetch_adzuna_json(url)
                    last_exc = None
                    break
                except HTTPError as exc:
                    last_exc = exc
                    if (
                        exc.code in ADZUNA_RETRYABLE_HTTP
                        and attempt < ADZUNA_FETCH_ATTEMPTS - 1
                    ):
                        polite_sleep(adzuna_retry_backoff_s(attempt))
                        continue
                    raise AdzunaTransientError(exc.code, url) from exc
                except (URLError, TimeoutError, ValueError) as exc:
                    last_exc = exc
                    if attempt < ADZUNA_FETCH_ATTEMPTS - 1:
                        polite_sleep(adzuna_retry_backoff_s(attempt))
                        continue
                    raise AdzunaTransientError(
                        0, url, detail=f"{type(exc).__name__}: {exc}",
                    ) from exc
            if last_exc is not None:
                if isinstance(last_exc, HTTPError):
                    raise AdzunaTransientError(last_exc.code, url) from last_exc
                raise AdzunaTransientError(
                    0, url, detail=f"{type(last_exc).__name__}: {last_exc}",
                ) from last_exc
            # Hard 4xx / unexpected None must not look like end-of-results.
            if data is None:
                raise AdzunaTransientError(0, url, detail="empty_response")
            if not isinstance(data, dict):
                raise AdzunaTransientError(0, url, detail="non_object_response")
            try:
                from poll_log import emit_quota
                emit_quota({
                    "provider": "adzuna",
                    "term": term,
                    "page": page,
                    "status": "ok" if (data.get("results") or []) else "empty",
                    "calls_today": None,
                    "daily_budget": 45,
                })
            except Exception:
                pass
            rows = normalize_results(data, search_term=term, country=country)
            if not rows:
                break
            if known:
                fresh = [r for r in rows if not listing_is_known(r, known)]
                skipped_here = len(rows) - len(fresh)
                listings.extend(fresh)
                log(
                    f"  got {len(rows)} results from {log_label}/{term} p{page}"
                    f" ({len(fresh)} new, {skipped_here} known)"
                )
                if not fresh:
                    consecutive_no_new += 1
                    if consecutive_no_new >= CONSECUTIVE_NO_NEW_STOP:
                        log(
                            f"  {log_label}/{term}: early-stop after "
                            f"{consecutive_no_new} consecutive pages with no new URLs"
                        )
                        break
                else:
                    consecutive_no_new = 0
            else:
                listings.extend(rows)
                log(f"  got {len(rows)} results from {log_label}/{term} p{page}")
            polite_sleep(REQUEST_DELAY_S)
    return dedup_by_url(listings)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--country", choices=sorted(COUNTRY_CONFIG), default="in",
        help="Adzuna country API (in=India, us=United States).",
    )
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--results-per-term", type=int, default=ADZUNA_MAX_RESULTS_PER_PAGE,
        help="Adzuna results_per_page (API max 50).",
    )
    parser.add_argument(
        "--max-pages", type=int, default=None,
        help="Pages per search term (US default 3, India default 1, cap 5).",
    )
    parser.add_argument(
        "--max-days", type=int, default=None,
        help="Recency window in days (sent as Adzuna max_days_old).",
    )
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to drop (jobs.json / blocked / prior listing)",
    )
    parser.add_argument(
        "--terms", nargs="+", default=None,
        help="Search term subset (continuous poll round-robin)",
    )
    args = parser.parse_args()

    country = args.country
    cfg = COUNTRY_CONFIG[country]
    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-{cfg['out_suffix']}.json"
    )

    app_id, app_key = _resolve_keys()
    if not app_id or not app_key:
        # Clean skip — write empty file so the merge step finds nothing, and
        # print a UI-visible status the dashboard log surfaces.
        write_listings(out_path, [])
        log(f"disabled/skipped ({cfg['log_label']}): no Adzuna API keys "
            f"(set ADZUNA_APP_ID/ADZUNA_APP_KEY or web_keys.json)")
        log(f"wrote 0 listings -> {out_path}")
        return

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    try:
        listings = scrape(
            app_id, app_key,
            country=country,
            results_per_term=max(1, min(args.results_per_term, ADZUNA_MAX_RESULTS_PER_PAGE)),
            max_pages=resolve_max_pages(country, args.max_pages),
            max_days=args.max_days if args.max_days and args.max_days > 0 else None,
            skip_keys=skip_keys,
            terms=args.terms,
        )
    except AdzunaTransientError as exc:
        log(f"failed: {exc}", err=True)
        raise SystemExit(2) from exc
    # Belt-and-suspenders: scrape() already drops known rows when skip_keys
    # is set; re-filter covers the no-skip path and any race with rebuild.
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")


if __name__ == "__main__":
    main()
