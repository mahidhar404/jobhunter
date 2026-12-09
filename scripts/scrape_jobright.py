#!/usr/bin/env python3
"""Jobright signed-in harvest — headless Chromium, saved profile.

Uses the cookies in ``/home/yoges/.jobright/chrome-profile`` (or
``JOBRIGHT_CHROME_PROFILE``). Yogesh signs in once over VNC; polls do not
need the viewer. The recommendations page keeps his saved filters (Past 24
hours, United States, role list, and the rest). This script does not change
those filters, does not click Apply / Autofill, and does not solve a CAPTCHA.

The primary apply URL is the detail pane's "Original Job Post" link when
that href is off jobright.ai. "Apply with Autofill" is tagged and kept.

Usage:
  python3 scrape_jobright.py [--out PATH] [--max-jobs N] [--poll-mode]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from india_scrape_common import (  # noqa: E402
    ROOT,
    dedup_by_url,
    log,
    write_listings,
)
from known_job_urls import (  # noqa: E402
    filter_out_known_listings,
    listing_is_known,
    load_skip_urls_file,
)

SITE = "jobright"
RECOMMEND_URL = "https://jobright.ai/jobs/recommend"
DEFAULT_PROFILE = Path(
    os.environ.get("JOBRIGHT_CHROME_PROFILE") or "/home/yoges/.jobright/chrome-profile"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/156.0.8078.79 Safari/537.36"
)
POLL_MAX_JOBS = 12
DISCOVER_MAX_JOBS = 25
_ET = ZoneInfo("America/New_York")

_POSTED_RE = re.compile(
    r"((?:Reposted\s+)?\d+\s+(?:minute|hour|day|week)s?\s+ago)",
    re.I,
)
_SALARY_RE = re.compile(
    r"(\$[\d.,]+\s*[Kk]?(?:\s*/\s*(?:yr|year|hr))?"
    r"(?:\s*[-–]\s*\$[\d.,]+\s*[Kk]?(?:\s*/\s*(?:yr|year|hr))?)?)"
)
_LOC_RE = re.compile(
    r"\b((?:[A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+){0,3},\s*[A-Z]{2})|United States)\b"
)
_TYPE_RE = re.compile(r"\b(Full-time|Part-time|Contract|Internship)\b", re.I)
_MODE_RE = re.compile(r"\b(Remote|Hybrid|Onsite)\b", re.I)
_LEVEL_RE = re.compile(
    r"\b(Intern/New Grad|New Grad|Intern|Entry Level|Mid Level|Senior Level|Lead/Staff)\b",
    re.I,
)
_YOE_RE = re.compile(r"(\d+\+?\s+years?\s+exp)", re.I)
_JOB_ID_RE = re.compile(r"/jobs/info/([A-Za-z0-9]+)")


def chromium_executable() -> str:
    env = (os.environ.get("JOBRIGHT_CHROMIUM") or "").strip()
    if env:
        return env
    for candidate in ("/usr/lib/chromium/chromium", "/usr/bin/chromium"):
        if Path(candidate).is_file():
            return candidate
    return "chromium"


def us_today(today: date | None = None) -> date:
    if today is not None:
        return today
    return datetime.now(_ET).date()


def job_id_from_href(href: str | None) -> str:
    if not href:
        return ""
    match = _JOB_ID_RE.search(href)
    return match.group(1) if match else ""


def jobright_job_url(href: str) -> str:
    path = (href or "").split("?", 1)[0]
    if path.startswith("/"):
        return "https://jobright.ai" + path
    return path


def external_apply_url(url: str | None) -> str | None:
    """Employer URL from Original Job Post. Drops Jobright's jr_id tracker."""
    if not url or not isinstance(url, str):
        return None
    raw = url.strip()
    if not raw.startswith("http"):
        return None
    parts = urlsplit(raw)
    host = (parts.netloc or "").lower()
    if "jobright.ai" in host:
        return None
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() != "jr_id"
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def stamp_apply(original: str | None, *, autofill: bool) -> dict:
    """Easy Apply / Direct Apply / blank. Autofill jobs are kept."""
    cleaned = external_apply_url(original)
    if cleaned:
        return {
            "job_url_direct": cleaned,
            "easy_apply": False,
            "apply_kind": "direct",
        }
    flagged = {
        "unresolved_apply_url": True,
        "apply_resolve_status": "failed",
        "apply_resolve_reason": "jobright_original_missing",
    }
    if autofill:
        flagged["easy_apply"] = True
        flagged["apply_kind"] = "easy_apply"
    return flagged


def posted_age_to_date(phrase: str | None, today: date | None = None) -> str | None:
    if not phrase:
        return None
    match = re.search(r"(\d+)\s+(minute|hour|day|week)", phrase, re.I)
    if not match:
        return None
    count = int(match.group(1))
    unit = match.group(2).lower()
    day = us_today(today)
    if unit.startswith("minute") or unit.startswith("hour"):
        return day.isoformat()
    if unit.startswith("day"):
        return (day - timedelta(days=count)).isoformat()
    if unit.startswith("week"):
        return (day - timedelta(days=7 * count)).isoformat()
    return None


def _location_from_tail(tail: str) -> str | None:
    scoped = tail
    type_match = _TYPE_RE.search(tail)
    if type_match:
        scoped = tail[: type_match.start()]
    matches = list(_LOC_RE.finditer(scoped))
    if not matches:
        return None
    raw = matches[-1].group(1)
    cleaned = re.sub(
        r"^(?:(?:Late|Early|Growth)\s+Stage|Public\s+Company|Private\s+Company)\s+",
        "",
        raw,
    ).strip()
    return cleaned or raw


def _company_from_tail(tail: str, location: str | None) -> str:
    pre = tail
    if location and location in pre:
        pre = pre.split(location, 1)[0]
    pre = re.split(
        r"\b(?:Full-time|Part-time|Contract|Internship)\b",
        pre,
        maxsplit=1,
        flags=re.I,
    )[0]
    if " / " in pre:
        pre = pre.split(" / ", 1)[0]
    return pre.strip(" ·-|")


def parse_card_blob(blob: str, title: str, *, today: date | None = None) -> dict:
    """Fields visible on a recommendation card. Title comes from the h2."""
    text = re.sub(r"\s+", " ", blob or "").strip()
    posted = None
    posted_match = _POSTED_RE.search(text)
    if posted_match:
        posted = re.sub(r"\s+", " ", posted_match.group(1)).strip()
    tail = text
    if title and title in text:
        tail = text.split(title, 1)[1]
    location = _location_from_tail(tail)
    salary_match = _SALARY_RE.search(tail)
    type_match = _TYPE_RE.search(tail)
    mode_match = _MODE_RE.search(tail)
    level_match = _LEVEL_RE.search(tail)
    yoe_match = _YOE_RE.search(tail)
    description = ""
    marker = "Why This Job Is A Match"
    if marker in text:
        description = text.split(marker, 1)[1].strip()
    job_type = ""
    if type_match:
        job_type = type_match.group(1).lower().replace("-", "").replace(" ", "")
    return {
        "posted_age": posted,
        "date_posted": posted_age_to_date(posted, today),
        "company": _company_from_tail(tail, location),
        "location": location,
        "salary": salary_match.group(1).strip() if salary_match else None,
        "job_type": job_type or None,
        "work_mode": mode_match.group(1) if mode_match else None,
        "seniority": level_match.group(1) if level_match else None,
        "years_experience": yoe_match.group(1) if yoe_match else None,
        "description": description,
    }


def listing_from_card(
    card: dict,
    *,
    original_url: str | None,
    autofill: bool,
    detail_text: str = "",
    skip_keys: set[str] | None = None,
) -> dict | None:
    title = (card.get("title") or "").strip()
    href = card.get("href") or ""
    if not title or not href:
        return None
    parsed = parse_card_blob(card.get("text") or "", title)
    description = (detail_text or "").strip() or parsed.get("description") or ""
    job_url = jobright_job_url(href)
    row = {
        "title": title,
        "company": parsed.get("company") or "",
        "site": SITE,
        "job_url": job_url,
        "job_url_direct": job_url,
        "description": description[:8000],
        "date_posted": parsed.get("date_posted"),
        "job_type": parsed.get("job_type") or "fulltime",
        "location": parsed.get("location"),
        "search_term": f"us:{SITE}",
        "posted_age": parsed.get("posted_age"),
        "salary": parsed.get("salary"),
        "work_mode": parsed.get("work_mode"),
        "seniority": parsed.get("seniority"),
        "years_experience": parsed.get("years_experience"),
    }
    row.update(stamp_apply(original_url, autofill=autofill))
    if "job_url_direct" not in row:
        row["job_url_direct"] = job_url
    known = skip_keys or set()
    if known and listing_is_known(row, known):
        return None
    return row


def session_block_reason(
    *,
    url: str,
    title: str,
    body_sample: str,
    card_count: int,
) -> str | None:
    """None when the signed-in list is usable. Never a prompt to solve a check."""
    if card_count > 0:
        return None
    blob = f"{title}\n{body_sample}".lower()
    if (
        "security check" in blob
        or "cf-turnstile" in blob
        or "challenges.cloudflare.com" in blob
    ):
        return "captcha"
    if "continue with jobright" in blob or "/login" in (url or "").lower():
        return "login"
    if "page not found" in blob:
        return "not_found"
    return "empty"


def _block_message(reason: str) -> str:
    if reason == "captcha":
        return (
            "jobright: bot wall in headless Chromium. Not solving it. "
            "Start jobright-vnc.service, sign in on the VNC desktop, then rerun."
        )
    if reason in ("login", "not_found"):
        return (
            "jobright: signed-in session did not open recommendations. "
            "Start jobright-vnc.service and sign in again, then rerun headless."
        )
    return "jobright: recommendations list was empty."


_LIST_CARDS_JS = """
() => {
  const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  const seen = new Set();
  const out = [];
  for (const a of document.querySelectorAll('a[href*="/jobs/info/"]')) {
    const href = (a.getAttribute('href') || '').split('?')[0];
    if (!href.includes('/jobs/info/') || seen.has(href)) continue;
    const h2 = a.querySelector('h2');
    if (!h2) continue;
    seen.add(href);
    const text = norm(a.innerText);
    let autofill = /apply with autofill/i.test(text);
    if (!autofill && a.parentElement) {
      autofill = /apply with autofill/i.test(a.parentElement.innerText || '');
    }
    out.push({href, title: norm(h2.innerText), text, autofill});
  }
  return out;
}
"""

_READ_DETAIL_JS = """
(jobId) => {
  const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
  const orig = [...document.querySelectorAll('a')].find((el) => {
    return norm(el.textContent) === 'Original Job Post';
  });
  const href = orig ? (orig.href || orig.getAttribute('href') || '') : '';
  let autofill = false;
  let detail = '';
  if (orig) {
    let node = orig.parentElement;
    for (let i = 0; i < 10 && node; i += 1, node = node.parentElement) {
      const text = node.innerText || '';
      if (text.includes('Past 24 hours') && text.includes('All Filters')) break;
      if (/apply with autofill/i.test(text)) autofill = true;
      if (text.length > detail.length) detail = text;
    }
  }
  const onJobPage = (location.pathname || '').includes('/jobs/info/');
  const ready = !!(href && (onJobPage || (jobId && href.includes(jobId))));
  return {href: ready ? href : '', autofill, detail: ready ? detail.slice(0, 8000) : ''};
}
"""

_SCROLL_JS = """
() => {
  const h2 = document.querySelector('a[href*="/jobs/info/"] h2');
  let node = h2;
  while (node && node.parentElement) {
    node = node.parentElement;
    if (node.scrollHeight > node.clientHeight + 80) {
      const before = node.scrollTop;
      node.scrollTop = before + Math.max(480, Math.floor(node.clientHeight * 0.85));
      return node.scrollTop > before;
    }
  }
  return false;
}
"""


def profile_lock_error(exc: BaseException) -> bool:
    """True when Chromium refused the profile because another process holds it."""
    blob = f"{type(exc).__name__}: {exc}".lower()
    return any(
        token in blob
        for token in (
            "processsingleton",
            "singletonlock",
            "profile appears to be in use",
            "profile is already in use",
            "browser is already running",
        )
    )


def _launch_context(playwright, profile: Path, *, headless: bool):
    return playwright.chromium.launch_persistent_context(
        str(profile),
        headless=headless,
        executable_path=chromium_executable(),
        user_agent=USER_AGENT,
        viewport={"width": 1440, "height": 900},
        args=[
            "--password-store=basic",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
        ],
        timeout=60000,
    )


def _read_original(page, job_id: str, *, waits: int = 16):
    last = {"href": "", "autofill": False, "detail": ""}
    for _ in range(waits):
        last = page.evaluate(_READ_DETAIL_JS, job_id) or last
        if last.get("href"):
            return last
        page.wait_for_timeout(400)
    return last


def harvest_page(page, *, max_jobs: int, skip_keys: set[str] | None = None) -> tuple[list[dict], str | None]:
    """Scrape the already-open recommendations page. Returns (rows, block_reason)."""
    page.goto(RECOMMEND_URL, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector('a[href*="/jobs/info/"] h2', timeout=25000)
    except Exception:
        pass
    page.wait_for_timeout(800)
    cards = page.evaluate(_LIST_CARDS_JS) or []
    body = ""
    try:
        body = page.inner_text("body")[:500]
    except Exception:
        body = ""
    reason = session_block_reason(
        url=page.url,
        title=page.title() or "",
        body_sample=body,
        card_count=len(cards),
    )
    if reason:
        return [], reason

    rows: list[dict] = []
    seen: set[str] = set()
    stale_scrolls = 0
    while len(rows) < max_jobs and stale_scrolls < 4:
        if "/jobs/recommend" not in (page.url or ""):
            page.goto(RECOMMEND_URL, wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_selector('a[href*="/jobs/info/"] h2', timeout=20000)
            except Exception:
                pass
        fresh: list[dict] = []
        for _ in range(10):
            cards = page.evaluate(_LIST_CARDS_JS) or []
            fresh = [card for card in cards if card.get("href") not in seen]
            if fresh:
                break
            try:
                page.evaluate(_SCROLL_JS)
            except Exception:
                pass
            page.wait_for_timeout(500)
        if not fresh:
            stale_scrolls += 1
            continue
        stale_scrolls = 0
        batch = fresh[: max_jobs - len(rows)]
        for card in batch:
            seen.add(card.get("href") or "")
        for card in batch:
            if len(rows) >= max_jobs:
                break
            href = card.get("href") or ""
            job_id = job_id_from_href(href)
            detail = {"href": "", "autofill": False, "detail": ""}
            if job_id:
                page.goto(jobright_job_url(href), wait_until="domcontentloaded", timeout=45000)
                try:
                    page.wait_for_selector("text=Original Job Post", timeout=8000)
                except Exception:
                    pass
                detail = _read_original(page, job_id)
            autofill = bool(card.get("autofill") or detail.get("autofill"))
            row = listing_from_card(
                card,
                original_url=detail.get("href") or "",
                autofill=autofill,
                detail_text=detail.get("detail") or "",
                skip_keys=skip_keys,
            )
            if not row:
                continue
            rows.append(row)
            direct = row.get("job_url_direct") or ""
            host = urlsplit(direct).netloc or "original-missing"
            if row.get("apply_resolve_reason") == "jobright_original_missing":
                host = "original-missing"
            log(f"  {row.get('title')} @ {row.get('company')} apply={host}")
    return rows, None


def scrape(
    *,
    profile: Path | None = None,
    max_jobs: int = DISCOVER_MAX_JOBS,
    headless: bool = True,
    skip_keys: set[str] | None = None,
) -> tuple[list[dict], int, int]:
    """Return (jobs, fetch_ok, fetch_fail)."""
    profile = profile or DEFAULT_PROFILE
    if not profile.is_dir():
        log(f"jobright: chrome profile missing at {profile}", err=True)
        return [], 0, 1
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("jobright: playwright is not installed in this interpreter", err=True)
        return [], 0, 1

    log(
        f"  jobright headless={headless} profile={profile} "
        f"max_jobs={max_jobs} url={RECOMMEND_URL}"
    )
    context = None
    try:
        with sync_playwright() as playwright:
            try:
                context = _launch_context(playwright, profile, headless=headless)
            except Exception as exc:
                if profile_lock_error(exc):
                    log(
                        "jobright: skip (chrome profile locked; "
                        "leave jobright-vnc stopped for headless polls). "
                        f"{type(exc).__name__}: {exc}",
                        err=True,
                    )
                else:
                    log(
                        "jobright: skip (could not open the chrome profile: "
                        f"{type(exc).__name__}: {exc}). "
                        "If VNC Chromium is still running, stop jobright-vnc.service first.",
                        err=True,
                    )
                return [], 0, 1
            page = context.pages[0] if context.pages else context.new_page()
            try:
                rows, reason = harvest_page(page, max_jobs=max_jobs, skip_keys=skip_keys)
            except Exception as exc:
                log(
                    "jobright: skip (signed-in session unusable: "
                    f"{type(exc).__name__}: {exc})",
                    err=True,
                )
                return [], 0, 1
            if reason:
                log(_block_message(reason), err=True)
                log(
                    "jobright: skip (signed-in session dead or recommendations unavailable)",
                    err=True,
                )
                return [], 0, 1
            jobs = dedup_by_url(rows)
            log(
                f"  got {len(jobs)} relevant results from {SITE}/recommend "
                f"(raw={len(rows)}, fetch_ok=1, fetch_fail=0)"
            )
            return jobs, 1, 0
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--skip-urls", default=None)
    parser.add_argument("--poll-mode", action="store_true")
    parser.add_argument("--max-jobs", type=int, default=None)
    parser.add_argument("--profile", default=None)
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Show Chromium on an existing display. Default is headless.",
    )
    args = parser.parse_args()
    max_jobs = args.max_jobs
    if max_jobs is None:
        max_jobs = POLL_MAX_JOBS if args.poll_mode else DISCOVER_MAX_JOBS
    max_jobs = max(1, max_jobs)

    out_path = (
        Path(args.out) if args.out
        else ROOT / "listings" / f"{date.today().isoformat()}-{SITE}.json"
    )
    profile = Path(args.profile) if args.profile else DEFAULT_PROFILE
    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s)")
    try:
        listings, fetch_ok, fetch_fail = scrape(
            profile=profile,
            max_jobs=max_jobs,
            headless=not args.headed,
            skip_keys=skip_keys,
        )
    except Exception as exc:
        # A locked profile or a dead session must not take down the poller.
        log(f"jobright: skip ({type(exc).__name__}: {exc})", err=True)
        return
    listings, skipped = filter_out_known_listings(listings, skip_keys)
    if skipped:
        log(f"skipped {skipped} already-known URL(s)")
    write_listings(out_path, listings)
    log(f"wrote {len(listings)} listings -> {out_path}")
    if listings:
        return
    if fetch_fail and not fetch_ok:
        log(
            "jobright: skip (profile locked, signed-in session dead, "
            "or recommendations unavailable)",
            err=True,
        )
        return


if __name__ == "__main__":
    main()
