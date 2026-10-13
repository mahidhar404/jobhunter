"""Shared helpers for the India Wave-A scrapers (Internshala / Hirist /
Cutshort / Adzuna).

These scrapers only READ public listing pages / official APIs at personal,
low volume — polite rate limits, a plain descriptive User-Agent, and no
login / CAPTCHA solving (see PLAYBOOK). They normalize to the same listing
shape every other scraper writes so dedup_listings.py and
write_discovered_jobs.py can consume them unchanged:

    title, company, site, job_url, job_url_direct, description,
    date_posted, job_type, location, search_term

The region gate in discovery_filters.py keeps their India roles only when
the India region is enabled; these scrapers deliberately do NOT re-implement
the region filter (single source of truth).
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from listings_write import write_listing_text
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_API_WORKERS = 6
MAX_API_WORKERS = 12

# Plain, honest UA — we are a personal agent, not pretending to be a browser
# farm. Kept identical to the ATS scraper's UA for consistency.
USER_AGENT = "Mozilla/5.0 (compatible; job-hunter-agent/1.0)"

# Software / data categories only (keeps volume + relevance sane). dedup's
# RELEVANT_KEYWORDS still filter titles downstream; these just scope queries.
SEARCH_TERMS = [
    "machine learning",
    "data scientist",
    "data engineer",
    "data analyst",
    "ai engineer",
    "software engineer",
    "backend developer",
    "python developer",
]


def log(msg: str, *, err: bool = False) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", file=sys.stderr if err else sys.stdout, flush=True)


def polite_sleep(seconds: float) -> None:
    """Small delay between requests to stay well under any rate limit."""
    if seconds > 0:
        time.sleep(seconds)


def api_workers_from_env() -> int:
    raw = (os.environ.get("SCRAPE_API_WORKERS") or "").strip()
    try:
        n = int(raw) if raw else DEFAULT_API_WORKERS
    except ValueError:
        n = DEFAULT_API_WORKERS
    return max(1, min(MAX_API_WORKERS, n))


def fetch_json_many(
    urls: list[str],
    *,
    max_workers: int | None = None,
) -> list[tuple[str, object | None]]:
    """Fetch independent JSON URLs in parallel (I/O-bound public APIs)."""
    if not urls:
        return []
    workers = max_workers if max_workers is not None else api_workers_from_env()
    if workers <= 1 or len(urls) <= 1:
        return [(url, fetch_json(url)) for url in urls]
    by_url: dict[str, object | None] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(fetch_json, url): url for url in urls}
        for fut in as_completed(futs):
            by_url[futs[fut]] = fut.result()
    return [(url, by_url.get(url)) for url in urls]


def count_fetch_results(
    rows: list[tuple[str, object | None]],
) -> tuple[int, int]:
    """Return (ok, fail) counts for ``fetch_json_many`` results."""
    ok = 0
    fail = 0
    for _url, data in rows:
        if data is None:
            fail += 1
        else:
            ok += 1
    return ok, fail


def count_listing_payloads(
    rows: list[tuple[str, object | None]],
    *,
    shape: str,
) -> tuple[int, int]:
    """Count bodies that are listing payloads, not error objects.

    ``shape='list'``: a JSON array (RemoteOK), including ``[]``.
    ``shape='jobs'``: an object with a ``jobs`` array (Remotive, Jobicy),
    including ``{"jobs": []}``. A message/error object is a failure so
    continuous poll does not record hash_skip or unchanged success.
    """
    ok = 0
    fail = 0
    for _url, data in rows:
        if shape == "list":
            good = isinstance(data, list)
        elif shape == "jobs":
            good = isinstance(data, dict) and isinstance(data.get("jobs"), list)
        else:
            good = data is not None
        if good:
            ok += 1
        else:
            fail += 1
    return ok, fail


def exit_if_all_fetches_failed(
    *,
    site: str,
    fetch_ok: int,
    fetch_fail: int,
    wrote: int,
) -> None:
    """Soft-fail (exit 2) when every JSON fetch died and nothing was written.

    Distinguishes dead APIs from legitimate all-known empties so continuous
    poll backs off / circuits instead of hash_skip-blind success on ``[]``.
    """
    if wrote > 0:
        return
    if fetch_fail <= 0 or fetch_ok > 0:
        return
    log(
        f"soft-fail: 0 listings from {site} after {fetch_fail} fetch_json failed",
        err=True,
    )
    raise SystemExit(2)


def fetch_json(url: str, *, headers: dict | None = None, timeout: int = 20,
               method: str = "GET", body: bytes | None = None):
    """GET/POST JSON; returns parsed data or None on any failure (no raise)."""
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        hdrs.update(headers)
    req = Request(url, data=body, method=method, headers=hdrs)
    try:
        with urlopen(req, timeout=timeout) as resp:
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return json.loads(raw)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        log(f"warn: fetch_json failed for {url}: {exc}", err=True)
        try:
            from poll_log import log_fetch_error

            status = exc.code if isinstance(exc, HTTPError) else None
            log_fetch_error(url, exc, status=status, url_class="aggregator_list")
        except Exception:
            pass
        return None


def fetch_html(url: str, *, headers: dict | None = None, timeout: int = 20) -> str | None:
    """Plain HTML GET; returns text or None on any failure (no raise)."""
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        hdrs.update(headers)
    req = Request(url, headers=hdrs)
    try:
        with urlopen(req, timeout=timeout) as resp:
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return raw.decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError) as exc:
        log(f"warn: fetch_html failed for {url}: {exc}", err=True)
        return None


def write_listings(out_path: Path, listings: list[dict]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_listing_text(out_path, json.dumps(listings, indent=2, default=str))


def dedup_by_url(listings: list[dict]) -> list[dict]:
    """Drop rows sharing a job_url (first wins)."""
    seen: set[str] = set()
    out: list[dict] = []
    for item in listings:
        url = item.get("job_url") or ""
        key = url or f"{item.get('company')}|{item.get('title')}"
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def load_web_keys() -> dict:
    """Load optional API keys from an ignored secrets file (web_keys.json).

    The file is git-ignored and holds provider keys (e.g. Adzuna). Missing
    file / bad JSON → empty dict so callers can skip cleanly. Env vars take
    precedence over this file (handled by each caller).
    """
    path = ROOT / "web_keys.json"
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
