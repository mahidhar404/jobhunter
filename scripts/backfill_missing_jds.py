#!/usr/bin/env python3
"""One-shot (re-runnable) backfill for jobs missing or truncated JDs.

Walks the jobs store (``data/jobs.db`` when populated, else jobs.json) for
entries with empty or intro-only descriptions (short text, no
requirements/responsibilities headings), fetches JD text via source-specific
public APIs (SmartRecruiters / Rippling / Lever / Breezy) or
``extract_job_posting.extract`` as HTML fallback, then writes:

  * resumes/<id>/jd_full.txt
  * job_description preview (≤500 chars, same trim as write_discovered_jobs.py)
  * recomputed min_yoe / min_yoe_fallback / work_mode / work_mode_fallback
  * clearance / us_person / salary stamps; prune+tombstone if newly
    disqualifying (discovered only)

Safety: HTTP/API first, then ``extract_job_posting`` (which may use
headless Chromium for JS-thin pages). Never submits, never CAPTCHA,
never uses applicant PII. Throttles between requests.

Usage:
  .venv/bin/python scripts/backfill_missing_jds.py [--dry-run] [--limit N]
  .venv/bin/python scripts/backfill_missing_jds.py --source adzuna --force
  .venv/bin/python scripts/backfill_missing_jds.py --stamp-marker
  .venv/bin/python scripts/backfill_missing_jds.py --restamp-ids ID [ID ...]

Marker: logs/missing_jd_backfill_v1.done (skip auto-run once stamped).
"""
from __future__ import annotations

import argparse
import codecs
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS_FILE = ROOT / "jobs.json"
RESUMES_DIR = ROOT / "resumes"
LOGS_DIR = ROOT / "logs"
MARKER = LOGS_DIR / "missing_jd_backfill_v1.done"
REPORT_PATH = LOGS_DIR / "missing_jd_backfill_report.json"
_PROGRESS_LINE_RE = re.compile(
    r"progress:\s*(\d+)/(\d+)\s+"
    r"filled=(\d+)\s+failed=(\d+)\s+"
    r"skipped=(\d+)\s+remaining=(\d+)"
)
DELAY_S = 0.35
DELAY_AFTER_EXTRACT_S = 1.5  # extract may launch headless Chromium
MIN_USEFUL_CHARS = 80

sys.path.insert(0, str(ROOT / "scripts"))
from jobs_lock import (  # noqa: E402
    locked_job_for_write,
    locked_jobs_for_read,
    locked_jobs_for_write,
    use_jobs_db,
)
from write_discovered_jobs import (  # noqa: E402
    looks_truncated_jd,
    trim_description,
    write_full_description,
)
from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    detect_work_mode,
    detect_work_mode_fallback,
    extract_min_required_yoe,
    extract_min_required_yoe_fallback,
    extract_salary,
    extract_salary_fallback,
    job_stamp_requires_excessive_yoe,
    not_relevant_prune_reason,
    stamp_clearance_us_person_tags,
)
from blocked_urls import block_deleted_job  # noqa: E402
from jd_quality import (  # noqa: E402
    classify_jd_text,
    looks_truncated_jd as jd_quality_truncated,
)
from scrape_ats import (  # noqa: E402
    TransientFetchError,
    fetch_json,
    fetch_html,
    lever_compose_description,
    smartrecruiters_api_posting_id,
    smartrecruiters_description_from_detail,
    rippling_description_from_detail,
    description_from_jobposting_ldjson,
    description_from_job_html,
    workable_compose_description,
    pinpoint_compose_description,
    clean_html_content,
)
from extract_job_posting import (  # noqa: E402
    extract as extract_posting,
    posting_url,
    jd_fetch_urls,
    try_greenhouse,
    try_ashby,
    is_json_board_job_url,
)
from block_page import (  # noqa: E402
    DEFAULT_BLOCK_RETRY_DELAY_S,
    classify_page_content,
    is_usable_jd_text,
    looks_like_block_or_challenge_text,
    looks_like_challenge_page,
    skip_method_for,
    user_message_for,
)

SMARTRECRUITERS_RE = re.compile(r"jobs\.smartrecruiters\.com/([^/?#]+)/([^/?#]+)")
RIPPLING_RE = re.compile(r"ats\.rippling\.com/([^/?#]+)/jobs/([^/?#]+)")
LEVER_RE = re.compile(r"jobs\.lever\.co/([^/]+)/([0-9a-f-]+)")
BREEZY_RE = re.compile(r"([a-z0-9-]+)\.breezy\.hr/p/([^/?#]+)")
WORKABLE_SHORT_RE = re.compile(r"apply\.workable\.com/j/([A-Za-z0-9]+)", re.I)
WORKABLE_HOST_RE = re.compile(
    r"https?://(?!apply\.|jobs\.|www\.)([a-z0-9-]+)\.workable\.com/",
    re.I,
)
PINPOINT_RE = re.compile(
    r"([a-z0-9-]+)\.pinpointhq\.com/(?:en/)?postings/([0-9a-f-]+)", re.I
)
REMOTEOK_ID_RE = re.compile(r"remoteok\.com/remote-jobs/[^/]*?(\d{5,})", re.I)
ZOHO_RE = re.compile(r"zohorecruit\.com", re.I)


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# Set only while iterating backfill candidates. Maps job id → jd_full byte size.
# None means callers stat the resume dir themselves (fetch, JSON store, tests).
_ACTIVE_JD_SIZES: dict[str, int] | None = None
# classify_jd_text treats len>=1800 as ok after wall/heading checks. A file at
# least this large, already stamped jd_incomplete=false, is not re-read.
_JD_FILE_OK_BYTES = 1800


def _read_jd_file(job_id: str) -> str:
    for name in ("jd_full.txt", "jd_full.md"):
        path = RESUMES_DIR / job_id / name
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                continue
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if text:
            return text
    return ""


def stored_jd_text(job: dict) -> str:
    """Canonical on-disk JD, then jobs.json preview (suffix stripped by heuristic)."""
    job_id = str(job.get("id") or "")
    sizes = _ACTIVE_JD_SIZES
    if sizes is not None and (not job_id or sizes.get(job_id, 0) <= 0):
        return (job.get("job_description") or "").strip()
    if job_id:
        text = _read_jd_file(job_id)
        if text:
            return text
    return (job.get("job_description") or "").strip()


def jd_file_sizes() -> dict[str, int]:
    """One directory walk: job id → byte size of the first non-empty jd_full.

    ``stored_jd_text`` prefers ``jd_full.txt`` over ``jd_full.md``. Missing
    resume dirs are omitted (preview is the canonical text for those ids).
    """
    found: dict[str, int] = {}
    root = RESUMES_DIR
    if not root.is_dir():
        return found
    with os.scandir(root) as it:
        for ent in it:
            if not ent.is_dir(follow_symlinks=False):
                continue
            size = 0
            for name in ("jd_full.txt", "jd_full.md"):
                try:
                    size = os.stat(os.path.join(ent.path, name)).st_size
                except OSError:
                    continue
                if size > 0:
                    break
                size = 0
            if size > 0:
                found[ent.name] = size
    return found


def has_jd_full(job_id: str) -> bool:
    return bool(stored_jd_text({"id": job_id, "job_description": ""}))


def needs_jd(job: dict) -> bool:
    """True when preview/jd_full is empty or looks like a truncated intro."""
    return looks_truncated_jd(stored_jd_text(job))


def candidate_urls(job: dict) -> list[str]:
    urls: list[str] = []
    for key in ("apply_url", "job_url", "source_url"):
        u = job.get(key)
        if u and u not in urls:
            urls.append(u)
    for u in job.get("alternate_urls") or []:
        if u and u not in urls:
            urls.append(u)
    return urls


def json_board_urls(job: dict) -> list[str]:
    """Greenhouse / Lever / Ashby posting URLs already on the job record."""
    return [u for u in candidate_urls(job) if is_json_board_job_url(u)]


def fetch_via_source_api(url: str) -> str:
    """Prefer source-specific APIs; return empty string on miss."""
    from extract_job_posting import try_workday

    wd = try_workday(url)
    if wd and (wd.get("description") or "").strip():
        return (wd.get("description") or "").strip()
    gh = try_greenhouse(url)
    if gh and (gh.get("description") or "").strip():
        return (gh.get("description") or "").strip()
    ashby = try_ashby(url)
    if ashby and (ashby.get("description") or "").strip():
        return (ashby.get("description") or "").strip()

    m = SMARTRECRUITERS_RE.search(url or "")
    if m:
        slug, job_id = m.groups()
        api_id = smartrecruiters_api_posting_id(job_id)
        if not api_id:
            return ""
        try:
            detail = fetch_json(
                f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{api_id}",
                enable_404_circuit=True,
            )
        except TransientFetchError:
            return ""
        if isinstance(detail, dict):
            return smartrecruiters_description_from_detail(detail)
        return ""

    m = RIPPLING_RE.search(url or "")
    if m:
        slug, uuid = m.groups()
        try:
            detail = fetch_json(
                f"https://ats.rippling.com/api/v1/board/{slug}/jobs/{uuid}"
            )
        except TransientFetchError:
            return ""
        if isinstance(detail, dict):
            return rippling_description_from_detail(detail)
        return ""

    m = LEVER_RE.search(url or "")
    if m:
        slug, posting_id = m.groups()
        try:
            detail = fetch_json(
                f"https://api.lever.co/v0/postings/{slug}/{posting_id}?mode=json",
                enable_404_circuit=True,
            )
        except TransientFetchError:
            return ""
        if isinstance(detail, dict):
            return lever_compose_description(detail)
        return ""

    m = BREEZY_RE.search(url or "")
    if m:
        html = fetch_html(url)
        if html:
            return description_from_job_html(html) or description_from_jobposting_ldjson(html)
        return ""

    if "applytojob.com" in (url or "").lower():
        html = fetch_html(url)
        if html:
            return description_from_job_html(html)
        return ""

    workable = _fetch_workable(url)
    if workable:
        return workable

    pinpoint = _fetch_pinpoint(url)
    if pinpoint:
        return pinpoint

    remoteok = _fetch_remoteok(url)
    if remoteok:
        return remoteok

    if ZOHO_RE.search(url or ""):
        html = fetch_html(url)
        if html and looks_like_challenge_page(html):
            return ""
        if html:
            return _zohorecruit_description_from_html(html)

    return ""


def http_status(url: str) -> int | None:
    """Return HTTP status for a GET, or None on network failure."""
    if not url:
        return None
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError

    req = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)"},
        method="GET",
    )
    try:
        with urlopen(req, timeout=15) as resp:
            return int(getattr(resp, "status", None) or resp.getcode() or 200)
    except HTTPError as exc:
        return int(exc.code)
    except (URLError, TimeoutError, OSError):
        return None


def jd_fetch_urls_for_job(job: dict, *, unwrap_aggregators: bool = False) -> list[str]:
    base = jd_fetch_urls(*candidate_urls(job))
    # Board JSON is enough; don't HTTP-unwrap Adzuna/Indeed first (Scrapling can hang).
    if unwrap_aggregators and json_board_urls(job):
        unwrap_aggregators = False
    if not unwrap_aggregators:
        return base
    from apply_urls import is_aggregator_url
    from extract_job_posting import jd_extract_candidates

    expanded: list[str] = []
    for url in base:
        if is_aggregator_url(url):
            try:
                for cand in jd_extract_candidates(url):
                    if cand and cand not in expanded:
                        expanded.append(cand)
            except Exception as exc:  # noqa: BLE001 — keep backfill moving
                log(f"  aggregator unwrap error for {url}: {exc}")
        if url not in expanded:
            expanded.append(url)
    return expanded


def _fetch_workable(url: str) -> str:
    m = WORKABLE_SHORT_RE.search(url or "")
    shortcode = m.group(1).upper() if m else None
    host = WORKABLE_HOST_RE.search(url or "")
    slug = host.group(1) if host else None
    if not shortcode and not slug:
        return ""
    if shortcode and not slug:
        try:
            listing = fetch_json(f"https://www.workable.com/api/jobs/{shortcode}")
        except TransientFetchError:
            listing = None
        if isinstance(listing, dict):
            host = WORKABLE_HOST_RE.search(listing.get("url") or "")
            slug = host.group(1) if host else None
    if not (slug and shortcode):
        return ""
    try:
        detail = fetch_json(
            f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{shortcode}"
        )
    except TransientFetchError:
        return ""
    if isinstance(detail, dict):
        return workable_compose_description(detail)
    return ""


def _fetch_pinpoint(url: str) -> str:
    m = PINPOINT_RE.search(url or "")
    if not m:
        return ""
    slug, uuid = m.groups()
    try:
        board = fetch_json(
            f"https://{slug}.pinpointhq.com/postings.json",
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
    except TransientFetchError:
        return ""
    if not isinstance(board, dict):
        return ""
    for item in board.get("data") or []:
        if not isinstance(item, dict):
            continue
        blob = f"{item.get('url') or ''} {item.get('id') or ''} {item.get('path') or ''}"
        if uuid in blob:
            return pinpoint_compose_description(item)
    return ""


def _fetch_remoteok(url: str) -> str:
    m = REMOTEOK_ID_RE.search(url or "")
    if not m:
        return ""
    job_id = m.group(1)
    from scrape_remoteok import query_urls  # local import: scraper side-effects

    for api_url in query_urls():
        try:
            rows = fetch_json(api_url)
        except TransientFetchError:
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("id") or "")
            rurl = str(row.get("url") or "")
            if job_id in rid or job_id in rurl:
                return clean_html_content(row.get("description") or "")
    return ""


def _zohorecruit_description_from_html(html: str) -> str:
    marker = "var jobs = JSON.parse('"
    start = (html or "").find(marker)
    if start < 0:
        return description_from_jobposting_ldjson(html) or description_from_job_html(
            html or ""
        )
    rest = html[start + len(marker) :]
    end = rest.find("');")
    if end < 0:
        return ""
    raw = rest[:end].replace("\\-", "-").replace("\\/", "/")
    try:
        decoded = codecs.decode(raw, "unicode_escape")
        jobs = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return ""
    if not isinstance(jobs, list):
        return ""
    for item in jobs:
        if not isinstance(item, dict):
            continue
        text = clean_html_content(item.get("Job_Description") or "")
        if text:
            return text
    return ""


def _url_hard_skip_reason(url: str) -> str | None:
    """Return icims|linkedin|indeed when *url* alone is unfetchable for JD.

    Indeed view/job URLs 401 from this worker and then burn a Playwright
    launch that has no Chromium cache. Skip them before HTTP or the browser.
    """
    u = url or ""
    if re.search(r"(?:^|[./])indeed\.com", u, re.I):
        return "indeed"
    if re.search(r"\.icims\.com|icims\.com/", u, re.I):
        return "icims"
    if re.search(r"linkedin\.com", u, re.I):
        return "linkedin"
    return None


def _job_has_linkedin_listing_url(job: dict) -> bool:
    try:
        from linkedin_resolve_apply import job_linkedin_url

        return bool(job_linkedin_url(job))
    except ImportError:
        return False


def _public_api_url(url: str) -> bool:
    """True when fetch_via_source_api can answer without a browser."""
    u = url or ""
    if is_json_board_job_url(u):
        return True
    low = u.lower()
    if "myworkdayjobs.com" in low or "applytojob.com" in low:
        return True
    return bool(
        SMARTRECRUITERS_RE.search(u)
        or RIPPLING_RE.search(u)
        or LEVER_RE.search(u)
        or BREEZY_RE.search(u)
        or WORKABLE_SHORT_RE.search(u)
        or WORKABLE_HOST_RE.search(u)
        or PINPOINT_RE.search(u)
        or REMOTEOK_ID_RE.search(u)
        or ZOHO_RE.search(u)
    )


def _adzuna_shell_url(url: str) -> bool:
    host = (url or "").lower()
    return "adzuna.com" in host or "adzuna.in" in host


def _doomed_fetch_url(url: str) -> bool:
    """Indeed 401s, LinkedIn/iCIMS need a browser, Adzuna shells have no JD."""
    return bool(_url_hard_skip_reason(url) or _adzuna_shell_url(url))


def backfill_target_rank(
    job: dict, sizes: dict[str, int] | None = None
) -> tuple:
    """Lower sorts first. Public ATS/API before company HTML before Indeed.

    Nextgenfed stays first inside a tier. A prior ``jd_fetch_status`` sorts
    after untried rows so a limit-N batch advances, then older stamps retry
    before newer ones. Shorter on-disk text is preferred so a real API body
    is an upgrade instead of no-upgrade.
    """
    urls = candidate_urls(job)
    if any(_public_api_url(u) for u in urls):
        tier = 0
    elif urls and all(_doomed_fetch_url(u) for u in urls):
        tier = 2
    else:
        tier = 1
    ng = 0 if "nextgenfed" in str(job.get("id") or "") else 1
    tried = 0 if not str(job.get("jd_fetch_status") or "").strip() else 1
    sz = int((sizes or {}).get(str(job.get("id") or ""), 0) or 0)
    stamp_at = str(job.get("jd_fetch_at") or "")
    return (tier, ng, tried, sz, stamp_at, str(job.get("id") or ""))


def _rank_backfill_targets(
    targets: list[dict],
    sizes: dict[str, int] | None,
    limit: int,
) -> list[dict]:
    targets.sort(key=lambda job: backfill_target_rank(job, sizes))
    if limit > 0:
        return targets[:limit]
    return targets


def skip_reason(job: dict) -> str | None:
    """Hard-skip when there is no fetchable JD URL.

    LinkedIn / iCIMS on *alternate_urls* alone must not skip a job
    whose apply_url is a normal ATS or company careers page.

    When only LinkedIn listing URLs exist, allow fetch via authenticated
    LinkedIn HTTP/CDP fallback (never Workday bypass).
    """
    urls = candidate_urls(job)
    if (job.get("source") or "").lower() == "recovered" and not urls:
        return "recovered-no-url"
    if not urls:
        return "no-url"
    usable = [u for u in urls if not _url_hard_skip_reason(u)]
    if usable:
        return None
    if _job_has_linkedin_listing_url(job):
        return None
    return _url_hard_skip_reason(urls[0]) or "no-url"


def _reject_block_text(text: str) -> str | None:
    """Return skip method when *text* is a wall page, else None."""
    kind = classify_page_content(text)
    return skip_method_for(kind)


def _html_block_method(html: str | None) -> str | None:
    """Return skip:blocked / skip:challenge when HTML is a wall."""
    if not html:
        return None
    kind = classify_page_content(html)
    method = skip_method_for(kind)
    if method:
        return method
    # Historical callers used skip:captcha for any challenge-ish wall.
    if looks_like_challenge_page(html):
        return "skip:challenge"
    return None


def fetch_description_for_job(
    job: dict,
    *,
    unwrap_aggregators: bool = False,
    retry_on_block: bool = True,
    retry_delay_s: float = DEFAULT_BLOCK_RETRY_DELAY_S,
) -> tuple[str, str]:
    """Return (description, method) where method is api|extract|none|skip:<reason>.

    On block/challenge: optional single retry with short backoff, then give up
    for this run (no thrashing). Never stores wall pages as a complete JD.
    """
    reason = skip_reason(job)
    if reason:
        return "", f"skip:{reason}"
    old = stored_jd_text(job)
    template_hit = False
    board_urls = json_board_urls(job)

    def _try_source_api(url: str) -> tuple[str, str] | None:
        nonlocal template_hit
        text = fetch_via_source_api(url)
        if not text:
            return None
        blocked = _reject_block_text(text.strip())
        if blocked:
            return ("", blocked)
        kind = classify_jd_text(text.strip())
        if kind == "template":
            template_hit = True
            return None
        if kind == "blocked":
            return ("", "skip:blocked")
        if is_upgrade(old, text.strip()):
            return (text.strip(), "api")
        return None

    # Public Greenhouse/Lever/Ashby JSON first — never LinkedIn snippet or
    # aggregator unwrap/browser when a board posting URL is already in hand.
    for url in jd_fetch_urls(*board_urls):
        got = _try_source_api(url)
        if got:
            return got

    linkedin_tried = False
    if (not board_urls) and _job_has_linkedin_listing_url(job):
        linkedin_tried = True
        li_first = _try_linkedin_jd_fallback(job, old=old)
        if li_first:
            text, method = li_first
            if text:
                return text, method
            if method.endswith("challenge") or method.endswith("captcha"):
                return "", method
    urls = jd_fetch_urls_for_job(job, unwrap_aggregators=unwrap_aggregators)
    for url in urls:
        got = _try_source_api(url)
        if got:
            return got
    if any(PINPOINT_RE.search(u or "") for u in urls):
        return "", "skip:closed"
    if any(LEVER_RE.search(u or "") for u in urls):
        posting_seen: list[str] = []
        statuses: list[int | None] = []
        for url in urls:
            post = posting_url(url)
            if post in posting_seen:
                continue
            posting_seen.append(post)
            statuses.append(http_status(post))
        if statuses and all(s in (404, 410) for s in statuses):
            return "", "skip:closed"

    block_hit: str | None = None

    def _try_extract(url: str, *, allow_playwright: bool) -> tuple[str, str] | None:
        nonlocal block_hit, template_hit
        if skip_reason({"apply_url": url, "id": job.get("id"), "source": job.get("source")}):
            return None
        if WORKABLE_SHORT_RE.search(url or ""):
            return None
        try:
            result = extract_posting(url, allow_playwright=allow_playwright)
        except Exception as exc:  # noqa: BLE001 — backfill must keep going
            log(f"  extract error for {url}: {exc}")
            return None
        if result and (result.get("description") or "").strip():
            text = result["description"].strip()
            blocked = _reject_block_text(text)
            if blocked:
                block_hit = blocked
                return None
            kind = classify_jd_text(text)
            if kind == "template":
                template_hit = True
                return None
            if kind == "blocked":
                block_hit = "skip:blocked"
                return None
            if len(text) >= MIN_USEFUL_CHARS and is_usable_jd_text(text, min_chars=MIN_USEFUL_CHARS):
                return text, "extract"
        return None

    def _pass(*, allow_playwright: bool) -> tuple[str, str] | None:
        nonlocal block_hit
        for url in urls:
            if _url_hard_skip_reason(url):
                continue
            if allow_playwright and LEVER_RE.search(url or "") and posting_url(url) != url:
                continue
            got = _try_extract(url, allow_playwright=allow_playwright)
            if got:
                return got
            html = fetch_html(url)
            hit = _html_block_method(html)
            if hit:
                block_hit = hit
                return None
        return None

    def _urls_are_adzuna_shells(cands: list[str]) -> bool:
        """True when every candidate is an Adzuna land/details tracker.

        Those shells do not expose a full JD over HTTP; Appcast click-through
        is bot-blocked. Playwright rarely upgrades past the API snippet — skip
        the expensive browser pass and leave Resolve ATS + ATS API backfill.
        """
        if not cands:
            return False
        for u in cands:
            host = (u or "").lower()
            if "adzuna.com" not in host and "adzuna.in" not in host:
                return False
        return True

    for allow_pw in (False, True):
        if allow_pw and _urls_are_adzuna_shells(urls):
            log("  skip playwright on Adzuna shell URLs (use Resolve ATS for full JD)")
            break
        if allow_pw:
            try:
                from pw_fetch_html import resolve_chromium_executable

                chromium = resolve_chromium_executable()
            except Exception:  # noqa: BLE001 — missing browser must not stall the batch
                chromium = None
            if not chromium:
                log("  skip playwright (chromium missing)")
                break
        got = _pass(allow_playwright=allow_pw)
        if got:
            return got
        if block_hit and retry_on_block:
            log(f"  block/challenge ({block_hit}); retry once after {retry_delay_s:.1f}s")
            time.sleep(max(0.0, float(retry_delay_s)))
            block_hit = None
            got = _pass(allow_playwright=allow_pw)
            if got:
                return got
            if block_hit:
                break
            # One retry exhausted for this tier — stop thrashing this URL set.
            if allow_pw:
                break
        elif block_hit:
            break
    li_fallback = None if linkedin_tried else _try_linkedin_jd_fallback(job, old=old)
    if li_fallback:
        return li_fallback
    if block_hit:
        return "", block_hit
    if template_hit:
        return "", "skip:template"
    return "", "none"


def _try_linkedin_jd_fallback(job: dict, *, old: str) -> tuple[str, str] | None:
    """When ATS/Workday fetch failed, try the job's LinkedIn listing via HTTP/CDP."""
    try:
        from linkedin_resolve_apply import fetch_linkedin_jd, job_linkedin_url
    except ImportError:
        return None
    li_url = job_linkedin_url(job)
    if not li_url:
        return None
    # CDP only if LINKEDIN_ALLOW_CDP=1 — never force tabs from auto-backfill.
    text, method = fetch_linkedin_jd(li_url, allow_cdp=None)
    if method.startswith("skip:"):
        return ("", method)
    if text and is_upgrade(old, text):
        return text.strip(), method
    return None


def preview_needs_disk_sync(preview: str, disk: str) -> bool:
    """jobs.json preview is *supposed* to be a 500-char clip of jd_full.

    Only rewrite when the preview looks like the entire stored posting
    (intro-only, no 'full text in resumes' suffix) and disk has a real JD.
    """
    disk = (disk or "").strip()
    preview = (preview or "").strip()
    if not disk or looks_truncated_jd(disk):
        return False
    if not preview:
        return True
    if "full text in resumes" in preview:
        return False
    return looks_truncated_jd(preview) and len(disk) > len(preview) + 80


def is_upgrade(old: str, new: str) -> bool:
    """Keep a fetch only when it is useful and longer than a truncated original."""
    new = (new or "").strip()
    old = (old or "").strip()
    if not new or len(new) < MIN_USEFUL_CHARS:
        return False
    if looks_like_block_or_challenge_text(new) or not is_usable_jd_text(
        new, min_chars=MIN_USEFUL_CHARS
    ):
        return False
    kind = classify_jd_text(new)
    if kind in ("template", "blocked"):
        return False
    if not old:
        return True
    if looks_truncated_jd(new) and len(new) <= len(old) + 80:
        return False
    return len(new) > len(old) + 80 or (
        looks_truncated_jd(old) and not looks_truncated_jd(new)
    )


def maybe_prune_discovered_job(job: dict, full_text: str) -> str | None:
    """If a discovered job is newly disqualifying, soft-delete it in place.

    Returns the prune reason (or None). Caller must tombstone URLs after
    releasing the jobs write lock — same pattern as write_discovered_jobs.
    Only touches ``status == discovered``; never resurrects or re-prunes
    jobs already in progress / deleted.

    JD-event path: not_relevant, and missing JD when the text is empty.
    Clearance, citizenship, YOE, and contract stay on the job as tags for
    filters. They do not delete the row.
    """
    status = str(job.get("status") or "").strip().lower()
    if status != "discovered":
        return None
    from discovery_complete import awaiting_auto_enrich
    from discovery_filters import (
        PERSONAL_FIT_PRUNE_REASONS,
        hard_catalog_prune_reason,
        has_plain_job_description,
    )
    from apply_urls import is_easy_apply_job

    # Last-stage enrich has not run. An empty shell is not a missing-JD verdict.
    if awaiting_auto_enrich(job) and not has_plain_job_description(full_text or ""):
        return None
    if is_easy_apply_job(job) and not has_plain_job_description(full_text or ""):
        return None

    reason = hard_catalog_prune_reason(
        date_posted=job.get("date_posted"),
        date_posted_fallback=job.get("date_posted_fallback"),
        urls=(job.get("apply_url"), job.get("job_url")),
        description=full_text,
        check_url=False,
        check_jd=True,
    )
    if reason in PERSONAL_FIT_PRUNE_REASONS or reason == "stale_listing":
        reason = None
    if not reason:
        reason = not_relevant_prune_reason(
            title=job.get("title"),
            description=full_text,
        )
    if not reason:
        return None
    now = datetime.now(timezone.utc).isoformat()
    job["status"] = "deleted"
    job["deleted_reason"] = reason
    job["deleted_at"] = now
    job["updated_at"] = now
    job["status_detail"] = f"Pruned after JD backfill ({reason})."
    return reason


def apply_jd_fields(job: dict, full_text: str) -> str | None:
    """Stamp list fields from full JD text; prune discovered if disqualifying.

    Returns prune reason when the job was tombstoned in-place, else None.
    """
    title = job.get("title") or ""
    location = job.get("location") or ""
    job["job_description"] = trim_description(full_text)
    work_mode = detect_work_mode(
        title=title, location=location, description=full_text
    )
    wm_fb = detect_work_mode_fallback(
        title=title, location=location, description=full_text
    )
    job["min_yoe"] = extract_min_required_yoe(title=title, description=full_text)
    job["min_yoe_fallback"] = extract_min_required_yoe_fallback(
        title=title, description=full_text
    )
    job["work_mode"] = work_mode
    job["work_mode_fallback"] = (
        wm_fb if work_mode == "unknown" and wm_fb != "unknown" else None
    )
    sal = extract_salary(title=title, description=full_text)
    sal_fb = extract_salary_fallback(title=title, description=full_text)
    job["salary_min"] = (sal or {}).get("min")
    job["salary_max"] = (sal or {}).get("max")
    job["salary_min_fallback"] = (sal_fb or {}).get("min")
    job["salary_max_fallback"] = (sal_fb or {}).get("max")
    tags = stamp_clearance_us_person_tags(
        title=title,
        company=job.get("company"),
        location=location,
        description=full_text,
        url=job.get("apply_url") or job.get("job_url"),
        job_type=job.get("job_type"),
    )
    job["clearance"] = tags["clearance"]
    job["us_person"] = tags["us_person"]
    job["staffing_agency"] = tags["staffing_agency"]
    job["c2c"] = tags["c2c"]
    job["visa_sponsorship"] = tags.get("visa_sponsorship")
    job["jd_incomplete"] = jd_quality_truncated(full_text)
    job["updated_at"] = datetime.now(timezone.utc).isoformat()
    return maybe_prune_discovered_job(job, full_text)


def restamp_ids(job_ids: list[str], *, dry_run: bool = False) -> int:
    """Re-apply JD stamps from on-disk jd_full.txt for specific job ids.

    Safe for YOE/work_mode/salary chip refresh — reads jd_full only, never
    profile/credentials/resumes PII, never fetches the network.
    """
    wanted = {str(x).strip() for x in job_ids if str(x).strip()}
    if not wanted:
        return 0
    updated = 0
    to_block: list[dict] = []
    if dry_run:
        with locked_jobs_for_read() as data:
            for job in data.get("jobs") or []:
                jid = str(job.get("id") or "")
                if jid not in wanted:
                    continue
                disk = stored_jd_text({"id": jid, "job_description": ""})
                if not (disk or "").strip():
                    log(f"restamp skip {jid}: no jd_full.txt")
                    continue
                yoe = extract_min_required_yoe(
                    title=job.get("title") or "", description=disk
                )
                log(
                    f"restamp dry-run {jid}: min_yoe {job.get('min_yoe')!r} -> {yoe!r} "
                    f"({len(disk)} chars jd_full)"
                )
                updated += 1
        return updated
    with locked_jobs_for_write() as locked:
        for job in locked.get("jobs") or []:
            jid = str(job.get("id") or "")
            if jid not in wanted:
                continue
            disk = stored_jd_text({"id": jid, "job_description": ""})
            if not (disk or "").strip():
                log(f"restamp skip {jid}: no jd_full.txt")
                continue
            reason = apply_jd_fields(job, disk)
            updated += 1
            log(
                f"restamp {jid}: min_yoe={job.get('min_yoe')!r} "
                f"work_mode={job.get('work_mode')!r}"
            )
            if reason:
                to_block.append({
                    "id": job.get("id"),
                    "company": job.get("company"),
                    "title": job.get("title"),
                    "apply_url": job.get("apply_url"),
                    "job_url": job.get("job_url"),
                    "alternate_urls": list(job.get("alternate_urls") or []),
                })
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                log(f"warn: block on restamp prune {snap.get('id')}: {e}")
        except Exception as e:
            log(f"warn: block on restamp prune {snap.get('id')}: {e}")
    return updated



def stamp_marker() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(
        json.dumps({
            "done_at": datetime.now(timezone.utc).isoformat(),
            "note": "missing JD backfill completed or skipped",
        }, indent=2)
        + "\n"
    )


def write_missing_jd_backfill_report(summary: dict) -> Path:
    """Persist batch counters for health/drip — always bump finished_at."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    out = dict(summary)
    out.setdefault("finished_at", datetime.now(timezone.utc).isoformat())
    REPORT_PATH.write_text(json.dumps(out, indent=2) + "\n")
    return REPORT_PATH


def _read_missing_jd_backfill_report() -> dict:
    try:
        raw = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, UnicodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _parse_backfill_progress(stdout: str) -> dict[str, int]:
    last: dict[str, int] = {}
    for line in (stdout or "").splitlines():
        m = _PROGRESS_LINE_RE.search(line)
        if not m:
            continue
        last = {
            "jobs_done": int(m.group(1)),
            "batch_total": int(m.group(2)),
            "filled": int(m.group(3)),
            "failed": int(m.group(4)),
            "skipped": int(m.group(5)),
            "remaining_total": int(m.group(6)),
        }
    return last


def build_backfill_summary(
    *,
    before_total: int,
    before_by_source: Counter[str],
    targets: list[dict],
    filled: int,
    failed: int,
    skipped: int,
    skipped_by_reason: Counter[str],
    filled_by_source: Counter[str],
    failed_by_source: Counter[str],
    method_counts: Counter[str],
    dry_run: bool,
    batch_status: str = "ok",
    jobs_done: int = 0,
    error: str | None = None,
) -> dict:
    remaining_by_source: Counter[str] = Counter(
        {
            src: before_by_source[src] - filled_by_source.get(src, 0)
            for src in before_by_source
        }
    )
    remaining_total = max(0, before_total - filled)
    summary = {
        "before_total": before_total,
        "before_by_source": dict(before_by_source),
        "attempted": len(targets),
        "jobs_done": jobs_done or len(targets),
        "filled": filled if not dry_run else 0,
        "failed": failed if not dry_run else 0,
        "skipped": skipped,
        "skipped_by_reason": dict(skipped_by_reason),
        "filled_by_source": dict(filled_by_source),
        "failed_by_source": dict(failed_by_source),
        "methods": dict(method_counts),
        "remaining_total": remaining_total,
        "remaining_by_source": dict(remaining_by_source),
        "dry_run": dry_run,
        "batch_status": batch_status,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    if error:
        summary["error"] = (error or "")[:500]
    return summary


def write_backfill_worker_outcome(
    *,
    batch_status: str,
    limit: int,
    stdout: str = "",
    error: str | None = None,
) -> Path:
    """Worker subprocess killed or aborted — merge captured progress into the report."""
    prog = _parse_backfill_progress(stdout)
    prev = _read_missing_jd_backfill_report()
    filled = int(prog.get("filled", prev.get("filled") or 0))
    failed = int(prog.get("failed", prev.get("failed") or 0))
    skipped = int(prog.get("skipped", prev.get("skipped") or 0))
    attempted = int(prog.get("batch_total") or prev.get("attempted") or limit)
    jobs_done = int(prog.get("jobs_done", prev.get("jobs_done") or 0))
    remaining = prog.get("remaining_total")
    if remaining is None:
        before = int(prev.get("before_total") or 0)
        remaining = max(0, before - filled) if before else prev.get("remaining_total")
    summary = {
        "before_total": int(prev.get("before_total") or 0),
        "before_by_source": dict(prev.get("before_by_source") or {}),
        "attempted": attempted,
        "jobs_done": jobs_done,
        "filled": filled,
        "failed": failed,
        "skipped": skipped,
        "skipped_by_reason": dict(prev.get("skipped_by_reason") or {}),
        "filled_by_source": dict(prev.get("filled_by_source") or {}),
        "failed_by_source": dict(prev.get("failed_by_source") or {}),
        "methods": dict(prev.get("methods") or {}),
        "remaining_total": int(remaining or 0),
        "remaining_by_source": dict(prev.get("remaining_by_source") or {}),
        "dry_run": False,
        "batch_status": batch_status,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    if error:
        summary["error"] = (error or "")[:500]
    return write_missing_jd_backfill_report(summary)


def backfill_subprocess_timeout_s(limit: int = 5) -> float:
    """Scan ~15s + bounded per-job fetch; cap so the worker cannot stall enrich for 10m."""
    scan = float(os.environ.get("MISSING_JD_BACKFILL_SCAN_BUDGET_S") or "25")
    per_job = float(os.environ.get("MISSING_JD_BACKFILL_PER_JOB_S") or "40")
    cap = float(os.environ.get("MISSING_JD_BACKFILL_TIMEOUT_CAP_S") or "180")
    want = scan + per_job * max(1, int(limit))
    return min(cap, max(60.0, want))


SKIP_MESSAGES: dict[str, str] = {
    "recovered-no-url": "Recovered stub has no apply/job URL — set a link first.",
    "no-url": "No apply or job URL on file.",
    "linkedin": "LinkedIn pages need login — use Resolve ATS first or paste the JD.",
    "icims": "iCIMS postings are not auto-fetchable — paste the JD or open manually.",
    "closed": "Posting appears closed (404/410).",
    "captcha": user_message_for("captcha"),
    "challenge": user_message_for("challenge"),
    "blocked": user_message_for("blocked"),
    "jd_fetch_blocked": user_message_for("blocked"),
    "jd_fetch_challenge": user_message_for("challenge"),
    "template": "Page was an unrendered template / SPA shell — not a job description.",
    "fetch_failed": "Could not extract a job description from the URL.",
    "incomplete": "Job description is empty or truncated.",
}

_BLOCK_SKIP_REASONS = frozenset({"captcha", "challenge", "blocked", "jd_fetch_blocked", "jd_fetch_challenge"})
_QUALITY_SKIP_REASONS = frozenset({"template", "fetch_failed", "incomplete"})
# Terminal store states. Open / discovered / ready rows stay eligible.
_CLOSED_BACKFILL_STATUSES = frozenset({
    "deleted",
    "merged",
    "applied",
    "blocked_captcha",
})


def _backfill_row_is_open(job: dict) -> bool:
    """True when a missing-JD row is still on an open workflow status.

    Missing status (older rows and unit fixtures) stays eligible. Deleted,
    applied, and merged rows are not fetched: that would spend the limit-N
    batch without clearing open ``jd_incomplete`` jobs.
    """
    status = str((job or {}).get("status") or "").strip().lower()
    if not status:
        return True
    return status not in _CLOSED_BACKFILL_STATUSES


def batch_fetch_miss_stamp(method: str, text: str) -> str | None:
    """Stamp kind for a batch fetch that did not fill a JD.

    Empty text and non-upgrades become ``fetch_failed`` so the row keeps
    ``jd_fetch_status`` and the next limited batch can move to an untried
    job. ``incomplete`` is not used here: that stamp clears ``jd_fetch_status``.
    Hard skips (indeed, linkedin, no-url) are not stamped.
    """
    method = str(method or "")
    if method.startswith("skip:"):
        reason = method.split(":", 1)[1]
        if reason in _BLOCK_SKIP_REASONS or reason in _QUALITY_SKIP_REASONS:
            return reason
        return None
    if not (text or "").strip():
        return "fetch_failed"
    kind = classify_jd_text(text)
    if kind in ("blocked", "template"):
        return kind
    return "fetch_failed"


def note_batch_fetch_miss(
    stamps: dict, job_id: str, method: str, text: str
) -> str | None:
    """Record ``batch_fetch_miss_stamp`` onto the persist map. Returns the kind."""
    kind = batch_fetch_miss_stamp(method, text)
    jid = str(job_id or "").strip()
    if kind and jid:
        stamps[jid] = kind
    return kind


def stamp_jd_quality(job: dict, kind: str, *, reason: str | None = None) -> None:
    """Stamp existing jd_fetch_* fields. No schema migration.

    kind: blocked | challenge | template | fetch_failed | incomplete
    incomplete uses jd_incomplete only (clears a prior fetch stamp).
    """
    r = (kind or "fetch_failed").strip().lower()
    if r == "captcha":
        r = "challenge"
    if r in ("jd_fetch_challenge",):
        r = "challenge"
    if r in ("jd_fetch_blocked",):
        r = "blocked"
    if r == "none":
        r = "fetch_failed"
    now = datetime.now(timezone.utc).isoformat()
    job["jd_incomplete"] = True
    job["updated_at"] = now
    if r == "incomplete":
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
        return
    if r == "challenge":
        status_val, machine = "challenge", "jd_fetch_challenge"
    elif r == "blocked":
        status_val, machine = "blocked", "jd_fetch_blocked"
    elif r == "template":
        status_val, machine = "template", "jd_fetch_template"
    else:
        status_val, machine = "fetch_failed", "jd_fetch_failed"
    job["jd_fetch_status"] = status_val
    job["jd_fetch_reason"] = reason or machine
    job["jd_fetch_message"] = SKIP_MESSAGES.get(r) or SKIP_MESSAGES["fetch_failed"]
    job["jd_fetch_at"] = now
    status = str(job.get("status") or "").strip().lower()
    if status in ("", "discovered"):
        job["status_detail"] = job["jd_fetch_message"]


def stamp_jd_fetch_blocked(job: dict, reason: str) -> None:
    """Mark a job so we stop thrashing a blocked/challenge URL this run.

    Does not change workflow status (discovered stays open). Keeps jd_incomplete
    True and never writes wall HTML as jd_full.
    """
    stamp_jd_quality(job, reason)


_BACKFILL_CANDIDATE_COLUMNS = """
SELECT
    id,
    source,
    title,
    location,
    apply_url,
    job_url,
    json_extract(payload_json, '$.source_url') AS source_url,
    json_extract(payload_json, '$.alternate_urls') AS alternate_urls,
    json_extract(payload_json, '$.job_description') AS job_description,
    json_extract(payload_json, '$.linkedin_auto_enrich_pending') AS linkedin_auto_enrich_pending,
    json_extract(payload_json, '$.linkedin_auto_enrich_at') AS linkedin_auto_enrich_at,
    json_extract(payload_json, '$.adzuna_auto_enrich_pending') AS adzuna_auto_enrich_pending,
    json_extract(payload_json, '$.adzuna_auto_enrich_at') AS adzuna_auto_enrich_at,
    json_extract(payload_json, '$.status') AS status,
    json_extract(payload_json, '$.jd_fetch_status') AS jd_fetch_status,
    json_extract(payload_json, '$.jd_fetch_at') AS jd_fetch_at
FROM jobs
"""

# Unstamped (NULL) and truthy jd_incomplete. JSON false extracts as 0.
# Every prod preview is trimmed under 1800 chars, so length(job_description)
# cannot separate complete JDs — the stamp plus on-disk size does.
_JD_NEEDS_REVIEW_SQL = """
IFNULL(json_extract(payload_json, '$.jd_incomplete'), 1)
    NOT IN (0, '0', 'false', 'False')
"""

_COMPLETE_STAMP_ID_SQL = """
SELECT id FROM jobs
WHERE json_extract(payload_json, '$.jd_incomplete') IN (0, '0', 'false', 'False')
"""

_CANDIDATE_ORDER_SQL = """
ORDER BY CASE WHEN id LIKE '%nextgenfed%' THEN 0 ELSE 1 END, id
"""


def _json_truthy(val) -> bool:
    if val is None:
        return False
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "on")
    return bool(val)


def _slim_job_from_row(row: sqlite3.Row) -> dict:
    alt = row["alternate_urls"]
    if isinstance(alt, str) and alt.strip():
        try:
            alt = json.loads(alt)
        except json.JSONDecodeError:
            alt = []
    elif not isinstance(alt, list):
        alt = []
    jd = row["job_description"]
    if jd is None:
        jd = ""
    elif not isinstance(jd, str):
        jd = str(jd)
    src = row["source"] or "unknown"
    return {
        "id": row["id"],
        "source": src,
        "title": row["title"] or "",
        "location": row["location"] or "",
        "apply_url": row["apply_url"],
        "job_url": row["job_url"],
        "source_url": row["source_url"],
        "alternate_urls": list(alt),
        "job_description": jd.strip(),
        "linkedin_auto_enrich_pending": _json_truthy(row["linkedin_auto_enrich_pending"]),
        "linkedin_auto_enrich_at": row["linkedin_auto_enrich_at"],
        "adzuna_auto_enrich_pending": _json_truthy(row["adzuna_auto_enrich_pending"]),
        "adzuna_auto_enrich_at": row["adzuna_auto_enrich_at"],
        "status": row["status"] or "",
        "jd_fetch_status": row["jd_fetch_status"] or "",
        "jd_fetch_at": row["jd_fetch_at"] or "",
    }


def _backfill_snap_from_job(job: dict) -> dict:
    src = job.get("source") or "unknown"
    return {
        "id": job["id"],
        "source": src,
        "title": job.get("title") or "",
        "location": job.get("location") or "",
        "apply_url": job.get("apply_url"),
        "job_url": job.get("job_url"),
        "source_url": job.get("source_url"),
        "alternate_urls": list(job.get("alternate_urls") or []),
        "status": str(job.get("status") or ""),
        "jd_fetch_status": str(job.get("jd_fetch_status") or ""),
        "jd_fetch_at": str(job.get("jd_fetch_at") or ""),
    }


def _passes_backfill_filters(
    job: dict,
    source_filters: list[str],
    *,
    before_by_source: Counter,
    skipped_by_reason: Counter,
    targets: list[dict],
    limit: int,
) -> bool:
    """Apply source / open status / needs_jd / enrich-pending / skip_reason."""
    src = job.get("source") or "unknown"
    if source_filters and not any(f in src.lower() for f in source_filters):
        return False
    if not _backfill_row_is_open(job):
        skipped_by_reason["not_open"] += 1
        return False
    if not _candidate_needs_jd(job):
        return False
    if job.get("linkedin_auto_enrich_pending") and not job.get("linkedin_auto_enrich_at"):
        skipped_by_reason["linkedin_auto_enrich_pending"] += 1
        return False
    if job.get("adzuna_auto_enrich_pending") and not job.get("adzuna_auto_enrich_at"):
        skipped_by_reason["adzuna_auto_enrich_pending"] += 1
        return False
    before_by_source[src] += 1
    snap = _backfill_snap_from_job(job)
    reason = skip_reason(snap)
    if reason:
        skipped_by_reason[reason] += 1
        return False
    if limit > 0 and len(targets) >= limit:
        return True
    targets.append(snap)
    return True


def _candidate_needs_jd(job: dict) -> bool:
    """``needs_jd`` without stating resume dirs the index already proved empty.

    A file under 200 bytes cannot classify as ok. Larger files are read.
    """
    sizes = _ACTIVE_JD_SIZES
    if sizes is None:
        return needs_jd(job)
    sz = sizes.get(str(job.get("id") or ""), 0)
    if sz <= 0:
        return looks_truncated_jd((job.get("job_description") or "").strip())
    if sz < 200:
        return True
    return needs_jd(job)


def _ids_in_clause(ids: list[str]) -> tuple[str, list[str]]:
    if not ids:
        return "", []
    parts: list[str] = []
    params: list[str] = []
    for i in range(0, len(ids), 5000):
        chunk = ids[i : i + 5000]
        parts.append("id IN (" + ",".join("?" * len(chunk)) + ")")
        params.extend(chunk)
    return "(" + " OR ".join(parts) + ")", params


def _complete_stamps_to_recheck(conn: sqlite3.Connection, sizes: dict[str, int]) -> list[str]:
    """Stamped complete, but the file is missing or shorter than a full JD.

    A ``jd_incomplete=false`` row with a jd_full of at least 1800 bytes is
    left in SQL. ``classify_jd_text`` already returned ok for that stamp, and
    re-reading those files is the full-table walk this selector replaces.
    Short or missing files can still be truncated, so they stay in the set.
    """
    out: list[str] = []
    for row in conn.execute(_COMPLETE_STAMP_ID_SQL):
        jid = str(row["id"] if isinstance(row, sqlite3.Row) else row[0])
        if sizes.get(jid, 0) < _JD_FILE_OK_BYTES:
            out.append(jid)
    return out


def _candidate_select(extra_ids: list[str]) -> tuple[str, list[str]]:
    where = _JD_NEEDS_REVIEW_SQL
    id_sql, params = _ids_in_clause(extra_ids)
    if id_sql:
        where = f"({where} OR {id_sql})"
    sql = (
        _BACKFILL_CANDIDATE_COLUMNS
        + "WHERE "
        + where
        + "\n"
        + _CANDIDATE_ORDER_SQL
    )
    return sql, params


def iter_backfill_candidates(
    conn: sqlite3.Connection,
    source_filters: list[str],
    *,
    limit: int = 0,
) -> tuple[list[dict], Counter[str], Counter[str], int]:
    """Slim rows that might need a JD. Same filter order as the JSON scan.

    Does not pull jobs already stamped complete when their jd_full is at
    least 1800 bytes. Unstamped rows (tests, new writes) still go through
    ``needs_jd``, so a long preview is not fetched.
    """
    global _ACTIVE_JD_SIZES
    started = time.perf_counter()
    sizes = jd_file_sizes()
    conn.row_factory = sqlite3.Row
    extra_ids = _complete_stamps_to_recheck(conn, sizes)
    sql, params = _candidate_select(extra_ids)
    before_by_source: Counter[str] = Counter()
    skipped_by_reason: Counter[str] = Counter()
    targets: list[dict] = []
    prev_sizes = _ACTIVE_JD_SIZES
    _ACTIVE_JD_SIZES = sizes
    try:
        for row in conn.execute(sql, params):
            job = _slim_job_from_row(row)
            _passes_backfill_filters(
                job,
                source_filters,
                before_by_source=before_by_source,
                skipped_by_reason=skipped_by_reason,
                targets=targets,
                limit=0,
            )
    finally:
        _ACTIVE_JD_SIZES = prev_sizes
    targets[:] = _rank_backfill_targets(targets, sizes, limit)
    before_total = sum(before_by_source.values())
    log(
        f"candidate scan {time.perf_counter() - started:.2f}s "
        f"recheck_complete={len(extra_ids)} jd_files={len(sizes)} "
        f"before={before_total} targets={len(targets)}"
    )
    return targets, before_by_source, skipped_by_reason, before_total


def _select_backfill_candidates_json(
    source_filters: list[str],
    *,
    limit: int = 0,
) -> tuple[list[dict], Counter[str], Counter[str], int]:
    before_by_source: Counter[str] = Counter()
    skipped_by_reason: Counter[str] = Counter()
    targets: list[dict] = []
    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            _passes_backfill_filters(
                job,
                source_filters,
                before_by_source=before_by_source,
                skipped_by_reason=skipped_by_reason,
                targets=targets,
                limit=0,
            )
    targets = _rank_backfill_targets(targets, None, limit)
    before_total = sum(before_by_source.values())
    return targets, before_by_source, skipped_by_reason, before_total


def select_backfill_candidates(
    source_filters: list[str],
    *,
    limit: int = 0,
) -> tuple[list[dict], Counter[str], Counter[str], int]:
    if not use_jobs_db():
        return _select_backfill_candidates_json(source_filters, limit=limit)
    import jobs_db

    # Full candidate walk — not the list hot path (150ms busy / 5s deadline).
    conn = jobs_db.connect_readonly()
    try:
        return iter_backfill_candidates(conn, source_filters, limit=limit)
    finally:
        conn.close()


def _sync_job_previews_from_disk() -> tuple[int, list[dict]]:
    """Rewrite truncated previews from jd_full (full pass / JSON store only)."""
    synced = 0
    to_block: list[dict] = []
    with locked_jobs_for_write() as locked:
        for job in locked.get("jobs") or []:
            disk = stored_jd_text({"id": job.get("id"), "job_description": ""})
            preview = job.get("job_description") or ""
            if preview_needs_disk_sync(preview, disk):
                reason = apply_jd_fields(job, disk)
                synced += 1
                if reason:
                    to_block.append({
                        "id": job.get("id"),
                        "company": job.get("company"),
                        "title": job.get("title"),
                        "apply_url": job.get("apply_url"),
                        "job_url": job.get("job_url"),
                        "alternate_urls": list(job.get("alternate_urls") or []),
                    })
    return synced, to_block


def _persist_backfill_writes(
    fetched: dict[str, str],
    blocked_stamps: dict[str, str],
) -> list[dict]:
    """Stamp blocked rows and apply successful JD fetches (per-job when on SQLite)."""
    to_block: list[dict] = []

    def _apply_filled(job_id: str, text: str, job: dict) -> None:
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
        reason = apply_jd_fields(job, text)
        if reason:
            to_block.append({
                "id": job.get("id"),
                "company": job.get("company"),
                "title": job.get("title"),
                "apply_url": job.get("apply_url"),
                "job_url": job.get("job_url"),
                "alternate_urls": list(job.get("alternate_urls") or []),
            })

    if use_jobs_db():
        for job_id, reason in blocked_stamps.items():
            with locked_job_for_write(job_id) as job:
                if job:
                    stamp_jd_fetch_blocked(job, reason)
        for job_id, text in fetched.items():
            with locked_job_for_write(job_id) as job:
                if job:
                    _apply_filled(job_id, text, job)
        return to_block

    with locked_jobs_for_write() as locked:
        by_id = {j["id"]: j for j in locked.get("jobs") or []}
        for job_id, reason in blocked_stamps.items():
            job = by_id.get(job_id)
            if job:
                stamp_jd_fetch_blocked(job, reason)
        for job_id, text in fetched.items():
            job = by_id.get(job_id)
            if not job:
                continue
            _apply_filled(job_id, text, job)
    return to_block


def _job_snap_for_fetch(job: dict) -> dict:
    return {
        "id": job.get("id"),
        "source": job.get("source"),
        "title": job.get("title") or "",
        "location": job.get("location") or "",
        "apply_url": job.get("apply_url"),
        "job_url": job.get("job_url"),
        "source_url": job.get("source_url"),
        "alternate_urls": list(job.get("alternate_urls") or []),
    }


def fetch_jd_for_job_record(
    job: dict,
    *,
    force: bool = False,
) -> dict:
    """On-demand JD fetch for one job (dashboard ``POST …/fetch-jd``).

    Returns a result dict; caller persists under ``locked_jobs_for_write``.
    Never submits, never CAPTCHA, never uses applicant PII.
    """
    job_id = str(job.get("id") or "").strip()
    if not job_id:
        return {"ok": False, "error": "missing job id"}

    old = stored_jd_text(job)
    if not force and not needs_jd(job):
        return {
            "ok": True,
            "skipped": True,
            "reason": "already_complete",
            "message": "JD already looks complete.",
            "chars": len(old),
        }

    hard_skip = skip_reason(job)
    if hard_skip:
        return {
            "ok": False,
            "reason": hard_skip,
            "message": SKIP_MESSAGES.get(hard_skip, hard_skip),
        }

    snap = _job_snap_for_fetch(job)
    text, method = fetch_description_for_job(snap, unwrap_aggregators=True)
    if method.startswith("skip:"):
        reason = method.split(":", 1)[1]
        out = {
            "ok": False,
            "reason": reason,
            "method": method,
            "message": SKIP_MESSAGES.get(reason, reason),
        }
        if reason in _BLOCK_SKIP_REASONS:
            out["stamp_blocked"] = True
        if reason == "template":
            out["stamp_quality"] = "template"
        return out
    if not text or not is_upgrade(old, text):
        if old.strip() and classify_jd_text(old) == "ok":
            return {
                "ok": True,
                "skipped": True,
                "reason": "already_complete",
                "message": "JD already looks complete.",
                "chars": len(old),
            }
        kind = classify_jd_text(text) if text else "fetch_failed"
        if kind == "ok":
            kind = "incomplete"
        stamp = "fetch_failed" if not text else kind
        reason = "no_upgrade" if text else "fetch_failed"
        return {
            "ok": False,
            "reason": reason,
            "method": method,
            "stamp_quality": stamp,
            "message": (
                "Extract ran but did not find a fuller description."
                if text
                else SKIP_MESSAGES["fetch_failed"]
            ),
        }
    return {
        "ok": True,
        "method": method,
        "chars": len(text),
        "text": text,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="Max jobs to attempt (0=all)")
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Only jobs whose source matches (repeatable; substring, case-insensitive). "
        "Example: --source adzuna",
    )
    parser.add_argument(
        "--stamp-marker",
        action="store_true",
        help="Only write the done marker (used after a successful full run)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Run even if marker exists",
    )
    parser.add_argument(
        "--restamp-ids",
        nargs="+",
        default=[],
        metavar="ID",
        help="Re-stamp min_yoe/work_mode/salary from existing jd_full.txt only "
        "(no network fetch). Example: --restamp-ids abc123",
    )
    args = parser.parse_args()
    try:
        from maintenance_priority import renice_self

        renice_self()
    except Exception:
        pass

    source_filters = [s.strip().lower() for s in (args.source or []) if s and s.strip()]

    if args.stamp_marker:
        stamp_marker()
        log(f"wrote {MARKER}")
        return 0

    if args.restamp_ids:
        n = restamp_ids(list(args.restamp_ids), dry_run=bool(args.dry_run))
        log(f"restamped {n} job(s) from jd_full")
        return 0 if n else 1

    if MARKER.exists() and not args.force and not args.dry_run:
        log(f"marker exists ({MARKER.name}); pass --force to re-run")
        return 0

    skip_preview_sync = (
        use_jobs_db() and args.limit and args.limit > 0 and not args.dry_run
    )
    synced = 0
    to_block: list[dict] = []
    if not args.dry_run and not skip_preview_sync:
        synced, to_block = _sync_job_previews_from_disk()
        for snap in to_block:
            try:
                block_deleted_job(snap, keep_tombstone=True)
            except TypeError:
                try:
                    block_deleted_job(snap)
                except Exception as e:
                    log(f"warn: block on JD-sync prune {snap.get('id')}: {e}")
            except Exception as e:
                log(f"warn: block on JD-sync prune {snap.get('id')}: {e}")
        if synced:
            log(f"synced jobs.json preview from jd_full.txt: {synced}")
            if to_block:
                log(f"pruned after JD sync: {len(to_block)}")
        to_block = []

    targets, before_by_source, skipped_by_reason, before_total = (
        select_backfill_candidates(source_filters, limit=args.limit or 0)
    )
    log(
        f"missing JD: {before_total} total "
        f"(fetch {len(targets)}, skip {dict(skipped_by_reason)}); "
        f"by source={dict(before_by_source)}"
    )

    filled = 0
    failed = 0
    skipped = sum(skipped_by_reason.values())
    filled_by_source: Counter[str] = Counter()
    failed_by_source: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    fetched: dict[str, str] = {}
    blocked_stamps: dict[str, str] = {}
    batch_total = len(targets)

    def _emit_progress(done: int, *, detail: str = "") -> None:
        """Parseable live line for the dashboard yellow status bar."""
        # remaining ≈ missing before this batch, minus successful fills so far
        remaining = max(0, before_total - filled)
        parts = [
            f"progress: {done}/{batch_total}",
            f"filled={filled}",
            f"failed={failed}",
            f"skipped={skipped}",
            f"remaining={remaining}",
        ]
        if detail:
            parts.append(f"detail={detail}")
        log(" ".join(parts))

    _emit_progress(0, detail="starting")

    jobs_done = 0
    batch_status = "ok"
    batch_error: str | None = None

    def _persist_report(*, status: str, done: int, err: str | None = None) -> None:
        summary = build_backfill_summary(
            before_total=before_total,
            before_by_source=before_by_source,
            targets=targets,
            filled=filled,
            failed=failed,
            skipped=skipped,
            skipped_by_reason=skipped_by_reason,
            filled_by_source=filled_by_source,
            failed_by_source=failed_by_source,
            method_counts=method_counts,
            dry_run=bool(args.dry_run),
            batch_status=status,
            jobs_done=done,
            error=err,
        )
        path = write_missing_jd_backfill_report(summary)
        log(f"report: {path}")

    _persist_report(status="running", done=0)

    try:
        for i, job in enumerate(targets, 1):
            job_id = job["id"]
            src = job["source"]
            log(f"[{i}/{batch_total}] {src} {job_id}")
            if args.dry_run:
                jobs_done = i
                _emit_progress(i, detail=f"{src} {job_id}")
                continue
            try:
                text, method = fetch_description_for_job(job)
            except Exception as exc:
                failed += 1
                failed_by_source[src] += 1
                method_counts["exception"] += 1
                log(f"  FAIL (exception): {exc}")
                jobs_done = i
                _emit_progress(i, detail=f"{src} {job_id}")
                _persist_report(status="running", done=jobs_done)
                continue
            if method.startswith("skip:"):
                skip_r = method.split(":", 1)[1]
                skipped += 1
                skipped_by_reason[skip_r] += 1
                method_counts[method] += 1
                note_batch_fetch_miss(blocked_stamps, job_id, method, "")
                log(f"  SKIP {method}")
                jobs_done = i
                _emit_progress(i, detail=f"{src} {job_id}")
                _persist_report(status="running", done=jobs_done)
                continue
            time.sleep(DELAY_AFTER_EXTRACT_S if method == "extract" else DELAY_S)
            old = stored_jd_text(job)
            if not text or not is_upgrade(old, text):
                failed += 1
                failed_by_source[src] += 1
                method_counts["none" if not text else "no-upgrade"] += 1
                note_batch_fetch_miss(blocked_stamps, job_id, method or "none", text or "")
                log(
                    "  FAIL (no description)"
                    if not text
                    else "  FAIL (fetch not longer than stored)"
                )
                jobs_done = i
                _emit_progress(i, detail=f"{src} {job_id}")
                _persist_report(status="running", done=jobs_done)
                continue
            write_full_description(job_id, text)
            fetched[job_id] = text
            filled += 1
            filled_by_source[src] += 1
            method_counts[method] += 1
            log(f"  OK via {method} ({len(text)} chars)")
            jobs_done = i
            _emit_progress(i, detail=f"{src} {job_id}")
            _persist_report(status="running", done=jobs_done)
    except Exception as exc:
        batch_status = "error"
        batch_error = str(exc)[:500]
        log(f"warn: backfill batch abort: {exc}")
        raise
    finally:
        if batch_error:
            final_status = "error"
        elif batch_total == 0 or jobs_done >= batch_total:
            final_status = "ok"
        else:
            final_status = "partial"
        _persist_report(status=final_status, done=jobs_done, err=batch_error)

    if (fetched or blocked_stamps) and not args.dry_run:
        to_block = _persist_backfill_writes(fetched, blocked_stamps)
        for snap in to_block:
            try:
                block_deleted_job(snap, keep_tombstone=True)
            except TypeError:
                try:
                    block_deleted_job(snap)
                except Exception as e:
                    log(f"warn: block on JD-backfill prune {snap.get('id')}: {e}")
            except Exception as e:
                log(f"warn: block on JD-backfill prune {snap.get('id')}: {e}")
        if to_block:
            log(f"pruned after JD backfill: {len(to_block)}")
        if blocked_stamps:
            log(f"stamped jd_fetch blocked/challenge: {len(blocked_stamps)}")

    summary = build_backfill_summary(
        before_total=before_total,
        before_by_source=before_by_source,
        targets=targets,
        filled=filled,
        failed=failed,
        skipped=skipped,
        skipped_by_reason=skipped_by_reason,
        filled_by_source=filled_by_source,
        failed_by_source=failed_by_source,
        method_counts=method_counts,
        dry_run=bool(args.dry_run),
        batch_status=batch_status,
        jobs_done=jobs_done,
        error=batch_error,
    )
    # Final progress + summary — both parseable by dashboard log tailer.
    log(
        f"progress: {batch_total}/{batch_total} "
        f"filled={summary['filled']} failed={summary['failed']} "
        f"skipped={summary['skipped']} remaining={summary['remaining_total']} "
        f"detail=done"
    )
    log(
        f"filled={summary['filled']} failed={summary['failed']} "
        f"skipped={summary['skipped']} remaining={summary['remaining_total']} "
        f"skips={summary['skipped_by_reason']} "
        f"by_source_remaining={summary['remaining_by_source']}"
    )

    if not args.dry_run and args.limit == 0:
        stamp_marker()
        log(f"marker: {MARKER}")

    # Always exit 0 when the batch ran to completion. Soft-fail fetches
    # (failed>0 with filled=0) are normal for closed/blocked URLs — Discover
    # completion must not treat them as a hard pipeline halt (that forced
    # repeated Discover clicks to "continue" forever).
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
