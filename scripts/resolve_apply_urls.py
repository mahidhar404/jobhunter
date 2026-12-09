#!/usr/bin/env python3
"""Resolve aggregator (LinkedIn/Indeed/…) apply URLs to the company ATS page.

When a job's apply_url is LinkedIn (signin wall / Easy Apply hide the offsite
link):
  1. Opt-in authenticated path: if ``linkedin_resolve_profile`` has a login,
     open the LinkedIn job URL in Chrome-for-Testing with that profile, follow
     offsite Apply redirect, and capture company/ATS ``apply_url`` (never Easy
     Apply submit, never CAPTCHA solve). See ``linkedin_resolve_apply.py``.
  2. Else (or on miss): search the public web for the same posting and upgrade
     apply_url only at high confidence (title + company alias + distinctive JD
     overlap, or company-host job URL). LinkedIn is kept on job_url /
     source_url / alternate_urls.

Discovery / prune order for unresolved aggregators (reliable-only, no SERP):
  existing apply_url / sibling → board unwrap → ATS board API → LinkedIn HTTP
  (if LinkedIn) → only then stamp failed/no_external and Unresolved URL prune.
  Public SERP (Brave/Bing/DDG/CSE) is not used during Discover; manual CLI
  ``--all`` / ``--reresolve-deleted`` may still opt into search.

Public search still never scrapes authenticated LinkedIn for discovery.
Authenticated LinkedIn is only for apply-URL redirect capture via the dedicated
profile.

Never: submit applications, solve CAPTCHA, bypass Workday/iCIMS/Akamai, or use
applicant PII.

Resolve path for public company+title recovery (fail soft):
  0. Direct ATS board APIs (Ashby/Greenhouse/Lever/…) using ats_companies.json
     slugs + company-name slug guesses — finds jobs.ashbyhq.com the way a
     Google ``Title Company`` search would, without depending on HTML SERPs
  1. Google CSE if GOOGLE_CSE_KEY / GOOGLE_CSE_KEYS + GOOGLE_CSE_CX are set
     (multiple keys rotate on 403/429/quota)
  2. Brave Search HTML / Bing HTML / DuckDuckGo HTML (no key)
  3. Brave Search API if BRAVE_SEARCH_API_KEY is set
  4. JSearch if JSEARCH_API_KEY is set

Keys may also live in gitignored web_keys.json (Adzuna pattern). Never scrape
google.com HTML.

Usage:
  python3 scripts/resolve_apply_urls.py JOB_ID              # dry-run one
  python3 scripts/resolve_apply_urls.py --all               # dry-run LinkedIn/aggregator jobs
  python3 scripts/resolve_apply_urls.py --all --write       # persist high-confidence upgrades
  python3 scripts/resolve_apply_urls.py JOB_ID --write
  python3 scripts/resolve_apply_urls.py --all --limit 20 --delay 2.5
  python3 scripts/resolve_apply_urls.py --reresolve-deleted --write --limit 0
  # limit 0 = keep draining checkpointed chunks (40/cycle) until backlog empty;
  # or pass --limit 100 for a single bounded batch.

Dry-run is the default. --write records medium-confidence candidates without
overwriting apply_url. Easy Apply / CAPTCHA / profile lock skip public search;
other LinkedIn misses (http_error, no_external, …) always search before prune.
Dashboard does not background-reresolve pruned Unresolved URL rows; resolution
runs inline at Discover time only (reliable methods above).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
import http.cookiejar
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_urls import (  # noqa: E402
    apply_url_is_accepted_hop_destination,
    enrich_listing_urls,
    is_aggregator_url,
    is_ats_or_company_apply,
    is_easy_apply_job,
    is_intermediate_board_url,
    is_known_ats_url,
    normalize_url,
)
from jd_fingerprint import description_text, normalize_jd_text  # noqa: E402
from jobs_lock import locked_jobs_for_read, locked_jobs_for_write  # noqa: E402


def _sqlite_jobs() -> bool:
    try:
        from jobs_lock import use_jobs_db

        return bool(use_jobs_db())
    except Exception:
        return False


def _read_one_job(job_id: str) -> dict | None:
    """One payload. SQLite reads that row; JSON mode still scans the file."""
    jid = str(job_id or "")
    if _sqlite_jobs():
        try:
            import jobs_db

            job = jobs_db.get_job(jid, readonly=True)
        except Exception:
            job = None
        return dict(job) if isinstance(job, dict) else None
    with locked_jobs_for_read() as data:
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        return dict(job) if isinstance(job, dict) else None


@contextmanager
def _locked_one_job(job_id: str):
    """Mutate one job. SQLite upserts that row instead of the full store."""
    jid = str(job_id or "")
    if _sqlite_jobs():
        from jobs_lock import locked_job_for_write

        with locked_job_for_write(jid) as job:
            yield job if isinstance(job, dict) else None
        return
    with locked_jobs_for_write() as data:
        job = next((j for j in data.get("jobs") or [] if j.get("id") == job_id), None)
        yield job if isinstance(job, dict) else None
from text_normalize import normalize_company, normalize_title  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT / "logs"
PROGRESS_FILE = LOGS_DIR / "resolve_apply_urls_progress.json"
RERESOLVE_PROGRESS_FILE = LOGS_DIR / "reresolve_unresolved_deleted_progress.json"
REGISTRY_FILE = ROOT / "ats_companies.json"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# Phrase-overlap gate for high confidence. LinkedIn vs ATS text almost never
# hash-equal (jd_fingerprint); this is overlap of distinctive shingles.
HIGH_OVERLAP = 0.20
DEFAULT_DELAY_S = 2.5
CONF_RANK = {"high": 0, "medium": 1, "low": 2}
APPLY_RESOLVE_MSG_MAX = 200

# Machine reason → compact status stamped on the job.
_REASON_STATUS = {
    "easy_apply": "easy_apply",
    "closed_posting": "closed_posting",
    "no_external_apply": "no_external",
    "not_needed": "skipped",
    "medium_no_overwrite": "skipped",
    "not_logged_in": "skipped",
    "authwall": "skipped",
    "blocked_captcha": "failed",
    "challenge": "failed",
    "site_blocked": "failed",
    "linkedin_apply_href": "ok",
    "linkedin_external_redirect": "ok",
    "upgraded": "ok",
    "ats_board_api": "ok",
    "public_search": "ok",
    "board_unwrap": "ok",
    "careers_search": "ok",
}

# Terminal outcomes — discovery auto-resolve skips these unless apply_url is
# still LinkedIn (ok stamped but never upgraded).
TERMINAL_APPLY_RESOLVE_STATUSES = frozenset({"ok", "easy_apply", "no_external", "closed_posting"})

# Default HTTP batch size for post-discover LinkedIn resolve (clamped 1–40).
DISCOVERY_RESOLVE_HTTP_CONCURRENCY = 36
# Parallel public-search workers for non-LinkedIn + LinkedIn HTTP misses.
DISCOVERY_SEARCH_DEFAULT_WORKERS = 6
DISCOVERY_SEARCH_MAX_WORKERS = 24

# Company careers / job-posting path hints (Greenhouse embeds, /positions/N, …).
_JOB_APPLY_PATH_RE = re.compile(
    r"/(?:jobs?|job-detail|positions?|openings?|careers|opportunit(?:y|ies)|"
    r"requisitions?|apply)(?:/|$)",
    re.I,
)
# Static / CDN paths that contain "/jobs/" (Adzuna og:image, logos) — not apply URLs.
_STATIC_PATH_NOISE_RE = re.compile(
    r"/(?:images?|img|static|assets?|media|cdn|css|js|fonts?|icons?|logos?)"
    r"(?:/|$)",
    re.I,
)
_STATIC_ASSET_EXT_RE = re.compile(
    r"\.(?:png|jpe?g|gif|webp|svg|ico|css|js|mjs|map|woff2?|ttf|eot|pdf|"
    r"mp4|webm|mp3|zip|gz)(?:\?|#|$)",
    re.I,
)
_GH_JID_RE = re.compile(r"(?:^|&)gh_jid=\d+", re.I)
_NUMERIC_JOB_ID_RE = re.compile(r"/\d{5,}(?:/|$)")
# Ashby / Lever-style UUID job ids in the path.
_ATS_UUID_RE = re.compile(
    r"/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?:/|$)",
    re.I,
)

# Public board JSON endpoints used when HTML SERPs miss ATS hosts.
_ATS_BOARD_API = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "smartrecruiters": (
        "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100"
    ),
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}",
}
_ATS_BOARD_PROBE_ORDER = (
    "ashby",
    "greenhouse",
    "lever",
    "smartrecruiters",
    "workable",
)
_ATS_BOARD_CACHE: dict[tuple[str, str], list[dict]] = {}
_ATS_BOARD_CACHE_LOCK = threading.Lock()
_ATS_BOARD_MAX_PROBES = 12

# LinkedIn HTTP/session outcomes that are terminal — do not fall back to search.
_LINKEDIN_TERMINAL_NO_SEARCH = frozenset(
    {"easy_apply", "closed_posting", "blocked_captcha", "profile_in_use", "not_logged_in", "authwall"}
)
# Login/authwall: terminal skip — persist message, never prune/tombstone.
_LINKEDIN_LOGIN_SKIP_REASONS = frozenset({"not_logged_in", "authwall"})
# May soft-delete without a public-search attempt (search cannot help).
# Intentionally excludes not_logged_in/authwall (user must login; keep Open).
_PRUNE_OK_WITHOUT_SEARCH_REASONS = frozenset(
    {"easy_apply", "closed_posting", "blocked_captcha", "profile_in_use"}
)
# Reasons that imply public company+title search already ran (legacy + current).
_SEARCH_ATTEMPTED_REASONS = frozenset(
    {"no_ats_host", "public_search", "unfetchable_ats"}
)

# Cap for re-resolving pruned unresolved_apply_url rows via public search.
# 0 / None = process the full remaining backlog (checkpointed).
RERESOLVE_DELETED_DEFAULT_LIMIT = 0
RERESOLVE_DELETED_DEFAULT_WORKERS = 2
RERESOLVE_DELETED_CHUNK = 25
_AGGREGATOR_RERESOLVE_PRIORITY = (
    "weworkremotely",
    "rss",
    "indeed",
    "remoteok",
    "remotive",
    "jobicy",
    "builtin",
    "authenticjobs",
)

_DEFAULT_RESOLVE_MESSAGES = {
    "not_logged_in": "Open LinkedIn resolve browser first: ./open_linkedin_resolve.sh",
    "authwall": "Open LinkedIn resolve browser first: ./open_linkedin_resolve.sh",
    "blocked_captcha": (
        "CAPTCHA / bot check — stopped (never solve). "
        "Try later or open in browser."
    ),
    "challenge": (
        "Bot check / challenge page — stopped (never solve CAPTCHA). "
        "Try later or open in browser."
    ),
    "site_blocked": (
        "Blocked / suspicious activity — try later or open in browser."
    ),
    "easy_apply": "Easy Apply only (stays on LinkedIn) — not automating apply.",
    "no_external_apply": "No offsite Apply redirect found on LinkedIn.",
    "no_ats_host": "Search did not find a company/ATS apply URL.",
    "unfetchable_ats": "Landed on Workday/iCIMS — left unresolved.",
    "profile_in_use": "LinkedIn resolve profile is locked — close login window first.",
    "browser_error": "LinkedIn resolve browser error.",
    "http_error": "LinkedIn HTTP fetch failed.",
}

UNFETCHABLE_HOST_HINTS = (
    "myworkdayjobs.com",
    "myworkdaysite.com",
    "icims.com",
)

_STOPWORDS = frozenset(
    """
    a an the and or of to for in on with our you will your we are is be at as
    by from this that those these it its they their them was were been being
    have has had do does did not no nor but if then than so such into over
    also can may must should would could about after before more most other
    into per via using including include includes including job role team
    work working experience years year plus ability able strong join us
    company posted applicants apply application sign login linkedin easy
    description requirements responsibilities what youll you'll you'll
    """.split()
)

_HTTP_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_UDDG_RE = re.compile(r"[?&]uddg=([^&\"'#]+)")
_ADZUNA_AD_ID_RE = re.compile(
    r"https?://(?:www\.)?adzuna\.[^/]+/(?:land/ad|details)/(\d+)",
    re.I,
)

# Product / brand names that post on a parent company's ATS board.
# search_ats_boards probes these slugs after the company's own slug guesses.
COMPANY_ATS_BOARD_ALIASES: dict[str, tuple[str, ...]] = {
    # Fin.ai roles are listed on Intercom's Greenhouse board.
    "fin": ("intercom",),
    "finai": ("intercom",),
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _host(url: str) -> str:
    try:
        host = (urlparse(str(url or "")).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def adzuna_details_url(url: str) -> str | None:
    """Map Adzuna land/details URL → canonical ``/details/{id}`` (Apply UI lives here).

    Preserves the original query string when present — Adzuna API ``utm_*`` /
    ``aztt`` tokens often unlock the Apply / ``apply-capture-skip`` controls.
    """
    m = _ADZUNA_AD_ID_RE.search(str(url or ""))
    if not m:
        return None
    host = _host(url) or "adzuna.com"
    # Keep regional Adzuna hosts when present.
    if not host.startswith("adzuna.") and "adzuna." not in host:
        host = "www.adzuna.com"
    elif not host.startswith("www."):
        # www.adzuna.com vs adzuna.co.uk — prefer www for .com
        if host == "adzuna.com":
            host = "www.adzuna.com"
    base = f"https://{host}/details/{m.group(1)}"
    try:
        q = (urlparse(str(url or "")).query or "").strip()
    except ValueError:
        q = ""
    return f"{base}?{q}" if q else base


def adzuna_land_url(url: str) -> str | None:
    """Same Adzuna id as ``/land/ad/{id}``.

    ``/details/{id}`` is often a WAF page over plain HTTP. The land URL is the
    Apply hop and may still embed the Appcast tracker.
    """
    details = adzuna_details_url(url)
    if not details:
        return None
    return details.replace("/details/", "/land/ad/", 1)


def is_adzuna_landing_url(url) -> bool:
    """True for Adzuna details/land pages that front a real apply destination."""
    host = _host(url)
    if not host:
        return False
    # Any Adzuna TLD (com / co.uk / in / …) — never a final employer ATS.
    return host == "adzuna.com" or host.endswith(".adzuna.com") or host.startswith(
        "adzuna."
    ) or ".adzuna." in host


def is_landing_unwrap_url(url) -> bool:
    """Intermediate board mirrors or Adzuna landings we hop off via Apply href."""
    return is_intermediate_board_url(url) or is_adzuna_landing_url(url)


def is_unfetchable_ats(url) -> bool:
    host = _host(url)
    if not host:
        return False
    return any(h in host for h in UNFETCHABLE_HOST_HINTS)


def is_static_asset_url(url) -> bool:
    """True for images/CSS/JS/fonts — never treat as an apply destination.

    Adzuna details pages embed ``…/images/global/jobs/fb_share.png`` (og:image).
    The path contains ``/jobs/``, which used to match ``_JOB_APPLY_PATH_RE`` and
    poison board-unwrap with a CDN PNG (medium "ok", apply_url unchanged).
    """
    s = str(url or "").strip()
    if not s:
        return False
    try:
        p = urlparse(s)
    except ValueError:
        return False
    path = p.path or ""
    if _STATIC_ASSET_EXT_RE.search(path) or _STATIC_ASSET_EXT_RE.search(s):
        return True
    if _STATIC_PATH_NOISE_RE.search(path):
        return True
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    # Known Adzuna static CDN hosts (kxcdn share images / logos).
    if "zunastatic" in host or host.endswith(".kxcdn.com"):
        return True
    return False


def looks_like_job_apply_url(url) -> bool:
    """True for known ATS hosts or company career URLs that look like a job post."""
    s = str(url or "").strip()
    if not s:
        return False
    if is_static_asset_url(s):
        return False
    if is_known_ats_url(s):
        return True
    if not is_ats_or_company_apply(s):
        return False
    try:
        p = urlparse(s)
    except ValueError:
        return False
    path = p.path or ""
    query = p.query or ""
    if _JOB_APPLY_PATH_RE.search(path):
        return True
    if _GH_JID_RE.search(query):
        return True
    # Bare /12345/ on a random company host is too loose (matches /questions/514625/).
    # Only accept numeric ids when the path also has a job-ish segment.
    if _NUMERIC_JOB_ID_RE.search(path) and re.search(
        r"/(?:job|jobs|position|positions|opening|openings|career|careers|"
        r"opportunit|requisition|apply|role|roles)(?:/|$)",
        path,
        re.I,
    ):
        return True
    return False


def is_acceptable_resolve_target(url) -> bool:
    """ATS or company job URL usable as apply_url (not aggregator / Workday / iCIMS)."""
    s = str(url or "").strip()
    if not s or is_aggregator_url(s) or is_unfetchable_ats(s) or is_static_asset_url(s):
        return False
    if is_known_ats_url(s):
        return True
    return bool(is_ats_or_company_apply(s) and looks_like_job_apply_url(s))


def is_resolved_apply_url(url) -> bool:
    """True when apply_url is already a company/ATS destination (not aggregator)."""
    s = str(url or "").strip()
    if not s or is_aggregator_url(s) or is_static_asset_url(s):
        return False
    return bool(is_ats_or_company_apply(s))


def is_fetchable_ats_url(url) -> bool:
    """ATS / company job URL we can try to fetch without bypassing Akamai/CAPTCHA."""
    return is_acceptable_resolve_target(url)


def is_unwrap_destination_url(url) -> bool:
    """True for a real final apply destination after intermediate-board unwrap.

    Accepts known ATS including Workday/iCIMS (valid apply_url even though we
    do not fetch their JD HTML for scoring), plus company career job URLs.
    Never accepts aggregators, intermediate mirrors, or static CDN assets.
    """
    s = str(url or "").strip()
    if not s or is_aggregator_url(s) or is_intermediate_board_url(s):
        return False
    if is_static_asset_url(s):
        return False
    if is_known_ats_url(s):
        return True
    return bool(is_ats_or_company_apply(s) and looks_like_job_apply_url(s))


def is_linkedin_apply_hop_destination_url(url) -> bool:
    """True for any post-Apply landing LinkedIn resolve may store as apply_url.

    Yogesh (2026-09-18): after the Apply control, Dice / Jooble / Indeed /
    company sites / ATS are all valid. Only reject empty/non-http, static
    assets, and still-on-LinkedIn destinations (Easy Apply stays prune).
    """
    s = str(url or "").strip()
    if not s.startswith(("http://", "https://")):
        return False
    if is_static_asset_url(s):
        return False
    host = _host(s)
    if not host or "linkedin.com" in host:
        return False
    return True


# Canonical hop predicate lives in apply_urls (re-exported for rau.* callers).


def is_adzuna_apply_hop_destination_url(url) -> bool:
    """True for any post-Apply landing Adzuna unwrap may store as apply_url.

    Yogesh (2026-09-16): the Apply → "No thanks, take me to the job" hop
    destination is valid even when it is still an aggregator (LinkedIn,
    Indeed, Jooble/Jobly, …), a company site, or an Appcast final. Only reject
    empty/non-http, static assets, still-on-Adzuna shells, and mid-hop
    ``click.appcast.io`` trackers (keep following those).
    """
    s = _sanitize_unwrap_url(url)
    if not s.startswith(("http://", "https://")):
        return False
    if is_static_asset_url(s):
        return False
    if is_adzuna_landing_url(s):
        return False
    host = _host(s)
    if host == "click.appcast.io" or host.endswith(".click.appcast.io"):
        return False
    return True


_META_REFRESH_RE = re.compile(
    r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]+content=["\']?\d+\s*;\s*url=([^"\'>\s]+)',
    re.I,
)
_APPLY_ANCHOR_RE = re.compile(
    r"""<a\b[^>]*href=["']([^"']+)["'][^>]*>\s*(?:[^<]*\b)?(?:apply(?:\s+now)?|apply\s+on|apply\s+for\s+this\s+job|external\s+apply|continue\s+to\s+application|take\s+me\s+to\s+the\s+job)(?:\b[^<]*)?\s*</a>""",
    re.I,
)
_HREF_APPLY_ATTR_RE = re.compile(
    r"""href=["'](https?://[^"']+)["'][^>]*(?:apply|external)|(?:apply|external)[^>]*href=["'](https?://[^"']+)["']""",
    re.I,
)


def _sanitize_unwrap_url(url: str) -> str:
    """Decode HTML entities / whitespace in redirect and Apply hrefs."""
    import html as html_lib

    s = html_lib.unescape(str(url or "").strip())
    # Common double-encoding from Appcast / Adzuna shells.
    if "&amp;" in s:
        s = html_lib.unescape(s)
    return s.strip()


def _absolutize_url(base: str, href: str) -> str:
    href = _sanitize_unwrap_url(href)
    if not href:
        return ""
    if href.startswith("http://") or href.startswith("https://"):
        return href
    try:
        from urllib.parse import urljoin

        return urljoin(base, href)
    except Exception:
        return href


def _make_http_get_follow(
    *,
    referer: str | None = None,
) -> Callable[[str], tuple[str, str]]:
    """Cookie-jar GET follower so Adzuna details → /land/ad/ hops share session."""
    jar = http.cookiejar.CookieJar()
    opener = build_opener(HTTPCookieProcessor(jar))
    last_url = {"u": str(referer or "").strip()}

    def _fetch(url: str, timeout: int = 15) -> tuple[str, str]:
        hdrs = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if last_url["u"]:
            hdrs["Referer"] = last_url["u"]
        req = Request(str(url), headers=hdrs)
        with opener.open(req, timeout=timeout) as resp:
            final = str(resp.geturl() or url)
            body = resp.read(512_000).decode("utf-8", errors="replace")
            last_url["u"] = final
            return final, body

    return _fetch


def _http_get_follow(url: str, timeout: int = 15) -> tuple[str, str]:
    """GET url following redirects. Returns (final_url, html). Raises on error."""
    return _make_http_get_follow()(url)


def _html_looks_like_challenge(html: str) -> bool:
    try:
        from block_page import looks_like_challenge_page

        return bool(looks_like_challenge_page(html))
    except ImportError:
        low = (html or "")[:8000].lower()
        return any(
            m in low
            for m in (
                "awsWafCookieDomainList".lower(),
                "awswaf",
                "cf-browser-verification",
                "cdn-cgi/challenge",
                "just a moment",
                "checking your browser",
            )
        )


def _prefer_land_ad_hops(candidates: list[str]) -> list[str]:
    """Put Adzuna /land/ad/ and Appcast click-tracker URLs first for redirect hops."""
    land: list[str] = []
    trackers: list[str] = []
    other: list[str] = []
    for raw in candidates or []:
        u = str(raw or "").strip()
        if not u:
            continue
        path = (urlparse(u).path or "").lower()
        host = _host(u)
        if "/land/ad/" in path:
            land.append(u)
        elif "appcast" in host:
            trackers.append(u)
        else:
            other.append(u)
    return land + trackers + other


def extract_apply_destinations_from_board_html(html: str, page_url: str) -> list[str]:
    """Pull Apply / external destinations from an intermediate job-board page."""
    blob = html or ""
    out: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        u = _absolutize_url(page_url, raw)
        if not u.startswith("http"):
            return
        if is_static_asset_url(u):
            return
        key = normalize_url(u) or u.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(u)

    # Meta refresh → destination
    for m in _META_REFRESH_RE.finditer(blob):
        _add(unquote(m.group(1).strip("'\"")))

    # Anchors whose visible text looks like Apply
    for m in _APPLY_ANCHOR_RE.finditer(blob):
        _add(m.group(1))

    # href near apply-ish attributes
    for m in _HREF_APPLY_ATTR_RE.finditer(blob):
        _add(m.group(1) or m.group(2) or "")

    # Reuse LinkedIn Apply-href HTML parser when available (data-* / nested).
    try:
        from linkedin_resolve_apply import (
            extract_apply_href_candidates_from_html,
            extract_embedded_apply_urls,
            http_urls_in_text,
        )
    except ImportError:
        extract_apply_href_candidates_from_html = None  # type: ignore[assignment]
        extract_embedded_apply_urls = None  # type: ignore[assignment]
        http_urls_in_text = None  # type: ignore[assignment]

    if extract_apply_href_candidates_from_html:
        for c in extract_apply_href_candidates_from_html(blob):
            href = str((c or {}).get("href") or "").strip()
            label = str((c or {}).get("label") or "").lower()
            attrs = str((c or {}).get("attrs_blob") or "")
            if href:
                _add(href)
            if attrs and http_urls_in_text:
                for mined in http_urls_in_text(attrs):
                    _add(mined)
            # Prefer apply-labeled controls; still collect others as fallback.
            if "apply" in label and href:
                _add(href)
        if extract_embedded_apply_urls:
            for u in extract_embedded_apply_urls(blob):
                _add(u)

    # Last resort: any known-ATS https URL embedded in the page.
    for m in _HTTP_RE.finditer(blob):
        raw = m.group(0).rstrip(".,;:!?)")
        if is_known_ats_url(raw) or (
            is_ats_or_company_apply(raw) and looks_like_job_apply_url(raw)
        ):
            _add(raw)

    return out


def pick_unwrap_destination(
    candidates: list[str],
    *,
    company: str = "",
    board_url: str = "",
    accept_aggregators: bool = False,
) -> str | None:
    """Pick best ATS/company destination from unwrap candidates.

    When ``accept_aggregators`` is True (Adzuna Apply hop), LinkedIn / Indeed /
    Jooble / Jobly landings are eligible — Yogesh treats those as resolved.
    """
    company = str(company or "").strip()
    preferred: list[str] = []
    other: list[str] = []
    for raw in candidates or []:
        u = _sanitize_unwrap_url(raw)
        if not u:
            continue
        if accept_aggregators:
            if not is_adzuna_apply_hop_destination_url(u):
                continue
        else:
            if not is_unwrap_destination_url(u):
                continue
            # Skip destinations that are still the same intermediate board.
            if is_intermediate_board_url(u):
                continue
        # Skip destinations that are still the same board URL.
        if board_url and normalize_url(u) == normalize_url(board_url):
            continue
        company_ok = (
            not company
            or company_matches_url(company, u)
            or company_matches_url(company, board_url)
            or companies_match(company, _host(u).split(".")[0] if _host(u) else "")
        )
        if company_ok:
            preferred.append(u)
        else:
            other.append(u)
    # Prefer known ATS, then any hop destination (incl. aggregators when allowed).
    for bucket in (preferred, other if not preferred else []):
        ats = [u for u in bucket if is_known_ats_url(u)]
        if ats:
            return ats[0]
        if bucket:
            return bucket[0]
    return None


def _unwrap_result(
    dest: str,
    *,
    company: str,
    board_url: str,
) -> dict | None:
    dest = _sanitize_unwrap_url(dest)
    # Adzuna Apply hop may land on LinkedIn/Jooble/Indeed — still high confidence.
    if not dest or not (
        is_unwrap_destination_url(dest) or is_adzuna_apply_hop_destination_url(dest)
    ):
        return None
    # Apply hop is authoritative. Aggregators often truncate legal suffixes
    # ("Synergy Recruitment Pty Ltd" → "Pty"), so company-host mismatch must not
    # downgrade the destination (Resolve used to drop it as medium → no ATS).
    return {
        "confidence": "high",
        "url": dest,
        "reason": "board_unwrap",
        "method": "board_unwrap",
        "score": 1.0,
    }


def unwrap_adzuna_playwright(url: str, *, timeout_ms: int = 14000) -> str | None:
    """Last-resort headless hop when HTML+HTTP redirect unwrap fails.

    Prefer `unwrap_intermediate_board_url` / HTML extract first. This path
    opens the Adzuna **details** page (Apply UI), dismisses the email-alert
    modal, then follows `data-js=apply-capture-skip` ("No thanks, take me to
    the job") / Apply → land/ad → Appcast → employer ATS. Never fills, never
    submits, never CAPTCHA. Uses system Chrome via channel= when Playwright
    browsers are missing (common on Windows prod).
    """
    board = str(url or "").strip()
    if not board or not is_adzuna_landing_url(board):
        return None
    # Apply interstitial + skip link live on /details/{id}, not /land/ad shell.
    # Keep query tokens from the board URL (API utm/aztt unlock Apply controls).
    start = adzuna_details_url(board) or board
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        from pw_fetch_html import (
            ensure_playwright_browsers_path,
            looks_like_challenge_page,
            resolve_chromium_executable,
        )
    except ImportError:
        return None

    def _click_text(
        page,
        names: tuple[str, ...],
        *,
        timeout: int = 1800,
        force: bool = False,
    ) -> bool:
        for name in names:
            try:
                loc = page.get_by_text(name, exact=False)
                n = loc.count()
            except Exception:
                continue
            if n <= 0:
                continue
            try:
                loc.first.click(timeout=timeout, force=force)
                return True
            except Exception:
                continue
        return False

    def _dismiss_email_alert(page) -> None:
        """Close Adzuna magnify popup that intercepts Apply clicks."""
        for sel in (
            "button.mfp-close",
            ".mfp-close",
            "a:has-text('No, thanks')",
            "button:has-text('No, thanks')",
        ):
            try:
                loc = page.locator(sel)
                if loc.count() <= 0:
                    continue
                if not loc.first.is_visible():
                    continue
                loc.first.click(timeout=1500, force=True)
                return
            except Exception:
                continue
        _click_text(page, ("No, thanks",), timeout=1200, force=True)

    def _follow_offsite(page, deadline_ms: int) -> str | None:
        """Wait through Appcast until any post-Apply landing URL appears.

        LinkedIn / Indeed / Jooble / Jobly / company / ATS are all accepted
        (Adzuna Apply hop rule). Only Adzuna shells and click.appcast mid-hops
        keep polling.
        """
        import time

        t0 = time.monotonic()
        last_html = ""
        while (time.monotonic() - t0) * 1000 < deadline_ms:
            current = _sanitize_unwrap_url(page.url or "")
            if current and is_adzuna_apply_hop_destination_url(current):
                return current
            try:
                last_html = page.content() or ""
            except Exception:
                last_html = ""
            if last_html and not looks_like_challenge_page(last_html):
                picked = pick_unwrap_destination(
                    extract_apply_destinations_from_board_html(
                        last_html, current or start
                    ),
                    board_url=board,
                    accept_aggregators=True,
                )
                if picked:
                    return _sanitize_unwrap_url(picked)
            # Still on Adzuna or click.appcast — keep waiting for auto-redirect.
            if current and is_adzuna_apply_hop_destination_url(current):
                return current
            if current and not (
                is_adzuna_landing_url(current)
                or _host(current) == "click.appcast.io"
                or _host(current).endswith(".click.appcast.io")
                or is_intermediate_board_url(current)
            ):
                # Left trackers but gate rejected — stop.
                break
            try:
                page.wait_for_timeout(500)
            except Exception:
                break
        current = _sanitize_unwrap_url(page.url or "")
        if current and is_adzuna_apply_hop_destination_url(current):
            return current
        if last_html and not looks_like_challenge_page(last_html):
            picked = pick_unwrap_destination(
                extract_apply_destinations_from_board_html(
                    last_html, current or start
                ),
                board_url=board,
                accept_aggregators=True,
            )
            return _sanitize_unwrap_url(picked) if picked else None
        return None

    def _hop_from_apply_controls(page, context) -> str | None:
        """Click Apply / No-thanks (same-tab or popup), else goto skip href."""
        follow_budget = max(timeout_ms, 16000)

        def _try_click(locator) -> str | None:
            if locator.count() <= 0:
                return None
            # Prefer real click — Appcast affiliates often open a popup tab.
            try:
                with context.expect_page(timeout=5000) as new_page_info:
                    locator.first.click(timeout=3000, force=True)
                np = new_page_info.value
                try:
                    np.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
                except Exception:
                    pass
                dest = _follow_offsite(np, follow_budget)
                if dest:
                    return dest
            except Exception:
                pass
            try:
                locator.first.click(timeout=3000, force=True)
            except Exception:
                # Hidden magnify-modal skip link: JS click bypasses visibility.
                try:
                    locator.first.evaluate("el => el.click()")
                except Exception:
                    return None
            try:
                page.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:
                pass
            return _follow_offsite(page, follow_budget)

        for sel in ("a[data-js='apply-capture-skip']", "a[data-js='apply']"):
            try:
                dest = _try_click(page.locator(sel))
            except Exception:
                dest = None
            if dest:
                return dest

        # Href goto fallback (some shells bind navigation only via location=).
        skip_href = ""
        try:
            skip = page.locator("a[data-js='apply-capture-skip']")
            if skip.count() > 0:
                skip_href = str(skip.first.get_attribute("href") or "").strip()
        except Exception:
            skip_href = ""
        if not skip_href:
            try:
                apply = page.locator("a[data-js='apply']")
                if apply.count() > 0:
                    skip_href = str(apply.first.get_attribute("href") or "").strip()
            except Exception:
                skip_href = ""
        if skip_href:
            hop = _absolutize_url(start, skip_href)
            if hop.startswith("http"):
                try:
                    page.goto(hop, wait_until="domcontentloaded", timeout=timeout_ms)
                except Exception:
                    pass
                dest = _follow_offsite(page, follow_budget)
                if dest:
                    return dest

        # Visible-text fallback (modal may still block data-js controls).
        _click_text(
            page,
            ("No thanks, take me to the job",),
            timeout=2500,
            force=True,
        )
        try:
            page.wait_for_load_state("domcontentloaded", timeout=4000)
        except Exception:
            pass
        _click_text(page, ("Apply for this job",), timeout=2500, force=True)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        return _follow_offsite(page, follow_budget)

    def _run(page, context) -> str | None:
        page.set_default_timeout(timeout_ms)
        try:
            page.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            )
        except Exception:
            pass
        page.goto(start, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=min(4000, timeout_ms))
        except Exception:
            pass
        _click_text(page, ("Decline All", "DECLINE ALL", "Reject All", "Reject all"))
        _dismiss_email_alert(page)
        return _hop_from_apply_controls(page, context)

    ensure_playwright_browsers_path()
    exe = resolve_chromium_executable()
    try:
        with sync_playwright() as p:
            launch_kwargs: dict = {
                "headless": True,
                "args": ["--disable-blink-features=AutomationControlled"],
            }
            browser = None
            if exe:
                launch_kwargs["executable_path"] = exe
                browser = p.chromium.launch(**launch_kwargs)
            else:
                try:
                    browser = p.chromium.launch(channel="chrome", **launch_kwargs)
                except Exception:
                    browser = p.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/122.0.0.0 Safari/537.36"
                    ),
                    viewport={"width": 1400, "height": 900},
                    locale="en-US",
                )
                return _run(context.new_page(), context)
            finally:
                browser.close()
    except Exception as exc:
        # Avoid Windows console UnicodeEncodeError on Playwright tips.
        try:
            log(f"adzuna playwright unwrap failed: {exc}")
        except Exception:
            log("adzuna playwright unwrap failed")
        return None



_ADZUNA_APPLY_CONTROL_RE = re.compile(
    r"""<a\b[^>]*\bdata-js=["'](apply|apply-capture-skip)["'][^>]*>""",
    re.I,
)
_TAG_HREF_RE = re.compile(r"""\bhref=["']([^"']+)["']""", re.I)


def adzuna_apply_control_hrefs(html: str, page_url: str) -> tuple[list[str], list[str]]:
    """(button_hrefs, text_hrefs) from an Adzuna details page.

    Button hrefs are ``data-js=apply`` / ``apply-capture-skip`` only — the
    control a human clicks. Text hrefs are ``Apply for this job`` anchors
    used when that attribute is absent. Order is document order.
    """
    blob = html or ""
    buttons: list[str] = []
    text: list[str] = []
    seen: set[str] = set()

    def _add(bucket: list[str], raw: str) -> None:
        u = _absolutize_url(page_url, raw)
        if not u.startswith("http") or is_static_asset_url(u):
            return
        key = (normalize_url(u) or u).lower()
        if key in seen:
            return
        seen.add(key)
        bucket.append(u)

    ranked: list[tuple[int, str]] = []
    for m in _ADZUNA_APPLY_CONTROL_RE.finditer(blob):
        kind = (m.group(1) or "").lower()
        hm = _TAG_HREF_RE.search(m.group(0))
        if not hm:
            continue
        rank = 0 if kind == "apply" else 1
        ranked.append((rank, hm.group(1)))
    for _rank, href in sorted(ranked, key=lambda item: item[0]):
        _add(buttons, href)
    for m in _APPLY_ANCHOR_RE.finditer(blob):
        _add(text, m.group(1))
    return buttons, text


def _note_apply_hop_challenge(notes: dict | None, url: str | None = None) -> None:
    """Record a bot wall on an Apply hop. Never a solve signal.

    ``url`` is the hop that walled us (Appcast, /land/ad/, …), not the
    listing page. Callers use it so a tracker wall does not freeze every
    other Adzuna job.
    """
    if notes is None:
        return
    notes["apply_hop_challenge"] = True
    hop = str(url or "").strip()
    if hop and not notes.get("wall_host"):
        notes["wall_host"] = hop


def _tracker_host_backed_off(url: str) -> bool:
    """True when this hop's host is already in the drain backoff window.

    Skips another GET of a known bot wall (Appcast 403, /land/ad/ WAF).
    Does not solve anything.
    """
    try:
        from jobhunter.apply_resolve_drain import host_backoff_until, wall_host_key
    except Exception:
        return False
    host = wall_host_key(url)
    if not host:
        return False
    return host_backoff_until(host) > time.time()


def unwrap_intermediate_board_url(
    url: str,
    *,
    company: str = "",
    fetch_follow_fn: Callable[[str], tuple[str, str]] | None = None,
    notes: dict | None = None,
    prefetched: tuple[str, str] | None = None,
) -> str | None:
    """Follow HTTP redirects + Apply hrefs on a board/Adzuna landing → apply URL.

    HTML-first (stdlib urlopen + cookie jar). Never submits, never CAPTCHA.
    For Adzuna, aggregator landings (LinkedIn/Indeed/Jooble/…) are accepted.
    For other intermediate boards, still require ATS/company careers.
    """
    board = str(url or "").strip()
    if not board or not is_landing_unwrap_url(board):
        return None
    adzuna_mode = is_adzuna_landing_url(board)
    fetch = fetch_follow_fn or _make_http_get_follow(referer=board)
    if prefetched and str(prefetched[1] or "").strip():
        final_url, html = prefetched
    else:
        try:
            final_url, html = fetch(board)
        except (URLError, HTTPError, TimeoutError, OSError, ValueError):
            return None
    final_url = _sanitize_unwrap_url(final_url or board)
    # Redirect already left the board.
    if final_url and (
        is_adzuna_apply_hop_destination_url(final_url)
        if adzuna_mode
        else is_unwrap_destination_url(final_url)
    ):
        picked = pick_unwrap_destination(
            [final_url],
            company=company,
            board_url=board,
            accept_aggregators=adzuna_mode,
        )
        if picked:
            return picked
        if adzuna_mode:
            return final_url
    candidates = extract_apply_destinations_from_board_html(html or "", final_url or board)
    if final_url and final_url not in candidates and not is_static_asset_url(final_url):
        candidates.insert(0, final_url)
    # Apply-button href is the destination even when it is not a known ATS
    # and the path is not job-shaped (company site, Workday, Dice, Jobright).
    # Only the Apply control — not sidebar LinkedIn chrome.
    button_hrefs: list[str] = []
    if adzuna_mode:
        button_hrefs, text_hrefs = adzuna_apply_control_hrefs(
            html or "", final_url or board
        )
        for href in button_hrefs:
            if is_adzuna_apply_hop_destination_url(href):
                return href
        if not button_hrefs:
            for href in text_hrefs:
                if is_adzuna_apply_hop_destination_url(href):
                    return href
        for href in button_hrefs:
            if href not in candidates:
                candidates.append(href)
    candidates = _prefer_land_ad_hops(candidates)
    # Strict pick from HTML first (prefer ATS). Adzuna mode also allows aggregators
    # only after following /land/ad/ hops — avoids Adzuna-page LinkedIn chrome links.
    picked = pick_unwrap_destination(
        candidates, company=company, board_url=board, accept_aggregators=False
    )
    if picked:
        return picked
    # Adzuna Apply often points at /land/ad/{id} which 302s to the employer/aggregator.
    # Thin AWS WAF shells on hop responses are skipped below (never CAPTCHA).
    seen_hop: set[str] = set()
    for raw in (board, final_url):
        key = normalize_url(raw) or str(raw or "").lower()
        if key:
            seen_hop.add(key)
    hops = 0
    for raw in candidates:
        if hops >= 4:
            break
        u = str(raw or "").strip()
        if not u.startswith("http"):
            continue
        key = normalize_url(u) or u.lower()
        if not key or key in seen_hop:
            continue
        if not is_landing_unwrap_url(u) and not is_aggregator_url(u):
            continue
        seen_hop.add(key)
        hops += 1
        if adzuna_mode and _tracker_host_backed_off(u):
            _note_apply_hop_challenge(notes, u)
            continue
        try:
            hop_final, hop_html = fetch(u)
        except HTTPError as exc:
            if adzuna_mode and getattr(exc, "code", 0) in (401, 403, 429):
                _note_apply_hop_challenge(notes, u)
            continue
        except (URLError, TimeoutError, OSError, ValueError):
            continue
        hop_final = _sanitize_unwrap_url(hop_final or "")
        hop_ok = (
            is_adzuna_apply_hop_destination_url(hop_final)
            if adzuna_mode
            else is_unwrap_destination_url(hop_final)
        )
        if _html_looks_like_challenge(hop_html or "") and not hop_ok:
            if adzuna_mode:
                _note_apply_hop_challenge(notes, hop_final or u)
            continue
        if hop_final and hop_ok:
            picked = pick_unwrap_destination(
                [hop_final],
                company=company,
                board_url=board,
                accept_aggregators=adzuna_mode,
            )
            if picked:
                return picked
            if adzuna_mode:
                return hop_final
        nested = extract_apply_destinations_from_board_html(
            hop_html or "", hop_final or u
        )
        picked = pick_unwrap_destination(
            nested,
            company=company,
            board_url=board,
            accept_aggregators=adzuna_mode,
        )
        if picked:
            return picked
    return None


def try_intermediate_board_unwrap(
    job: dict,
    *,
    fetch_follow_fn: Callable[[str], tuple[str, str]] | None = None,
    playwright_unwrap_fn: Callable[[str], str | None] | None = None,
) -> dict | None:
    """If apply/job URL is an intermediate mirror or Adzuna, unwrap to ATS.

    HTML/HTTP first. Playwright only when HTTP misses and a pw fn is provided
    (on-demand Resolve & Fetch) — never the happy path for discovery.
    """
    if not isinstance(job, dict):
        return None
    company = str(job.get("company") or "").strip()
    seen: set[str] = set()
    for key in ("apply_url", "job_url", "source_url"):
        u = str(job.get(key) or "").strip()
        if not is_landing_unwrap_url(u):
            continue
        nk = normalize_url(u) or u.lower()
        if nk in seen:
            continue
        seen.add(nk)
        dest = unwrap_intermediate_board_url(
            u, company=company, fetch_follow_fn=fetch_follow_fn
        )
        result = _unwrap_result(dest or "", company=company, board_url=u)
        # Only accept high-confidence HTTP unwrap immediately. Medium
        # (company mismatch / weak CDN false positives historically) must not
        # short-circuit Playwright or public search.
        if result and str(result.get("confidence") or "") == "high":
            return result
        if playwright_unwrap_fn and is_adzuna_landing_url(u):
            try:
                pw_dest = playwright_unwrap_fn(u)
            except Exception as exc:
                log(f"adzuna playwright unwrap failed: {exc}")
                pw_dest = None
            pw_result = _unwrap_result(pw_dest or "", company=company, board_url=u)
            if pw_result and str(pw_result.get("confidence") or "") == "high":
                return pw_result
            if pw_result:
                return pw_result
        if result:
            return result
    return None


def expand_hits_with_board_unwrap(
    hits: list[str],
    *,
    company: str = "",
    fetch_follow_fn: Callable[[str], tuple[str, str]] | None = None,
) -> tuple[list[str], str | None]:
    """Replace intermediate-board SERP hits with unwrapped ATS URLs.

    Returns ``(expanded_hits, early_destination)``. ``early_destination`` is set
    when unwrap yields a known ATS (incl. Workday) that filter_candidate_urls
    would otherwise drop — caller may accept it as a high-confidence result.
    """
    out: list[str] = []
    seen: set[str] = set()
    early: str | None = None

    def _push(u: str) -> None:
        nonlocal early
        key = normalize_url(u) or u.lower()
        if not key or key in seen:
            return
        seen.add(key)
        # Workday/iCIMS: valid apply_url but not fetchable for JD scoring.
        if is_unfetchable_ats(u) and is_known_ats_url(u):
            if early is None:
                early = u
            return
        out.append(u)

    for raw in hits or []:
        u = str(raw or "").strip()
        if not u:
            continue
        if is_landing_unwrap_url(u):
            dest = unwrap_intermediate_board_url(
                u, company=company, fetch_follow_fn=fetch_follow_fn
            )
            if dest:
                _push(dest)
            # Never keep the mirror/Adzuna landing as a candidate.
            continue
        _push(u)
    return out, early


def filter_candidate_urls(urls) -> list[str]:
    """Keep unique fetchable ATS/company job URLs; drop aggregators and Workday/iCIMS."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in urls or []:
        u = str(raw or "").strip()
        if not u or not is_fetchable_ats_url(u):
            continue
        # Intermediate mirrors are never final (even if path looks job-shaped).
        if is_intermediate_board_url(u):
            continue
        key = normalize_url(u) or u.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(u)
    return out


def prefer_company_relevant_urls(urls: list[str], company: str) -> list[str]:
    """When company is known, prefer URLs whose host/path mention the employer.

    Stops Bing ``Applied …`` false-positives (applied.com) from crowding out
    real ATS hits when both appear in a SERP mix.
    """
    company = str(company or "").strip()
    if not company or not urls:
        return list(urls or [])
    relevant: list[str] = []
    other: list[str] = []
    for u in urls:
        if company_matches_url(company, u) or companies_match(
            company, _host(u).split(".")[0] if _host(u) else ""
        ):
            relevant.append(u)
        else:
            other.append(u)
    return relevant + other if relevant else list(urls)


def build_search_queries(
    company: str,
    title: str,
    location: str | None = None,
) -> list[str]:
    """Company + title queries. Prefer Google-style company-first phrasing.

    Title-first queries make Bing latch onto common words like ``Applied``
    (applied.com) and miss the employer. Do not rely on guessing
    ``{company}.applytojob.com`` alone.
    """
    company = str(company or "").strip()
    title = str(title or "").strip()
    if not company or not title:
        return []
    out = [
        # Google page-1 style: company first, then title (no filler words).
        f"{company} {title}",
        f'"{company}" "{title}"',
        f'"{title}" "{company}" apply',
        (
            f'"{title}" {company} '
            "(greenhouse OR lever OR ashby OR ashbyhq OR applytojob OR "
            "smartrecruiters OR workable OR bamboohr OR careers)"
        ),
        f"site:jobs.ashbyhq.com {company} {title}",
        f"site:boards.greenhouse.io {company} {title}",
        f"site:jobs.lever.co {company} {title}",
        f"{title} {company} careers apply",
    ]
    loc = str(location or "").strip()
    if loc and loc.lower() not in ("remote", "remote, us", "united states", "us"):
        out.append(f'"{company}" "{title}" {loc} apply')
    # Dedupe while preserving order.
    seen: set[str] = set()
    uniq: list[str] = []
    for q in out:
        if q in seen:
            continue
        seen.add(q)
        uniq.append(q)
    return uniq


_ATS_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def company_ats_slug_candidates(company: str) -> list[str]:
    """Slug guesses for Ashby/Greenhouse/Lever board hosts.

    Only URL-safe path segments (no spaces/commas) — raw multi-word company
    names must never be interpolated into board API URLs.
    """
    raw = str(company or "").strip()
    if not raw:
        return []
    out: list[str] = []
    seen: set[str] = set()

    def _add(s: str) -> None:
        s = str(s or "").strip()
        if not s or not _ATS_SLUG_RE.fullmatch(s):
            return
        key = s.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(s)

    # Prefer compact / hyphenated forms; skip raw "Foo Bar Inc." with spaces.
    if _ATS_SLUG_RE.fullmatch(raw):
        _add(raw)
    if _ATS_SLUG_RE.fullmatch(raw.lower()):
        _add(raw.lower())
    compact = normalize_company(raw)
    if compact:
        _add(compact)
    words = re.findall(r"[A-Za-z0-9]+", raw)
    if words:
        _add("".join(words).lower())
        _add("-".join(w.lower() for w in words))
        if len(words) > 1:
            _add(words[0].lower())
    return out


def load_ats_registry(registry_path: Path | None = None) -> dict:
    path = Path(registry_path) if registry_path is not None else REGISTRY_FILE
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def registry_slugs_matching_company(
    company: str,
    registry: dict | None = None,
) -> list[tuple[str, str]]:
    """``(ats, slug)`` pairs from ``ats_companies.json`` that match ``company``."""
    reg = registry if isinstance(registry, dict) else load_ats_registry()
    company = str(company or "").strip()
    if not company:
        return []
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for ats in _ATS_BOARD_PROBE_ORDER:
        slugs = reg.get(ats)
        if not isinstance(slugs, list):
            continue
        for slug in slugs:
            s = str(slug or "").strip()
            if not s:
                continue
            if not (
                companies_match(company, s)
                or companies_match(company, s.replace("-", " "))
            ):
                continue
            key = (ats, s.lower())
            if key in seen:
                continue
            seen.add(key)
            out.append((ats, s))
    return out


def _http_get_json(url: str, *, timeout: int = 15) -> dict | list | None:
    try:
        raw = _http_get(url, headers={"Accept": "application/json"}, timeout=timeout)
        data = json.loads(raw)
    except (URLError, HTTPError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return None
    return data if isinstance(data, (dict, list)) else None


def fetch_ats_board_postings(ats: str, slug: str) -> list[dict]:
    """Fetch public board JSON → ``[{title, url, company}]``. Cached per process."""
    ats_key = str(ats or "").strip().lower()
    slug = str(slug or "").strip()
    if not ats_key or not slug or ats_key not in _ATS_BOARD_API:
        return []
    cache_key = (ats_key, slug.lower())
    with _ATS_BOARD_CACHE_LOCK:
        if cache_key in _ATS_BOARD_CACHE:
            return list(_ATS_BOARD_CACHE[cache_key])

    postings: list[dict] = []
    url = _ATS_BOARD_API[ats_key].format(slug=slug)
    data = _http_get_json(url)
    if data is None:
        with _ATS_BOARD_CACHE_LOCK:
            _ATS_BOARD_CACHE[cache_key] = []
        return []

    # SmartRecruiters caps at 100 per page — paginate via offset.
    pages: list[dict | list] = [data]
    if ats_key == "smartrecruiters" and isinstance(data, dict):
        offset = 100
        total = int(data.get("totalFound") or 0)
        while offset < total and offset < 2000:
            page_url = (
                f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
                f"?limit=100&offset={offset}"
            )
            page = _http_get_json(page_url)
            if not isinstance(page, dict):
                break
            content = page.get("content") or []
            if not content:
                break
            pages.append(page)
            if len(content) < 100:
                break
            offset += 100

    for page_data in pages:
        _append_board_postings(ats_key, slug, page_data, postings)

    with _ATS_BOARD_CACHE_LOCK:
        _ATS_BOARD_CACHE[cache_key] = list(postings)
    return list(postings)


def _append_board_postings(
    ats_key: str, slug: str, data: dict | list, postings: list[dict]
) -> None:
    """Parse one board JSON payload into ``postings`` (mutates list)."""
    if ats_key == "ashby" and isinstance(data, dict):
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            job_url = str(job.get("jobUrl") or job.get("applyUrl") or "").strip()
            title = str(job.get("title") or "").strip()
            if job_url and title:
                postings.append({"title": title, "url": job_url, "company": slug})
    elif ats_key == "greenhouse" and isinstance(data, dict):
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            job_url = str(job.get("absolute_url") or "").strip()
            title = str(job.get("title") or "").strip()
            if job_url and title:
                postings.append({"title": title, "url": job_url, "company": slug})
    elif ats_key == "lever" and isinstance(data, list):
        for job in data:
            if not isinstance(job, dict):
                continue
            job_url = str(job.get("hostedUrl") or job.get("applyUrl") or "").strip()
            title = str(job.get("text") or "").strip()
            if job_url and title:
                postings.append({"title": title, "url": job_url, "company": slug})
    elif ats_key == "smartrecruiters" and isinstance(data, dict):
        for job in data.get("content") or []:
            if not isinstance(job, dict):
                continue
            title = str(job.get("name") or "").strip()
            ref = str(job.get("refNumber") or job.get("id") or "").strip()
            company_slug = str(
                ((job.get("company") or {}) if isinstance(job.get("company"), dict) else {}).get(
                    "identifier"
                )
                or slug
            ).strip()
            job_url = str(job.get("applyUrl") or "").strip()
            if not job_url and ref:
                job_url = (
                    f"https://jobs.smartrecruiters.com/{company_slug}/{ref}"
                )
            if job_url and title:
                postings.append({"title": title, "url": job_url, "company": company_slug})
    elif ats_key == "workable" and isinstance(data, dict):
        for job in data.get("jobs") or []:
            if not isinstance(job, dict):
                continue
            title = str(job.get("title") or "").strip()
            shortcode = str(job.get("shortcode") or "").strip()
            job_url = str(job.get("url") or "").strip()
            # Prefer slug-prefixed apply URLs so company_matches_url / scoring
            # can see the employer (API often returns /j/{code} without slug).
            if shortcode:
                slug_url = f"https://apply.workable.com/{slug}/j/{shortcode}/"
                if (not job_url) or re.search(
                    r"apply\.workable\.com/j/[A-Za-z0-9]+/?$", job_url, re.I
                ):
                    job_url = slug_url
            if job_url and title:
                postings.append({"title": title, "url": job_url, "company": slug})


def search_ats_boards(
    company: str,
    title: str,
    *,
    registry_path: Path | None = None,
    max_probes: int = _ATS_BOARD_MAX_PROBES,
) -> list[str]:
    """Return ATS job URLs by probing known boards (registry + slug guesses).

    This is the free path that recovers ``jobs.ashbyhq.com/…`` when Brave/Bing
    HTML SERPs are empty, rate-limited, or return irrelevant hosts.
    """
    company = str(company or "").strip()
    title = str(title or "").strip()
    if not company or not title:
        return []

    reg = load_ats_registry(registry_path)
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def _add_pair(ats: str, slug: str) -> None:
        ats_k = str(ats or "").strip().lower()
        s = str(slug or "").strip()
        if not ats_k or not s or ats_k not in _ATS_BOARD_API:
            return
        key = (ats_k, s.lower())
        if key in seen:
            return
        seen.add(key)
        pairs.append((ats_k, s))

    for ats, slug in registry_slugs_matching_company(company, reg):
        _add_pair(ats, slug)

    # Brand → parent ATS board early (Fin.ai → Intercom) so max_probes is not
    # spent only on empty product-brand boards (ashby/fin has no FDDS role).
    alias_key = normalize_company(company)
    for alias in COMPANY_ATS_BOARD_ALIASES.get(alias_key, ()):
        for ats in ("ashby", "greenhouse", "lever"):
            _add_pair(ats, alias)

    # Slug guesses only for the big three (cheap, high hit-rate).
    for slug in company_ats_slug_candidates(company):
        for ats in ("ashby", "greenhouse", "lever"):
            _add_pair(ats, slug)

    matched: list[str] = []
    matched_seen: set[str] = set()
    probes = 0
    limit = max(1, int(max_probes or _ATS_BOARD_MAX_PROBES))
    for ats, slug in pairs:
        if probes >= limit:
            break
        probes += 1
        try:
            postings = fetch_ats_board_postings(ats, slug)
        except Exception as e:
            log(f"ats board {ats}/{slug} failed: {e}")
            continue
        board_hits = 0
        for post in postings:
            if not titles_match(title, post.get("title") or ""):
                continue
            u = str(post.get("url") or "").strip()
            if not u or not is_fetchable_ats_url(u):
                continue
            key = normalize_url(u) or u.lower()
            if key in matched_seen:
                continue
            matched_seen.add(key)
            matched.append(u)
            board_hits += 1
        if board_hits:
            # One matching board is enough — avoid extra probes.
            break
    return matched



def companies_match(a: str, b: str) -> bool:
    na = normalize_company(a)
    nb = normalize_company(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 4 and (na in nb or nb in na):
        return True
    return False


_HOST_LABEL_SKIP = frozenset(
    {
        "www",
        "careers",
        "jobs",
        "job",
        "apply",
        "boards",
        "board",
        "my",
        "app",
        "apps",
        "go",
        "get",
        "hire",
        "hiring",
        "talent",
        "recruiting",
        "recruit",
        "com",
        "org",
        "net",
        "io",
        "co",
        "us",
        "uk",
        "ai",
    }
)


def company_matches_url(company: str, url: str) -> bool:
    """True when the employer appears in the URL host or early path segments.

    Checks every host label (not just the subdomain) so
    ``careers.airbnb.com`` / ``apply.careers.microsoft.com`` / ``jobs.greystar.com``
    still match — Ashby UUID paths already match via the company slug segment.
    """
    host = _host(url)
    if not host:
        return False
    for label in host.split("."):
        lab = str(label or "").strip().lower()
        if not lab or lab in _HOST_LABEL_SKIP:
            continue
        if companies_match(company, lab):
            return True
    try:
        path = unquote(urlparse(url).path or "")
    except ValueError:
        path = ""
    for part in [p for p in path.split("/") if p][:3]:
        if companies_match(company, part.replace("-", " ")):
            return True
    return False


def titles_match(title, other) -> bool:
    nt = normalize_title(title)
    if not nt:
        return False
    other_s = str(other or "").strip()
    if re.match(r"https?://", other_s, re.I) or "://" in other_s:
        try:
            path = unquote(urlparse(other_s).path or "")
        except ValueError:
            path = other_s
        slug = path.rstrip("/").split("/")[-1] if path else ""
        other_n = normalize_title(slug.replace("-", " ").replace("_", " "))
    else:
        other_n = normalize_title(other_s)
    if not other_n:
        return False
    if nt == other_n:
        return True
    a, b = set(nt.split()), set(other_n.split())
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return shorter <= longer


def _content_words(text: str) -> list[str]:
    return [
        w
        for w in normalize_jd_text(text).split()
        if w not in _STOPWORDS and len(w) > 2
    ]


def distinctive_phrases(text: str, n: int = 4) -> set[str]:
    words = _content_words(text)
    if len(words) < n:
        return set()
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


def distinctive_tokens(text: str) -> set[str]:
    return {w for w in _content_words(text) if len(w) > 3}


def jd_overlap_score(in_hand: str, candidate: str) -> float:
    """Distinctive 4-gram overlap plus token overlap. Not an exact hash."""
    pa = distinctive_phrases(in_hand)
    pb = distinctive_phrases(candidate)
    if pa and pb:
        phrase = len(pa & pb) / min(len(pa), len(pb))
    else:
        phrase = 0.0
    ta = distinctive_tokens(in_hand)
    tb = distinctive_tokens(candidate)
    if ta and tb:
        token = len(ta & tb) / min(len(ta), len(tb))
    else:
        token = 0.0
    return 0.7 * phrase + 0.3 * token


# is_easy_apply_job re-exported from apply_urls (import above).


def needs_apply_resolution(job: dict) -> bool:
    """True when apply/job URL is still an aggregator and not Easy Apply / already ATS."""
    if not isinstance(job, dict):
        return False
    if is_easy_apply_job(job):
        return False
    apply = str(job.get("apply_url") or "").strip()
    job_url = str(job.get("job_url") or "").strip()
    if is_resolved_apply_url(apply):
        return False
    res = job.get("apply_url_resolution") if isinstance(job.get("apply_url_resolution"), dict) else {}
    if str(res.get("confidence") or "") == "high" and is_resolved_apply_url(
        res.get("url") or apply
    ):
        return False
    # Successful Apply hop (LinkedIn or Adzuna) → keep Dice/Jooble/etc.; no SERP.
    hop_url = str(res.get("url") or apply or "").strip()
    reason = str(
        res.get("reason") or job.get("apply_resolve_reason") or ""
    ).strip().lower()
    method = str(res.get("method") or "").strip().lower()
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    high_or_ok = str(res.get("confidence") or "") == "high" or resolve_status == "ok"
    if high_or_ok:
        linkedin_hop = reason in (
            "linkedin_external_redirect",
            "linkedin_apply_href",
        ) or method in (
            "linkedin_session",
            "linkedin_listing",
        )
        adzuna_hop = reason in ("board_unwrap",) or method in (
            "board_unwrap",
            "playwright_unwrap",
            "adzuna_listing",
        )
        if linkedin_hop and is_linkedin_apply_hop_destination_url(hop_url):
            return False
        if adzuna_hop and is_adzuna_apply_hop_destination_url(hop_url):
            return False
        if apply_url_is_accepted_hop_destination(apply) and resolve_status == "ok":
            return False
    primary = apply or job_url
    if not primary:
        return False
    return is_aggregator_url(primary) or is_aggregator_url(job_url)


def apply_url_still_linkedin(job: dict) -> bool:
    """True when ``apply_url`` itself is still a LinkedIn job page."""
    try:
        from linkedin_resolve_apply import is_linkedin_job_url
    except ImportError:
        apply = str((job or {}).get("apply_url") or "").strip().lower()
        return "linkedin.com" in apply and "/jobs/" in apply
    return bool(is_linkedin_job_url(str((job or {}).get("apply_url") or "").strip()))


def discovery_auto_resolve_linkedin_enabled() -> bool:
    """Opt-in: include LinkedIn jobs in Discover/Cleanup batch resolve.

    Default is off — LinkedIn apply-URL resolve is manual per-job
    (``POST /api/jobs/{id}/resolve-apply`` / Resolve ATS). Set
    ``JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN=1`` to restore batch LinkedIn HTTP.
    """
    v = (os.environ.get("JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def should_auto_resolve_job(
    job: dict,
    *,
    include_linkedin: bool | None = None,
) -> bool:
    """Whether Discover/Cleanup batch resolve should touch this job.

    Skip when apply_url is already a known ATS/company careers page, or when
    ``apply_resolve_status`` is terminal (ok / easy_apply / no_external).

    LinkedIn jobs are skipped by default (manual Resolve ATS). Pass
    ``include_linkedin=True`` or set ``JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN=1``
    to include them in batch HTTP resolve.
    """
    if not isinstance(job, dict):
        return False
    if is_easy_apply_job(job):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status in ("deleted", "merged", "applied", "blocked_captcha"):
        return False
    apply = str(job.get("apply_url") or "").strip()
    if is_resolved_apply_url(apply):
        return False
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    still_li = apply_url_still_linkedin(job)
    if include_linkedin is None:
        include_linkedin = discovery_auto_resolve_linkedin_enabled()
    if still_li and not include_linkedin:
        return False
    if resolve_status in TERMINAL_APPLY_RESOLVE_STATUSES and not still_li:
        return False
    if still_li:
        # Re-resolve ok+still-linkedin; skip easy_apply / no_external terminals
        # that correctly remain on LinkedIn.
        if resolve_status in ("easy_apply", "no_external"):
            return False
        return True
    return needs_apply_resolution(job)


def _iso_ts(value: str | None) -> str:
    return str(value or "").strip()


def job_touched_since(job: dict, since_iso: str | None) -> bool:
    """True when job was created/updated at or after ``since_iso`` (lexicographic ISO)."""
    if not since_iso:
        return True
    since = _iso_ts(since_iso)
    if not since:
        return True
    created = _iso_ts(job.get("created_at"))
    updated = _iso_ts(job.get("updated_at"))
    stamp = max(created, updated)
    return bool(stamp and stamp >= since)


def _newest_first_sort_key(job: dict) -> tuple:
    """Strictly newest-to-oldest order with deterministic id tie-breaker."""
    for key in (
        "created_at",
        "discovered_at",
        "first_seen",
        "first_seen_at",
        "date_posted",
        "updated_at",
    ):
        raw = str((job or {}).get(key) or "").strip()
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return (-dt.timestamp(), str((job or {}).get("id") or ""))
        except ValueError:
            continue
    return (float("inf"), str((job or {}).get("id") or ""))


def select_jobs_for_discovery_resolve(
    jobs: list,
    *,
    since_iso: str | None = None,
    job_ids: set[str] | None = None,
    limit: int | None = None,
    include_linkedin: bool | None = None,
) -> list[dict]:
    """Jobs Discover should HTTP-resolve after merge (this-run filter optional).

    Always sorted newest-to-oldest so fresh listings resolve first. ``limit``
    caps how many jobs are returned. LinkedIn is excluded unless
    ``include_linkedin`` / ``JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN`` is on.
    """
    if include_linkedin is None:
        include_linkedin = discovery_auto_resolve_linkedin_enabled()
    id_filter = {str(x) for x in (job_ids or ()) if x}
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "")
        if id_filter and jid not in id_filter:
            continue
        if since_iso and not job_touched_since(job, since_iso):
            continue
        if should_auto_resolve_job(job, include_linkedin=include_linkedin):
            out.append(job)
    out.sort(key=_newest_first_sort_key)
    if limit is not None and limit > 0 and len(out) > limit:
        out = out[:limit]
    return out


def _specific_job_id_in_url(url: str) -> bool:
    try:
        p = urlparse(str(url or ""))
    except ValueError:
        return False
    path = p.path or ""
    return bool(
        _GH_JID_RE.search(p.query or "")
        or _NUMERIC_JOB_ID_RE.search(path)
        or _ATS_UUID_RE.search(path)
    )


def score_candidate(job: dict, url: str, page: dict | None) -> dict:
    page = page or {}
    title_ok = titles_match(job.get("title"), page.get("title") or "") or titles_match(
        job.get("title"), url
    )
    company_ok = companies_match(job.get("company") or "", page.get("company") or "") or (
        company_matches_url(job.get("company") or "", url)
    )
    company_host_ok = company_matches_url(job.get("company") or "", url)
    in_hand = (
        (job.get("job_description") or "")
        or (job.get("description") or "")
    )
    overlap = 0.0
    if in_hand and page.get("description"):
        overlap = jd_overlap_score(in_hand, page.get("description") or "")

    if not is_fetchable_ats_url(url):
        conf = "low"
    elif not company_ok:
        conf = "low"
    elif title_ok and overlap >= HIGH_OVERLAP:
        conf = "high"
    elif title_ok and company_host_ok and looks_like_job_apply_url(url):
        # Company careers / Greenhouse-backed pages often block JD fetch; title +
        # company host match on a job-shaped URL is enough for high confidence.
        conf = "high"
    elif title_ok:
        conf = "medium"
    elif (
        company_host_ok
        and looks_like_job_apply_url(url)
        and _specific_job_id_in_url(url)
        and not str(page.get("title") or "").strip()
    ):
        # Public-search hit on a company job-id URL when the page title was not
        # fetchable (SPA / bot wall) — still upgrade rather than prune.
        conf = "high"
    else:
        conf = "low"

    return {
        "confidence": conf,
        "url": url,
        "title_match": bool(title_ok),
        "company_match": bool(company_ok),
        "score": overlap,
    }


def merge_resolved_apply(job: dict, ats_url: str) -> dict:
    """Upgrade apply_url to ATS; keep aggregator on job_url/source_url/alts."""
    original_apply = str(job.get("apply_url") or "").strip()
    original_job = str(job.get("job_url") or original_apply).strip()
    alts = [u for u in (job.get("alternate_urls") or []) if u]
    if original_apply and original_apply not in alts:
        alts.append(original_apply)
    item = dict(job)
    item["apply_url"] = ats_url
    item["job_url"] = original_job or original_apply
    if is_aggregator_url(original_apply) and not str(item.get("source_url") or "").strip():
        item["source_url"] = original_apply
    item["alternate_urls"] = alts
    enriched = enrich_listing_urls(item)
    job["apply_url"] = enriched.get("apply_url") or ats_url
    job["job_url"] = enriched.get("job_url") or original_job
    if enriched.get("source_url"):
        job["source_url"] = enriched["source_url"]
    job["alternate_urls"] = enriched.get("alternate_urls") or alts
    return job


def maybe_upgrade_jd_from_ats_url(job: dict, ats_url: str) -> bool:
    """If stored JD looks truncated, try ATS APIs for a fuller description.

    Used after a high-confidence apply-URL resolve so Adzuna/Indeed snippets
    (~500 chars) get replaced without waiting for a separate backfill pass.
    Soft-fails: never raises; never stores block/challenge text.
    """
    url = (ats_url or "").strip()
    if not url or not isinstance(job, dict):
        return False
    try:
        from jd_quality import looks_truncated_jd
        from backfill_missing_jds import (
            apply_jd_fields,
            fetch_via_source_api,
            is_upgrade,
            stored_jd_text,
        )
        from block_page import looks_like_block_or_challenge_text
    except ImportError:
        return False
    old = stored_jd_text(job)
    if old and not looks_truncated_jd(old):
        return False
    try:
        text = (fetch_via_source_api(url) or "").strip()
    except Exception:
        return False
    if not text or looks_like_block_or_challenge_text(text):
        return False
    if not is_upgrade(old, text):
        return False
    job_id = str(job.get("id") or "").strip()
    if job_id:
        try:
            from write_discovered_jobs import write_full_description

            write_full_description(job_id, text)
        except Exception:
            pass
    apply_jd_fields(job, text)
    job.pop("jd_fetch_status", None)
    job.pop("jd_fetch_reason", None)
    job.pop("jd_fetch_message", None)
    job.pop("jd_fetch_at", None)
    return True


def apply_scored_resolution(job: dict, scored: dict) -> dict:
    """High → overwrite apply_url. Medium → record candidate only. Low → clear bad candidate.

    Never overwrites a good apply_url with a challenge/block interstitial URL.
    """
    conf = str((scored or {}).get("confidence") or "low")
    if conf == "low":
        # Drop stale medium CDN / aggregator false positives from prior runs.
        old = job.get("apply_url_resolution")
        if isinstance(old, dict):
            old_url = str(old.get("url") or "")
            if (
                is_static_asset_url(old_url)
                or is_adzuna_landing_url(old_url)
                or is_aggregator_url(old_url)
            ):
                job.pop("apply_url_resolution", None)
        return job
    url = str((scored or {}).get("url") or "").strip()
    if conf == "high" and url:
        if _url_looks_like_block_or_challenge(url, scored):
            scored["confidence"] = "low"
            scored["url"] = None
            scored["reason"] = str(scored.get("reason") or "site_blocked")
            if scored["reason"] not in (
                "blocked_captcha",
                "challenge",
                "site_blocked",
                "captcha",
            ):
                scored["reason"] = "site_blocked"
            scored["message"] = _DEFAULT_RESOLVE_MESSAGES.get(
                scored["reason"],
                _DEFAULT_RESOLVE_MESSAGES["site_blocked"],
            )
            return job
        before = str(job.get("apply_url") or "").strip()
        merge_resolved_apply(job, url)
        # Guard: if merge somehow cleared a good URL, restore.
        after = str(job.get("apply_url") or "").strip()
        if before and not after:
            job["apply_url"] = before
        job.pop("apply_url_manual", None)
    new_res = {
        "confidence": conf,
        "url": url or None,
        "score": (scored or {}).get("score"),
    }
    old = job.get("apply_url_resolution") if isinstance(job.get("apply_url_resolution"), dict) else {}
    if (
        old.get("confidence") == new_res["confidence"]
        and old.get("url") == new_res["url"]
        and old.get("score") == new_res["score"]
    ):
        # Idempotent: keep existing resolved_at
        return job
    new_res["resolved_at"] = now_iso()
    job["apply_url_resolution"] = new_res
    return job


def _url_looks_like_block_or_challenge(url: str, scored: dict | None = None) -> bool:
    """True when resolved URL or fetched body is a wall — do not overwrite apply_url."""
    reason = str((scored or {}).get("reason") or "").strip().lower()
    if reason in ("blocked_captcha", "challenge", "site_blocked", "captcha"):
        return True
    desc = str((scored or {}).get("description") or "")
    if desc:
        try:
            from block_page import looks_like_block_or_challenge_text

            if looks_like_block_or_challenge_text(desc):
                return True
        except ImportError:
            pass
    low = (url or "").lower()
    if any(
        m in low
        for m in (
            "cdn-cgi/challenge",
            "cf-browser-verification",
            "/challenge?",
            "captcha",
            "accessdenied",
            "access-denied",
        )
    ):
        return True
    return False


def classify_apply_resolve_status(result: dict | None) -> str:
    """Map a resolve result to ``apply_resolve_status``."""
    result = result or {}
    conf = str(result.get("confidence") or "low")
    reason = str(result.get("reason") or "").strip()
    if conf == "high" and result.get("url"):
        return "ok"
    # Medium must not inherit reason→ok (e.g. board_unwrap on a CDN og:image).
    if conf == "medium":
        return "skipped"
    mapped = _REASON_STATUS.get(reason)
    if mapped:
        return mapped
    return "failed"


def sanitize_apply_resolve_message(msg: str | None) -> str | None:
    """Short human message — never cookies/secrets/PII."""
    if msg is None:
        return None
    s = str(msg).strip()
    if not s:
        return None
    low = s.lower()
    # Strip anything that looks like a cookie dump.
    if "li_at=" in low or "jsessionid=" in low or "cookie:" in low:
        return _DEFAULT_RESOLVE_MESSAGES["not_logged_in"]
    if len(s) > APPLY_RESOLVE_MSG_MAX:
        s = s[: APPLY_RESOLVE_MSG_MAX - 1] + "…"
    return s


def success_apply_resolve_reason(result: dict | None) -> str:
    result = result or {}
    reason = str(result.get("reason") or "").strip()
    if reason and reason not in ("upgraded",):
        return reason[:80]
    method = str(result.get("method") or "").strip()
    if method == "linkedin_http":
        return "linkedin_apply_href"
    if method == "linkedin_session":
        return "linkedin_external_redirect"
    if method:
        return method[:80]
    return "upgraded"


def compact_apply_resolve_fields(result: dict | None) -> dict:
    """Build compact job fields for a resolve outcome (no secrets)."""
    result = result or {}
    status = classify_apply_resolve_status(result)
    if status == "ok":
        reason = success_apply_resolve_reason(result)
        message = None
    else:
        reason = str(result.get("reason") or "failed")[:80] or "failed"
        message = sanitize_apply_resolve_message(result.get("message"))
        if not message:
            message = _DEFAULT_RESOLVE_MESSAGES.get(reason)
    out = {
        "apply_resolve_status": status,
        "apply_resolve_reason": reason,
        "apply_resolve_at": now_iso(),
    }
    if message:
        out["apply_resolve_message"] = message
    return out


def apply_resolve_fields_unchanged(job: dict, fields: dict) -> bool:
    for key in ("apply_resolve_status", "apply_resolve_reason", "apply_resolve_message"):
        if (job.get(key) or None) != (fields.get(key) or None):
            return False
    return True


def set_apply_resolve_fields(job: dict, result: dict | None) -> bool:
    """Stamp resolve outcome on ``job``. Returns True if fields changed.

    Idempotent: same status/reason/message → no mutation (avoids thrashing
    jobs.json via timestamp-only updates).
    """
    fields = compact_apply_resolve_fields(result)
    changed = False
    if not apply_resolve_fields_unchanged(job, fields):
        job["apply_resolve_status"] = fields["apply_resolve_status"]
        job["apply_resolve_reason"] = fields["apply_resolve_reason"]
        job["apply_resolve_at"] = fields["apply_resolve_at"]
        if fields.get("apply_resolve_message"):
            job["apply_resolve_message"] = fields["apply_resolve_message"]
        else:
            job.pop("apply_resolve_message", None)
        changed = True
    if public_search_was_attempted(job, result) and not job.get(
        "apply_resolve_search_attempted"
    ):
        job["apply_resolve_search_attempted"] = True
        changed = True
    return changed


# Soft-delete discovered Open jobs when apply resolve leaves a non-ATS
# LinkedIn/aggregator URL (failed / no_external / easy_apply). Stamps
# ``unresolved_apply_url`` for the OmniDex "Unresolved URL" chip.
UNRESOLVED_APPLY_URL_REASON = "unresolved_apply_url"
# Backward-compatible alias (older prune-settings / docs).
APPLY_RESOLVE_FAILED_REASON = UNRESOLVED_APPLY_URL_REASON
UNRESOLVED_APPLY_RESOLVE_STATUSES = frozenset({"failed", "no_external", "easy_apply"})


def apply_url_still_unresolved_aggregator(job: dict) -> bool:
    """True when apply_url is still LinkedIn/unwrap-landing (not an accepted hop)."""
    if not isinstance(job, dict):
        return False
    apply = str(job.get("apply_url") or "").strip()
    job_url = str(job.get("job_url") or "").strip()
    if apply_url_is_accepted_hop_destination(apply):
        return False
    if is_resolved_apply_url(apply):
        return False
    primary = apply or job_url
    if not primary:
        return False
    return is_aggregator_url(primary) or is_aggregator_url(job_url)


def public_search_was_attempted(job: dict | None = None, result: dict | None = None) -> bool:
    """True when company+title public search already ran for this job/result."""
    if isinstance(result, dict) and result.get("search_attempted"):
        return True
    if not isinstance(job, dict):
        return False
    if job.get("apply_resolve_search_attempted"):
        return True
    reason = str(job.get("apply_resolve_reason") or "").strip().lower()
    return reason in _SEARCH_ATTEMPTED_REASONS


def should_prune_unresolved_apply_url(job: dict) -> bool:
    """True when an Open job should be tombstoned for unresolved apply URL.

    Never prune LinkedIn/aggregator misses (http_error, no_external, failed, …)
    until public company+title search was attempted — except Easy Apply /
    CAPTCHA / profile lock, where search is intentionally skipped.

    ``not_logged_in`` / ``authwall`` never prune (login required; keep Open).
    """
    if not isinstance(job, dict):
        return False
    if str(job.get("status") or "").strip().lower() != "discovered":
        return False
    if not apply_url_still_unresolved_aggregator(job):
        return False
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    reason = str(job.get("apply_resolve_reason") or "").strip().lower()
    if reason in _LINKEDIN_LOGIN_SKIP_REASONS:
        return False
    if resolve_status == "easy_apply" or reason in _PRUNE_OK_WITHOUT_SEARCH_REASONS:
        return True
    if resolve_status in UNRESOLVED_APPLY_RESOLVE_STATUSES:
        return public_search_was_attempted(job)
    # Legacy Easy Apply flag without a resolve stamp, still on LinkedIn.
    if is_easy_apply_job(job) and apply_url_still_linkedin(job):
        return True
    return False


# Aliases — older call sites / scheduled prune.
should_prune_apply_resolve_failed = should_prune_unresolved_apply_url


def stamp_unresolved_apply_url_tag(job: dict, *, on: bool = True) -> None:
    """Stamp/clear the list+detail ``Unresolved URL`` chip field."""
    if on:
        job["unresolved_apply_url"] = True
    else:
        job.pop("unresolved_apply_url", None)


def tombstone_unresolved_apply_url(job: dict) -> bool:
    """Soft-delete a discovered job with unresolved apply URL. Mutates in place.

    Sets ``status=deleted``, ``deleted_reason=unresolved_apply_url``,
    ``unresolved_apply_url=True`` (chip), and ``status_detail`` from resolve
    reason/message (sanitized, no secrets). Returns True when mutated.
    Caller must URL-tombstone after releasing the jobs write lock.
    """
    if not should_prune_unresolved_apply_url(job):
        return False
    now = now_iso()
    resolve_status = str(job.get("apply_resolve_status") or "").strip().lower()
    reason = str(job.get("apply_resolve_reason") or resolve_status or "unresolved").strip()
    reason = reason or "unresolved"
    message = sanitize_apply_resolve_message(job.get("apply_resolve_message"))
    detail = f"Pruned: unresolved apply URL ({reason})."
    if message:
        detail = f"{detail} {message}"
    if len(detail) > 500:
        detail = detail[:499] + "…"
    job["status"] = "deleted"
    job["deleted_reason"] = UNRESOLVED_APPLY_URL_REASON
    job["deleted_at"] = now
    job["updated_at"] = now
    job["status_detail"] = detail
    stamp_unresolved_apply_url_tag(job, on=True)
    return True


tombstone_apply_resolve_failed = tombstone_unresolved_apply_url


def _block_snap_for_job(job: dict) -> dict:
    return {
        "id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "apply_url": job.get("apply_url"),
        "job_url": job.get("job_url"),
        "alternate_urls": list(job.get("alternate_urls") or []),
    }


def _tombstone_url_block(snap: dict | None) -> None:
    if not snap:
        return
    try:
        from blocked_urls import block_deleted_job

        block_deleted_job(snap, keep_tombstone=True)
    except TypeError:
        try:
            from blocked_urls import block_deleted_job

            block_deleted_job(snap)
        except Exception:
            pass
    except Exception:
        pass


def sweep_unresolved_apply_urls(*, write: bool = True) -> dict:
    """One-shot: tombstone discovered jobs with unresolved LinkedIn/aggregator URL.

    Covers ``apply_resolve_status`` in failed / no_external / easy_apply (and
    legacy Easy Apply flags still on LinkedIn). Only ``status=discovered``.
    """
    to_block: list[dict] = []
    moved = 0
    if write:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if not isinstance(job, dict):
                    continue
                if tombstone_unresolved_apply_url(job):
                    moved += 1
                    to_block.append(_block_snap_for_job(job))
        for snap in to_block:
            _tombstone_url_block(snap)
    else:
        with locked_jobs_for_read() as data:
            for job in data.get("jobs") or []:
                if isinstance(job, dict) and should_prune_unresolved_apply_url(job):
                    moved += 1
    return {"moved": moved, "dry_run": not write}


sweep_apply_resolve_failed = sweep_unresolved_apply_urls


def clear_unresolved_deleted_fields(job: dict) -> None:
    """Clear soft-delete / Unresolved URL fields; set status back to discovered."""
    job["status"] = "discovered"
    job.pop("deleted_reason", None)
    job.pop("deleted_at", None)
    job.pop("status_detail", None)
    stamp_unresolved_apply_url_tag(job, on=False)
    job["updated_at"] = now_iso()


def _company_title_key(company: str, title: str) -> tuple[str, str]:
    return (normalize_company(company), normalize_title(title))


def find_sibling_resolved_apply_url(
    job: dict,
    jobs: list | None,
) -> str | None:
    """Return another job's company/ATS apply_url for the same company+title.

    Fast restore path when a duplicate/sibling row already has a good URL —
    no public search required. Uses ``companies_match`` (substring aliases like
    ``UMB Bank`` / ``UMB Banks``) and accepts Workday/iCIMS apply URLs via
    ``is_resolved_apply_url`` (valid apply destination; JD fetch still gated).
    """
    if not isinstance(job, dict) or not jobs:
        return None
    company = str(job.get("company") or "").strip()
    title_key = normalize_title(job.get("title") or "")
    if not company or not title_key:
        return None
    jid = str(job.get("id") or "")
    for other in jobs:
        if not isinstance(other, dict):
            continue
        oid = str(other.get("id") or "")
        if oid and oid == jid:
            continue
        if normalize_title(other.get("title") or "") != title_key:
            continue
        if not companies_match(company, str(other.get("company") or "")):
            continue
        url = str(other.get("apply_url") or "").strip()
        # Prefer fetchable ATS; also accept Workday/iCIMS (resolved apply_url).
        if url and (
            is_acceptable_resolve_target(url) or is_resolved_apply_url(url)
        ):
            return url
    return None


def _restore_method_bucket(reason: str | None, method: str | None = None) -> str:
    """Map resolve reason/method to sibling | existing | ats_board_api | public_search."""
    r = str(reason or "").strip().lower()
    m = str(method or "").strip().lower()
    if r == "sibling_resolved_apply_url" or m == "sibling":
        return "sibling"
    if r == "already_resolved_apply_url" or m == "existing":
        return "existing"
    if r == "ats_board_api" or m == "ats_board_api":
        return "ats_board_api"
    return "public_search"


def try_existing_or_sibling_apply_url(
    job: dict,
    jobs: list | None,
) -> dict | None:
    """Return a high-confidence result from existing apply_url or a sibling row.

    Used by Discover post-resolve and deleted re-resolve before board/search.
    """
    if not isinstance(job, dict):
        return None
    existing = str(job.get("apply_url") or "").strip()
    if existing and (
        is_acceptable_resolve_target(existing) or is_resolved_apply_url(existing)
    ):
        return {
            "confidence": "high",
            "url": existing,
            "reason": "already_resolved_apply_url",
            "method": "existing",
            "score": 1.0,
            "search_attempted": True,
        }
    sibling_url = find_sibling_resolved_apply_url(job, jobs)
    if sibling_url:
        return {
            "confidence": "high",
            "url": sibling_url,
            "reason": "sibling_resolved_apply_url",
            "method": "sibling",
            "score": 1.0,
            "search_attempted": True,
        }
    return None


def restore_unresolved_deleted_job(
    job: dict,
    *,
    apply_url: str | None = None,
    resolve_reason: str = "public_search",
    resolve_method: str | None = None,
) -> bool:
    """Undelete a job tombstoned for unresolved_apply_url. Optionally set apply_url.

    Mutates ``job`` in place. Caller should ``unblock_job`` outside the jobs lock
    when write=True. Returns True when the job was restored.
    """
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    reason = str(job.get("deleted_reason") or "").strip().lower()
    if status != "deleted" or reason != UNRESOLVED_APPLY_URL_REASON:
        return False
    clear_unresolved_deleted_fields(job)
    url = str(apply_url or "").strip()
    if url and is_acceptable_resolve_target(url):
        merge_resolved_apply(job, url)
        method = str(resolve_method or "").strip() or (
            "sibling"
            if resolve_reason == "sibling_resolved_apply_url"
            else "existing"
            if resolve_reason == "already_resolved_apply_url"
            else "ats_board_api"
            if resolve_reason == "ats_board_api"
            else "public_search"
        )
        set_apply_resolve_fields(
            job,
            {
                "confidence": "high",
                "url": url,
                "reason": resolve_reason,
                "method": method,
                "score": 1.0,
            },
        )
        stamp_unresolved_apply_url_tag(job, on=False)
    return True


def _aggregator_reresolve_rank(job: dict) -> tuple:
    """Lower = higher priority for bounded re-resolve batches."""
    company = str(job.get("company") or "").strip().lower()
    reason = str(job.get("apply_resolve_reason") or "").strip().lower()
    blob = " ".join(
        str(job.get(k) or "")
        for k in ("source", "apply_url", "job_url", "source_url")
    ).lower()
    # Coinbase / recent http_error first (user-visible false prunes).
    coinbase = 0 if "coinbase" in company else 1
    http_err = 0 if reason == "http_error" else 1
    agg_rank = 50
    for i, hint in enumerate(_AGGREGATOR_RERESOLVE_PRIORITY):
        if hint in blob:
            agg_rank = i
            break
    else:
        if "linkedin.com" in blob or (job.get("source") or "").lower() == "linkedin":
            agg_rank = 99
    deleted_at = str(job.get("deleted_at") or job.get("updated_at") or "")
    # Recent first within bucket (ISO lexicographic invert via negation of string).
    return (coinbase, http_err, agg_rank, "" if not deleted_at else deleted_at, str(job.get("id") or ""))


def select_unresolved_deleted_for_reresolve(
    jobs: list,
    *,
    limit: int | None = RERESOLVE_DELETED_DEFAULT_LIMIT,
    include_linkedin: bool = True,
    skip_ids: set[str] | None = None,
) -> list[dict]:
    """Pick pruned unresolved_apply_url jobs for a cheap public-search retry.

    LinkedIn-sourced rows are included by default (http_error backlog). Pass
    ``include_linkedin=False`` only to prefer non-LinkedIn aggregators.
    """
    skip = {str(x) for x in (skip_ids or set()) if x}
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "")
        if jid and jid in skip:
            continue
        if str(job.get("status") or "").strip().lower() != "deleted":
            continue
        if str(job.get("deleted_reason") or "").strip().lower() != UNRESOLVED_APPLY_URL_REASON:
            continue
        if not (job.get("company") and job.get("title")):
            continue
        if not include_linkedin:
            blob = " ".join(
                str(job.get(k) or "")
                for k in ("source", "apply_url", "job_url")
            ).lower()
            if "linkedin.com" in blob or (job.get("source") or "").lower() == "linkedin":
                continue
        out.append(job)

    def _sort_key(j: dict) -> tuple:
        r = _aggregator_reresolve_rank(j)
        deleted_iso = r[3]
        try:
            ts = datetime.fromisoformat(deleted_iso.replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            ts = 0.0
        # Newest deleted_at first within the same priority bucket.
        return (r[0], r[1], r[2], -ts, r[4])

    out.sort(key=_sort_key)
    if limit is not None and int(limit) > 0:
        out = out[: int(limit)]
    return out


def reresolve_unresolved_deleted(
    *,
    limit: int | None = RERESOLVE_DELETED_DEFAULT_LIMIT,
    write: bool = True,
    include_linkedin: bool = True,
    search_fn=None,
    fetch_fn=None,
    job_ids: set[str] | None = None,
    workers: int = RERESOLVE_DELETED_DEFAULT_WORKERS,
    progress_path: Path | str | None = None,
    reset_progress: bool = False,
    reliable_only: bool = False,
    extra_skip_ids: set[str] | None = None,
) -> dict:
    """Re-resolve pruned Unresolved URL jobs (HTTP, no Chrome).

    Order per job: existing apply_url → sibling company+title → ATS board API
    → optional public search (skipped when ``reliable_only``).

    On high-confidence hit: restore to discovered, upgrade apply_url, unblock.
    ``limit`` 0/None = full remaining backlog. Checkpointed via
    ``logs/reresolve_unresolved_deleted_progress.json`` so long runs resume.
    LinkedIn included by default. Parallel workers for search (default 4).

    ``reliable_only``: sibling + board API only (no CSE/HTML SERP). Ignores the
    search checkpoint for selection so registry/sibling growth can still restore
    previously attempted rows; non-restores are *not* marked done (search backlog
    stays eligible). Restores are checkpointed so full search skips them.
    ``extra_skip_ids``: session-local skips (reliable-only multi-chunk drains).
    """
    progress_path = Path(progress_path) if progress_path else RERESOLVE_PROGRESS_FILE
    if reset_progress and progress_path.is_file():
        try:
            progress_path.unlink()
        except OSError:
            pass
    done_ids = _load_progress(progress_path)
    with locked_jobs_for_read() as data:
        jobs = list(data.get("jobs") or [])
    # Process in chunks so checkpoints land frequently on large backlogs.
    chunk = int(limit) if (limit is not None and int(limit) > 0) else RERESOLVE_DELETED_CHUNK
    # Reliable-only re-probes unresolved rows (ignore search checkpoint) but
    # honors extra_skip_ids so multi-chunk drains advance.
    skip_ids: set[str] | None
    if job_ids:
        skip_ids = None
    elif reliable_only:
        skip_ids = {str(x) for x in (extra_skip_ids or set()) if x}
    else:
        skip_ids = set(done_ids)
        if extra_skip_ids:
            skip_ids |= {str(x) for x in extra_skip_ids if x}
    selected = select_unresolved_deleted_for_reresolve(
        jobs,
        limit=chunk if not job_ids else None,
        include_linkedin=include_linkedin,
        skip_ids=skip_ids,
    )
    if job_ids:
        want = {str(x) for x in job_ids if x}
        selected = [
            j for j in select_unresolved_deleted_for_reresolve(
                jobs, limit=None, include_linkedin=include_linkedin, skip_ids=None,
            )
            if str(j.get("id") or "") in want
        ]
        if limit and int(limit) > 0 and len(selected) > int(limit):
            selected = selected[: int(limit)]

    summary: dict = {
        "considered": len(selected),
        "restored": 0,
        "still_unresolved": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "upgraded": [],
        "errors": [],
        "dry_run": not write,
        "include_linkedin": include_linkedin,
        "workers": max(1, int(workers or 1)),
        "checkpoint": str(progress_path),
        "skipped_done": 0 if reliable_only else len(done_ids),
        "reliable_only": bool(reliable_only),
        "restored_by": {
            "sibling": 0,
            "existing": 0,
            "ats_board_api": 0,
            "public_search": 0,
        },
        "considered_ids": [
            str(j.get("id") or "") for j in selected if j.get("id")
        ],
    }
    workers_n = max(1, int(workers or 1))
    # Board/sibling only — never call CSE/HTML/Brave/JSearch.
    effective_search = (lambda _q: []) if reliable_only else search_fn

    def _resolve_one(job: dict) -> tuple[str, dict | None, str | None]:
        jid = str(job.get("id") or "")
        cheap = try_existing_or_sibling_apply_url(job, jobs)
        if cheap:
            return jid, cheap, None
        snap = dict(job)
        snap["status"] = "discovered"
        snap.pop("deleted_reason", None)
        try:
            result = resolve_job(
                snap,
                search_fn=effective_search,
                fetch_fn=fetch_fn,
                write=False,
                linkedin_session=False,
            )
            return jid, result, None
        except Exception as e:
            return jid, None, str(e)[:200]

    results: list[tuple[str, dict | None, str | None]] = []
    if workers_n <= 1 or len(selected) <= 1:
        for job in selected:
            results.append(_resolve_one(job))
    else:
        with ThreadPoolExecutor(max_workers=workers_n) as pool:
            futs = {pool.submit(_resolve_one, job): job for job in selected}
            for fut in as_completed(futs):
                results.append(fut.result())

    # Preserve selection order for logging/upgrades
    by_id = {jid: (res, err) for jid, res, err in results}
    progress_dirty = False
    for job in selected:
        jid = str(job.get("id") or "")
        result, err = by_id.get(jid, (None, "missing"))
        # Full search marks attempts done; reliable-only only checkpoints restores.
        if not reliable_only:
            done_ids.add(jid)
            progress_dirty = True
        if err or result is None:
            summary["errors"].append({"id": jid, "error": err or "missing"})
            summary["still_unresolved"] += 1
            continue
        conf = str(result.get("confidence") or "low")
        summary[conf] = summary.get(conf, 0) + 1
        if conf != "high" or not result.get("url"):
            summary["still_unresolved"] += 1
            # Stamp search_attempted on deleted row so prune gate / UI know
            # we tried — without restoring. Skip on reliable-only (board miss
            # is not a public-search attempt).
            if write and not reliable_only:
                try:
                    with locked_jobs_for_write() as data:
                        live = next(
                            (j for j in data.get("jobs") or [] if j.get("id") == jid),
                            None,
                        )
                        if live is not None and public_search_was_attempted(
                            live, result
                        ):
                            live["apply_resolve_search_attempted"] = True
                            live["apply_resolve_reason"] = str(
                                result.get("reason") or live.get("apply_resolve_reason") or ""
                            )[:80]
                            live["apply_resolve_at"] = now_iso()
                            live["updated_at"] = now_iso()
                except Exception as e:
                    summary["errors"].append({"id": jid, "error": str(e)[:200]})
            continue
        url = str(result.get("url") or "").strip()
        bucket = _restore_method_bucket(
            result.get("reason"), result.get("method")
        )
        if not write:
            summary["restored"] += 1
            summary["restored_by"][bucket] = int(
                summary["restored_by"].get(bucket) or 0
            ) + 1
            summary["upgraded"].append({"id": jid, "url": url, "method": bucket})
            if reliable_only:
                done_ids.add(jid)
                progress_dirty = True
            continue
        unblocked = None
        with locked_jobs_for_write() as data:
            live = next(
                (j for j in data.get("jobs") or [] if j.get("id") == jid),
                None,
            )
            if live is None:
                summary["still_unresolved"] += 1
                continue
            if not restore_unresolved_deleted_job(
                live,
                apply_url=url,
                resolve_reason=str(result.get("reason") or "public_search"),
                resolve_method=str(result.get("method") or "") or None,
            ):
                # Already restored / wrong reason — still try apply upgrade.
                if is_acceptable_resolve_target(url):
                    merge_resolved_apply(live, url)
                    set_apply_resolve_fields(live, result)
                    stamp_unresolved_apply_url_tag(live, on=False)
                    live["status"] = "discovered"
                    live.pop("deleted_reason", None)
                    live.pop("deleted_at", None)
                    live["updated_at"] = now_iso()
                else:
                    summary["still_unresolved"] += 1
                    continue
            live["apply_resolve_search_attempted"] = True
            unblocked = dict(live)
        if unblocked is not None:
            try:
                from blocked_urls import unblock_job

                unblock_job(unblocked)
            except Exception:
                pass
            summary["restored"] += 1
            summary["restored_by"][bucket] = int(
                summary["restored_by"].get(bucket) or 0
            ) + 1
            summary["upgraded"].append({"id": jid, "url": url, "method": bucket})
            log(f"restored {jid} → {url} ({bucket})")
            if reliable_only:
                done_ids.add(jid)
                progress_dirty = True
        else:
            summary["still_unresolved"] += 1

    if progress_dirty or not reliable_only:
        try:
            _save_progress(
                progress_path,
                done_ids,
                extra={
                    "restored_total": int(summary.get("restored") or 0),
                    "last_batch_considered": len(selected),
                    "last_batch_restored": int(summary.get("restored") or 0),
                    "last_reliable_only": bool(reliable_only),
                },
            )
        except OSError as e:
            summary["errors"].append({"id": "*", "error": f"checkpoint: {e}"[:200]})
    return summary


def jazzhr_slug_from_url(url: str) -> str | None:
    host = _host(url)
    if host.endswith(".applytojob.com"):
        slug = host[: -len(".applytojob.com")]
        return slug or None
    return None


def seed_jazzhr_slug(url: str, registry_path: Path | None = None) -> bool:
    """Optional: remember *.applytojob.com slugs so sibling roles can skip search."""
    slug = jazzhr_slug_from_url(url)
    if not slug:
        return False
    path = Path(registry_path) if registry_path is not None else REGISTRY_FILE
    try:
        reg = json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(reg, dict):
        return False
    slugs = reg.setdefault("jazzhr", [])
    if not isinstance(slugs, list):
        slugs = []
        reg["jazzhr"] = slugs
    if slug in slugs:
        return False
    slugs.append(slug)
    try:
        path.write_text(json.dumps(reg, indent=2, sort_keys=True))
    except OSError:
        return False
    return True


def parse_ddg_html(html: str) -> list[str]:
    """Extract result URLs from DuckDuckGo HTML/lite (uddg= unwrap)."""
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        u = unquote(str(raw or "").strip())
        if not u:
            return
        if u.startswith("//"):
            u = "https:" + u
        if not u.startswith("http"):
            return
        host = _host(u)
        if not host or "duckduckgo.com" in host:
            # Maybe a redirect wrapper still carrying uddg=
            qs = parse_qs(urlparse(u).query)
            inner = (qs.get("uddg") or [""])[0]
            if inner:
                _add(inner)
            return
        if "google.com" in host and "/search" in u:
            return
        key = normalize_url(u) or u
        if key in seen:
            return
        seen.add(key)
        found.append(u)

    for m in _UDDG_RE.finditer(html or ""):
        _add(m.group(1))
    for m in _HTTP_RE.finditer(html or ""):
        _add(m.group(0).rstrip(".,;:!?)"))
    return found


def _parse_cse_key_list(raw) -> list[str]:
    """Normalize a GOOGLE_CSE_KEYS value (list or JSON-array string) to strings."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x or "").strip()]
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
            except json.JSONDecodeError:
                return []
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x or "").strip()]
            return []
        return [s]
    return []


def _unique_nonempty(*groups: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for item in group:
            s = str(item or "").strip()
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def load_search_keys() -> dict:
    """Env vars win / merge first; fall back to web_keys.json. Missing → empty.

    Expected ``web_keys.json`` CSE shape (placeholders only — never commit secrets)::

        {
          "GOOGLE_CSE_CX": "...",
          "GOOGLE_CSE_KEYS": ["key1", "key2", "key3", "key4"]
        }

    Single ``GOOGLE_CSE_KEY`` / ``google_cse_key`` still works and is merged
    uniquely into the fallback list (env then file). Shared CX via
    ``GOOGLE_CSE_CX`` / ``google_cse_cx``.
    """
    file_keys: dict = {}
    try:
        from india_scrape_common import load_web_keys

        loaded = load_web_keys()
        if isinstance(loaded, dict):
            file_keys = loaded
    except Exception:
        path = ROOT / "web_keys.json"
        try:
            loaded = json.loads(path.read_text())
            if isinstance(loaded, dict):
                file_keys = loaded
        except (OSError, json.JSONDecodeError, TypeError):
            file_keys = {}

    def pick(*names: str) -> str | None:
        for n in names:
            v = os.environ.get(n) or file_keys.get(n)
            if v:
                return str(v)
        return None

    cse_keys = _unique_nonempty(
        _parse_cse_key_list(os.environ.get("GOOGLE_CSE_KEY")),
        _parse_cse_key_list(os.environ.get("GOOGLE_CSE_KEYS")),
        _parse_cse_key_list(
            file_keys.get("GOOGLE_CSE_KEY") or file_keys.get("google_cse_key")
        ),
        _parse_cse_key_list(
            file_keys.get("GOOGLE_CSE_KEYS") or file_keys.get("google_cse_keys")
        ),
    )

    return {
        "brave": pick("BRAVE_SEARCH_API_KEY", "brave_search_api_key"),
        "google_cse_key": cse_keys[0] if cse_keys else None,
        "google_cse_keys": cse_keys,
        "google_cse_cx": pick("GOOGLE_CSE_CX", "google_cse_cx"),
        "jsearch": pick("JSEARCH_API_KEY", "jsearch_api_key"),
    }


# Process-level CSE quota flag. Set when every configured key returns 403/429/
# quota; available_search_backends then omits google_cse for the rest of the
# process lifetime so we never thrash exhausted keys.
_CSE_QUOTA_EXHAUSTED = False


def available_search_backends(*, include_ddg: bool = True) -> list[dict]:
    keys = load_search_keys()
    out: list[dict] = []
    cse_keys = keys.get("google_cse_keys") or (
        [keys["google_cse_key"]] if keys.get("google_cse_key") else []
    )
    # Prefer CSE early when key(s)+cx are configured (API more reliable than HTML).
    # Once this process marks CSE quota/429 exhausted, omit it entirely so we
    # never burn another request until the interpreter restarts.
    if cse_keys and keys.get("google_cse_cx") and not _CSE_QUOTA_EXHAUSTED:
        out.append({"name": "google_cse"})
    # HTML engines need no API keys. DDG often times out — Brave/Bing first.
    out.append({"name": "brave_html"})
    out.append({"name": "bing"})
    if include_ddg:
        out.append({"name": "duckduckgo"})
    if keys.get("brave"):
        out.append({"name": "brave"})
    if keys.get("jsearch"):
        out.append({"name": "jsearch"})
    return out


# Simple cross-thread throttle for HTML search backends (avoid 429).
_SEARCH_LOCK = threading.Lock()
_LAST_HTML_SEARCH_AT = 0.0
_HTML_SEARCH_MIN_INTERVAL_S = 0.75


def _throttle_html_search() -> None:
    global _LAST_HTML_SEARCH_AT
    with _SEARCH_LOCK:
        now = time.monotonic()
        wait = _HTML_SEARCH_MIN_INTERVAL_S - (now - _LAST_HTML_SEARCH_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_HTML_SEARCH_AT = time.monotonic()


def _http_get(url: str, headers: dict | None = None, timeout: int = 20) -> str:
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    req = Request(url, headers=hdrs)
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def search_duckduckgo(query: str) -> list[str]:
    _throttle_html_search()
    q = urlencode({"q": query})
    for base in (
        "https://html.duckduckgo.com/html/",
        "https://lite.duckduckgo.com/lite/",
    ):
        try:
            html = _http_get(base + "?" + q, timeout=12)
        except (URLError, HTTPError, TimeoutError, OSError, ValueError):
            continue
        urls = parse_ddg_html(html)
        if urls:
            return urls
    return []


def search_bing_html(query: str) -> list[str]:
    """Parse Bing web search HTML for result URLs (no API key)."""
    _throttle_html_search()
    url = "https://www.bing.com/search?" + urlencode({"q": query, "count": "10"})
    try:
        html = _http_get(url, timeout=15)
    except (URLError, HTTPError, TimeoutError, OSError, ValueError):
        return []
    html = (html or "").replace("&amp;", "&")
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        u = str(raw or "").strip()
        if not u:
            return
        host = _host(u)
        if not host or "bing.com" in host or "microsoft.com" in host:
            return
        key = normalize_url(u) or u.lower()
        if key in seen:
            return
        seen.add(key)
        found.append(u)

    # Unwrap bing.com/ck redirect ``u=a1…`` base64 payloads.
    for m in re.finditer(r"[?&]u=(a1[^&\"'\s]+)", html):
        payload = m.group(1)[2:]
        pad = "=" * ((4 - len(payload) % 4) % 4)
        try:
            import base64

            dec = base64.urlsafe_b64decode(payload + pad).decode("utf-8", "replace")
        except Exception:
            continue
        if dec.startswith("http"):
            _add(dec)
        elif dec.startswith("/"):
            continue
    # Cite display URLs (often the real host/path with › separators).
    for m in re.finditer(r"<cite[^>]*>(.*?)</cite>", html, re.I | re.S):
        cite = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        cite = cite.replace(" › ", "/").replace("»", "/").strip()
        if cite.startswith("http"):
            _add(cite)
        elif "." in cite and " " not in cite:
            _add("https://" + cite.lstrip("/"))
    for m in _HTTP_RE.finditer(html):
        u = m.group(0).rstrip(".,;:!?)")
        if is_known_ats_url(u) or looks_like_job_apply_url(u):
            _add(u)
    return found


def search_brave_html(query: str) -> list[str]:
    """Parse Brave Search HTML for result URLs (no API key)."""
    _throttle_html_search()
    url = "https://search.brave.com/search?" + urlencode({"q": query})
    try:
        html = _http_get(
            url,
            headers={"Accept": "text/html"},
            timeout=15,
        )
    except HTTPError as e:
        if getattr(e, "code", None) == 429:
            time.sleep(2.0)
            try:
                html = _http_get(
                    url,
                    headers={"Accept": "text/html"},
                    timeout=15,
                )
            except (URLError, HTTPError, TimeoutError, OSError, ValueError):
                return []
        else:
            return []
    except (URLError, TimeoutError, OSError, ValueError):
        return []
    html = (html or "").replace("&amp;", "&")
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        u = str(raw or "").strip()
        if not u.startswith("http"):
            return
        host = _host(u)
        if not host or "brave.com" in host or "search.brave" in host:
            return
        key = normalize_url(u) or u.lower()
        if key in seen:
            return
        seen.add(key)
        found.append(u)

    # Prefer result anchors; Brave uses hashed svelte class names.
    for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"', html, re.I):
        u = m.group(1).strip()
        if is_known_ats_url(u) or looks_like_job_apply_url(u) or is_ats_or_company_apply(u):
            _add(u)
    if not found:
        for m in _HTTP_RE.finditer(html):
            u = m.group(0).rstrip(".,;:!?)")
            if is_known_ats_url(u) or looks_like_job_apply_url(u):
                _add(u)
                if len(found) >= 20:
                    break
    return found


def search_brave(query: str, api_key: str) -> list[str]:
    url = "https://api.search.brave.com/res/v1/web/search?" + urlencode(
        {"q": query, "count": 10}
    )
    try:
        raw = _http_get(
            url,
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": api_key,
            },
        )
        data = json.loads(raw)
    except (URLError, HTTPError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return []
    urls: list[str] = []
    web = (data.get("web") or {}) if isinstance(data, dict) else {}
    for item in web.get("results") or []:
        if isinstance(item, dict) and item.get("url"):
            urls.append(item["url"])
    return urls


def _is_cse_quota_or_rate_error(exc: BaseException) -> bool:
    """True for CSE 403/429 or quota/rate-limit bodies (no secrets logged)."""
    if not isinstance(exc, HTTPError):
        return False
    code = getattr(exc, "code", None)
    if code in (403, 429):
        return True
    body = ""
    try:
        fp = getattr(exc, "fp", None)
        if fp is not None:
            raw = fp.read() if hasattr(fp, "read") else b""
            if isinstance(raw, bytes):
                body = raw.decode("utf-8", errors="replace")
            else:
                body = str(raw or "")
    except Exception:
        body = ""
    blob = body.lower()
    return any(
        marker in blob
        for marker in (
            "dailylimitexceeded",
            "userratelimitexceeded",
            "ratelimitexceeded",
            "quotaexceeded",
            "quota exceeded",
            "rate limit",
        )
    )


def search_google_cse(
    query: str,
    api_key: str | list[str],
    cx: str,
) -> list[str]:
    """Query Google Programmable Search. ``api_key`` may be one key or a list.

    On 403/429/quota for a key, try the next key; stop on the first successful
    HTTP response (including empty result sets). Never logs key material.
    When every key is rate-limited, marks CSE exhausted for this process so
    ``default_search`` falls through to Brave/Bing/… instead of thrashing.
    """
    global _CSE_QUOTA_EXHAUSTED
    if _CSE_QUOTA_EXHAUSTED:
        return []

    if isinstance(api_key, str):
        keys = _unique_nonempty([api_key])
    else:
        keys = _unique_nonempty(list(api_key or []))
    cx = str(cx or "").strip()
    if not keys or not cx:
        return []

    rate_limited = 0
    for key in keys:
        url = "https://www.googleapis.com/customsearch/v1?" + urlencode(
            {"key": key, "cx": cx, "q": query, "num": 10}
        )
        try:
            data = json.loads(_http_get(url))
        except HTTPError as e:
            try:
                if _is_cse_quota_or_rate_error(e):
                    rate_limited += 1
                    continue
                return []
            finally:
                close = getattr(e, "close", None)
                if callable(close):
                    close()
        except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
            return []
        urls: list[str] = []
        for item in (data.get("items") or []) if isinstance(data, dict) else []:
            if isinstance(item, dict) and item.get("link"):
                urls.append(item["link"])
        return urls
    if rate_limited and rate_limited >= len(keys):
        _CSE_QUOTA_EXHAUSTED = True
        log(
            f"google_cse: all {rate_limited} key(s) rate-limited/quota — "
            "falling through to other backends"
        )
    return []


def search_jsearch(query: str, api_key: str) -> list[str]:
    url = "https://jsearch.p.rapidapi.com/search?" + urlencode(
        {"query": query, "page": "1", "num_pages": "1"}
    )
    try:
        data = json.loads(
            _http_get(
                url,
                headers={
                    "X-RapidAPI-Key": api_key,
                    "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
                },
            )
        )
    except (URLError, HTTPError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return []
    urls: list[str] = []
    for item in (data.get("data") or []) if isinstance(data, dict) else []:
        if not isinstance(item, dict):
            continue
        for key in ("job_apply_link", "apply_link", "job_url"):
            u = item.get(key)
            if u:
                urls.append(u)
    return urls


def default_search(query: str) -> list[str]:
    """Try configured backends in order; empty list if all fail (soft).

    Aggregator-only hits (LinkedIn, etc.) do not stop later backends — we keep
    going until a known ATS URL appears or every backend has been tried.
    """
    keys = load_search_keys()
    collected: list[str] = []
    for backend in available_search_backends(include_ddg=True):
        name = backend.get("name")
        urls: list[str] = []
        try:
            if name == "duckduckgo" and collected:
                # DDG often times out; skip when Brave/Bing already returned hits.
                continue
            if name == "bing":
                urls = search_bing_html(query)
            elif name == "brave_html":
                urls = search_brave_html(query)
            elif name == "duckduckgo":
                urls = search_duckduckgo(query)
            elif name == "brave" and keys.get("brave"):
                urls = search_brave(query, keys["brave"])
            elif name == "google_cse" and keys.get("google_cse_cx"):
                if _CSE_QUOTA_EXHAUSTED:
                    continue
                cse_keys = keys.get("google_cse_keys") or (
                    [keys["google_cse_key"]] if keys.get("google_cse_key") else []
                )
                if cse_keys:
                    urls = search_google_cse(query, cse_keys, keys["google_cse_cx"])
            elif name == "jsearch" and keys.get("jsearch"):
                urls = search_jsearch(query, keys["jsearch"])
        except Exception as e:
            log(f"search backend {name} failed: {e}")
            urls = []
        if urls:
            collected.extend(urls)
            if filter_candidate_urls(collected):
                return collected
    return collected


def default_fetch(url: str) -> dict | None:
    """Fetch a candidate ATS page. Never Workday/iCIMS/LinkedIn; no Playwright.

    Rejects bot-wall / suspicious-activity bodies so they cannot score as a
    real posting. One short retry on soft block, then give up.
    """
    if not is_fetchable_ats_url(url):
        return None
    try:
        from extract_job_posting import extract
    except ImportError:
        return None

    def _once() -> dict | None:
        try:
            result = extract(url, allow_playwright=False)
        except Exception:
            return None
        if not isinstance(result, dict):
            return None
        desc = (result.get("description") or "").strip()
        try:
            from block_page import classify_page_content, looks_like_block_or_challenge_text

            if looks_like_block_or_challenge_text(desc):
                return {"_block": classify_page_content(desc)}
        except ImportError:
            pass
        return {
            "title": result.get("title") or "",
            "company": result.get("company") or "",
            "description": desc,
        }

    out = _once()
    if isinstance(out, dict) and out.get("_block"):
        time.sleep(1.5)
        out = _once()
        if isinstance(out, dict) and out.get("_block"):
            return None
    return out if isinstance(out, dict) and not out.get("_block") else None


def _better(a: dict | None, b: dict) -> dict:
    if a is None:
        return b
    ra, rb = CONF_RANK.get(a.get("confidence"), 9), CONF_RANK.get(b.get("confidence"), 9)
    if rb < ra:
        return b
    if rb == ra and float(b.get("score") or 0) > float(a.get("score") or 0):
        return b
    return a


def try_linkedin_session_resolve(
    job: dict,
    *,
    headless: bool = False,
) -> dict | None:
    """Opt-in LinkedIn profile path for offsite Apply redirect capture.

    Always headed (visible CfT) — ``headless`` is ignored / coerced False.
    HTTP-first; CDP when env allows **or** live Resolve Chrome has ``li_at``
    (attach-only). Returns a result dict when the job has a LinkedIn URL;
    None if not LinkedIn (caller should use public search only). Never
    submits / never CAPTCHA.
    """
    try:
        from linkedin_resolve_apply import (
            job_linkedin_url,
            resolve_linkedin_apply_url,
        )
    except ImportError as e:
        log(f"linkedin session resolve unavailable: {e}")
        return None
    li_url = job_linkedin_url(job)
    if not li_url:
        return None
    try:
        # Force headed: headless Playwright hits LinkedIn authwall and can wipe li_at.
        # allow_cdp=None → effective_linkedin_allow_cdp (env OR live cdp_li_at).
        # Do not pass linkedin_allow_cdp_from_env() as allow_cdp — False hard-offs
        # CDP even when ChromeLinkedInResolve is already logged in.
        result = resolve_linkedin_apply_url(
            li_url,
            headless=False,
            allow_cdp=None,
        )
    except Exception as e:
        log(f"linkedin session resolve failed: {e}")
        return {
            "confidence": "low",
            "url": None,
            "reason": "browser_error",
            "message": str(e)[:300],
            "method": "linkedin_session",
            "score": 0.0,
        }
    if not isinstance(result, dict):
        return result
    # CAPTCHA / block messages are clear for the dashboard toast.
    # Retry later via the per-host drip backoff — no extra pause here.
    final_reason = str(result.get("reason") or "").strip().lower()
    if result.get("captcha") or final_reason == "blocked_captcha":
        result.setdefault("reason", "blocked_captcha")
        result["message"] = _DEFAULT_RESOLVE_MESSAGES["blocked_captcha"]
        result["captcha"] = True
    return result


def resolve_job(
    job: dict,
    *,
    search_fn: Callable[[str], list[str]] | None = None,
    fetch_fn: Callable[[str], dict | None] | None = None,
    board_search_fn: Callable[[str, str], list[str]] | None = None,
    board_fetch_fn: Callable[[str], tuple[str, str]] | None = None,
    playwright_unwrap_fn: Callable[[str], str | None] | None = None,
    write: bool = False,
    resumes_dir: Path | None = None,
    delay_s: float = 0.0,
    linkedin_session: bool = True,
) -> dict:
    """Search + score candidates. Mutates job only when write=True."""

    def _done(result: dict) -> dict:
        if write:
            conf = str(result.get("confidence") or "low")
            if conf in ("high", "medium"):
                apply_scored_resolution(job, result)
                if conf == "high" and result.get("url"):
                    try:
                        seed_jazzhr_slug(result["url"])
                    except Exception:
                        pass
            set_apply_resolve_fields(job, result)
        return result

    if is_easy_apply_job(job):
        return _done({"confidence": "low", "url": None, "reason": "easy_apply", "score": 0.0})
    if not needs_apply_resolution(job):
        return _done({"confidence": "low", "url": None, "reason": "not_needed", "score": 0.0})

    # Intermediate boards + Adzuna landings: unwrap Apply / redirects to ATS
    # before LinkedIn session or public search. Playwright hop is on-demand
    # only (linkedin_session) so discovery stays HTTP.
    pw_fn = playwright_unwrap_fn
    if pw_fn is None and linkedin_session:
        pw_fn = unwrap_adzuna_playwright
    board_result = try_intermediate_board_unwrap(
        job,
        fetch_follow_fn=board_fetch_fn,
        playwright_unwrap_fn=pw_fn,
    )
    if board_result and str(board_result.get("confidence") or "") == "high" and board_result.get("url"):
        return _done(board_result)

    session_result: dict | None = None
    if linkedin_session:
        session_result = try_linkedin_session_resolve(job)
        if session_result:
            conf = str(session_result.get("confidence") or "low")
            reason = str(session_result.get("reason") or "")
            # Terminal: high upgrade, Easy Apply, CAPTCHA, profile lock
            if conf == "high" and session_result.get("url"):
                session_result.setdefault("reason", "linkedin_external_redirect")
                return _done(session_result)
            if reason in _LINKEDIN_TERMINAL_NO_SEARCH:
                return _done(session_result)
            # LinkedIn HTTP/session miss (http_error, no_external, failed, …)
            # → fall through to public company+title search before prune.

    search_fn = search_fn or default_search
    fetch_fn = fetch_fn or default_fetch
    board_search_fn = board_search_fn or search_ats_boards
    loc = (
        job.get("location")
        or job.get("job_location")
        or job.get("city")
        or ""
    )
    company = str(job.get("company") or "").strip()
    title = str(job.get("title") or "").strip()
    queries = build_search_queries(
        company,
        title,
        location=str(loc) if loc else None,
    )
    hits: list[str] = []
    seen_q: set[str] = set()
    search_attempted = False

    # Prefer direct ATS board APIs before HTML SERPs — Brave/Bing often 429 or
    # return irrelevant hosts while Ashby/GH/Lever board JSON has the job.
    board_hit_set: set[str] = set()
    if company and title:
        try:
            board_hits = board_search_fn(company, title) or []
        except Exception as e:
            log(f"ats board search failed: {e}")
            board_hits = []
        if board_hits:
            hits.extend(board_hits)
            search_attempted = True
            for u in board_hits:
                key = normalize_url(u) or u.lower()
                board_hit_set.add(key)

    for i, q in enumerate(queries):
        if q in seen_q:
            continue
        seen_q.add(q)
        # Skip slow HTML search when board API already produced ATS candidates.
        if filter_candidate_urls(hits):
            break
        search_attempted = True
        if delay_s and i:
            time.sleep(delay_s)
        try:
            hits.extend(search_fn(q) or [])
        except Exception as e:
            log(f"search failed for {q!r}: {e}")
        if filter_candidate_urls(hits):
            break
    # Empty query list still counts as attempted when we reached this path
    # (company+title missing → cannot search; stamp so we don't spin forever).
    if not queries and not hits:
        search_attempted = True

    def _with_search(result: dict) -> dict:
        if search_attempted:
            result = dict(result)
            result["search_attempted"] = True
        return result

    # Unwrap SERP mirrors (pulsjob / gamesjobsdirect / …) → ATS before filtering.
    early_unwrap: str | None = None
    if hits:
        hits, early_unwrap = expand_hits_with_board_unwrap(
            hits, company=company, fetch_follow_fn=board_fetch_fn
        )
        if early_unwrap and is_unwrap_destination_url(early_unwrap):
            company_ok = (
                not company
                or company_matches_url(company, early_unwrap)
                or companies_match(
                    company, _host(early_unwrap).split(".")[0] if _host(early_unwrap) else ""
                )
            )
            if company_ok:
                return _done(
                    _with_search(
                        {
                            "confidence": "high",
                            "url": early_unwrap,
                            "reason": "board_unwrap",
                            "method": "board_unwrap",
                            "score": 1.0,
                        }
                    )
                )

    candidates = prefer_company_relevant_urls(filter_candidate_urls(hits), company)
    if not candidates:
        # Prefer LinkedIn session's not_logged_in / no_external message over bare
        # no_ats_host when we already tried the profile path. Login/authwall must
        # NOT stamp search_attempted (would falsely open the prune gate).
        if session_result and session_result.get("reason") in (
            "not_logged_in",
            "no_external_apply",
            "unfetchable_ats",
            "browser_error",
            "http_error",
            "failed",
            "authwall",
        ):
            reason = str(session_result.get("reason") or "")
            if reason in _LINKEDIN_LOGIN_SKIP_REASONS:
                return _done(dict(session_result))
            return _done(_with_search(session_result))
        return _done(
            _with_search(
                {"confidence": "low", "url": None, "reason": "no_ats_host", "score": 0.0}
            )
        )

    in_hand = description_text(job, resumes_dir=resumes_dir) or (
        job.get("job_description") or job.get("description") or ""
    )
    scoring_job = dict(job)
    if in_hand:
        scoring_job["job_description"] = in_hand

    best: dict | None = None
    for url in candidates:
        try:
            page = fetch_fn(url)
        except Exception:
            page = None
        scored = score_candidate(scoring_job, url, page)
        best = _better(best, scored)
        if best and best.get("confidence") == "high":
            break

    if best is None:
        return _done(
            _with_search(
                {"confidence": "low", "url": None, "reason": "no_ats_host", "score": 0.0}
            )
        )
    if not best.get("reason"):
        best_url_key = normalize_url(str(best.get("url") or "")) or str(
            best.get("url") or ""
        ).lower()
        if best_url_key and best_url_key in board_hit_set:
            best["reason"] = "ats_board_api"
            best["method"] = "ats_board_api"
            # Board APIs already title-filtered the posting against a company
            # registry/slug probe. Promote low/medium → high when the URL is
            # job-shaped — Workable/SmartRecruiters/Ashby hosts often miss the
            # stricter company_host gate without a fetchable JD overlap.
            if (
                best.get("confidence") in ("low", "medium")
                and looks_like_job_apply_url(str(best.get("url") or ""))
            ):
                best = dict(best)
                best["confidence"] = "high"
        elif best.get("confidence") == "low":
            best["reason"] = "low_confidence"
        elif best.get("confidence") == "medium":
            best["reason"] = "medium_no_overwrite"
        else:
            best["reason"] = "upgraded"
    return _done(_with_search(best))


def _load_progress(progress_path: Path | None) -> set[str]:
    if not progress_path:
        return set()
    try:
        data = json.loads(Path(progress_path).read_text())
    except (OSError, json.JSONDecodeError, TypeError):
        return set()
    ids = data.get("done_ids") if isinstance(data, dict) else None
    if not isinstance(ids, list):
        return set()
    return {str(x) for x in ids if x}


def _save_progress(progress_path: Path, done_ids: set[str], extra: dict | None = None) -> None:
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"done_ids": sorted(done_ids), "updated_at": now_iso()}
    if extra:
        payload.update(extra)
    progress_path.write_text(json.dumps(payload, indent=2))


def select_jobs_for_resolution(
    jobs: list,
    progress_path: Path | str | None = None,
) -> list[dict]:
    done = _load_progress(Path(progress_path) if progress_path else None)
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "")
        if jid and jid in done:
            continue
        if needs_apply_resolution(job):
            out.append(job)
    out.sort(key=_newest_first_sort_key)
    return out


def persist_job_resolution(job_id: str, scored: dict) -> dict | None:
    """Apply a scored result (+ resolve status fields) onto jobs.json under lock.

    Always stamps ``apply_resolve_*`` (success or failure). High/medium still
    update apply_url / apply_url_resolution. Idempotent: unchanged meta skips
    write (jobs_lock compares before/after).

    When the result carries ``date_posted`` / ``date_posted_fallback`` (LinkedIn
    HTTP HTML parse), merge them with exact-beats-approx rules.

    After an unresolved stamp (failed / no_external / easy_apply) on a
    discovered job still on LinkedIn/unwrap-landing, stamps the Unresolved URL
    chip and leaves the job in Open for manual Resolve ATS — does NOT
    auto-delete. Accepted Apply hops (company, ATS, Dice, Jobright, …) and
    successful ATS upgrades clear the chip.
    """
    with _locked_one_job(job_id) as job:
        if job is None:
            return None
        before_url = job.get("apply_url")
        before_res = job.get("apply_url_resolution")
        before_status = job.get("status")
        before_tag = bool(job.get("unresolved_apply_url"))
        before_posted = (
            job.get("date_posted"),
            job.get("date_posted_fallback"),
            job.get("date_posted_source"),
        )
        apply_scored_resolution(job, scored)
        meta_changed = set_apply_resolve_fields(job, scored)
        posted_changed = False
        exact = (scored or {}).get("date_posted")
        approx = (scored or {}).get("date_posted_fallback")
        if exact or approx:
            try:
                from posted_date import apply_posted_dates

                posted_changed = apply_posted_dates(
                    job,
                    exact if exact else None,
                    approx if approx else None,
                    source=str((scored or {}).get("date_posted_source") or "linkedin_http"),
                )
            except Exception:
                posted_changed = False
        url_changed = job.get("apply_url") != before_url
        res_changed = job.get("apply_url_resolution") != before_res
        after_posted = (
            job.get("date_posted"),
            job.get("date_posted_fallback"),
            job.get("date_posted_source"),
        )
        if posted_changed or after_posted != before_posted:
            posted_changed = True
        # Clear chip when apply_url is already an accepted Apply hop (company,
        # ATS, Dice, Jobright, … — anything off LinkedIn that is not an unwrap
        # landing). Do not require the *current* scored result's method/reason:
        # a later failed re-resolve must not re-tag a job that already hopped.
        # Adzuna Apply hop may land on LinkedIn; that still counts as resolved.
        apply_now = str(job.get("apply_url") or "").strip()
        reason_now = str((scored or {}).get("reason") or "").strip().lower()
        method_now = str((scored or {}).get("method") or "").strip().lower()
        adzuna_hop_ok = (
            reason_now in ("board_unwrap",)
            or method_now in ("board_unwrap", "playwright_unwrap")
        ) and is_adzuna_apply_hop_destination_url(apply_now)
        pruned_closed_snap: dict | None = None
        if apply_url_is_accepted_hop_destination(apply_now) or adzuna_hop_ok:
            stamp_unresolved_apply_url_tag(job, on=False)
        elif str(job.get("apply_resolve_status") or "").strip().lower() == "easy_apply":
            pass
        elif (
            reason_now == "closed_posting"
            or str(job.get("apply_resolve_status") or "").strip().lower() == "closed_posting"
        ):
            cur_st = str(job.get("status") or "").strip().lower()
            if cur_st in ("discovered", "", "open", "new", "pending"):
                now = now_iso()
                detail = (
                    str((scored or {}).get("message") or "").strip()
                    or "LinkedIn job is no longer accepting applications — pruned."
                )[:500]
                job["status"] = "deleted"
                job["deleted_reason"] = "closed_posting"
                job["deleted_at"] = now
                job["closed_posting"] = True
                job["closed_posting_label"] = str(
                    (scored or {}).get("closed_posting_label") or "closed/linkedin"
                ).strip()[:60]
                job["status_detail"] = detail
                job["jd_incomplete"] = False
                job.pop("unresolved_apply_url", None)
                job.pop("linkedin_auto_enrich_pending", None)
                pruned_closed_snap = dict(job)
        else:
            try:
                from jobhunter.apply_resolve_drain import (
                    keep_open_after_resolve_miss,
                    result_is_bot_wall,
                )
            except Exception:
                keep_open_after_resolve_miss = None  # type: ignore[assignment]
                result_is_bot_wall = lambda _r: False  # type: ignore[assignment]
            if keep_open_after_resolve_miss is not None and (
                result_is_bot_wall(scored)
                or needs_apply_resolution(job)
                or should_prune_unresolved_apply_url(job)
            ):
                keep_open_after_resolve_miss(job, scored)
            elif should_prune_unresolved_apply_url(job):
                # Tag only — Yogesh deletes personally if Resolve ATS fails.
                stamp_unresolved_apply_url_tag(job, on=True)
        status_changed = job.get("status") != before_status
        tag_changed = bool(job.get("unresolved_apply_url")) != before_tag
        if (
            meta_changed
            or url_changed
            or res_changed
            or posted_changed
            or status_changed
            or tag_changed
        ):
            job["updated_at"] = now_iso()
        if scored.get("confidence") == "high" and scored.get("url"):
            try:
                seed_jazzhr_slug(scored["url"])
            except Exception:
                pass
        out_job = dict(job)
        ats_url = (
            str(job.get("apply_url") or "").strip()
            if scored.get("confidence") == "high"
            else ""
        )
    if pruned_closed_snap is not None:
        try:
            from blocked_urls import block_deleted_job

            block_deleted_job(pruned_closed_snap, keep_tombstone=True)
        except Exception:
            pass
    if ats_url:
        try:
            upgraded = maybe_upgrade_jd_from_ats_url(out_job, ats_url)
        except Exception:
            upgraded = False
        if upgraded:
            with _locked_one_job(job_id) as job:
                if job is not None:
                    for key in (
                        "job_description",
                        "jd_incomplete",
                        "min_yoe",
                        "min_yoe_fallback",
                        "work_mode",
                        "work_mode_fallback",
                        "salary_min",
                        "salary_max",
                        "salary_min_fallback",
                        "salary_max_fallback",
                        "clearance",
                        "us_person",
                        "staffing_agency",
                        "c2c",
                        "visa_sponsorship",
                        "updated_at",
                    ):
                        if key in out_job:
                            job[key] = out_job[key]
                    job.pop("jd_fetch_status", None)
                    job.pop("jd_fetch_reason", None)
                    job.pop("jd_fetch_message", None)
                    job.pop("jd_fetch_at", None)
                    out_job = dict(job)
    if (
        isinstance(out_job, dict)
        and str(out_job.get("status") or "").strip().lower()
        in ("discovered", "active", "open", "new", "pending")
        and str(out_job.get("apply_url") or "").strip()
    ):
        try:
            from dedup_jobs import collapse_apply_url_peers

            collapse_apply_url_peers(str(out_job.get("id") or ""))
        except Exception:
            pass
    return out_job


def resolve_job_id(
    job_id: str,
    *,
    write: bool = False,
    search_fn=None,
    fetch_fn=None,
    delay_s: float = 0.0,
    linkedin_session: bool = True,
) -> dict:
    snapshot = _read_one_job(job_id)
    if snapshot is None:
        return {"ok": False, "error": f"no job found with id {job_id!r}"}
    result = resolve_job(
        snapshot,
        search_fn=search_fn,
        fetch_fn=fetch_fn,
        write=write,
        delay_s=delay_s,
        linkedin_session=linkedin_session,
    )
    persisted = None
    if write:
        # Persist success *and* failure/skip so the dashboard can show reason.
        persisted = persist_job_resolution(job_id, result)
    src = persisted or snapshot
    if persisted:
        fields = {
            "apply_resolve_status": src.get("apply_resolve_status"),
            "apply_resolve_reason": src.get("apply_resolve_reason"),
            "apply_resolve_at": src.get("apply_resolve_at"),
            "apply_resolve_message": src.get("apply_resolve_message"),
        }
    else:
        fields = compact_apply_resolve_fields(result)
    return {
        "ok": True,
        "id": job_id,
        "confidence": result.get("confidence"),
        "url": result.get("url"),
        "reason": result.get("reason") or fields.get("apply_resolve_reason"),
        "score": result.get("score"),
        "message": result.get("message") or fields.get("apply_resolve_message"),
        "method": result.get("method"),
        "captcha": result.get("captcha"),
        "apply_url": src.get("apply_url") if write else snapshot.get("apply_url"),
        "apply_resolve_status": fields.get("apply_resolve_status"),
        "apply_resolve_reason": fields.get("apply_resolve_reason"),
        "apply_resolve_at": fields.get("apply_resolve_at"),
        "apply_resolve_message": fields.get("apply_resolve_message"),
        "dry_run": not write,
    }


def discovery_search_workers_from_env() -> int:
    raw = (os.environ.get("DISCOVERY_SEARCH_WORKERS") or "").strip()
    try:
        n = int(raw) if raw else DISCOVERY_SEARCH_DEFAULT_WORKERS
    except ValueError:
        n = DISCOVERY_SEARCH_DEFAULT_WORKERS
    return max(1, min(DISCOVERY_SEARCH_MAX_WORKERS, n))


def resolve_discovery_apply_urls(
    *,
    since_iso: str | None = None,
    job_ids: set[str] | None = None,
    limit: int | None = None,
    write: bool = True,
    concurrency: int | None = None,
    search_workers: int | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
    abort_cb: Callable[[], bool] | None = None,
    http_many_fn: Callable[..., list[dict]] | None = None,
    resolve_job_fn: Callable[..., dict] | None = None,
    reliable_only: bool = True,
    include_linkedin: bool | None = None,
) -> dict:
    """Post-discover apply-URL resolve: reliable pipeline only (no public SERP).

    Order per job: existing apply_url / sibling → board unwrap → ATS board API
    → LinkedIn HTTP batch (``resolve_linkedin_http_many``) for LinkedIn rows
    when ``include_linkedin`` is on (default off — use per-job Resolve ATS).
    LinkedIn HTTP misses fall back to sibling/unwrap/board via ``resolve_job``
    with ``search_fn`` disabled — never Brave/Bing/DDG/CSE during Discover.

    HTTP-only for LinkedIn. No CDP unless the caller later uses Resolve ATS with
    ``LINKEDIN_ALLOW_CDP=1``. ``reliable_only=False`` opts into public search
    (legacy / tests only; Discover always passes ``True``).

    Stamps ``apply_resolve_*`` via ``persist_job_resolution`` when write=True.
    ``progress_cb(done, total)`` fires as each job finishes. ``abort_cb`` may
    stop between batches. ``limit`` caps how many jobs are selected.
    """
    if include_linkedin is None:
        include_linkedin = discovery_auto_resolve_linkedin_enabled()
    workers = int(concurrency) if concurrency is not None else DISCOVERY_RESOLVE_HTTP_CONCURRENCY
    try:
        from linkedin_resolve_apply import (
            job_linkedin_url,
            resolve_linkedin_http_many,
            clamp_http_concurrency,
        )
        workers = clamp_http_concurrency(workers)
    except ImportError:
        job_linkedin_url = None  # type: ignore[assignment]
        resolve_linkedin_http_many = None  # type: ignore[assignment]

    with locked_jobs_for_read() as data:
        jobs = list(data.get("jobs") or [])
    # Full jobs list for sibling lookups (not just the resolve batch).
    all_jobs = jobs
    selected = select_jobs_for_discovery_resolve(
        jobs,
        since_iso=since_iso,
        job_ids=job_ids,
        limit=limit,
        include_linkedin=include_linkedin,
    )
    summary: dict = {
        "considered": len(selected),
        "linkedin": 0,
        "other": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "upgraded": [],
        "errors": [],
        "aborted": False,
        "dry_run": not write,
        "reliable_only": bool(reliable_only),
        "include_linkedin": bool(include_linkedin),
    }
    if not selected:
        if progress_cb:
            progress_cb(0, 0)
        return summary

    linkedin_pairs: list[tuple[str, str]] = []
    other_jobs: list[dict] = []
    for job in selected:
        jid = str(job.get("id") or "")
        li_url = None
        if job_linkedin_url is not None:
            try:
                li_url = job_linkedin_url(job)
            except Exception:
                li_url = None
        if not li_url and apply_url_still_linkedin(job):
            li_url = str(job.get("apply_url") or "").strip() or None
        if li_url and jid:
            linkedin_pairs.append((jid, li_url))
        elif jid:
            other_jobs.append(job)

    summary["linkedin"] = len(linkedin_pairs)
    summary["other"] = len(other_jobs)
    total = len(linkedin_pairs) + len(other_jobs)
    done = 0
    if progress_cb:
        progress_cb(done, total)

    def _bump(result: dict | None, jid: str) -> None:
        nonlocal done
        conf = str((result or {}).get("confidence") or "low")
        summary[conf] = summary.get(conf, 0) + 1
        if conf == "high" and (result or {}).get("url"):
            summary["upgraded"].append({"id": jid, "url": result.get("url")})
        done += 1
        if progress_cb:
            progress_cb(done, total)

    # LinkedIn HTTP misses — reliable fallback (sibling/unwrap/board) before prune.
    linkedin_reliable_fallback: list[dict] = []
    jobs_by_id = {
        str(j.get("id") or ""): j
        for j in selected
        if isinstance(j, dict) and j.get("id")
    }

    http_many = http_many_fn or resolve_linkedin_http_many
    if linkedin_pairs and http_many is not None:
        if abort_cb and abort_cb():
            summary["aborted"] = True
            return summary
        try:
            results = http_many(linkedin_pairs, concurrency=workers)
        except Exception as e:
            summary["errors"].append({"id": "*", "error": f"http_many: {e}"[:200]})
            results = []
            for jid, _u in linkedin_pairs:
                results.append({
                    "id": jid,
                    "confidence": "low",
                    "url": None,
                    "reason": "browser_error",
                    "message": str(e)[:300],
                    "method": "linkedin_http",
                    "score": 0.0,
                })
        by_id = {str(r.get("id") or ""): r for r in (results or []) if isinstance(r, dict)}
        for jid, _u in linkedin_pairs:
            if abort_cb and abort_cb():
                summary["aborted"] = True
                break
            result = by_id.get(jid) or {
                "confidence": "low",
                "url": None,
                "reason": "failed",
                "method": "linkedin_http",
                "score": 0.0,
            }
            conf = str(result.get("confidence") or "low")
            reason = str(result.get("reason") or "")
            if conf == "high" and result.get("url"):
                try:
                    if write:
                        persist_job_resolution(jid, result)
                except Exception as e:
                    summary["errors"].append({"id": jid, "error": str(e)[:200]})
                _bump(result, jid)
                continue
            if reason in _LINKEDIN_TERMINAL_NO_SEARCH:
                try:
                    if write:
                        persist_job_resolution(jid, result)
                except Exception as e:
                    summary["errors"].append({"id": jid, "error": str(e)[:200]})
                _bump(result, jid)
                continue
            # Miss → sibling/unwrap/board (no public SERP when reliable_only).
            job_snap = jobs_by_id.get(jid)
            if job_snap:
                linkedin_reliable_fallback.append(dict(job_snap))
            else:
                try:
                    if write:
                        persist_job_resolution(jid, result)
                except Exception as e:
                    summary["errors"].append({"id": jid, "error": str(e)[:200]})
                _bump(result, jid)
    elif linkedin_pairs and http_many is None:
        for jid, _u in linkedin_pairs:
            job_snap = jobs_by_id.get(jid)
            if job_snap:
                linkedin_reliable_fallback.append(dict(job_snap))
            else:
                summary["errors"].append({"id": jid, "error": "linkedin_resolve_apply unavailable"})
                _bump({"confidence": "low", "reason": "browser_error"}, jid)

    if summary.get("aborted"):
        return summary

    resolve_one = resolve_job_fn or resolve_job
    search_jobs = list(linkedin_reliable_fallback) + list(other_jobs)
    no_public_search: Callable[[str], list[str]] = lambda _q: []
    if abort_cb and abort_cb():
        summary["aborted"] = True
        return summary

    search_workers_n = (
        int(search_workers)
        if search_workers is not None
        else discovery_search_workers_from_env()
    )
    search_workers_n = max(1, min(DISCOVERY_SEARCH_MAX_WORKERS, search_workers_n))

    def _resolve_search_job(job: dict) -> tuple[str, dict, str | None]:
        jid = str(job.get("id") or "")
        try:
            # Prefer existing ATS URL / same company+title sibling before unwrap/board.
            result = try_existing_or_sibling_apply_url(job, all_jobs)
            if result is None:
                resolve_kwargs: dict = {
                    "write": False,
                    "linkedin_session": False,
                }
                if reliable_only:
                    resolve_kwargs["search_fn"] = no_public_search
                result = resolve_one(dict(job), **resolve_kwargs)
            return jid, result, None
        except Exception as e:
            return jid, {
                "confidence": "low",
                "url": None,
                "reason": "failed",
                "message": str(e)[:300],
                "score": 0.0,
            }, str(e)[:200]

    resolved: list[tuple[str, dict, str | None]] = []
    if search_workers_n <= 1 or len(search_jobs) <= 1:
        for job in search_jobs:
            resolved.append(_resolve_search_job(job))
    else:
        with ThreadPoolExecutor(max_workers=search_workers_n) as pool:
            futs = [pool.submit(_resolve_search_job, job) for job in search_jobs]
            for fut in as_completed(futs):
                resolved.append(fut.result())

    # Preserve selection order for deterministic persist / progress.
    by_jid = {jid: (result, err) for jid, result, err in resolved}
    for job in search_jobs:
        if abort_cb and abort_cb():
            summary["aborted"] = True
            break
        jid = str(job.get("id") or "")
        result, err = by_jid.get(jid, ({
            "confidence": "low",
            "url": None,
            "reason": "failed",
            "score": 0.0,
        }, "missing"))
        if err:
            summary["errors"].append({"id": jid, "error": err})
        if write:
            try:
                persist_job_resolution(jid, result)
            except Exception as e:
                summary["errors"].append({"id": jid, "error": str(e)[:200]})
        _bump(result, jid)
    return summary


def resolve_all(
    *,
    write: bool = False,
    limit: int | None = None,
    delay_s: float = DEFAULT_DELAY_S,
    progress_path: Path | None = None,
    search_fn=None,
    fetch_fn=None,
    linkedin_session: bool = True,
) -> dict:
    progress_path = progress_path or PROGRESS_FILE
    with locked_jobs_for_read() as data:
        jobs = list(data.get("jobs") or [])
    selected = select_jobs_for_resolution(jobs, progress_path=progress_path)
    if limit is not None:
        selected = selected[: max(0, int(limit))]
    done = _load_progress(progress_path)
    summary = {
        "considered": len(selected),
        "high": 0,
        "medium": 0,
        "low": 0,
        "upgraded": [],
        "errors": [],
        "dry_run": not write,
    }
    for i, job in enumerate(selected):
        jid = str(job.get("id") or "")
        log(
            f"{i + 1}/{len(selected)} {jid} {job.get('company')} / {job.get('title')}"
        )
        try:
            result = resolve_job(
                dict(job),
                search_fn=search_fn,
                fetch_fn=fetch_fn,
                write=False,
                delay_s=0.0,
                linkedin_session=linkedin_session,
            )
            conf = result.get("confidence") or "low"
            summary[conf] = summary.get(conf, 0) + 1
            if write:
                persist_job_resolution(jid, result)
            if conf == "high" and result.get("url"):
                summary["upgraded"].append({"id": jid, "url": result["url"]})
                log(f"  HIGH → {result['url']}")
            elif conf == "medium":
                log(f"  MEDIUM (not overwriting) {result.get('url')}")
            else:
                log(f"  LOW ({result.get('reason')})")
        except Exception as e:
            summary["errors"].append({"id": jid, "error": str(e)[:200]})
            log(f"  error: {e}")
        if write and jid:
            done.add(jid)
            _save_progress(
                progress_path,
                done,
                extra={"high": summary["high"], "medium": summary["medium"], "low": summary["low"]},
            )
        if delay_s and i + 1 < len(selected):
            time.sleep(delay_s)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("job_id", nargs="?", help="Resolve a single job id")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Walk LinkedIn/aggregator open jobs (skip already-ATS / Easy Apply)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Persist high-confidence apply_url upgrades (default is dry-run)",
    )
    parser.add_argument("--limit", type=int, default=None, help="Max jobs for --all")
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY_S,
        help=f"Seconds between jobs (default {DEFAULT_DELAY_S})",
    )
    parser.add_argument(
        "--reset-progress",
        action="store_true",
        help="Ignore logs/resolve_apply_urls_progress.json and start fresh",
    )
    parser.add_argument(
        "--no-linkedin-session",
        action="store_true",
        help="Skip authenticated LinkedIn profile redirect capture (public search only)",
    )
    parser.add_argument(
        "--reresolve-deleted",
        action="store_true",
        help="Public-search retry for pruned unresolved_apply_url jobs (checkpointed)",
    )
    parser.add_argument(
        "--include-linkedin",
        action="store_true",
        default=True,
        help="With --reresolve-deleted, include LinkedIn-sourced rows (default: on)",
    )
    parser.add_argument(
        "--no-linkedin",
        action="store_true",
        help="With --reresolve-deleted, skip LinkedIn-sourced rows",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=RERESOLVE_DELETED_DEFAULT_WORKERS,
        help=f"Parallel public-search workers for --reresolve-deleted (default {RERESOLVE_DELETED_DEFAULT_WORKERS})",
    )
    parser.add_argument(
        "--reliable-only",
        action="store_true",
        help=(
            "With --reresolve-deleted: sibling + ATS board API only "
            "(skip CSE/HTML search; ignore search checkpoint for selection)"
        ),
    )
    args = parser.parse_args(argv)

    if args.reset_progress:
        for path in (PROGRESS_FILE, RERESOLVE_PROGRESS_FILE):
            if path.is_file():
                path.write_text(json.dumps({"done_ids": [], "updated_at": now_iso()}, indent=2))

    if not args.job_id and not args.all and not args.reresolve_deleted:
        parser.error("pass JOB_ID, --all, or --reresolve-deleted")

    backends = [b["name"] for b in available_search_backends(include_ddg=True)]
    log(f"search backends: {', '.join(backends) or '(none — fail soft)'}")
    if args.write:
        log("WRITE mode: high-confidence apply_url upgrades will be persisted")
    else:
        log("dry-run (pass --write to persist)")
    use_li = not args.no_linkedin_session

    if args.reresolve_deleted:
        include_li = not args.no_linkedin
        lim = args.limit if args.limit is not None else RERESOLVE_DELETED_DEFAULT_LIMIT
        # limit 0 / None → drain checkpointed chunks until no candidates remain.
        drain = lim is None or int(lim) <= 0
        totals = {
            "considered": 0,
            "restored": 0,
            "still_unresolved": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "upgraded": [],
            "errors": [],
            "batches": 0,
            "dry_run": not args.write,
            "include_linkedin": include_li,
            "workers": args.workers,
            "reliable_only": bool(args.reliable_only),
            "restored_by": {
                "sibling": 0,
                "existing": 0,
                "ats_board_api": 0,
                "public_search": 0,
            },
        }
        session_skip: set[str] = set()
        while True:
            summary = reresolve_unresolved_deleted(
                limit=0 if drain else lim,
                write=args.write,
                include_linkedin=include_li,
                job_ids={args.job_id} if args.job_id else None,
                workers=args.workers,
                reset_progress=False,
                reliable_only=bool(args.reliable_only),
                extra_skip_ids=session_skip if args.reliable_only else None,
            )
            totals["batches"] += 1
            for k in ("considered", "restored", "still_unresolved", "high", "medium", "low"):
                totals[k] = int(totals.get(k) or 0) + int(summary.get(k) or 0)
            totals["upgraded"].extend(summary.get("upgraded") or [])
            totals["errors"].extend(summary.get("errors") or [])
            for bk, bv in (summary.get("restored_by") or {}).items():
                totals["restored_by"][bk] = int(
                    totals["restored_by"].get(bk) or 0
                ) + int(bv or 0)
            totals["checkpoint"] = summary.get("checkpoint")
            for cid in summary.get("considered_ids") or []:
                if cid:
                    session_skip.add(str(cid))
            log(
                f"reresolve batch {totals['batches']}: "
                f"considered={summary.get('considered')} "
                f"restored={summary.get('restored')} "
                f"still={summary.get('still_unresolved')} "
                f"by={summary.get('restored_by')}"
            )
            if args.job_id or not drain:
                break
            if int(summary.get("considered") or 0) <= 0:
                break
            # Reliable-only over the full unresolved set: stop when a full
            # chunk yields zero restores (gains flattened) after at least one
            # non-empty pass — but keep chunking via session_skip until empty.
            if args.reliable_only and int(summary.get("considered") or 0) <= 0:
                break
        print(json.dumps(totals, indent=2))
        return 0

    if args.job_id:
        out = resolve_job_id(
            args.job_id,
            write=args.write,
            delay_s=args.delay,
            linkedin_session=use_li,
        )
        print(json.dumps(out, indent=2))
        return 0 if out.get("ok") else 1

    summary = resolve_all(
        write=args.write,
        limit=args.limit,
        delay_s=args.delay,
        linkedin_session=use_li,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
