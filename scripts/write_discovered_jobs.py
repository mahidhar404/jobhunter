#!/usr/bin/env python3
"""Deterministically turn qualified listings into jobs.json entries.

Writing hundreds of complete, correctly-shaped JSON objects by hand in an
LLM turn is unreliable at this volume (observed: the agent wrote 321 new
entries missing the source/date_posted fields entirely, even though it had
clearly seen both values - it just didn't carry them into the structured
fields every time). The field mapping here is pure mechanical
transformation, so a script does it instead - every entry gets every
field, every time.

The full list of companies already tracked comes from the local Excel
tracker (application_tracker.xlsx, via scripts/tracker.py list-companies)
- that's a separate, equally mechanical step run just before this one and
passed here as --skip-companies.

Usage:
  python3 write_discovered_jobs.py QUALIFIED_FILE [QUALIFIED_FILE ...] [--skip-companies PATH]

Accepts one or more qualified JSON arrays (concatenated in order). Discovery
phase-batch merge feeds every source's qualified file into a single call so
only one jobs.json lock is held for the whole batch.

Appends one new jobs.json entry per qualifying listing (skipping any
company in --skip-companies or already present in jobs.json by URL) and
prints how many were added vs skipped.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_WRITE_WORKERS = 12
MAX_WRITE_WORKERS = 16
_PLAYWRIGHT_SEMAPHORE = threading.Semaphore(2)
_STAMP_FIRST_LOGGED = False

ROOT = Path(__file__).parent.parent
JOBS_FILE = ROOT / "jobs.json"
RESUMES_DIR = ROOT / "resumes"

sys.path.insert(0, str(Path(__file__).parent))
from jobs_lock import locked_jobs_for_write, use_jobs_db
from apply_urls import collect_all_urls, enrich_listing_urls, normalize_url  # noqa: E402
from extract_job_posting import extract as extract_posting, jd_fetch_urls  # noqa: E402
from text_normalize import (  # noqa: E402
    normalize_company,
    normalize_title,
    stamp_company_key,
)
from blocked_urls import (  # noqa: E402
    _blocked_urls_mtime,
    block_deleted_job,
    block_keys_for_url,
    listing_identity_key,
    load_blocked_id_set,
    load_blocked_identity_keys,
    load_blocked_url_set,
)
from dedup_jobs import (  # noqa: E402
    fold_urls_into_winner,
    soft_link_exact_title_peers,
)
from posting_identity import (  # noqa: E402
    ats_org_key,
    company_org_key,
    fresh_board_posting_key,
    posting_key,
)
from discovery_complete import (  # noqa: E402
    ALWAYS_ON_PRUNE_REASONS,
    ORG_TITLE_TOMBSTONE_REASONS,
    SILENT_PRUNE_REASONS,
)
from multi_opening import detect_multi_opening  # noqa: E402
from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    is_stale_listing_dates,
    region_for_job,
    stale_max_age_days_for,
    stale_tombstone_blocks,
    detect_work_mode,
    detect_work_mode_fallback,
    detect_extra_precision_tags,
    extract_inr_salary,
    extract_min_required_yoe,
    extract_min_required_yoe_fallback,
    extract_salary,
    extract_salary_fallback,
    stamp_clearance_us_person_tags,
)
from jd_quality import (  # noqa: E402
    classify_jd_text,
    looks_like_unrendered_template,
    looks_truncated_jd,
)


def apply_jd_quality_stamp(job: dict, text: str | None) -> str:
    """Set jd_incomplete + jd_fetch_status from existing schema fields."""
    kind = classify_jd_text(text)
    job["jd_incomplete"] = kind != "ok"
    if kind in ("template", "blocked"):
        job["jd_fetch_status"] = kind
        job["jd_fetch_reason"] = f"jd_fetch_{kind}"
        job["jd_fetch_message"] = (
            "Page was an unrendered template / SPA shell — not a job description."
            if kind == "template"
            else "Blocked / login / cookie wall — not a job description."
        )
    elif kind == "ok":
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
    return kind
from posted_date import apply_discovered_posted_fallback  # noqa: E402
from listing_relevance import match_skill_tags  # noqa: E402
from ats_hot_allowlist_promote import (  # noqa: E402
    _extract_pairs_from_url,
    log_promotions,
    promote_on_hit_enabled,
    promote_slugs,
)
DESCRIPTION_PREVIEW_CHARS = 500
_NULLISH_POSTED = frozenset({"nan", "nat", "none", "null", ""})


def _clean_posted_value(value) -> str | None:
    """Normalize JobSpy/pandas nullish posted dates to None (never invent)."""
    if value is None:
        return None
    if isinstance(value, float):
        try:
            import math
            if math.isnan(value):
                return None
        except (TypeError, ValueError):
            pass
    text = str(value).strip()
    if text.lower() in _NULLISH_POSTED:
        return None
    return text


def _listing_text(*values) -> str:
    """First usable string field; treat pandas NaN floats as empty."""
    for value in values:
        if value is None:
            continue
        if isinstance(value, float):
            try:
                import math
                if math.isnan(value):
                    continue
            except (TypeError, ValueError):
                pass
        text = str(value).strip()
        if text.lower() in _NULLISH_POSTED:
            continue
        if text:
            return text
    return ""


def trim_description(full_text: str) -> str:
    """Full JDs can run 1,500-3,000+ words and get pulled into context at
    multiple points if stored whole in jobs.json, for every one of
    potentially thousands of jobs. The full text is still needed for
    tailoring (see write_full_description), just not for every read of
    jobs.json - so only a short preview lives here."""
    if len(full_text) <= DESCRIPTION_PREVIEW_CHARS:
        return full_text
    cut = full_text.rfind(" ", 0, DESCRIPTION_PREVIEW_CHARS)
    if cut == -1:
        cut = DESCRIPTION_PREVIEW_CHARS
    return full_text[:cut] + " … [full text in resumes/<id>/jd_full.txt]"


# macOS/APFS NAME_MAX is 255; leave headroom for ``-<n>`` suffixes and
# ``jd_full.txt``. Unbounded title slugs previously crashed ingest with
# ``OSError: [Errno 63] File name too long`` and stranded entire merge batches.
MAX_JOB_ID_LEN = 180


def write_full_description(job_id: str, full_text: str) -> None:
    if not isinstance(full_text, str):
        full_text = "" if full_text is None else str(full_text)
    job_dir = RESUMES_DIR / job_id
    try:
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "jd_full.txt").write_text(full_text, encoding="utf-8")
    except OSError as e:
        # Never fail the whole merge batch on one pathological title/path.
        log(f"warn: jd_full write failed for {job_id[:96]}: {e}")


def write_description_html(job_id: str, html: str) -> None:
    """Sidecar for sanitized JD HTML. Does not touch other job fields."""
    if not job_id or "/" in str(job_id) or "\\" in str(job_id):
        return
    try:
        from jd_html import description_html_or_blank
    except ImportError:
        return
    clean = description_html_or_blank(html or "")
    if not clean:
        return
    job_dir = RESUMES_DIR / str(job_id)
    try:
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "jd_html.txt").write_text(clean, encoding="utf-8")
    except OSError as e:
        log(f"warn: jd_html write failed for {str(job_id)[:96]}: {e}")


def _listing_description_html(item: dict, plain: str) -> str:
    """Keep HTML only when it belongs to the plain text we are storing."""
    if not isinstance(item, dict):
        return ""
    html = str(item.get("description_html") or "").strip()
    if not html or not (plain or "").strip():
        return ""
    source_plain = str(item.get("description") or item.get("job_description") or "").strip()
    if source_plain and source_plain != (plain or "").strip():
        return ""
    return html


def slugify(text) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")
    return text or "job"


def job_id_base(company, title) -> str:
    """Stable ``company-title`` id capped for filesystem path safety."""
    import hashlib

    raw = f"{slugify(company)}-{slugify(title)}"
    if len(raw) <= MAX_JOB_ID_LEN:
        return raw
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    keep = MAX_JOB_ID_LEN - 1 - len(digest)
    return f"{raw[:keep].rstrip('-')}-{digest}"


def generated_job_id(
    item: dict, *, existing_ids: set[str], blocked_ids: set[str]
) -> str | None:
    """Choose a new id without bypassing a user-delete tombstone."""
    base_id = job_id_base(item.get("company"), item.get("title"))
    # Same company+title on Jobicy/RemoteOK/Internshala/RSS is a new posting
    # when the board id changed. Suffix past a blocked base id. LinkedIn and
    # Indeed keep the hard stop so a deleted role is not renamed to "-2".
    if base_id in blocked_ids and not fresh_board_posting_key(posting_key(item)):
        return None
    job_id = base_id
    n = 1
    while job_id in existing_ids or job_id in blocked_ids:
        n += 1
        job_id = f"{base_id}-{n}"
    return job_id


# Soft-deleted / skipped rows must not absorb rediscovery folds or stub upgrades.
_INACTIVE_MATCH_STATUSES = frozenset({
    "deleted",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
    "skipped_manual",
    "applied",
    "cancelled",
})


def is_recovered_stub(job: dict) -> bool:
    return (
        str(job.get("source") or "").lower() == "recovered"
        and not collect_all_urls(job)
    )


def _is_active_match_candidate(job: dict) -> bool:
    return str(job.get("status") or "").lower() not in _INACTIVE_MATCH_STATUSES


def _normalized_url_keys(record: dict) -> set[str]:
    try:
        from posting_identity import owned_job_urls

        urls = owned_job_urls(record)
    except Exception:
        urls = collect_all_urls(record)
    return {normalize_url(u) for u in urls if normalize_url(u)}


class _JobIdentityIndex:
    """O(1) identity lookups preserving first-in-jobs-list match order."""

    def __init__(self, jobs: list[dict]) -> None:
        self._order: dict[int, int] = {}
        self._active_by_posting_key: dict[str, dict] = {}
        self._active_by_url: dict[str, dict] = {}
        self._active_recovered_stub: dict[tuple[str, str], dict] = {}
        self._inactive_by_posting_key: dict[str, dict] = {}
        self._inactive_by_url: dict[str, dict] = {}
        # Permanent-prune tombstones: company-org + exact title so a new
        # LinkedIn/Indeed id for the same role stays deleted, not Open.
        self._inactive_by_org_title: dict[tuple[str, str], dict] = {}
        for i, job in enumerate(jobs):
            if isinstance(job, dict):
                self._register(job, i)

    def _register(self, job: dict, index: int) -> None:
        self._order[id(job)] = index
        if _is_active_match_candidate(job):
            pk = posting_key(job)
            if pk and pk not in self._active_by_posting_key:
                self._active_by_posting_key[pk] = job
            for url in _normalized_url_keys(job):
                if url not in self._active_by_url:
                    self._active_by_url[url] = job
            if is_recovered_stub(job):
                company = normalize_company(job.get("company"))
                title = normalize_title(job.get("title"))
                if company and title:
                    key = (company, title)
                    if key not in self._active_recovered_stub:
                        self._active_recovered_stub[key] = job
        else:
            pk = posting_key(job)
            if pk and pk not in self._inactive_by_posting_key:
                self._inactive_by_posting_key[pk] = job
            for url in _normalized_url_keys(job):
                if url not in self._inactive_by_url:
                    self._inactive_by_url[url] = job
            reason = str(job.get("deleted_reason") or "").strip()
            if reason in ORG_TITLE_TOMBSTONE_REASONS:
                org = ats_org_key(job) or company_org_key(job)
                title = normalize_title(job.get("title"))
                if org and title:
                    key = (org, title)
                    if key not in self._inactive_by_org_title:
                        self._inactive_by_org_title[key] = job

    def register_new(self, job: dict, index: int) -> None:
        """Register a job appended during ingest (first-wins for each key)."""
        self._register(job, index)

    def refresh_job_keys(self, job: dict) -> None:
        """After an in-place upgrade, index any new posting/url keys."""
        index = self._order.get(id(job))
        if index is not None:
            self._register(job, index)

    def _earliest(self, *candidates: dict | None) -> dict | None:
        best: dict | None = None
        best_i: int | None = None
        for job in candidates:
            if job is None:
                continue
            i = self._order.get(id(job))
            if i is None:
                continue
            if best_i is None or i < best_i:
                best = job
                best_i = i
        return best

    def find_existing_match(self, item: dict) -> dict | None:
        item_key = posting_key(item)
        url_jobs = [self._active_by_url.get(u) for u in _normalized_url_keys(item)]
        match = self._earliest(
            self._active_by_posting_key.get(item_key) if item_key else None,
            *url_jobs,
        )
        if match:
            return match
        company = normalize_company(item.get("company"))
        title = normalize_title(item.get("title"))
        if company and title:
            stub = self._active_recovered_stub.get((company, title))
            if stub and is_recovered_stub(stub):
                return stub
        return None

    def find_inactive_identity_match(self, item: dict) -> dict | None:
        item_key = posting_key(item)
        url_jobs = [self._inactive_by_url.get(u) for u in _normalized_url_keys(item)]
        org = ats_org_key(item) or company_org_key(item)
        title = normalize_title(item.get("title"))
        org_title = (
            self._inactive_by_org_title.get((org, title))
            if org and title
            else None
        )
        # A new Jobicy/Internshala/RSS id is not the stale row that shared
        # the title. Same posting key still matches above via posting/URL.
        if org_title is not None and fresh_board_posting_key(item_key):
            if posting_key(org_title) != item_key:
                org_title = None
        return self._earliest(
            self._inactive_by_posting_key.get(item_key) if item_key else None,
            *url_jobs,
            org_title,
        )


def find_existing_match(item: dict, jobs: list[dict]) -> dict | None:
    """Match posting key/URL first, then an URL-less recovered exact-title stub.

    Inactive/deleted rows are ignored so a soft-delete (or host-variant
    posting_key twin) cannot swallow rediscovery or upgrade the wrong stub.
    """
    return _JobIdentityIndex(jobs).find_existing_match(item)


def find_inactive_identity_match(item: dict, jobs: list[dict]) -> dict | None:
    """Match deleted tombstones by posting key, URL, or permanent-prune identity.

    Age tombstones (``stale_listing``) also match company-org + exact title
    so a new apply_url / LinkedIn id for the same aged role stays deleted.
    Personal-fit reasons do not.
    """
    return _JobIdentityIndex(jobs).find_inactive_identity_match(item)


def _listing_slug_pairs(item: dict) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str]] = []
    for field in ("apply_url", "job_url", "job_url_direct"):
        url = item.get(field) or ""
        for ats, slug in _extract_pairs_from_url(url):
            key = (ats, slug)
            if key in seen:
                continue
            seen.add(key)
            pairs.append(key)
    return pairs


def _batch_promote_listings(items: list[dict]) -> None:
    if not promote_on_hit_enabled() or not items:
        return
    seen: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str]] = []
    for item in items:
        for key in _listing_slug_pairs(item):
            if key in seen:
                continue
            seen.add(key)
            pairs.append(key)
    added = promote_slugs(pairs)
    if added:
        log_promotions(added)


UNREACHABLE_URL_RE = re.compile(
    r"\.icims\.com|linkedin\.com",
    re.I,
)


def stamp_first_enabled() -> bool:
    raw = (os.environ.get("WRITE_DISCOVERED_STAMP_FIRST") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _maybe_log_stamp_first() -> None:
    global _STAMP_FIRST_LOGGED
    if stamp_first_enabled() and not _STAMP_FIRST_LOGGED:
        _STAMP_FIRST_LOGGED = True
        log(
            "stamp-first: skipping Playwright JD extracts in prep "
            "(WRITE_DISCOVERED_STAMP_FIRST)"
        )


def _listing_urls(item: dict) -> list[str]:
    urls: list[str] = []
    for key in ("job_url_direct", "apply_url", "job_url"):
        u = item.get(key)
        if u and u not in urls:
            urls.append(u)
    return jd_fetch_urls(*urls)


def _fetch_description_from_urls(item: dict) -> str:
    stamp_first = stamp_first_enabled()
    best = ""
    try:
        from block_page import looks_like_block_or_challenge_text
    except ImportError:

        def looks_like_block_or_challenge_text(text: str | None) -> bool:  # type: ignore[misc]
            return False

    # Prefer ATS JSON APIs when apply_url is already resolved (common after
    # Adzuna/Indeed resolve) — cheaper and fuller than aggregator HTML shells.
    try:
        from backfill_missing_jds import fetch_via_source_api
    except ImportError:
        fetch_via_source_api = None  # type: ignore[assignment]
    if fetch_via_source_api is not None:
        for url in _listing_urls(item):
            if UNREACHABLE_URL_RE.search(url or ""):
                continue
            try:
                api_text = (fetch_via_source_api(url) or "").strip()
            except Exception:
                api_text = ""
            if api_text and looks_like_block_or_challenge_text(api_text):
                continue
            if api_text and looks_like_unrendered_template(api_text):
                continue
            if api_text and not looks_truncated_jd(api_text):
                return api_text
            if api_text and (not best or len(api_text) > len(best)):
                best = api_text

    for url in _listing_urls(item):
        if UNREACHABLE_URL_RE.search(url or ""):
            continue
        try:
            result = extract_posting(url, allow_playwright=False)
        except Exception as exc:  # noqa: BLE001 — discovery must keep going
            log(f"warn: JD extract failed for {url}: {exc}")
            result = None
        desc = ((result or {}).get("description") or "").strip()
        if desc and looks_like_block_or_challenge_text(desc):
            log(f"warn: JD extract hit block/challenge for {url} — skipped")
            continue
        if desc and looks_like_unrendered_template(desc):
            log(f"warn: JD extract hit unrendered SPA template for {url} — skipped")
            continue
        kind = classify_jd_text(desc) if desc else "incomplete"
        if desc and kind in ("template", "blocked"):
            log(f"warn: JD extract hit {kind} for {url} — skipped")
            continue
        if desc and not looks_truncated_jd(desc):
            return desc
        if desc and (not best or len(desc) > len(best)):
            best = desc
        if stamp_first:
            continue
        try:
            with _PLAYWRIGHT_SEMAPHORE:
                result = extract_posting(url, allow_playwright=True)
        except Exception as exc:  # noqa: BLE001
            log(f"warn: JD playwright extract failed for {url}: {exc}")
            result = None
        desc = ((result or {}).get("description") or "").strip()
        if desc and looks_like_block_or_challenge_text(desc):
            log(f"warn: JD playwright extract hit block/challenge for {url} — skipped")
            continue
        if desc and looks_like_unrendered_template(desc):
            log(f"warn: JD playwright extract hit unrendered SPA template for {url} — skipped")
            continue
        kind = classify_jd_text(desc) if desc else "incomplete"
        if desc and kind in ("template", "blocked"):
            log(f"warn: JD playwright extract hit {kind} for {url} — skipped")
            continue
        if desc and (not best or len(desc) > len(best)):
            best = desc
        if best and not looks_truncated_jd(best):
            return best
    if best and looks_like_block_or_challenge_text(best):
        return ""
    if best and looks_like_unrendered_template(best):
        return ""
    if best and not looks_truncated_jd(best):
        return best
    return best


def resolve_listing_description(item: dict) -> str:
    """Prefer full listing text; re-fetch apply/job URL when the listing looks truncated."""
    text = _listing_text(item.get("description"), item.get("job_description"))
    if text and not looks_truncated_jd(text):
        return text
    fetched = _fetch_description_from_urls(item)
    if fetched and (not text or len(fetched) > len(text)):
        return fetched
    return text


def _existing_full_jd(existing: dict) -> str:
    job_id = existing.get("id")
    if job_id:
        path = RESUMES_DIR / str(job_id) / "jd_full.txt"
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace").strip()
                if text:
                    return text
            except OSError:
                pass
    return (existing.get("job_description") or "").strip()


def fold_discovered_urls(
    existing: dict,
    item: dict,
    *,
    prefetched_description: str | None = None,
) -> None:
    """Fold every discovered URL onto an existing winner without minting an id."""
    candidate = dict(item)
    if not candidate.get("job_description") and candidate.get("description"):
        candidate["job_description"] = candidate["description"]
    incoming = (candidate.get("job_description") or "").strip()
    existing_text = _existing_full_jd(existing)
    if not incoming or looks_truncated_jd(incoming) or looks_truncated_jd(existing_text):
        fetched = (
            prefetched_description
            if prefetched_description is not None
            else resolve_listing_description(item)
        )
        if fetched:
            incoming = fetched
            candidate["job_description"] = incoming
            candidate["description"] = incoming
    fold_urls_into_winner(existing, candidate)
    should_write = incoming and (
        not existing_text
        or (
            looks_truncated_jd(existing_text)
            and len(incoming) > len(existing_text)
        )
    )
    if should_write:
        existing["job_description"] = trim_description(incoming)
        job_id = existing.get("id")
        if job_id:
            write_full_description(str(job_id), incoming)
            html_side = _listing_description_html(item, incoming)
            if html_side:
                write_description_html(str(job_id), html_side)
    # Keep list stamps honest after fold (preview ≠ complete JD).
    best_text = incoming if should_write and incoming else _existing_full_jd(existing)
    apply_jd_quality_stamp(existing, best_text or "")
    key = posting_key(existing) or posting_key(candidate)
    if key:
        existing["posting_key"] = key
    existing["updated_at"] = now_iso()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def write_workers_from_env() -> int:
    raw = (os.environ.get("WRITE_DISCOVERED_WORKERS") or "").strip()
    try:
        n = int(raw) if raw else DEFAULT_WRITE_WORKERS
    except ValueError:
        n = DEFAULT_WRITE_WORKERS
    return max(1, min(MAX_WRITE_WORKERS, n))


def _item_blocked_by_sets(
    item: dict,
    *,
    blocked_urls: set,
    blocked_ids: set,
    blocked_identities: set | None = None,
) -> bool:
    """True when URL keys, base id, or org+title identity hit the blocklist.

    Company+title ``job_id_base`` collisions are ignored when the listing has a
    distinct ATS ``posting_key`` (Lever UUID, etc.). Aggregator boards such as
    ``jobs.lever.co/jobgether/`` reuse titles across different postings; a prior
    base-id block must not swallow a new Lever id. URL block keys still apply.
    Org+title identity still blocks LinkedIn/Indeed. Jobicy, RemoteOK,
    Internshala, Remotive, and RSS use the board posting id instead.
    """
    company = item.get("company") or ""
    base_id = job_id_base(company, item.get("title"))
    pk = posting_key(item)
    if base_id in blocked_ids and not pk:
        return True
    blocked_keys: set[str] = set()
    for u in collect_all_urls(item):
        if u:
            blocked_keys.update(block_keys_for_url(u))
    if blocked_keys & blocked_urls:
        return True
    # Fresh board ids are different postings. Org+title identity still blocks
    # LinkedIn/Indeed, where a new numeric id is the same role.
    if blocked_identities and not fresh_board_posting_key(pk):
        ident = listing_identity_key(item)
        if ident and ident in blocked_identities:
            return True
    return False


def _prep_listing_for_ingest(
    item: dict,
    *,
    skip_companies: set,
    blocked_urls: set,
    blocked_ids: set,
    blocked_identities: set | None = None,
) -> dict:
    """Resolve JD + tag fields for one listing (no jobs.json mutation).

    I/O-heavy ``resolve_listing_description`` runs here so a thread pool can
    overlap HTTP fetches. Cheap skip checks run first to avoid useless work.
    """
    company = item.get("company") or ""
    norm = normalize_company(company)
    enriched = enrich_listing_urls(item)
    item = dict(item)
    url = enriched.get("job_url") or item.get("job_url") or ""
    direct_url = item.get("job_url_direct") or ""
    apply_url = enriched.get("apply_url") or ""
    if enriched.get("source_url"):
        item["source_url"] = enriched["source_url"]
    if enriched.get("alternate_urls"):
        item["alternate_urls"] = enriched["alternate_urls"]
    if url:
        item["job_url"] = url
    if apply_url:
        item["apply_url"] = apply_url

    # Tracker companies are a per-user filter, not an ingest drop.
    del skip_companies
    if _item_blocked_by_sets(
        item,
        blocked_urls=blocked_urls,
        blocked_ids=blocked_ids,
        blocked_identities=blocked_identities,
    ):
        return {"skip": "blocked", "item": item}

    if not apply_url:
        apply_url = url or direct_url
    title = item.get("title") or ""
    location = item.get("location") or ""
    full_description = resolve_listing_description(item)
    date_posted = _clean_posted_value(item.get("date_posted"))
    date_posted_fallback = _clean_posted_value(item.get("date_posted_fallback"))
    if date_posted:
        date_posted_fallback = None
    prune_reason = auto_delete_reason(
        title=title,
        location=location,
        company=company,
        description=full_description,
        url=apply_url or direct_url or url,
        job_type=item.get("job_type"),
        date_posted=date_posted,
        date_posted_fallback=date_posted_fallback,
        job_url=item.get("job_url") or url,
        site=item.get("site"),
        source=item.get("site"),
        source_names=item.get("source_names"),
    )
    try:
        from discovery_filters import usable_http_url

        if not prune_reason and not usable_http_url(
            apply_url, direct_url, url, item.get("source_url")
        ):
            prune_reason = "missing_url"
    except Exception:
        pass
    # Path 1: prune from signals already on the listing (Easy Apply, dead
    # link, existing filters). Path 2: no reason yet → stay Open; the drip
    # resolves/fetches and prunes only after that new information arrives.
    try:
        from jobhunter.apply_resolve_drain import finalize_ingest_prune_reason

        prune_reason = finalize_ingest_prune_reason(
            item,
            filter_reason=prune_reason,
            description=full_description,
        )
    except Exception:
        pass
    work_mode = detect_work_mode(
        title=title, location=location, description=full_description
    )
    wm_fb = detect_work_mode_fallback(
        title=title, location=location, description=full_description
    )
    sal = extract_salary(title=title, description=full_description)
    sal_fb = extract_salary_fallback(title=title, description=full_description)
    inr = extract_inr_salary(title=title, description=full_description)
    tags = stamp_clearance_us_person_tags(
        title=title,
        company=company,
        location=location,
        description=full_description,
        url=apply_url or direct_url or url,
        job_type=item.get("job_type"),
    )
    # Extra precision chips for training/filters — never prune reasons.
    # New ingest only (no bulk Open rewrite).
    extra_tags = detect_extra_precision_tags(
        title=title,
        description=full_description,
        location=location,
        company=company,
    )
    skill_tags = match_skill_tags(title, full_description)
    return {
        "skip": None,
        "item": item,
        "company": company,
        "norm": norm,
        "url": url,
        "direct_url": direct_url,
        "apply_url": apply_url,
        "title": title,
        "location": location,
        "full_description": full_description,
        "prune_reason": prune_reason,
        "work_mode": work_mode,
        "wm_fb": wm_fb,
        "sal": sal,
        "sal_fb": sal_fb,
        "inr": inr,
        "tags": tags,
        "extra_tags": extra_tags,
        "skill_tags": skill_tags,
        "description_html": _listing_description_html(item, full_description),
        "date_posted": date_posted,
        "date_posted_fallback": date_posted_fallback,
        "enriched": enriched,
    }


def _precompute_listing_preps(
    listings: list,
    *,
    skip_companies: set,
    blocked_urls: set,
    blocked_ids: set,
    blocked_identities: set | None = None,
) -> list[dict]:
    workers = write_workers_from_env()
    if workers <= 1 or len(listings) <= 1:
        return [
            _prep_listing_for_ingest(
                item,
                skip_companies=skip_companies,
                blocked_urls=blocked_urls,
                blocked_ids=blocked_ids,
                blocked_identities=blocked_identities,
            )
            for item in listings
        ]
    log(f"parallel prep: {len(listings)} listing(s), workers={workers}")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(
            pool.map(
                lambda item: _prep_listing_for_ingest(
                    item,
                    skip_companies=skip_companies,
                    blocked_urls=blocked_urls,
                    blocked_ids=blocked_ids,
                    blocked_identities=blocked_identities,
                ),
                listings,
            )
        )


def _prepare_listings_phase(
    listings: list,
    *,
    skip_companies: set,
    blocked_urls: set,
    blocked_ids: set,
    blocked_identities: set | None = None,
) -> list[dict]:
    """Phase 1: JD fetches (incl. Playwright) + cheap skip checks.

    Must run WITHOUT the jobs.json write lock held - it can take minutes
    of network I/O, which would freeze every dashboard read/update behind
    the lock for the whole prep window.
    """
    total = len(listings)
    _maybe_log_stamp_first()
    log(f"preparing: {total} listings")
    log(f"progress: 0/{total}")
    return _precompute_listing_preps(
        listings,
        skip_companies=skip_companies,
        blocked_urls=blocked_urls,
        blocked_ids=blocked_ids,
        blocked_identities=blocked_identities,
    )


def _silent_block_snap(
    *,
    job_id: str | None,
    company,
    title,
    apply_url: str | None,
    job_url: str | None,
    alternate_urls=None,
) -> dict:
    base = job_id_base(company, title)
    ids = []
    if job_id:
        ids.append(str(job_id))
    if base and base not in ids:
        ids.append(base)
    return {
        "id": job_id or base,
        "company": company,
        "title": title,
        "apply_url": apply_url,
        "job_url": job_url,
        "alternate_urls": list(alternate_urls or []),
        "also_block_ids": ids,
    }


def _materialize_merge_job(job: dict, fingerprints: dict[str, str]) -> dict:
    """Replace a slim identity row with the full payload before mutation.

    The dict object stays the same so the identity index still points at it.
    """
    if not job.get("_merge_slim"):
        return job
    jid = str(job.get("id") or "").strip()
    from jobs_db import fingerprint_jobs, get_job

    full = get_job(jid) if jid else None
    if full:
        fingerprints[jid] = fingerprint_jobs([full]).get(jid, "")
        job.clear()
        job.update(full)
    else:
        job.pop("_merge_slim", None)
        job.pop("_rel_before", None)
    return job


_merge_resident_lock = threading.Lock()
_merge_resident: dict | None = None
_blocked_identities_resident: tuple[float, set[tuple[str, str]]] | None = None


def clear_merge_resident() -> None:
    """Drop in-process slim merge cache (tests and revision-mismatch safety)."""
    global _merge_resident, _blocked_identities_resident
    with _merge_resident_lock:
        _merge_resident = None
    _blocked_identities_resident = None


def _blocked_identities_for_ingest() -> set[tuple[str, str]]:
    """Tombstone identity keys — cached until blocked_urls.json mtime changes."""
    global _blocked_identities_resident
    mtime = _blocked_urls_mtime()
    cached = _blocked_identities_resident
    if cached is not None and cached[0] == mtime:
        return cached[1]
    built = load_blocked_identity_keys()
    _blocked_identities_resident = (mtime, built)
    return built


def _slim_sort_key(job: dict) -> tuple[str, str]:
    """``load_merge_slim_jobs`` order: created_at DESC, id ASC."""
    return (str(job.get("created_at") or ""), str(job.get("id") or ""))


def _slim_row_before(a: dict, b: dict) -> bool:
    ca, ia = _slim_sort_key(a)
    cb, ib = _slim_sort_key(b)
    if ca != cb:
        return ca > cb
    return ia < ib


def _insert_slim_sorted(jobs: list[dict], row: dict) -> int:
    for i, job in enumerate(jobs):
        if _slim_row_before(row, job):
            jobs.insert(i, row)
            return i
    jobs.append(row)
    return len(jobs) - 1


def _replay_slim_rev_events(
    jobs_db,
    cached: dict,
    rev_now: int,
) -> _JobIdentityIndex | None:
    """Apply cross-process revision deltas onto resident slim list; None → full load."""
    cached_rev = int(cached.get("revision") or 0)
    if cached_rev < 0 or rev_now <= cached_rev:
        return None
    try:
        events = jobs_db.fetch_slim_rev_events(cached_rev + 1, rev_now)
    except Exception:
        return None
    if events is None:
        return None
    started = time.perf_counter()
    jobs = cached["jobs"]
    identity_index = cached["identity_index"]
    rebuild = False
    for ev in events:
        for jid in ev.get("deleted") or []:
            jid_s = str(jid).strip()
            if not jid_s:
                continue
            before_len = len(jobs)
            jobs[:] = [j for j in jobs if str(j.get("id") or "") != jid_s]
            if len(jobs) != before_len:
                rebuild = True
        for row in ev.get("replaced") or []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            jid = str(row["id"])
            found = False
            for i, job in enumerate(jobs):
                if str(job.get("id") or "") != jid:
                    continue
                found = True
                if _slim_sort_key(job) == _slim_sort_key(row):
                    job.clear()
                    job.update(row)
                    if rebuild:
                        pass
                    elif identity_index is not None:
                        identity_index.refresh_job_keys(job)
                else:
                    jobs.pop(i)
                    _insert_slim_sorted(jobs, row)
                    rebuild = True
                break
            if not found:
                _insert_slim_sorted(jobs, dict(row))
                rebuild = True
        for row in ev.get("added") or []:
            if not isinstance(row, dict) or not row.get("id"):
                continue
            if any(str(j.get("id") or "") == str(row["id"]) for j in jobs):
                continue
            _insert_slim_sorted(jobs, dict(row))
            rebuild = True
    if rebuild or identity_index is None:
        identity_index = _JobIdentityIndex(jobs)
    cached["revision"] = rev_now
    cached["identity_index"] = identity_index
    log(
        f"slim-rev replay rev={cached_rev + 1}..{rev_now} n={len(jobs)} "
        f"{time.perf_counter() - started:.2f}s"
    )
    return identity_index


def _acquire_slim_merge_store(jobs_db) -> tuple[dict, set[str]]:
    """Load or reuse slim job rows for SQLite merge ingest."""
    rev = int(jobs_db.get_revision() or 0)
    with _merge_resident_lock:
        cached = _merge_resident
        if (
            cached
            and cached.get("revision") == rev
            and cached.get("jobs")
            and cached.get("identity_index") is not None
        ):
            jobs = cached["jobs"]
            before_ids = {
                str(j.get("id") or "") for j in jobs if isinstance(j, dict) and j.get("id")
            }
            data = {
                "jobs": jobs,
                "_merge_slim": True,
                "_merge_fp": {},
                "_resident_identity_index": cached["identity_index"],
            }
            return data, before_ids
        if (
            cached
            and cached.get("jobs")
            and cached.get("identity_index") is not None
            and int(cached.get("revision") or 0) != rev
        ):
            replayed = _replay_slim_rev_events(jobs_db, cached, rev)
            if replayed is not None:
                jobs = cached["jobs"]
                before_ids = {
                    str(j.get("id") or "")
                    for j in jobs
                    if isinstance(j, dict) and j.get("id")
                }
                data = {
                    "jobs": jobs,
                    "_merge_slim": True,
                    "_merge_fp": {},
                    "_resident_identity_index": replayed,
                }
                return data, before_ids

    slim = jobs_db.load_merge_slim_jobs()
    before_ids = {
        str(j.get("id") or "") for j in slim if isinstance(j, dict) and j.get("id")
    }
    data = {"jobs": slim, "_merge_slim": True, "_merge_fp": {}}
    return data, before_ids


def _commit_slim_merge_resident(
    jobs_db, data: dict, identity_index: _JobIdentityIndex
) -> None:
    """Remember slim list + identity index through the next ingest in this process."""
    rev = int(jobs_db.get_revision() or 0)
    global _merge_resident
    with _merge_resident_lock:
        _merge_resident = {
            "revision": rev,
            "jobs": data["jobs"],
            "identity_index": identity_index,
        }


def _flush_slim_merge(data: dict, before_ids: set[str]) -> None:
    """Write only jobs this merge actually changed. Leave the rest on disk."""
    from jobs_db import apply_merge_writes, fingerprint_jobs, get_job

    fingerprints: dict[str, str] = dict(data.get("_merge_fp") or {})
    upserts: list[dict] = []
    after_ids: set[str] = set()
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        after_ids.add(jid)
        if job.get("_merge_slim"):
            rel = job.get("related_listing_ids")
            before_rel = job.get("_rel_before")
            if rel == before_rel or (not rel and not before_rel):
                continue
            full = get_job(jid)
            if not full:
                continue
            fingerprints[jid] = fingerprint_jobs([full]).get(jid, "")
            if rel:
                full["related_listing_ids"] = list(rel)
            else:
                full.pop("related_listing_ids", None)
            upserts.append(full)
            continue
        upserts.append(job)
    deletes = sorted(before_ids - after_ids)
    apply_merge_writes(upserts, deletes, fingerprints)


def _ingest_prepared(
    preps: list[dict],
    data: dict,
    *,
    blocked_ids: set,
    blocked_urls: set | None = None,
    to_block: list | None = None,
    drop_prune: bool = False,
    blocked_identities: set | None = None,
) -> dict:
    """Phase 2: in-memory ingest of prepared listings onto ``data['jobs']``.

    Pure CPU/memory work over already-fetched preps - safe to run while
    holding the jobs.json write lock. Prune hits become status=deleted;
    ``to_block`` collects snapshots for ``block_deleted_job`` after the
    lock is released.

    When ``blocked_urls`` is set (fresh reload under the write lock), re-check
    each prep so hard-deletes mid-prep are not re-minted.
    """
    added = upgraded = skipped_tracked = skipped_existing = skipped_blocked = 0
    skipped_filtered: dict[str, int] = {}
    if to_block is None:
        to_block = []
    existing_ids = {
        j["id"] for j in data["jobs"] if isinstance(j, dict) and j.get("id")
    }
    identity_index = data.pop("_resident_identity_index", None)
    if identity_index is None:
        identity_index = _JobIdentityIndex(data["jobs"])
    ident_keys: set[tuple[str, str]] = set(blocked_identities or ())
    drop_ids: set[str] = set()
    run_soft_link = False
    promote_items: list[dict] = []
    total = len(preps)

    def _emit_progress(i: int) -> None:
        pruned = sum(skipped_filtered.values())
        skipped = skipped_tracked + skipped_existing + skipped_blocked
        log(
            f"progress: {i}/{total} added={added} pruned={pruned} skipped={skipped}"
        )

    def _maybe_emit(i: int) -> None:
        if i == 1 or i == total or i % 2 == 0:
            _emit_progress(i)

    for i, prep in enumerate(preps, 1):
        skip = prep.get("skip")
        if skip == "tracked":
            skipped_tracked += 1
            _maybe_emit(i)
            continue
        if skip == "blocked":
            skipped_blocked += 1
            _maybe_emit(i)
            continue

        item = prep["item"]
        # Fresh blocklist under write lock — catch deletes that landed during prep.
        if blocked_urls is not None and _item_blocked_by_sets(
            item,
            blocked_urls=blocked_urls,
            blocked_ids=blocked_ids,
            blocked_identities=ident_keys,
        ):
            skipped_blocked += 1
            _maybe_emit(i)
            continue

        company = prep["company"]
        url = prep["url"]
        direct_url = prep["direct_url"]
        apply_url = prep["apply_url"]
        title = prep["title"]
        location = prep["location"]
        full_description = prep["full_description"]
        prune_reason = prep["prune_reason"]
        enriched = prep["enriched"]

        existing_match = identity_index.find_existing_match(item)
        upgrading_recovered = bool(
            existing_match and is_recovered_stub(existing_match)
        )
        if existing_match and not upgrading_recovered:
            _materialize_merge_job(existing_match, data.setdefault("_merge_fp", {}))
            fold_discovered_urls(
                existing_match,
                item,
                prefetched_description=full_description,
            )
            stamp_company_key(existing_match)
            identity_index.refresh_job_keys(existing_match)
            always_reason = (
                prune_reason if prune_reason in ALWAYS_ON_PRUNE_REASONS else None
            )
            if not always_reason and existing_match.get("status") == "discovered":
                age_cap = stale_max_age_days_for(
                    source=existing_match.get("source"),
                    site=existing_match.get("site") or existing_match.get("source"),
                    job_url=existing_match.get("job_url"),
                    url=existing_match.get("apply_url"),
                    source_names=existing_match.get("source_names"),
                )
                if age_cap is not None and is_stale_listing_dates(
                    existing_match.get("date_posted"),
                    existing_match.get("date_posted_fallback"),
                    max_age_days=age_cap,
                ):
                    always_reason = "stale_listing"
            if (
                always_reason
                and existing_match.get("status") == "discovered"
            ):
                skipped_filtered[always_reason] = skipped_filtered.get(
                    always_reason, 0
                ) + 1
                snap = _silent_block_snap(
                    job_id=existing_match.get("id"),
                    company=existing_match.get("company") or company,
                    title=existing_match.get("title") or title,
                    apply_url=existing_match.get("apply_url") or apply_url,
                    job_url=existing_match.get("job_url") or url or apply_url,
                    alternate_urls=existing_match.get("alternate_urls"),
                )
                ident = listing_identity_key(existing_match) or listing_identity_key(
                    {"company": company, "title": title}
                )
                if ident:
                    ident_keys.add(ident)
                to_block.append(snap)
                if always_reason in SILENT_PRUNE_REASONS:
                    jid = existing_match.get("id")
                    if jid:
                        drop_ids.add(str(jid))
                        run_soft_link = True
                else:
                    now = now_iso()
                    run_soft_link = True
                    existing_match["status"] = "deleted"
                    existing_match["deleted_reason"] = always_reason
                    existing_match["deleted_at"] = now
                    existing_match["updated_at"] = now
                    existing_match["status_detail"] = (
                        f"Pruned at ingest ({always_reason})."
                    )
            else:
                skipped_existing += 1
            _maybe_emit(i)
            continue
        if drop_prune and prune_reason:
            skipped_filtered[prune_reason] = skipped_filtered.get(prune_reason, 0) + 1
            _maybe_emit(i)
            continue
        tomb = (
            None
            if existing_match
            else identity_index.find_inactive_identity_match(item)
        )
        if tomb is not None and stale_tombstone_blocks(
            tomb.get("deleted_reason"),
            prep.get("date_posted"),
            prep.get("date_posted_fallback"),
            site=item.get("site"),
            source=item.get("site"),
            job_url=item.get("job_url") or url,
            source_names=item.get("source_names"),
        ):
            # Keep the deleted tombstone row. Fold the new URL / posting_key
            # onto it and re-block so a new LinkedIn id cannot remint Open.
            _materialize_merge_job(tomb, data.setdefault("_merge_fp", {}))
            fold_discovered_urls(
                tomb,
                item,
                prefetched_description=full_description,
            )
            stamp_company_key(tomb)
            identity_index.refresh_job_keys(tomb)
            to_block.append({
                "id": tomb.get("id"),
                "company": tomb.get("company"),
                "title": tomb.get("title"),
                "apply_url": tomb.get("apply_url") or apply_url,
                "job_url": tomb.get("job_url") or url or apply_url,
                "alternate_urls": list(tomb.get("alternate_urls") or []),
            })
            skipped_existing += 1
            _maybe_emit(i)
            continue

        if prune_reason in SILENT_PRUNE_REASONS:
            skipped_filtered[prune_reason] = skipped_filtered.get(prune_reason, 0) + 1
            snap = _silent_block_snap(
                job_id=None,
                company=company,
                title=title,
                apply_url=apply_url,
                job_url=url or apply_url,
                alternate_urls=enriched.get("alternate_urls"),
            )
            ident = listing_identity_key({"company": company, "title": title, "apply_url": apply_url, "job_url": url})
            if ident:
                ident_keys.add(ident)
            to_block.append(snap)
            _maybe_emit(i)
            continue

        if upgrading_recovered:
            job_id = str(existing_match["id"])
        else:
            job_id = generated_job_id(
                item, existing_ids=existing_ids, blocked_ids=blocked_ids
            )
            if not job_id:
                skipped_blocked += 1
                _maybe_emit(i)
                continue
        existing_ids.add(job_id)

        date_posted = prep["date_posted"]
        date_posted_fallback = prep["date_posted_fallback"]
        work_mode = prep["work_mode"]
        wm_fb = prep["wm_fb"]
        sal = prep["sal"]
        sal_fb = prep["sal_fb"]
        inr = prep["inr"]
        tags = prep["tags"]
        skill_tags = prep.get("skill_tags") or []
        extra_tags = prep.get("extra_tags") or {}

        if full_description:
            write_full_description(job_id, full_description)
        html_side = (prep.get("description_html") or "").strip()
        if html_side:
            write_description_html(job_id, html_side)

        now = now_iso()
        # When the source has no posting date, use discovery day as approximate
        # posted date (date_posted_fallback → "~Nd" in the list). Exact source
        # dates still win when present.

        entry = {
            "id": job_id,
            "company": company,
            "title": title,
            "location": location,
            "source": item.get("site"),
            "date_posted": date_posted,
            "date_posted_fallback": date_posted_fallback,
            "job_url": url or apply_url,
            "apply_url": apply_url,
            "posting_key": posting_key(item),
            "job_description": trim_description(full_description),
            "multi_opening": detect_multi_opening(
                title=title, description=full_description
            ),
            "min_yoe": extract_min_required_yoe(
                title=title, description=full_description
            ),
            "min_yoe_fallback": extract_min_required_yoe_fallback(
                title=title, description=full_description
            ),
            "work_mode": work_mode,
            "work_mode_fallback": wm_fb if work_mode == "unknown" and wm_fb != "unknown" else None,
            "region": region_for_job(
                title=title,
                location=location,
                description=full_description,
                source=item.get("site"),
                url=url or apply_url,
                search_term=item.get("search_term"),
            ),
            "salary_min": (sal or {}).get("min"),
            "salary_max": (sal or {}).get("max"),
            "salary_min_fallback": (sal_fb or {}).get("min"),
            "salary_max_fallback": (sal_fb or {}).get("max"),
            "salary_inr_display": (inr or {}).get("display"),
            "salary_inr_min_lpa": (inr or {}).get("min_lpa"),
            "salary_inr_max_lpa": (inr or {}).get("max_lpa"),
            "clearance": tags["clearance"],
            "us_person": tags["us_person"],
            "staffing_agency": tags["staffing_agency"],
            "c2c": tags["c2c"],
            "visa_sponsorship": tags.get("visa_sponsorship"),
            "skill_tags": skill_tags,
            # Precision chips (training/filters). Not prune reasons.
            "phd_required": bool(extra_tags.get("phd_required")),
            "phd_preferred": bool(extra_tags.get("phd_preferred")),
            "relocation_required": bool(extra_tags.get("relocation_required")),
            "travel_required": bool(extra_tags.get("travel_required")),
            "internship_title": bool(extra_tags.get("internship_title")),
            "new_grad_or_entry": bool(extra_tags.get("new_grad_or_entry")),
            "senior_ic_title": bool(extra_tags.get("senior_ic_title")),
            "management_track_title": bool(extra_tags.get("management_track_title")),
            # Dual stamp: preview may be non-empty while still truncated.
            # List uses has_description (preview present) + jd_incomplete.
            # jd_fetch_status (existing field): template | blocked when the
            # listing text is a shell/wall — never persist that as a complete JD.
            "jd_incomplete": looks_truncated_jd(full_description or ""),
            "status": "discovered",
            "status_detail": f"New listing from {item.get('site')}, posted {date_posted or 'unknown date'}.",
            "question": None,
            "pending_command": None,
            "session_key": f"agent:job-hunter:job-{job_id}",
            "resume_path": None,
            "created_at": now,
            "updated_at": now,
            "qa_log": [],
        }
        apply_jd_quality_stamp(entry, full_description or "")
        try:
            from apply_urls import apply_type_for_listing, stamp_apply_type

            stamp_apply_type(entry, apply_type_for_listing(item))
        except Exception:
            pass
        apply_discovered_posted_fallback(entry)
        posted_for_detail = (
            entry.get("date_posted")
            or entry.get("date_posted_fallback")
            or "unknown date"
        )
        entry["status_detail"] = (
            f"New listing from {item.get('site')}, posted {posted_for_detail}."
        )
        stamp_company_key(entry)
        if enriched.get("source_url"):
            entry["source_url"] = enriched["source_url"]
        if enriched.get("alternate_urls"):
            entry["alternate_urls"] = enriched["alternate_urls"]
        source_names = item.get("source_names")
        if isinstance(source_names, list) and source_names:
            entry["source_names"] = [str(s) for s in source_names if s]
        elif item.get("site"):
            entry["source_names"] = [str(item.get("site"))]
        if isinstance(item.get("sources"), list) and item.get("sources"):
            entry["sources"] = item["sources"]
        if item.get("job_type"):
            entry["job_type"] = str(item.get("job_type"))
        if entry.get("source_names") and len(entry["source_names"]) > 1:
            entry["status_detail"] = (
                f"New listing from {', '.join(entry['source_names'])}, "
                f"posted {posted_for_detail}."
            )
        if prune_reason == "easy_apply":
            # Keep Easy Apply in Open. The tag is already on the entry.
            prune_reason = None
        if prune_reason:
            entry["status"] = "deleted"
            entry["deleted_reason"] = prune_reason
            entry["deleted_at"] = now
            entry["status_detail"] = f"Pruned at discovery ({prune_reason})."
            if prune_reason == "easy_apply":
                entry["easy_apply"] = True
                entry["apply_resolve_status"] = "easy_apply"
                entry["apply_resolve_reason"] = "easy_apply"
            elif prune_reason == "closed_posting":
                entry["closed_posting"] = True
            skipped_filtered[prune_reason] = skipped_filtered.get(prune_reason, 0) + 1
            to_block.append({
                "id": job_id,
                "company": company,
                "title": title,
                "apply_url": apply_url,
                "job_url": url or apply_url,
                "alternate_urls": list(entry.get("alternate_urls") or []),
            })
        else:
            # New LinkedIn / Adzuna survivors only — never stamp deleted-at-write
            # or existing Open rows (those lack these flags).
            try:
                from linkedin_auto_enrich import should_stamp_pending_on_write

                if should_stamp_pending_on_write(entry):
                    entry["linkedin_auto_enrich_pending"] = True
            except ImportError:
                pass
            try:
                from adzuna_auto_enrich import (
                    should_stamp_pending_on_write as should_stamp_adzuna_pending,
                )

                if should_stamp_adzuna_pending(entry):
                    entry["adzuna_auto_enrich_pending"] = True
            except ImportError:
                pass
            if item.get("unresolved_apply_url"):
                entry["unresolved_apply_url"] = True
                for key in (
                    "apply_resolve_status",
                    "apply_resolve_reason",
                    "apply_resolve_message",
                ):
                    if item.get(key):
                        entry[key] = item[key]
        if upgrading_recovered and existing_match is not None:
            _materialize_merge_job(existing_match, data.setdefault("_merge_fp", {}))
            preserved = {
                "created_at": existing_match.get("created_at"),
                "resume_path": existing_match.get("resume_path"),
                "qa_log": existing_match.get("qa_log"),
            }
            from dedup_jobs import is_applied

            if is_applied(existing_match):
                preserved.update({
                    "status": existing_match.get("status"),
                    "applied_at": existing_match.get("applied_at"),
                    "applied_address": existing_match.get("applied_address"),
                    "applied_email": existing_match.get("applied_email"),
                    "applied_via": existing_match.get("applied_via"),
                    "applied_notes": existing_match.get("applied_notes"),
                })
            for field in ("company", "title", "status"):
                if entry.get(field) != existing_match.get(field):
                    run_soft_link = True
                    break
            existing_match.update(entry)
            for field, value in preserved.items():
                if value not in (None, [], ""):
                    existing_match[field] = value
            existing_match["needs_url"] = False
            identity_index.refresh_job_keys(existing_match)
            upgraded += 1
            run_soft_link = True
            log(f"added_id: {job_id}")
        else:
            data["jobs"].append(entry)
            identity_index.register_new(entry, len(data["jobs"]) - 1)
            # Tombstones are new rows in the store — count as added (UI/log).
            added += 1
            run_soft_link = True
            log(f"added_id: {job_id}")
            if entry.get("status") != "deleted":
                promote_items.append(item)
        _maybe_emit(i)
    if drop_ids:
        data["jobs"] = [
            j for j in (data.get("jobs") or []) if str(j.get("id") or "") not in drop_ids
        ]
    _batch_promote_listings(promote_items)
    if run_soft_link or added or upgraded or drop_ids:
        soft_link_exact_title_peers(data["jobs"])
    data["_resident_identity_index"] = identity_index
    return {
        "added": added,
        "upgraded": upgraded,
        "skipped_tracked": skipped_tracked,
        "skipped_existing": skipped_existing,
        "skipped_blocked": skipped_blocked,
        "skipped_filtered": skipped_filtered,
    }


def ingest_qualified_listings(
    listings: list,
    data: dict,
    *,
    skip_companies: set,
    blocked_urls: set,
    blocked_ids: set,
    to_block: list | None = None,
    drop_prune: bool = False,
    blocked_identities: set | None = None,
) -> dict:
    """Prep + ingest in one call.

    Kept for tests and scripts that pass their own ``data`` dict; main()
    no longer uses it - there, prep (network) runs BEFORE
    locked_jobs_for_write and only _ingest_prepared holds the lock.
    """
    preps = _prepare_listings_phase(
        listings,
        skip_companies=skip_companies,
        blocked_urls=blocked_urls,
        blocked_ids=blocked_ids,
        blocked_identities=blocked_identities,
    )
    return _ingest_prepared(
        preps,
        data,
        blocked_ids=blocked_ids,
        blocked_urls=blocked_urls,
        to_block=to_block,
        drop_prune=drop_prune,
        blocked_identities=blocked_identities,
    )


def load_qualified_listings(paths: list[Path]) -> list:
    """Load and concatenate one or more qualified JSON arrays."""
    listings: list = []
    for path in paths:
        raw = json.loads(path.read_text())
        if not isinstance(raw, list):
            raise SystemExit(f"expected JSON array in {path}")
        listings.extend(raw)
    return listings


def run_ingest_qualified(
    paths: list[Path],
    *,
    drop_prune: bool = False,
    skip_companies_path: Path | None = None,
) -> tuple[dict, list[dict]]:
    """In-process ingest — same semantics as ``main()`` for poll merge.

    Returns ``(stats, to_block)``. Raises on missing qualified files.
    """
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(str(path))
    listings = load_qualified_listings(paths)

    skip_companies: set[str] = set()
    if skip_companies_path and skip_companies_path.exists():
        raw = json.loads(skip_companies_path.read_text())
        skip_companies = {normalize_company(c) for c in raw}

    blocked_urls = load_blocked_url_set()
    blocked_ids = load_blocked_id_set()
    blocked_identities = _blocked_identities_for_ingest()
    to_block: list[dict] = []
    preps = _prepare_listings_phase(
        listings,
        skip_companies=skip_companies,
        blocked_urls=blocked_urls,
        blocked_ids=blocked_ids,
        blocked_identities=blocked_identities,
    )

    def _ingest_under_lock(data: dict) -> dict:
        # URLs/ids can change during slow prep; tombstones are unchanged over
        # the in-process poll chunk window so skip a second full scan here.
        fresh_urls = load_blocked_url_set()
        fresh_ids = load_blocked_id_set()
        return _ingest_prepared(
            preps,
            data,
            blocked_ids=fresh_ids,
            blocked_urls=fresh_urls,
            to_block=to_block,
            drop_prune=bool(drop_prune),
            blocked_identities=blocked_identities,
        )

    if use_jobs_db():
        import jobs_db

        with jobs_db.write_serial():
            data, before_ids = _acquire_slim_merge_store(jobs_db)
            stats = _ingest_under_lock(data)
            _flush_slim_merge(data, before_ids)
            idx = data.get("_resident_identity_index")
            if isinstance(idx, _JobIdentityIndex):
                _commit_slim_merge_resident(jobs_db, data, idx)
    else:
        with locked_jobs_for_write() as data:
            stats = _ingest_under_lock(data)
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                log(f"warn: block on prune tombstone {snap.get('id')}: {e}")
        except Exception as e:
            log(f"warn: block on prune tombstone {snap.get('id')}: {e}")
    return stats, to_block


def _log_ingest_stats(stats: dict, run_start: float) -> None:
    log(f"added: {stats['added']}")
    if stats.get("upgraded"):
        log(f"upgraded recovered stubs: {stats['upgraded']}")
    if stats.get("skipped_tracked"):
        log(f"skipped (already tracked): {stats['skipped_tracked']}")
    if stats.get("skipped_existing"):
        log(f"skipped (already in jobs.json): {stats['skipped_existing']}")
    if stats.get("skipped_blocked"):
        log(f"skipped (user-deleted / blocked URL): {stats['skipped_blocked']}")
    for reason in sorted(stats.get("skipped_filtered") or {}):
        log(f"tombstoned ({reason}): {stats['skipped_filtered'][reason]}")
    log(f"done (total {time.monotonic() - run_start:.2f}s)")


def main() -> None:
    run_start = time.monotonic()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "qualified_files",
        nargs="+",
        help="One or more qualified listing JSON arrays (concatenated)",
    )
    parser.add_argument("--skip-companies", default=None,
                         help="JSON file: array of company names already tracked (scripts/tracker.py list-companies)")
    parser.add_argument(
        "--drop-prune",
        action="store_true",
        help="Do not mint deleted rows for prune:* listings",
    )
    args = parser.parse_args()

    paths = [Path(p) for p in args.qualified_files]
    if len(paths) > 1:
        listings = load_qualified_listings(paths)
        log(f"loaded: {len(listings)} listings from {len(paths)} qualified file(s)")

    skip_path = Path(args.skip_companies) if args.skip_companies else None
    stats, _to_block = run_ingest_qualified(
        paths,
        drop_prune=bool(args.drop_prune),
        skip_companies_path=skip_path,
    )
    _log_ingest_stats(stats, run_start)


if __name__ == "__main__":
    main()
