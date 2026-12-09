#!/usr/bin/env python3
"""Direct scraper for Built In (builtin.com) - a job board with no public
API and no JobSpy support (checked live: JobSpy's supported sites are
LinkedIn/Indeed/Glassdoor/Google/ZipRecruiter/Bayt/Naukri/BDJobs, no
Built In). Reverse-engineered live against real pages rather than any
official docs, since none exist:

- Search results (builtin.com/jobs/<filters>?search=<term>&page=<n>) are
  plain server-rendered HTML with real /job/<slug>/<id> links directly in
  the markup - no JS execution needed to discover them. Pagination is the
  &page=<n> query param that Built In's own pager links use; a /<n> path
  segment after the filter prefix re-serves page 1 (A/B verified live
  2026-08-05, see build_search_url).
- Each job page embeds a small JSON blob passed to a JS init call,
  `Builtin.jobPostInit({"job": {...}})`, containing companyName, title,
  applyUrl / howToApply, and isEasyApply. As of 2026-09 Built In stopped
  embedding absolute external apply URLs in that blob: applyUrl is a
  relative `?handler=ApplyRedirect` that login-walls to a hosted form.
  When the embedded apply field is not a real http(s) company URL, this
  scraper resolves the company's public ATS via GraphQL
  `companyATSDetails` (Greenhouse / Lever / Ashby / Workday CXS /
  Aspentech XML feeds / iCIMS public search) and exact-title-matches the posting.
  isEasyApply stays in the catalog and is tagged Easy Apply. It is not dropped.
- The full job description isn't in that JSON - it's the first
  `bg-midnight` section header's next sibling div ("The Role"), which in
  every page checked contains the complete posting text (What you'll do/
  What you'll bring etc. are subheadings within that same block, not
  separate top-level sections).
- Location isn't in the JSON either, but the page's own <meta
  name="description"> follows a completely consistent Built-In-authored
  template: "<Company> is hiring for a <Title> in <Location>. Find more
  details..." - reliable enough to regex out the location cleanly.

isEasyApply is kept and tagged Easy Apply. A real external http(s) apply
URL is tagged Direct Apply. No resolvable external URL stays ingestible
with no apply-type tag (Unresolved URL), not dropped.

Usage:
  python3 scrape_builtin.py [--out PATH] [--max-pages-per-term N]
                            [--skip-urls PATH]

Writes a JSON array of listings (same schema as scout.py/scrape_ats.py)
to --out (default: ../listings/<date>-builtin.json).

--skip-urls: JSON array of URL keys already in jobs.json / blocked /
partial listing — detail pages for those are not re-fetched. Existing
--out content is seeded so an interrupted run continues without
re-downloading pages already collected.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from known_job_urls import (  # noqa: E402
    load_skip_urls_file,
    url_is_known,
)

BASE = "https://builtin.com"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
# A smaller, broad-coverage subset of scout.py's full 14-term list - Built
# In's own search already ranks by relevance per term, and dedup_listings.py
# downstream re-filters every listing by the full RELEVANT_KEYWORDS list
# anyway, so this only needs enough terms to surface the bulk of postings,
# not exhaustive phrase coverage.
#
# Tuned empirically 2026-08-05 (4 pages/term,
# country=USA, 7-day window, terms evaluated in listed order so each term's
# yield is measured *after* the ones above it). Kept = contributes relevant
# URLs no earlier term already found. Numbers below are relevant URLs that
# term added on top of every preceding term, and that jobs.json didn't have.
SEARCH_TERMS = [
    "machine learning engineer",     # +24
    "data scientist",                # +43
    "data engineer",                 # +31
    "ai engineer",                   # +20 (noisiest of the core five, still pays)
    "applied scientist",             # +3  (low volume, distinct role class)
    "data analyst",                  # +91 - by far the largest gap in the old list
    "research scientist",            # +24
    "analytics engineer",            # +20
    "mlops engineer",                # +10
    "computer vision engineer",      # +5
    "business intelligence engineer",# +4
    "generative ai engineer",        # +3
]
# Dropped after measurement, do not re-add without re-running the benchmark:
#   ai/ml engineer, software engineer machine learning - 39/13 URLs, 100%
#     already found by the core five (0 new).
#   machine learning operations engineer - 100% duplicate of "mlops engineer".
#   quantitative analyst - 5 URLs, none title-relevant (finance noise).
#   nlp engineer, natural language processing engineer - 0 results at all.
#   llm engineer, deep learning engineer - 1 new URL each; those roles are
#     titled "AI/ML Engineer" on Built In and already covered above.
DEFAULT_MAX_PAGES_PER_TERM = 15
# Built In's search has no date-sort - order is relevance-based and a real
# posting can rank many pages deep (verified live: an Intel "Data
# Scientist" req, real Workday apply link, ranked page 9/~207th for the
# plain "data scientist" term - past DEFAULT_MAX_PAGES_PER_TERM=2, so it
# was silently never fetched at all, not filtered out downstream). Rather
# than brute-forcing more pages against an unbounded relevance ranking,
# this narrows the search itself server-side via Built In's own filter
# UI (reverse-engineered from its jobs page's Alpine.js state + the
# criteria echoed back in the page's embedded JSON): a path-segment
# experience-level filter and a `daysSinceUpdated` query param. With both
# applied, the same Intel req moved from page 9 to page 2 of a
# ~230-result set (vs. an unbounded one before) - narrowing the pool
# rather than just paging deeper into it. DEFAULT_MAX_PAGES_PER_TERM is a
# hard safety ceiling; collect_job_urls() also early-stops a term after
# an empty page (zero listings) or CONSECUTIVE_EMPTY_PAGES_STOP consecutive
# pages that add no new job URLs (duplicates already seen this run).
# Do not stop on a partial page — Built In last pages can have fewer than 25
# listings and still contain new URLs.
# Built In's posted-date control presets are 1, 3, 7, and 30 (Past month).
# The daysSinceUpdated query accepts every integer in between (verified live
# 2026-12-08: 10, 21, and 30 return different result sets). 30 is the harvest
# window so a repost aged ~21 days (Comcast "Reposted 22 Days Ago",
# datePosted 21 days back) is inside the search, not dropped before fetch.
SUPPORTED_DAYS_SINCE_UPDATED = tuple(range(1, 31))
DEFAULT_DAYS_SINCE_UPDATED = 30
DAYS_SINCE_UPDATED = DEFAULT_DAYS_SINCE_UPDATED  # CLI/dashboard can override
# National board (builtin.com/jobs) is US-scoped; criteria.country=USA is the
# verified United States filter. allLocations=true clears country and pulls
# non-US — never set that. US Remote stays on the national board (do not force
# /jobs/remote/ which drops on-site US roles).
SEARCH_COUNTRY = "USA"
# Stop paging a search term after this many consecutive pages with no new URLs
# (all duplicates). A truly empty page (zero listings) stops immediately.
CONSECUTIVE_EMPTY_PAGES_STOP = 2
# experiencesFilterOptions aliases, excluding "internship" (not a fit for
# this project's roles) and "expert-leader" (Expert/Leader, 9+ years -
# explicitly excluded, matching the project's existing seniority-exclusion
# policy for Lead/Manager/VP titles elsewhere in the pipeline).
EXPERIENCE_LEVEL_ALIASES = ["entry-level", "junior", "mid-level", "senior"]
# Observed live: a first attempt at this used 4 concurrent workers for
# job-detail fetches and got 429'd on 280 of 369 requests within under a
# minute. Built In is a consumer-facing website with real bot-detection/
# rate-limiting, not a dedicated public API like Greenhouse/Lever/Ashby -
# unlike scrape_ats.py's fetch loop, this stays fully sequential with a
# real per-request delay, plus retry-with-backoff specifically for 429s
# (a transient "slow down", not "this page doesn't exist" - conflating
# the two would wrongly drop real jobs that just got rate-limited).
FETCH_DELAY_S = 1.5  # was 1.2; slightly politer baseline across ticks
SEARCH_PAGE_DELAY_S = 1.2
DELAY_CAP_S = 12.0  # was 8; hold elevated delay longer after 429 storms
DELAY_GROWTH = 1.6
SUCCESS_STREAK_TO_DECAY = 8  # was 5; decay slower so inter-tick cools less
DELAY_DECAY = 0.9
MAX_429_RETRIES = 3
RETRY_BACKOFF_S = (5, 12, 30)  # was (3, 8, 20)
# Persist adaptive delay across poll ticks so each subprocess does not
# restart at FETCH_DELAY_S and re-burn the 429 budget.
PACING_STATE_NAME = "builtin_pacing.json"
PACING_STATE_MAX_AGE_S = 6 * 3600
# After this many exhausted-429 hits in one run, abort remaining detail
# fetches (circuit opens via continuous_poll blocker markers).
MAX_EXHAUSTED_429_PER_RUN = 8
# After a detail pass for a search fingerprint yields 0 usable rows, do not
# re-crawl the same URL set until this cool-down (matches Built In circuit).
DETAIL_EXHAUSTED_RETRY_S = 3 * 3600
# Consecutive job-page login/challenge hits before aborting the detail crawl.
DETAIL_BLOCKER_STREAK_STOP = 3
# Sidecar next to --search-fp-out (or ROOT/logs) so empty-listing recovery
# only forces detail once per search fingerprint.
DETAIL_DONE_FP_NAME = "builtin_detail_done_fp.json"
# Never solve CAPTCHA / login — detect and abort so poll can circuit-open.
_BUILTIN_BLOCKER_RE = re.compile(
    r"(sign\s*in\s+to\s+(continue|apply|view)"
    r"|log\s*in\s+to\s+(continue|apply|view)"
    r"|create\s+(an\s+)?account\s+to\s+apply"
    r"|cf-browser-verification"
    r"|/cdn-cgi/challenge-platform/(?!scripts/jsd/)"
    r"|cf-turnstile\b"
    r"|attention\s+required|access\s+denied|unusual\s+traffic"
    r"|just\s+a\s+moment\.{0,3}\s*</title>"
    r"|checking\s+your\s+browser"
    r"|please\s+verify\s+you\s+are\s+a\s+human"
    r"|captcha)",
    re.I,
)
_last_search_blocker: str | None = None


def normalize_days_since_updated(value) -> int:
    """Allowlist Built In UI filter values only; raise ValueError otherwise."""
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"days_since_updated must be one of {SUPPORTED_DAYS_SINCE_UPDATED}"
        ) from None
    if days not in SUPPORTED_DAYS_SINCE_UPDATED:
        raise ValueError(
            f"days_since_updated must be one of {SUPPORTED_DAYS_SINCE_UPDATED}, got {days}"
        )
    return days


def looks_like_builtin_blocker(html: str | None) -> str | None:
    """Return a short blocker reason, or None. Never solves CAPTCHA/login."""
    if not html:
        return None
    if _BUILTIN_BLOCKER_RE.search(html):
        low = html.lower()
        if "captcha" in low or "turnstile" in low:
            return "captcha"
        if "sign in" in low or "log in" in low or "create an account" in low:
            return "login_wall"
        return "challenge"
    return None


def detail_done_fp_path(search_fp_out: str | Path | None = None) -> Path:
    """Sidecar path for 'detail already attempted for this search FP'."""
    if search_fp_out:
        return Path(search_fp_out).resolve().parent / DETAIL_DONE_FP_NAME
    return Path(__file__).resolve().parent.parent / "logs" / DETAIL_DONE_FP_NAME


def read_detail_done_record(
    search_fp_out: str | Path | None = None,
) -> dict | None:
    path = detail_done_fp_path(search_fp_out)
    try:
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None


def write_detail_done_fp(
    fingerprint: str | None,
    *,
    listing_count: int = 0,
    search_fp_out: str | Path | None = None,
) -> None:
    if not fingerprint:
        return
    path = detail_done_fp_path(search_fp_out)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "search_fingerprint": str(fingerprint),
                    "listing_count": int(listing_count),
                    "updated_at": datetime.now().astimezone().isoformat(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        log(f"warn: could not write detail-done FP: {exc}", err=True)


def detail_exhausted_for_fp(
    fingerprint: str | None,
    *,
    search_fp_out: str | Path | None = None,
    now: datetime | None = None,
    retry_after_s: int = DETAIL_EXHAUSTED_RETRY_S,
) -> bool:
    """True when we already detail-crawled this search set recently (no thrash)."""
    if not fingerprint:
        return False
    rec = read_detail_done_record(search_fp_out)
    if not rec:
        return False
    if str(rec.get("search_fingerprint") or "") != str(fingerprint):
        return False
    # Non-empty prior detail for this FP means hash_skip should keep listings;
    # exhausted only applies when that pass left 0 usable rows.
    if int(rec.get("listing_count") or 0) > 0:
        return False
    ts_raw = rec.get("updated_at")
    if not ts_raw:
        return True
    try:
        ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
    except ValueError:
        return True
    now = now or datetime.now().astimezone()
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=now.tzinfo)
    age_s = (now - ts).total_seconds()
    return age_s < max(60, int(retry_after_s))


def build_search_url(
    term: str,
    page: int = 1,
    *,
    days_since_updated: int = DEFAULT_DAYS_SINCE_UPDATED,
    experience_aliases: list[str] | None = None,
    country: str = SEARCH_COUNTRY,
) -> str:
    """Build a Built In jobs search URL (experience path + query filters).

    Pagination uses ``?page=N`` - the form Built In's own pager links use.
    Re-verified live 2026-08-05 with an A/B of both forms (with and without
    ``country``/experience filters): ``?page=2`` returned 25 URLs none of
    which were on page 1, while the ``/2`` path segment returned page 1's
    markup again (0-1 new URLs). A path segment silently caps every term at
    one page, so do not switch back without re-running that A/B.
    """
    days = normalize_days_since_updated(days_since_updated)
    aliases = experience_aliases if experience_aliases is not None else EXPERIENCE_LEVEL_ALIASES
    filter_prefix = "/".join(aliases)
    q = quote(term)
    url = (
        f"{BASE}/jobs/{filter_prefix}?search={q}"
        f"&daysSinceUpdated={days}&country={quote(country)}"
    )
    if page > 1:
        url += f"&page={page}"
    return url

# Adaptive pacing for one scrape run (search + detail share the same throttle).
_current_delay_s = FETCH_DELAY_S
_success_streak = 0
_pw_fallback_hits = 0
_exhausted_429_hits = 0
_abort_on_429 = False


def _pacing_state_path() -> Path:
    return Path(__file__).resolve().parent.parent / "logs" / PACING_STATE_NAME


def load_persisted_pacing() -> None:
    """Restore delay from prior tick so we do not re-hammer after 429."""
    global _current_delay_s, _success_streak
    path = _pacing_state_path()
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return
    if not isinstance(data, dict):
        return
    try:
        saved_at = float(data.get("saved_at") or 0)
    except (TypeError, ValueError):
        return
    if saved_at <= 0 or (time.time() - saved_at) > PACING_STATE_MAX_AGE_S:
        return
    try:
        delay = float(data.get("delay_s") or FETCH_DELAY_S)
    except (TypeError, ValueError):
        return
    _current_delay_s = max(FETCH_DELAY_S, min(DELAY_CAP_S, delay))
    _success_streak = 0
    if _current_delay_s > FETCH_DELAY_S:
        log(f"pacing: restored delay {_current_delay_s:.1f}s from prior tick")


def save_persisted_pacing() -> None:
    path = _pacing_state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({
                "delay_s": round(float(_current_delay_s), 3),
                "saved_at": time.time(),
                "exhausted_429": int(_exhausted_429_hits),
            })
            + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def log(msg: str, *, err: bool = False) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", file=sys.stderr if err else sys.stdout, flush=True)


def _bump_delay_after_429() -> None:
    global _current_delay_s, _success_streak
    _success_streak = 0
    _current_delay_s = min(DELAY_CAP_S, max(_current_delay_s, FETCH_DELAY_S) * DELAY_GROWTH)
    log(f"pacing: delay raised to {_current_delay_s:.1f}s after 429")
    save_persisted_pacing()


def _note_fetch_success() -> None:
    global _current_delay_s, _success_streak
    _success_streak += 1
    if _success_streak >= SUCCESS_STREAK_TO_DECAY and _current_delay_s > FETCH_DELAY_S:
        _current_delay_s = max(FETCH_DELAY_S, _current_delay_s * DELAY_DECAY)
        _success_streak = 0
        log(f"pacing: delay cooled to {_current_delay_s:.1f}s")


def _note_exhausted_429() -> bool:
    """Count exhausted 429s; return True when the run should abort."""
    global _exhausted_429_hits, _abort_on_429
    _exhausted_429_hits += 1
    save_persisted_pacing()
    if _exhausted_429_hits >= MAX_EXHAUSTED_429_PER_RUN:
        _abort_on_429 = True
        log(
            "failed: builtin_blocker:http 429 exhausted — aborting remaining fetches",
            err=True,
        )
        return True
    return False


def should_abort_for_429() -> bool:
    return bool(_abort_on_429)


# Detail URLs that exhausted HTTP 429 are not dropped with the tick. The
# poller still merges listings already parsed. This queue is drained later,
# a slice at a time, after DETAIL_RETRY_BACKOFF_S (and after the Built In
# circuit, which the 429 log line still opens).
DETAIL_RETRY_NAME = "builtin_detail_retry.json"
DETAIL_RETRY_BACKOFF_S = 45 * 60
DETAIL_RETRY_PER_RUN = 40


def detail_retry_path() -> Path:
    return Path(__file__).resolve().parent.parent / "logs" / DETAIL_RETRY_NAME


def load_detail_retry() -> dict:
    path = detail_retry_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def due_detail_retry_urls(*, now: float | None = None, limit: int | None = None) -> list[str]:
    """URLs whose 429 backoff has elapsed, capped so one tick cannot re-hammer."""
    rec = load_detail_retry()
    urls = [
        u for u in (rec.get("urls") or [])
        if isinstance(u, str) and u.startswith("http")
    ]
    if not urls:
        return []
    try:
        not_before = float(rec.get("not_before") or 0)
    except (TypeError, ValueError):
        not_before = 0.0
    if (time.time() if now is None else now) < not_before:
        return []
    cap = DETAIL_RETRY_PER_RUN if limit is None else max(0, int(limit))
    return urls[:cap]


def save_detail_retry(urls: list[str], *, now: float | None = None) -> None:
    path = detail_retry_path()
    cleaned: list[str] = []
    seen: set[str] = set()
    for url in urls:
        if not isinstance(url, str) or not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        cleaned.append(url)
    if not cleaned:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        return
    stamp = time.time() if now is None else now
    payload = {
        "urls": cleaned,
        "not_before": stamp + DETAIL_RETRY_BACKOFF_S,
        "reason": "http_429",
        "updated_at": datetime.now().astimezone().isoformat(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    except OSError as exc:
        log(f"warn: could not write detail retry queue: {exc}", err=True)


def record_detail_retry_result(
    *,
    fetched_ok: set[str],
    permanent_miss: set[str],
    deferred: list[str],
    attempted: bool,
) -> int:
    """Drop finished URLs, keep new 429 deferrals, and back off whatever remains."""
    if not deferred and not attempted:
        prior = load_detail_retry().get("urls") or []
        return len(prior) if isinstance(prior, list) else 0
    prior = [
        u for u in (load_detail_retry().get("urls") or [])
        if isinstance(u, str)
    ]
    remaining: list[str] = []
    seen: set[str] = set()
    for url in prior + list(deferred):
        if url in fetched_ok or url in permanent_miss or url in seen:
            continue
        seen.add(url)
        remaining.append(url)
    save_detail_retry(remaining)
    return len(remaining)


def adaptive_sleep(*, search: bool = False) -> None:
    """Sleep using the adaptive delay (search uses a slightly lighter floor)."""
    base = SEARCH_PAGE_DELAY_S if search else FETCH_DELAY_S
    delay = max(base, _current_delay_s) if not search else max(SEARCH_PAGE_DELAY_S, _current_delay_s * 0.85)
    time.sleep(delay)


def _fetch_html_scrapling_http(url: str) -> tuple[str | None, bool]:
    """Scrapling Fetcher (chrome TLS) with the same 429 retry/pacing as urllib.

    Returns (html_or_None, hit_429). Soft-skips when Scrapling is missing/disabled.
    """
    try:
        from scrapling_fetch import fetch_http_scrapling, scrapling_available
    except ImportError:
        return None, False
    if not scrapling_available():
        return None, False

    saw_429 = False
    for attempt in range(MAX_429_RETRIES + 1):
        result = fetch_http_scrapling(
            url,
            timeout=20.0,
            log=lambda m: log(f"scrapling: {m}", err=True),
        )
        if result.ok and result.html:
            _note_fetch_success()
            return result.html, False
        if result.usable and result.html:
            # Thin SPA shell — return it so fetch_html can escalate to browser
            # without wasting another urllib round-trip on the same shell.
            return result.html, False
        if result.status == 429:
            saw_429 = True
            _bump_delay_after_429()
            if attempt < MAX_429_RETRIES:
                wait_s = RETRY_BACKOFF_S[attempt]
                log(
                    f"warn: scrapling 429 for {url}, retrying in {wait_s}s "
                    f"(attempt {attempt + 1}/{MAX_429_RETRIES})",
                    err=True,
                )
                time.sleep(wait_s)
                continue
            log(f"warn: scrapling HTTP 429 exhausted for {url}", err=True)
            _note_exhausted_429()
            return None, True
        if result.status in (404, 410):
            return None, False
        # Soft miss (challenge / empty / other) — fall through to urllib.
        return None, False
    return None, saw_429


def _fetch_html_http(url: str) -> tuple[str | None, bool]:
    """HTTP-only fetch. Returns (html_or_None, hit_429).

    Prefer Scrapling chrome-TLS impersonation when installed; else urllib.
    hit_429 is True when we exhausted retries specifically due to 429s
    (browser fallback is appropriate). Other failures leave hit_429 False.
    """
    html, hit_429 = _fetch_html_scrapling_http(url)
    if html is not None or hit_429:
        return html, hit_429

    saw_429 = False
    for attempt in range(MAX_429_RETRIES + 1):
        req = Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "gzip, deflate",
        })
        try:
            with urlopen(req, timeout=20) as resp:
                from http_decode import decode_http_body

                raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
                html = raw.decode("utf-8", errors="replace")
                _note_fetch_success()
                return html, False
        except HTTPError as exc:
            if exc.code == 429:
                saw_429 = True
                _bump_delay_after_429()
                if attempt < MAX_429_RETRIES:
                    wait_s = RETRY_BACKOFF_S[attempt]
                    log(
                        f"warn: 429 for {url}, retrying in {wait_s}s "
                        f"(attempt {attempt + 1}/{MAX_429_RETRIES})",
                        err=True,
                    )
                    time.sleep(wait_s)
                    continue
                log(f"warn: HTTP 429 exhausted for {url}", err=True)
                _note_exhausted_429()
                return None, True
            log(f"warn: fetch failed for {url}: {exc}", err=True)
            return None, False
        except URLError as exc:
            log(f"warn: fetch failed for {url}: {exc}", err=True)
            return None, False
    return None, saw_429


def _http_needs_browser(html: str | None, *, hit_429: bool) -> bool:
    """Escalate to Stealthy/Dynamic/PW on 429, challenge wall, or thin SPA shell."""
    if hit_429:
        return True
    if html is None:
        return False
    try:
        from pw_fetch_html import is_thin_spa_shell, looks_like_challenge_page
    except ImportError:
        return False
    if looks_like_challenge_page(html):
        return True
    if is_thin_spa_shell(html):
        return True
    return False


def browser_fallback_allowed() -> bool:
    """Poll (JOBHUNTER_SCRAPLING=0) stays HTTP-only — no browser, no Playwright.

    Discover leaves Scrapling on (default) and may still escalate. Tests that
    need urllib→Playwright with Scrapling off can set JOBHUNTER_PLAYWRIGHT=1.
    """
    pw = (os.environ.get("JOBHUNTER_PLAYWRIGHT") or "").strip().lower()
    if pw in ("1", "true", "yes", "on"):
        return True
    scrapling = (os.environ.get("JOBHUNTER_SCRAPLING") or "1").strip().lower()
    return scrapling not in ("0", "false", "no", "off")


def fetch_html(url: str) -> str | None:
    """HTTP first; escalate Scrapling browser then Playwright on soft miss.

    Escalates when HTTP is 429-exhausted, a challenge wall, or a thin SPA shell
    (Ashby/Workable-style). CAPTCHA solving stays off unless
    JOBHUNTER_SCRAPLING_SOLVE_CF=1. Poll sets JOBHUNTER_SCRAPLING=0 so this
    stays HTTP-only (no Playwright on the poll path).
    """
    global _pw_fallback_hits
    if should_abort_for_429():
        return None
    html, hit_429 = _fetch_html_http(url)
    if html is not None and not _http_needs_browser(html, hit_429=hit_429):
        return html
    if html is None and not hit_429 and not _http_needs_browser(html, hit_429=False):
        # Hard miss (404 / transport) — do not burn a browser launch.
        return None
    if not browser_fallback_allowed():
        log(f"poll HTTP-only: skip browser/Playwright for {url}", err=True)
        return html

    reason = "429" if hit_429 else ("thin/challenge" if html else "http-miss")
    try:
        from scrapling_fetch import fetch_browser_scrapling, scrapling_available

        if scrapling_available():
            log(f"scrapling browser fallback ({reason}): {url}")
            browser = fetch_browser_scrapling(
                url,
                log=lambda m: log(f"scrapling: {m}", err=True),
            )
            if browser.usable and browser.html:
                _pw_fallback_hits += 1
                _note_fetch_success()
                log(f"scrapling browser fallback ok for {url}")
                return browser.html
    except ImportError:
        pass

    try:
        from pw_fetch_html import fetch_html_playwright
    except ImportError:
        log("warn: pw_fetch_html unavailable; cannot Playwright-fallback", err=True)
        # Soft keep thin HTTP shell if that is all we have.
        return html
    log(f"pw fallback ({reason}): {url}")
    pw_html = fetch_html_playwright(url, log=lambda m: log(f"pw_fetch: {m}", err=True))
    if pw_html:
        _pw_fallback_hits += 1
        _note_fetch_success()
        log(f"pw fallback ok for {url}")
        return pw_html
    log(f"warn: pw fallback failed for {url}", err=True)
    return html  # prefer thin shell over total miss


def extract_job_urls(search_html: str) -> list[str]:
    return sorted(set(re.findall(r'href="(/job/[^"?]+)"', search_html)))


def fetch_search_html(url: str) -> str | None:
    """Search listing pages: HTTP-only when ``/job/`` hrefs exist; escalate only if empty.

    Poll (JOBHUNTER_SCRAPLING=0) never escalates an empty search page to
    Playwright — 0 hrefs is a failed collect, not a browser crawl.
    """
    global _last_search_blocker
    html, _hit_429 = _fetch_html_http(url)
    found = extract_job_urls(html or "")
    if found:
        _last_search_blocker = None
        return html
    blocker = looks_like_builtin_blocker(html)
    if blocker:
        _last_search_blocker = blocker
        log(f"builtin_blocker:{blocker} on search {url.split('?', 1)[0]}", err=True)
    if not browser_fallback_allowed():
        return html
    return fetch_html(url)


def search_collect_status(urls, prev_fingerprint: str | None) -> str:
    if not urls:
        return "failed"
    if search_urls_unchanged(urls, prev_fingerprint):
        return "hash_skip"
    return "ok"


def unwrap_tracking_redirect(url: str) -> str:
    """Some listings' howToApply is wrapped in an ad-tech click-tracking
    redirect rather than a direct company link - observed live on real
    Optum/UnitedHealth postings: ad.doubleclick.net/ddm/clk/...;...;k?
    <real_url>. Following the tracker redirect would still work (it's a
    genuine HTTP redirect), but landing directly on the real destination
    is more reliable than depending on that hop succeeding."""
    if "doubleclick.net" in url and "?" in url:
        tail = url.split("?", 1)[1]
        if tail.startswith("http://") or tail.startswith("https://"):
            return tail
    return url


_JOB_INIT_RE = re.compile(r"Builtin\.jobPostInit\(")
_COMPANY_INIT_RE = re.compile(r"Builtin\.companyProfileInit\(")
_COMPANY_ALIAS_RE = re.compile(r'href="(/company/([^"/?#]+))"')
_META_DESC_RE = re.compile(r'<meta name="description" content="([^"]+)"')
_LOCATION_RE = re.compile(r"^.+? is hiring for an? .+? in (.+?)\.\s*Find more details")
# Posted dates live in shared posted_date.py (ld+json datePosted + relative
# Posted/Reposted). Re-exported here so existing callers/tests keep working.
from posted_date import extract_date_posted  # noqa: E402

# Per-run caches: Built In no longer embeds external howToApply in jobPostInit
# (2026-09); applyUrl is a login-gated ApplyRedirect. External apply URLs are
# recovered via companyATSDetails (GraphQL) + title match on the company's
# public ATS / XML job feed. Cache so one Optum-sized feed is not re-fetched
# per listing.
_company_ats_cache: dict[str, dict | None] = {}
_ats_title_url_cache: dict[str, dict[str, str]] = {}


def _extract_balanced_json(html: str, start: int) -> dict | None:
    depth = 0
    end = None
    for i in range(start, len(html)):
        c = html[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end is None:
        return None
    try:
        return json.loads(html[start:end])
    except json.JSONDecodeError:
        return None


def _extract_job_init_json(html: str) -> dict | None:
    m = _JOB_INIT_RE.search(html)
    if not m:
        return None
    return _extract_balanced_json(html, m.end())


def normalize_title_key(title: str) -> str:
    """Whitespace/case fold for exact title match against ATS feeds."""
    return re.sub(r"\s+", " ", (title or "").strip().lower())


def extract_company_alias(html: str) -> str | None:
    """First /company/<alias> link on the job page (skip FAQ subpaths)."""
    for _path, alias in _COMPANY_ALIAS_RE.findall(html or ""):
        alias = (alias or "").strip()
        if alias and "/" not in alias:
            return alias
    return None


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    accept: str = "application/json",
    origin: str | None = "https://builtin.com",
    referer: str | None = "https://builtin.com/",
) -> dict | list | None:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    if origin:
        headers["Origin"] = origin
    if referer:
        headers["Referer"] = referer
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=45) as resp:
            raw = resp.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log(f"warn: ATS JSON fetch failed for {url}: {exc}", err=True)
        return None
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None


def _graphql(query: str, variables: dict | None = None) -> dict | None:
    payload: dict = {"query": query}
    if variables is not None:
        payload["variables"] = variables
    data = _http_json(
        "https://api.builtin.com/graphql",
        method="POST",
        body=json.dumps(payload).encode("utf-8"),
    )
    return data if isinstance(data, dict) else None


def fetch_company_ats_details(alias: str) -> dict | None:
    """Return companyATSDetails for a Built In company alias (cached)."""
    key = (alias or "").strip().lower()
    if not key:
        return None
    if key in _company_ats_cache:
        return _company_ats_cache[key]
    html, _hit = _fetch_html_http(f"{BASE}/company/{key}")
    ats = None
    if html:
        m = _COMPANY_INIT_RE.search(html)
        init = _extract_balanced_json(html, m.end()) if m else None
        company_id = (init or {}).get("companyId")
        if company_id is not None:
            data = _graphql(
                "query($id:Int!){ companyByID(id:$id){ companyATSDetails "
                "{ atsType atsUrl atsTracking atsSourceType } } }",
                {"id": int(company_id)},
            )
            company = ((data or {}).get("data") or {}).get("companyByID") or {}
            details = company.get("companyATSDetails")
            if isinstance(details, dict):
                ats = details
    _company_ats_cache[key] = ats
    return ats


def _index_title_urls(pairs: list[tuple[str, str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for title, apply_url in pairs:
        k = normalize_title_key(title)
        url = (apply_url or "").strip()
        if not k or not url.startswith(("http://", "https://")):
            continue
        # First wins — feeds sometimes repeat titles.
        out.setdefault(k, unwrap_tracking_redirect(url))
    return out


def _load_aspentech_xml_titles(ats_url: str) -> dict[str, str]:
    """Parse Built In's Aspentech/webspidermount XML job feeds (title→url)."""
    req = Request(ats_url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/xml, text/xml, */*",
    })
    try:
        with urlopen(req, timeout=90) as resp:
            raw = resp.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log(f"warn: Aspentech feed fetch failed: {exc}", err=True)
        return {}
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        log(f"warn: Aspentech feed XML parse failed: {exc}", err=True)
        return {}
    pairs: list[tuple[str, str]] = []
    for job_el in root.findall("job"):
        title = (job_el.findtext("title") or "").strip()
        url = (job_el.findtext("url") or "").strip()
        if title and url:
            pairs.append((title, url))
    return _index_title_urls(pairs)


def _load_greenhouse_titles(slug: str) -> dict[str, str]:
    data = _http_json(
        f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs",
        origin=None,
        referer=None,
    )
    if not isinstance(data, dict):
        return {}
    pairs = [
        (str(j.get("title") or ""), str(j.get("absolute_url") or ""))
        for j in (data.get("jobs") or [])
        if isinstance(j, dict)
    ]
    return _index_title_urls(pairs)


def _load_lever_titles(slug: str) -> dict[str, str]:
    data = _http_json(
        f"https://api.lever.co/v0/postings/{quote(slug)}?mode=json",
        origin=None,
        referer=None,
    )
    if not isinstance(data, list):
        return {}
    pairs = [
        (str(j.get("text") or j.get("title") or ""), str(j.get("hostedUrl") or j.get("applyUrl") or ""))
        for j in data
        if isinstance(j, dict)
    ]
    return _index_title_urls(pairs)


def _load_ashby_titles(slug: str) -> dict[str, str]:
    data = _http_json(
        f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug)}",
        origin=None,
        referer=None,
    )
    if not isinstance(data, dict):
        return {}
    pairs = [
        (str(j.get("title") or ""), str(j.get("jobUrl") or j.get("applyUrl") or ""))
        for j in (data.get("jobs") or [])
        if isinstance(j, dict)
    ]
    return _index_title_urls(pairs)


_ICIMS_TITLE_PREFIX_RE = re.compile(r"^\d+\s*-\s*")
_ICIMS_JOB_HREF_TITLE_RE = re.compile(
    r'href="((?:https?://[^"]+)?/jobs/\d+/[^"]+/job[^"]*)"[^>]*title="([^"]+)"',
    re.I,
)
_ICIMS_JOB_HREF_H3_RE = re.compile(
    r'href="((?:https?://[^"]+)?/jobs/\d+/[^"]+/job[^"]*)"[^>]*>\s*'
    r'<span[^>]*>\s*Title\s*</span>\s*<h3[^>]*>\s*([^<]+)',
    re.I | re.S,
)


def _icims_portal_base(ats_url: str) -> str | None:
    """Build https://{portal}.icims.com from a Built In atsUrl slug or URL."""
    raw = (ats_url or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        from urllib.parse import urlparse

        parsed = urlparse(raw)
        if not parsed.netloc:
            return None
        return f"{parsed.scheme}://{parsed.netloc}"
    # Built In stores bare portal ids like "careers-healthedge" or "peraton".
    slug = raw.strip("/").split("/")[0]
    if not slug:
        return None
    if slug.endswith(".icims.com"):
        return f"https://{slug}"
    if "." in slug:
        return None
    return f"https://{slug}.icims.com"


def _normalize_icims_job_title(title: str) -> str:
    """Strip iCIMS '1234 - Title' anchor chrome down to the posting title."""
    return _ICIMS_TITLE_PREFIX_RE.sub("", (title or "").strip()).strip()


def _load_icims_titles(ats_url: str, search_text: str) -> dict[str, str]:
    """Title→apply URL from a public iCIMS careers search page.

    Built In ``icims_public`` boards expose no JSON board API we can call
    without auth. Keyword search HTML includes ``/jobs/<id>/<slug>/job``
    anchors with the posting title — enough for exact-title rematch.
    """
    base = _icims_portal_base(ats_url)
    if not base:
        return {}
    q = quote((search_text or "").strip())
    search_url = f"{base}/jobs/search?ss=1&searchKeyword={q}&in_iframe=1"
    req = Request(
        search_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with urlopen(req, timeout=45) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log(f"warn: iCIMS search fetch failed for {base}: {exc}", err=True)
        return {}

    pairs: list[tuple[str, str]] = []
    for href, title in _ICIMS_JOB_HREF_TITLE_RE.findall(html):
        full = href if href.startswith("http") else f"{base}{href}"
        pairs.append((_normalize_icims_job_title(title), full.split("?", 1)[0]))
    for href, title in _ICIMS_JOB_HREF_H3_RE.findall(html):
        full = href if href.startswith("http") else f"{base}{href}"
        pairs.append((_normalize_icims_job_title(title), full.split("?", 1)[0]))
    return _index_title_urls(pairs)


def _load_workday_cxs_titles(ats_url: str, search_text: str) -> dict[str, str]:
    """Workday public CXS jobs endpoint; ats_url ends with /jobs."""
    from urllib.parse import urlparse

    parsed = urlparse(ats_url)
    site_origin = f"{parsed.scheme}://{parsed.netloc}"
    # Site path is usually /<locale>/<site_alias>/...; CXS is /wday/cxs/<tenant>/<site>/jobs
    site_alias = ""
    parts = [p for p in parsed.path.split("/") if p]
    if "cxs" in parts:
        try:
            site_alias = parts[parts.index("cxs") + 2]
        except (ValueError, IndexError):
            site_alias = ""
    referer = f"{site_origin}/en-US/{site_alias}" if site_alias else site_origin
    base = site_origin
    payload = json.dumps({
        "appliedFacets": {},
        "limit": 20,
        "offset": 0,
        "searchText": search_text or "",
    }).encode("utf-8")
    data = _http_json(
        ats_url,
        method="POST",
        body=payload,
        origin=None,
        referer=None,
    )
    if not isinstance(data, dict):
        return {}
    pairs: list[tuple[str, str]] = []
    for j in data.get("jobPostings") or []:
        if not isinstance(j, dict):
            continue
        title = str(j.get("title") or "")
        path = str(j.get("externalPath") or "")
        if not title or not path:
            continue
        if site_alias:
            pairs.append((title, f"{base}/en-US/{site_alias}{path}"))
        else:
            pairs.append((title, base.rstrip("/") + path))
    return _index_title_urls(pairs)


def _ats_title_map(ats: dict, *, title_hint: str = "") -> dict[str, str]:
    """Build/cached title→apply_url map for one companyATSDetails record."""
    ats_type = (ats.get("atsType") or "").strip().lower()
    ats_url = (ats.get("atsUrl") or "").strip()
    if not ats_url:
        return {}
    title_keyed = ats_type in ("workday_public_feed", "icims_public", "icims")
    cache_key = (
        f"{ats_type}|{ats_url}|"
        f"{normalize_title_key(title_hint) if title_keyed else ''}"
    )
    if cache_key in _ats_title_url_cache:
        return _ats_title_url_cache[cache_key]

    mapping: dict[str, str] = {}
    if ats_url.startswith("http") and "webspidermount.com" in ats_url:
        mapping = _load_aspentech_xml_titles(ats_url)
    elif ats_type in ("greenhouse", "greenhouse_public"):
        mapping = _load_greenhouse_titles(ats_url)
    elif ats_type in ("lever", "lever_public"):
        mapping = _load_lever_titles(ats_url)
    elif ats_type in ("ashby", "ashby_public"):
        mapping = _load_ashby_titles(ats_url)
    elif ats_type == "workday_public_feed" and ats_url.startswith("http"):
        mapping = _load_workday_cxs_titles(ats_url, title_hint)
    elif ats_type in ("icims_public", "icims"):
        mapping = _load_icims_titles(ats_url, title_hint)
    elif ats_url.startswith("http") and ats_url.rstrip("/").endswith(".xml"):
        mapping = _load_aspentech_xml_titles(ats_url)
    # rippling / keka / oraclecloud / workable_no_auth: no reliable HTTP title index yet.

    _ats_title_url_cache[cache_key] = mapping
    return mapping


def resolve_external_apply_url(
    *,
    title: str,
    html: str,
    embedded_apply: str,
) -> str | None:
    """Return a real http(s) external apply URL, or None if unusable.

    Built In's jobPostInit (as of 2026-09) exposes ``applyUrl`` as a relative
    ``?handler=ApplyRedirect`` that login-walls to the hosted apply form.
    Prefer a legacy absolute ``howToApply`` / ``applyUrl`` when present; else
    resolve via the company's public ATS / XML feed with exact title match.
    """
    raw = (embedded_apply or "").strip()
    if raw.startswith(("http://", "https://")):
        # Skip Built In-hosted apply destinations.
        if "builtin.com" in raw.lower():
            pass
        else:
            return unwrap_tracking_redirect(raw)

    alias = extract_company_alias(html)
    if not alias:
        return None
    ats = fetch_company_ats_details(alias)
    if not ats:
        return None
    mapping = _ats_title_map(ats, title_hint=title)
    return mapping.get(normalize_title_key(title))


def parse_job_page(url: str, search_term: str) -> dict | None:
    html = fetch_html(url)
    if not html:
        return None

    data = _extract_job_init_json(html)
    if not data:
        blocker = looks_like_builtin_blocker(html)
        if blocker:
            raise RuntimeError(f"builtin_blocker:{blocker}")
        return None
    job = data.get("job") or {}
    easy = bool(job.get("isEasyApply"))

    company = job.get("companyName") or ""
    title = job.get("title") or ""
    if not company or not title:
        return None

    embedded = (
        (job.get("howToApply") or "").strip()
        or (job.get("applyUrl") or "").strip()
    )
    unresolved_apply = False
    if easy:
        # The button is Easy Apply. Keep the Built In listing URL; do not
        # relabel it as a company apply link.
        apply_url = url
    else:
        apply_url = resolve_external_apply_url(
            title=title, html=html, embedded_apply=embedded,
        )
        if not apply_url:
            # Bot wall / unmatched ATS: keep the listing. No apply-type tag.
            unresolved_apply = True
            apply_url = url

    location = None
    m = _META_DESC_RE.search(html)
    if m:
        m2 = _LOCATION_RE.match(m.group(1))
        if m2:
            location = m2.group(1)

    date_posted, date_posted_approx = extract_date_posted(html)

    soup = BeautifulSoup(html, "html.parser")
    role_header = soup.find("div", class_="bg-midnight")
    description = role_header.find_next_sibling("div").get_text(separator="\n", strip=True) \
        if role_header and role_header.find_next_sibling("div") else ""
    if not description:
        return None

    # Keep sub-day relative ISO beside date-only schema datePosted so Open-list
    # age/sort is better than calendar-day / pull-time (Built In chrome is often
    # "Posted 3 Hours Ago" while ld+json is YYYY-MM-DD).
    fallback = None
    if date_posted_approx:
        if not date_posted:
            fallback = date_posted_approx
        elif "T" not in str(date_posted) and "T" in str(date_posted_approx):
            fallback = date_posted_approx

    out = {
        "title": title,
        "company": company,
        "site": "builtin",
        "job_url": url,
        "job_url_direct": apply_url,
        "description": description,
        "date_posted": date_posted,  # from schema.org ld+json "datePosted" (YYYY-MM-DD); None only if absent
        "date_posted_fallback": fallback,
        "job_type": "fulltime",
        "location": location,
        "search_term": search_term,
    }
    if easy:
        out["easy_apply"] = True
        out["apply_kind"] = "easy_apply"
    elif not unresolved_apply:
        out["easy_apply"] = False
        out["apply_kind"] = "direct"
    if unresolved_apply:
        out["unresolved_apply_url"] = True
        out["apply_resolve_status"] = "failed"
        out["apply_resolve_reason"] = "builtin_apply_unresolved"
    return out


def collect_job_urls(
    max_pages_per_term: int,
    *,
    days_since_updated: int = DEFAULT_DAYS_SINCE_UPDATED,
    terms: list[str] | None = None,
) -> dict[str, str]:
    """Returns {job_url: search_term_that_found_it} - first term to find a
    URL wins the attribution, matching scout.py's dedup-by-url approach.

    Pages up to max_pages_per_term (hard ceiling). For each term, stops early
    on a page with zero job listings, or after CONSECUTIVE_EMPTY_PAGES_STOP
    consecutive pages that add no new job URLs (only duplicates already seen
    this run). A partial page of new URLs is not a stop signal. Fetch failure
    counts toward consecutive_empty (retry next page) instead of aborting the
    whole term."""
    days = normalize_days_since_updated(days_since_updated)
    search_terms = list(terms) if terms is not None else list(SEARCH_TERMS)
    urls: dict[str, str] = {}
    global _last_search_blocker
    _last_search_blocker = None
    for term in search_terms:
        consecutive_empty = 0
        for page in range(1, max_pages_per_term + 1):
            search_url = build_search_url(term, page, days_since_updated=days)
            try:
                from poll_log import emit_metrics

                emit_metrics({
                    "type": "request",
                    "url_class": "aggregator_list",
                    "source_id": "builtin",
                    "platform": "builtin",
                    "term": term,
                    "page": page,
                    "robots_allowed": False,
                    "url_redacted": search_url.split("?")[0] + "?…",
                })
            except Exception:
                pass
            html = fetch_search_html(search_url)
            if not html:
                consecutive_empty += 1
                log(
                    f"  {term!r} page {page}: fetch failed "
                    f"(consecutive_empty={consecutive_empty})"
                )
                if consecutive_empty >= CONSECUTIVE_EMPTY_PAGES_STOP:
                    log(
                        f"  {term!r}: early-stop after {consecutive_empty} consecutive "
                        f"empty/failed pages"
                    )
                    break
                continue
            found = extract_job_urls(html)
            if not found and _last_search_blocker and not urls:
                # Login/challenge on first empty search — abort whole collect.
                log(
                    f"  {term!r}: abort collect on builtin_blocker:{_last_search_blocker}",
                    err=True,
                )
                return urls
            new = 0
            for path in found:
                full = BASE + path
                if full not in urls:
                    urls[full] = term
                    new += 1
            log(f"  {term!r} page {page}: {len(found)} listed, {new} new")
            if not found:
                log(f"  {term!r}: early-stop on empty page {page}")
                break
            if new == 0:
                consecutive_empty += 1
                if consecutive_empty >= CONSECUTIVE_EMPTY_PAGES_STOP:
                    log(
                        f"  {term!r}: early-stop after {consecutive_empty} consecutive "
                        f"pages with no new URLs"
                    )
                    break
            else:
                consecutive_empty = 0
            if page < max_pages_per_term:
                adaptive_sleep(search=True)
    return urls


def search_url_fingerprint(urls) -> str:
    """Order-independent hash of Built In search result URLs."""
    from incremental_scrape import listings_fingerprint

    if isinstance(urls, dict):
        keys = urls.keys()
    else:
        keys = urls
    return listings_fingerprint(keys)


def search_urls_unchanged(urls, prev_fingerprint: str | None) -> bool:
    """True when search listing URLs match the previous poll fingerprint."""
    prev = (prev_fingerprint or "").strip()
    if not prev:
        return False
    fp = search_url_fingerprint(urls)
    return bool(fp) and fp == prev


def _load_existing_listings(out_path: Path) -> list[dict]:
    if not out_path.exists() or out_path.stat().st_size == 0:
        return []
    try:
        rows = json.loads(out_path.read_text())
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(rows, list):
        return []
    return [r for r in rows if isinstance(r, dict)]


def main() -> None:
    run_start = time.monotonic()
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--max-pages-per-term", type=int, default=DEFAULT_MAX_PAGES_PER_TERM)
    parser.add_argument(
        "--days-since-updated",
        type=int,
        default=DEFAULT_DAYS_SINCE_UPDATED,
        choices=list(SUPPORTED_DAYS_SINCE_UPDATED),
        help="Built In daysSinceUpdated lookback: 1–30 days (default: 30)",
    )
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to skip (jobs.json / blocked / prior listing)",
    )
    parser.add_argument(
        "--terms", nargs="+", default=None,
        help="Search term subset (continuous poll uses K=6)",
    )
    parser.add_argument(
        "--prev-fingerprint", default=None,
        help="Skip the 8-minute detail crawl when the search URL set is unchanged",
    )
    parser.add_argument(
        "--search-fp-out", default=None,
        help="Write the search-URL fingerprint JSON sidecar (survives Off)",
    )
    args = parser.parse_args()
    days_since_updated = normalize_days_since_updated(args.days_since_updated)
    load_persisted_pacing()

    out_path = Path(args.out) if args.out else Path(__file__).parent.parent / "listings" / f"{date.today().isoformat()}-builtin.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    listings = _load_existing_listings(out_path)
    already_have: set[str] = set()
    for row in listings:
        for f in ("job_url", "job_url_direct", "apply_url"):
            u = row.get(f)
            if u:
                already_have.add(u)
    if listings:
        log(f"seeded {len(listings)} listing(s) from existing {out_path.name}")
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")

    log(
        f"collecting job URLs from search results "
        f"(daysSinceUpdated={days_since_updated}, country={SEARCH_COUNTRY})..."
    )
    url_to_term = collect_job_urls(
        args.max_pages_per_term,
        days_since_updated=days_since_updated,
        terms=args.terms,
    )
    term_count = len(args.terms) if args.terms else len(SEARCH_TERMS)
    log(f"found {len(url_to_term)} unique job URLs across {term_count} search terms")
    status = search_collect_status(url_to_term, args.prev_fingerprint)
    fp = search_url_fingerprint(url_to_term) if url_to_term else None
    if args.search_fp_out and fp:
        out_fp = Path(args.search_fp_out)
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        out_fp.write_text(
            json.dumps({"search_fingerprint": fp}) + "\n",
            encoding="utf-8",
        )
    if status == "failed":
        blocker = _last_search_blocker
        if blocker:
            log(f"failed: builtin_blocker:{blocker} — not hash_skip", err=True)
        else:
            log("failed: 0 search URLs collected — not hash_skip")
        try:
            from poll_log import emit_metrics

            emit_metrics({
                "type": "builtin_stage",
                "source_id": "builtin",
                "stage": "search",
                "outcome": "failed",
                "url_count": 0,
                "detail_skipped": True,
                "blocker": blocker,
            })
        except Exception:
            pass
        out_path.write_text("[]\n", encoding="utf-8")
        raise SystemExit(2)
    retry_urls = due_detail_retry_urls()
    retries_only = False
    if status == "hash_skip":
        # Prior runs could fingerprint a healthy search set then still write
        # ``[]`` (apply-URL resolve miss). Force detail/ATS resolve once per
        # search FP. Do not thrash: if we already detail-crawled this FP and
        # it stayed empty, keep hash_skip until DETAIL_EXHAUSTED_RETRY_S.
        if not listings:
            if (
                detail_exhausted_for_fp(fp, search_fp_out=args.search_fp_out)
                and not retry_urls
            ):
                log(
                    "hash_skip: empty listing but detail already exhausted "
                    "for this search FP — skip re-crawl (no empty-detail thrash)"
                )
                try:
                    from poll_log import emit_metrics

                    emit_metrics({
                        "type": "builtin_stage",
                        "source_id": "builtin",
                        "stage": "search",
                        "outcome": "hash_skip",
                        "url_count": len(url_to_term),
                        "detail_skipped": True,
                        "detail_exhausted": True,
                    })
                except Exception:
                    pass
                log(
                    f"left {out_path} unchanged (hash_skip/exhausted) "
                    f"(total {time.monotonic() - run_start:.1f}s)"
                )
                return
            if retry_urls and detail_exhausted_for_fp(fp, search_fp_out=args.search_fp_out):
                log(
                    "hash_skip: detail exhausted for this search FP — "
                    f"draining {len(retry_urls)} deferred 429 detail URL(s)"
                )
                retries_only = True
            else:
                log("hash_skip suppressed: on-disk listing empty — run detail crawl")
                status = "ok"
        else:
            if not retry_urls:
                log("hash_skip: search URL set unchanged — skip detail crawl")
                try:
                    from poll_log import emit_metrics

                    emit_metrics({
                        "type": "builtin_stage",
                        "source_id": "builtin",
                        "stage": "search",
                        "outcome": "hash_skip",
                        "url_count": len(url_to_term),
                        "detail_skipped": True,
                    })
                except Exception:
                    pass
                log(
                    f"left {out_path} unchanged (hash_skip) "
                    f"(total {time.monotonic() - run_start:.1f}s)"
                )
                return
            log(
                "hash_skip: search URL set unchanged — "
                f"draining {len(retry_urls)} deferred 429 detail URL(s)"
            )
            retries_only = True

    skipped_unusable = 0  # no title/company/description, or fetch returned nothing
    fetch_failed = 0  # 404/malformed/exhausted 429 retries - not the same thing, don't conflate in the log
    blocker_streak = 0
    detail_blocker: str | None = None
    deferred: list[str] = []
    fetched_ok: set[str] = set()
    permanent_miss: set[str] = set()
    for url in retry_urls:
        if url in already_have or url_is_known(url, skip_keys):
            fetched_ok.add(url)
    # Only fetch detail pages we don't already have. Due 429 retries are
    # included even when this tick's search terms no longer list them.
    if retries_only:
        to_fetch = {
            url: "429-retry"
            for url in retry_urls
            if url not in fetched_ok
        }
    else:
        to_fetch = {
            url: term for url, term in url_to_term.items()
            if url not in already_have and not url_is_known(url, skip_keys)
        }
        for url in retry_urls:
            if url not in fetched_ok:
                to_fetch.setdefault(url, "429-retry")
    skipped_known = (
        0 if retries_only
        else sum(1 for url in url_to_term if url not in to_fetch)
    )
    if skipped_known:
        log(f"skipping {skipped_known} URL(s) already known / previously collected")
    total = len(to_fetch)
    items = list(to_fetch.items())
    idx = 0
    while idx < total:
        if should_abort_for_429():
            detail_blocker = detail_blocker or "http 429 exhausted"
            deferred.extend(url for url, _term in items[idx:])
            log("abort detail: 429 budget exhausted for this tick", err=True)
            break
        url, term = items[idx]
        hits_before = _exhausted_429_hits
        try:
            job = parse_job_page(url, term)
        except RuntimeError as exc:
            msg = str(exc)
            if msg.startswith("builtin_blocker:"):
                detail_blocker = msg.split(":", 1)[1] or "challenge"
                blocker_streak += 1
                log(f"warn: {msg} for {url}", err=True)
                if blocker_streak >= DETAIL_BLOCKER_STREAK_STOP:
                    log(
                        f"abort detail: {blocker_streak} consecutive "
                        f"builtin_blocker:{detail_blocker}",
                        err=True,
                    )
                    break
                idx += 1
                continue
            log(f"warn: parse failed for {url}: {exc}", err=True)
            fetch_failed += 1
            permanent_miss.add(url)
            idx += 1
            continue
        except Exception as exc:
            log(f"warn: parse failed for {url}: {exc}", err=True)
            fetch_failed += 1
            permanent_miss.add(url)
            idx += 1
            continue
        if job:
            listings.append(job)
            fetched_ok.add(url)
            blocker_streak = 0
        elif _exhausted_429_hits > hits_before or should_abort_for_429():
            deferred.append(url)
            blocker_streak = 0
        else:
            skipped_unusable += 1
            permanent_miss.add(url)
            blocker_streak = 0
        idx += 1
        if total and (idx % 20 == 0 or idx == total):
            log(f"  processed {idx}/{total} ({len(listings)} usable so far)")
            # Written periodically, not just at the end - if this run gets
            # killed by the caller's own timeout, whatever's completed so
            # far survives on disk instead of the whole run vanishing.
            out_path.write_text(json.dumps(listings, indent=2, default=str))
        if idx < total and not should_abort_for_429():
            adaptive_sleep(search=False)

    out_path.write_text(json.dumps(listings, indent=2, default=str))
    write_detail_done_fp(
        fp,
        listing_count=len(listings),
        search_fp_out=args.search_fp_out,
    )
    save_persisted_pacing()
    log(f"skipped {skipped_unusable} (empty page, or no title/company/description)")
    if skipped_known:
        log(f"skipped {skipped_known} (already known / collected)")
    if _pw_fallback_hits:
        log(f"playwright fallback succeeded {_pw_fallback_hits} time(s)")
    log(f"wrote {len(listings)} listings -> {out_path} (total {time.monotonic() - run_start:.1f}s)")
    queued = record_detail_retry_result(
        fetched_ok=fetched_ok,
        permanent_miss=permanent_miss,
        deferred=deferred,
        attempted=bool(retry_urls),
    )
    if deferred:
        log(f"queued {queued} detail URL(s) for HTTP 429 retry after backoff")
    partial_429 = should_abort_for_429() and bool(listings)
    stage_outcome = "ok"
    if partial_429:
        stage_outcome = "partial"
    elif detail_blocker or should_abort_for_429():
        stage_outcome = "failed"
    try:
        from poll_log import emit_metrics

        emit_metrics({
            "type": "builtin_stage",
            "source_id": "builtin",
            "stage": "detail",
            "outcome": stage_outcome,
            "url_count": len(url_to_term),
            "listing_count": len(listings),
            "detail_skipped": False,
            "blocker": detail_blocker,
            "deferred_429": len(deferred),
        })
    except Exception:
        pass
    # A 429 storm with rows already parsed must exit 0 so the poller merges
    # them. The "http 429 exhausted" line still opens the Built In circuit,
    # which is the backoff that keeps the next tick from hammering.
    if partial_429:
        log(
            "partial: http 429 exhausted during detail — "
            f"keeping {len(listings)} listing(s) for merge",
            err=True,
        )
        return
    if should_abort_for_429() and not listings:
        log("failed: builtin_blocker:http 429 exhausted during detail", err=True)
        raise SystemExit(2)
    if detail_blocker:
        log(f"failed: builtin_blocker:{detail_blocker} during detail", err=True)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
