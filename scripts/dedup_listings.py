#!/usr/bin/env python3
"""Deterministic dedup + qualify step for scraped job listings.

Merges one or more listings files (from scout.py and/or scrape_ats.py),
drops test/mock entries and obviously irrelevant titles. Prune matches
(seniority, non-US, clearance, YOE, citizenship, …) stay in the
qualified file so write_discovered_jobs can tombstone them into Deleted.
Staffing-agency and C2C/contract listings are kept (tagged at write).
key, gated full-JD fingerprint, or a same-ATS-org exact-title repost. The same
role seen via two different boards (e.g. Indeed AND the company's own
Greenhouse page) collapses only with one of those identity signals. When a duplicate is found, the
direct-ATS-sourced copy (greenhouse/lever/ashby) wins over an aggregator
copy (indeed/linkedin) since it tends to have a cleaner apply_url and a
fuller description. Loser URLs are preserved on alternate_urls / source_url
(see apply_urls.merge_listing_pair) — never discarded.

This is intentionally a plain script, not something the agent re-derives
each run - the matching logic is fiddly to get right from scratch every
time and doesn't need judgment, just consistency.

Usage:
  python3 dedup_listings.py [listings_file ...] [--out PATH]

With no listings_file args, reads every listings/*.json for today's date.
Writes the qualified, deduped candidate array to --out (default:
../listings/<date>-qualified.json) and prints a one-line summary per
skip reason plus the final count.
"""
import argparse
import hashlib
import json
import re

from listings_write import write_listing_text
import sys
import time
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from apply_urls import (  # noqa: E402
    enrich_listing_urls,
    is_aggregator_url,
    merge_listing_pair,
    normalize_url,
)
from blocked_urls import (  # noqa: E402
    block_keys_for_url,
    pin_qualify_blocked_url_set,
    unpin_qualify_blocked_url_set,
)
from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    enabled_regions_from_env,
)
from jd_fingerprint import item_jd_fingerprint  # noqa: E402
from listing_relevance import (  # noqa: E402
    is_relevant_listing,
    title_relevance_needs_jd,
)
from dedup_jobs import exact_url_overlap, is_fresher  # noqa: E402
from posting_identity import ats_org_key, posting_key, same_ats_org  # noqa: E402
from text_normalize import normalize_company, normalize_title  # noqa: E402

# Employer name lives in the apply URL or the JD head when JobSpy leaves it blank.
_ATS_ORG_RES = (
    re.compile(r"jobs\.lever\.co/([^/?#]+)", re.I),
    re.compile(r"(?:boards|job-boards)\.greenhouse\.io/([^/?#]+)", re.I),
    re.compile(r"jobs\.ashbyhq\.com/([^/?#]+)", re.I),
    re.compile(r"jobs\.smartrecruiters\.com/([^/?#]+)", re.I),
)
_ABOUT_COMPANY_RE = re.compile(r"\*\*\s*About\s+([^*\n]{2,80}?)\s*\*\*", re.I)
_LEADING_COMPANY_IS_RE = re.compile(
    r"^\**\s*([A-Z][A-Za-z0-9&.'’\- ]{1,60}?)\s+is\b"
)
_SKIP_ORG_SLUGS = {"jobs", "job", "www", "embed", "apply"}
_SKIP_ABOUT_NAMES = {
    "the role",
    "the company",
    "us",
    "the team",
    "you",
    "this role",
}


def recover_company_name(item: dict) -> str | None:
    """Best employer label when the scraper left company empty."""
    urls = (
        item.get("job_url_direct"),
        item.get("apply_url"),
        item.get("job_url"),
        item.get("source_url"),
    )
    for url in urls:
        text = str(url or "")
        for pat in _ATS_ORG_RES:
            match = pat.search(text)
            if not match:
                continue
            slug = match.group(1).strip().strip("/")
            if not slug or slug.lower() in _SKIP_ORG_SLUGS:
                continue
            pretty = slug.replace("-", " ").replace("_", " ").strip()
            if pretty:
                return pretty
    desc = str(item.get("description") or "")
    about = _ABOUT_COMPANY_RE.search(desc[:1500])
    if about:
        name = re.sub(r"\s+", " ", about.group(1)).strip(" *-:")
        if name and name.lower() not in _SKIP_ABOUT_NAMES:
            return name
    plain = re.sub(r"[*_`]+", "", desc[:400]).strip()
    leading = _LEADING_COMPANY_IS_RE.match(plain)
    if leading:
        name = re.sub(r"\s+", " ", leading.group(1)).strip()
        if 2 <= len(name) <= 60 and name.lower() not in _SKIP_ABOUT_NAMES:
            return name
    return None


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

ROOT = Path(__file__).parent.parent
JOBS_FILE = ROOT / "jobs.json"

TEST_HINTS = ["smart apply test", "internal test job", "test company"]
IRRELEVANT_TITLE_HINTS = [
    "drafter", "cad operator", "engineering technician", "business development manager",
    "customer support consultant", "workforce analytics", "solution architect",
    "infrastructure engineer - data center networking",
    # Clear non-DS / non-tech roles that still slip past weak JD keyword hits.
    "delivery driver", "delivery expert", "customer service rep",
    "customer service", "medical assistant", "shelter driver",
    "shelter program", "enrollment rep", "enrollment specialist",
    "enrollment associate", "fulfillment technician", "residential assistant",
    "account executive", "technical recruiter", "us non it recruiter",
    "office manager", "legal counsel", "graphic designer", "ux designer",
    "ui designer", "junior mechanical engineer", "sales associate",
    "benefits enrollment", "complex care coordinator",
    "help desk", "desktop support", "retail associate", "warehouse picker",
    "talent acquisition", "hr generalist", "customer success manager",
    "inside sales", "receptionist", "forklift operator",
]
# Seniority + US-location + clearance/intel filters live in
# discovery_filters.py (shared with the dashboard hide rules for
# already-stored discovered jobs).
# Title/JD relevance lives in listing_relevance.py (also used by eval).
# Fuzzy-merge winner selection uses apply_urls.listing_preference_rank /
# merge_listing_pair (URL quality + site), not a local ATS_SOURCE_RANK table.


def _accumulate_job_url_keys(
    existing: set[str],
    job: dict,
    *,
    add_url_keys,
    owned_job_urls,
) -> None:
    if not isinstance(job, dict):
        return
    urls = owned_job_urls(job) if owned_job_urls else []
    if not urls:
        for f in ("job_url", "apply_url", "source_url"):
            if job.get(f):
                urls.append(job[f])
        for u in job.get("alternate_urls") or []:
            if u:
                urls.append(u)
    for u in urls:
        if add_url_keys is not None:
            add_url_keys(existing, u)
        else:
            existing.add(normalize_url(u) or u)


def _load_jobs_json_list(path: Path) -> list:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text()).get("jobs") or []
        return list(raw) if isinstance(raw, list) else []
    except (json.JSONDecodeError, OSError):
        return []


# (url_generation or -1, revision, raw-column hash, keys). When
# ``meta.url_generation`` is set, a matching generation returns the set
# without hashing. Otherwise same revision / hash reuse as before.
# Callers must not mutate the returned set.
_existing_url_cache: tuple[int, int, str, set[str]] | None = None
_FP_FIELDS = ("job_url", "apply_url", "source_url", "posting_key")
# Punch fingerprint when url_generation is set — not a column SHA-256.
_URL_GEN_PUNCH_FP = "__url_generation_stamped__"


def clear_existing_url_cache() -> None:
    """Drop the process-local URL cache. Tests and a failed scan use this."""
    global _existing_url_cache
    _existing_url_cache = None


def url_columns_fingerprint(job: dict) -> str:
    """Stable hash of the URL columns ``load_existing_job_urls`` reads."""
    hasher = hashlib.sha256()
    _mix_url_row(hasher, job)
    return hasher.hexdigest()


def _raw_urls_for_job(job: dict) -> list[str]:
    urls: list[str] = []
    if not isinstance(job, dict):
        return urls
    for field in _FP_FIELDS:
        if field == "posting_key":
            continue
        val = job.get(field)
        if val:
            urls.append(str(val))
    for u in job.get("alternate_urls") or []:
        if u:
            urls.append(str(u))
    return urls


def _derive_job_url_keys(job: dict) -> set[str]:
    keys: set[str] = set()
    try:
        from known_job_urls import add_url_keys
    except Exception:
        add_url_keys = None  # type: ignore[assignment]
    try:
        from posting_identity import owned_job_urls
    except Exception:
        owned_job_urls = None  # type: ignore[assignment]
    _accumulate_job_url_keys(
        keys,
        job,
        add_url_keys=add_url_keys,
        owned_job_urls=owned_job_urls,
    )
    return keys


def _url_key_still_owned_elsewhere(
    key: str,
    raw_urls: list[str],
    *,
    exclude_ids: set[str],
) -> bool:
    import jobs_db

    for row in jobs_db.iter_jobs_sharing_raw_urls(
        raw_urls,
        exclude_ids=exclude_ids,
    ):
        if key in _derive_job_url_keys(row):
            return True
    return False


def _splice_remove_job_keys(
    keys: set[str],
    removed_jobs: list[dict],
    *,
    deleted_ids: set[str],
) -> None:
    excl = {str(i) for i in deleted_ids if i}
    for job in removed_jobs:
        if not isinstance(job, dict):
            continue
        job_keys = _derive_job_url_keys(job)
        if not job_keys:
            continue
        raw = _raw_urls_for_job(job)
        for k in job_keys:
            if _url_key_still_owned_elsewhere(k, raw, exclude_ids=excl):
                continue
            keys.discard(k)


def compute_url_gen_delta(
    *,
    inserted: list[dict] | None = None,
    removed_jobs: list[dict] | None = None,
    updated_url_jobs: list[dict] | None = None,
    deleted_ids: set[str] | None = None,
) -> tuple[set[str], set[str]]:
    """Added/removed normalized keys for one URL-generation bump."""
    added: set[str] = set()
    drop_ids = {str(i) for i in (deleted_ids or set()) if i}
    for job in inserted or []:
        if isinstance(job, dict):
            added.update(_derive_job_url_keys(job))
    for job in updated_url_jobs or []:
        if isinstance(job, dict):
            added.update(_derive_job_url_keys(job))
    removed: set[str] = set()
    for job in removed_jobs or []:
        if not isinstance(job, dict):
            continue
        job_keys = _derive_job_url_keys(job)
        raw = _raw_urls_for_job(job)
        for k in job_keys:
            if not _url_key_still_owned_elsewhere(k, raw, exclude_ids=drop_ids):
                removed.add(k)
    return added, removed


def punch_existing_url_cache_after_merge(
    new_rev: int,
    inserted_jobs: list[dict],
    *,
    invalidate: bool = False,
    removed_jobs: list[dict] | None = None,
    updated_url_jobs: list[dict] | None = None,
    deleted_ids: set[str] | None = None,
) -> None:
    """Refresh the in-process URL cache after ``apply_merge_writes``.

    Adds keys for brand-new rows and bumps the cached revision. Splices keys for
    URL-column edits and deletes when the cache is warm; otherwise leaves it empty
    so the next dedup full-scans.
    """
    global _existing_url_cache
    if invalidate:
        clear_existing_url_cache()
        return
    cached = _existing_url_cache
    if cached is None:
        return
    keys = cached[3]
    try:
        from known_job_urls import add_url_keys
    except Exception:
        add_url_keys = None  # type: ignore[assignment]
    try:
        from posting_identity import owned_job_urls
    except Exception:
        owned_job_urls = None  # type: ignore[assignment]
    removed = [j for j in (removed_jobs or []) if isinstance(j, dict)]
    updated = [j for j in (updated_url_jobs or []) if isinstance(j, dict)]
    drop_ids = {str(i) for i in (deleted_ids or set()) if i}
    if removed:
        _splice_remove_job_keys(keys, removed, deleted_ids=drop_ids)
    for job in updated:
        _accumulate_job_url_keys(
            keys,
            job,
            add_url_keys=add_url_keys,
            owned_job_urls=owned_job_urls,
        )
    for job in inserted_jobs:
        if isinstance(job, dict):
            _accumulate_job_url_keys(
                keys,
                job,
                add_url_keys=add_url_keys,
                owned_job_urls=owned_job_urls,
            )
    fp = cached[2]
    try:
        import jobs_db

        gen = jobs_db.get_url_generation()
    except Exception:
        gen = None
    if inserted_jobs or removed or updated:
        if gen is not None:
            fp = _URL_GEN_PUNCH_FP
        else:
            try:
                fp_new = _fingerprint_url_columns(jobs_db)
                if fp_new is not None:
                    fp = fp_new
                else:
                    clear_existing_url_cache()
                    return
            except Exception:
                clear_existing_url_cache()
                return
    gen_store = int(gen) if gen is not None else -1
    _existing_url_cache = (gen_store, new_rev, fp, keys)


def _mix_url_row(hasher, row: dict) -> None:
    """Hash the raw columns the derive reads. Not the normalized key set."""
    for field in _FP_FIELDS:
        hasher.update(str(row.get(field) or "").encode("utf-8", "replace"))
        hasher.update(b"\x1f")
    alts = row.get("alternate_urls") or []
    if not isinstance(alts, list):
        alts = []
    for url in alts:
        hasher.update(str(url or "").encode("utf-8", "replace"))
        hasher.update(b"\x1f")
    hasher.update(b"\x1e")


def _fingerprint_url_columns(jobs_db) -> str | None:
    hasher = hashlib.sha256()
    try:
        for row in jobs_db.iter_job_url_columns(readonly=True):
            _mix_url_row(hasher, row)
    except Exception:
        return None
    return hasher.hexdigest()


def _revision_or_none(jobs_db) -> int | None:
    try:
        return int(jobs_db.get_revision() or 0)
    except Exception:
        return None


def _url_generation_or_none(jobs_db) -> int | None:
    try:
        return jobs_db.get_url_generation()
    except Exception:
        return None


def _replay_url_gen_events(
    jobs_db,
    cached: tuple[int, int, str, set[str]],
    gen_now: int,
    rev_now: int | None,
) -> set[str] | None:
    """Apply cross-process URL-generation deltas; None → caller must full-scan."""
    cached_gen = cached[0]
    if cached_gen < 0 or gen_now <= cached_gen:
        return None
    try:
        events = jobs_db.fetch_url_gen_events(cached_gen + 1, gen_now)
    except Exception:
        return None
    if events is None:
        return None
    started = time.perf_counter()
    keys = set(cached[3])
    for ev in events:
        keys.difference_update(ev["removed"])
        keys.update(ev["added"])
    fp = _URL_GEN_PUNCH_FP
    global _existing_url_cache
    rev_store = rev_now if rev_now is not None else cached[1]
    _existing_url_cache = (gen_now, rev_store, fp, keys)
    log(
        f"url-keys replay gen={cached_gen + 1}..{gen_now} n={len(keys)} "
        f"{time.perf_counter() - started:.2f}s"
    )
    return keys


def load_existing_job_urls(*, jobs_path: Path | None = None) -> set[str]:
    """Normalized URL set from the active jobs store (SQLite or JSON).

    When SQLite is SoT, streams URL columns only — no full job hydrate.
    Falls back to ``jobs.json`` on SQLite errors (not ``locked_jobs_for_read``).
    Repeat calls reuse the set while ``meta.revision`` is unchanged, and
    also when revision moves but the raw URL-column hash does not.
    """
    existing: set[str] = set()
    try:
        from known_job_urls import add_url_keys
    except Exception:
        add_url_keys = None  # type: ignore[assignment]
    try:
        from posting_identity import owned_job_urls
    except Exception:
        owned_job_urls = None  # type: ignore[assignment]

    def _scan_jobs(jobs: list) -> None:
        for job in jobs:
            _accumulate_job_url_keys(
                existing,
                job,
                add_url_keys=add_url_keys,
                owned_job_urls=owned_job_urls,
            )

    if jobs_path is not None:
        _scan_jobs(_load_jobs_json_list(jobs_path))
        return existing

    try:
        from jobs_lock import use_jobs_db

        if use_jobs_db():
            import jobs_db

            global _existing_url_cache
            cached = _existing_url_cache
            rev_now = _revision_or_none(jobs_db)
            gen_now = _url_generation_or_none(jobs_db)
            if (
                cached is not None
                and gen_now is not None
                and cached[0] == gen_now
            ):
                return cached[3]
            if (
                cached is not None
                and gen_now is not None
                and cached[0] != gen_now
            ):
                replayed = _replay_url_gen_events(
                    jobs_db, cached, int(gen_now), rev_now
                )
                if replayed is not None:
                    return replayed
            if cached is not None and rev_now is not None and cached[1] == rev_now:
                if gen_now is None or cached[0] < 0 or cached[0] == gen_now:
                    return cached[3]
            if cached is not None and rev_now is not None and gen_now is None:
                started = time.perf_counter()
                fp = _fingerprint_url_columns(jobs_db)
                rev_mid = _revision_or_none(jobs_db)
                if fp is not None and rev_mid == rev_now and fp == cached[2]:
                    _existing_url_cache = (cached[0], rev_now, fp, cached[3])
                    log(
                        f"url-keys reused n={len(cached[3])} rev={rev_now} "
                        f"{time.perf_counter() - started:.2f}s"
                    )
                    return cached[3]
            started = time.perf_counter()
            hasher = hashlib.sha256()
            for row in jobs_db.iter_job_url_columns(readonly=True):
                _mix_url_row(hasher, row)
                _accumulate_job_url_keys(
                    existing,
                    row,
                    add_url_keys=add_url_keys,
                    owned_job_urls=owned_job_urls,
                )
            fp = hasher.hexdigest()
            rev_after = _revision_or_none(jobs_db)
            gen_after = _url_generation_or_none(jobs_db)
            if gen_after is None:
                try:
                    gen_after = jobs_db.ensure_url_generation_initialized()
                except Exception:
                    gen_after = None
            gen_store = int(gen_after) if gen_after is not None else -1
            if rev_now is not None and rev_after == rev_now:
                _existing_url_cache = (gen_store, rev_after, fp, existing)
            elif (
                gen_now is not None
                and gen_after is not None
                and int(gen_after) == int(gen_now)
            ):
                # Revision moved during the column walk but URL generation did
                # not — keep the finished set (see store-url-set-on-rev-drift).
                _existing_url_cache = (gen_store, rev_after, fp, existing)
            else:
                clear_existing_url_cache()
            log(
                f"url-keys scanned n={len(existing)} rev={rev_after} "
                f"{time.perf_counter() - started:.2f}s"
            )
            return existing
    except Exception:
        pass

    _scan_jobs(_load_jobs_json_list(JOBS_FILE))
    return existing


def is_relevant(title, description: str | None = "", *, title_only: bool = False) -> bool:
    """Backward-compatible wrapper; prefer is_relevant_listing()."""
    return is_relevant_listing(title, description, title_only=title_only)


def evaluate_listing(
    item: dict,
    *,
    existing_urls: set[str],
    blocked_urls: set[str],
    regions: tuple[str, ...],
    title_only_relevance: bool = False,
) -> tuple[str | None, dict | None]:
    """Return (drop_reason, enriched_item).

    ``drop_reason`` is None when the listing enters the qualified candidate set
    (including prune-tagged rows write_discovered_jobs tombstones). Hard drops
    return a reason string and ``None`` for the item.
    """
    if not isinstance(item, dict):
        return ("invalid", None)
    company = item.get("company")
    title = item.get("title") or ""
    description = item.get("description") or ""
    location = item.get("location") or ""
    enriched_fields = enrich_listing_urls(item)
    enriched = dict(item)
    enriched["apply_url"] = enriched_fields["apply_url"] or item.get("apply_url")
    if enriched_fields.get("source_url"):
        enriched["source_url"] = enriched_fields["source_url"]
    if enriched_fields.get("alternate_urls"):
        enriched["alternate_urls"] = enriched_fields["alternate_urls"]
    if enriched_fields.get("job_url") and not enriched.get("job_url"):
        enriched["job_url"] = enriched_fields["job_url"]
    if enriched_fields["apply_url"] and enriched.get("job_url_direct") != enriched_fields["apply_url"]:
        if enriched_fields["apply_url"] and not is_aggregator_url(enriched_fields["apply_url"]):
            enriched["job_url_direct"] = enriched_fields["apply_url"]

    url = enriched.get("job_url") or ""
    direct_url = enriched.get("job_url_direct") or ""
    apply_url = enriched.get("apply_url") or ""

    if not company or str(company).strip().lower() in ("", "nan", "none", "null"):
        # Indeed often omits employer.name. Dropping the row misses a live
        # posting (AI / GenAI Engineer, applied ML scientist, …).
        recovered = recover_company_name(enriched)
        if recovered:
            company = recovered
            enriched["company"] = recovered
        elif url or direct_url or apply_url:
            company = "Unknown"
            enriched["company"] = company
        else:
            return ("no_company", None)
    text_blob = f"{title} {description}".lower()
    if any(h in text_blob for h in TEST_HINTS) or any(h in str(company).lower() for h in TEST_HINTS):
        return ("test", None)
    url_keys: set[str] = set()
    try:
        from known_job_urls import add_url_keys as _add_url_keys
    except Exception:
        _add_url_keys = None  # type: ignore[assignment]
    for u in (url, direct_url, apply_url):
        if not u:
            continue
        if _add_url_keys is not None:
            _add_url_keys(url_keys, u)
        else:
            url_keys.add(normalize_url(u) or u)
    blocked_keys: set[str] = set()
    for u in dict.fromkeys((url, direct_url, apply_url)):
        if u:
            blocked_keys.update(block_keys_for_url(u))
    if blocked_keys & blocked_urls:
        return ("blocked_url", None)
    if url_keys & existing_urls:
        return ("existing_url", None)
    if any(h in normalize_title(title) for h in IRRELEVANT_TITLE_HINTS):
        return ("irrelevant_title", None)
    prune_reason = auto_delete_reason(
        title=title,
        location=location,
        company=company,
        description=description,
        url=apply_url or direct_url or url,
        job_type=item.get("job_type"),
        regions=regions,
        date_posted=item.get("date_posted"),
        date_posted_fallback=item.get("date_posted_fallback"),
        job_url=url or direct_url,
        site=item.get("site"),
        source=item.get("site") or item.get("source"),
        source_names=item.get("source_names"),
    )
    if prune_reason:
        return (f"prune:{prune_reason}", enriched)
    if not is_relevant_listing(
        title,
        description,
        title_only=title_only_relevance,
    ):
        site = str(item.get("site") or "").strip().lower()
        # Lean LinkedIn poll omits descriptions. A non-generic title with no
        # JD is not a verdict — write it and let post-enrich prune decide.
        # Bare software-engineering titles stay dropped (JD does not rescue them).
        if (
            site == "linkedin"
            and len(str(description or "").strip()) < 200
            and title_relevance_needs_jd(title)
        ):
            return (None, enriched)
        return ("not_relevant", None)
    return (None, enriched)


def deduplicate_candidates(candidates: list[dict]) -> tuple[list[dict], int]:
    """Apply URL/posting → gated full-JD → exact-title repost identity order."""
    merged_count = 0

    def merge_phase(items: list[dict], reason_for_pair) -> list[dict]:
        nonlocal merged_count
        kept: list[dict] = []
        for item in items:
            match_idx = None
            reason = None
            for i, existing in enumerate(kept):
                reason = reason_for_pair(item, existing)
                if reason:
                    match_idx = i
                    break
            if match_idx is None:
                kept.append(item)
                continue
            existing = kept[match_idx]
            if reason == "repost" and is_fresher(item, existing):
                kept[match_idx] = merge_listing_pair(item, existing)
            else:
                kept[match_idx] = merge_listing_pair(existing, item)
            merged_count += 1
        return kept

    def url_or_posting_reason(a: dict, b: dict) -> str | None:
        if exact_url_overlap(a, b):
            return "url"
        a_key, b_key = posting_key(a), posting_key(b)
        return "posting_key" if a_key and a_key == b_key else None

    survivors = merge_phase(candidates, url_or_posting_reason)

    fp_groups: dict[str, list[dict]] = {}
    without_fp: list[dict] = []
    for item in survivors:
        fp = item_jd_fingerprint(item)
        if fp:
            fp_groups.setdefault(fp, []).append(item)
        else:
            without_fp.append(item)
    survivors = without_fp
    for items in fp_groups.values():
        def fingerprint_reason(a: dict, b: dict) -> str | None:
            # Distinct ATS posting IDs with different titles are different jobs
            # that share a JD template (common on Ashby). Never collapse them
            # here — same-title fresher collapse is the repost phase.
            a_key, b_key = posting_key(a), posting_key(b)
            if (
                a_key
                and b_key
                and a_key != b_key
                and normalize_title(a.get("title")) != normalize_title(b.get("title"))
            ):
                return None
            same_company = (
                normalize_company(a.get("company"))
                and normalize_company(a.get("company"))
                == normalize_company(b.get("company"))
            )
            return "jd_fingerprint" if same_company or same_ats_org(a, b) else None

        survivors.extend(merge_phase(items, fingerprint_reason))

    repost_groups: dict[tuple[str, str], list[dict]] = {}
    without_repost_key: list[dict] = []
    for item in survivors:
        key = (ats_org_key(item) or "", normalize_title(item.get("title")))
        if all(key):
            repost_groups.setdefault(key, []).append(item)
        else:
            without_repost_key.append(item)
    survivors = without_repost_key
    for items in repost_groups.values():
        def repost_reason(a: dict, b: dict) -> str | None:
            a_key, b_key = posting_key(a), posting_key(b)
            if (
                a_key
                and b_key
                and a_key != b_key
                and (is_fresher(a, b) or is_fresher(b, a))
            ):
                return "repost"
            return None

        survivors.extend(merge_phase(items, repost_reason))
    return survivors, merged_count


def qualify_listing_files(
    paths: list[Path],
    out_path: Path,
    *,
    drop_prune: bool = False,
) -> tuple[int, int]:
    """Dedup + qualify in-process (same logic as ``main()``).

    Returns ``(qualified_count, merged_count)``. Raises on missing inputs.
    """
    all_listings: list = []
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(str(p))
        all_listings.extend(json.loads(p.read_text()))

    existing_urls = load_existing_job_urls()
    blocked_urls = pin_qualify_blocked_url_set()
    regions = enabled_regions_from_env()

    try:
        candidates: list[dict] = []
        for item in all_listings:
            drop_reason, enriched = evaluate_listing(
                item,
                existing_urls=existing_urls,
                blocked_urls=blocked_urls,
                regions=regions,
            )
            if drop_reason is None:
                candidates.append(enriched)
                continue
            if drop_reason.startswith("prune:"):
                if not drop_prune:
                    candidates.append(enriched)
                continue
            # Other skip reasons are dropped (same as main).

        qualified, merged_count = deduplicate_candidates(candidates)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_listing_text(out_path, json.dumps(qualified, indent=2, default=str))
        return len(qualified), merged_count
    finally:
        unpin_qualify_blocked_url_set()


def main() -> None:
    run_start = time.monotonic()
    parser = argparse.ArgumentParser()
    parser.add_argument("listings_files", nargs="*")
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--drop-prune",
        action="store_true",
        help="Drop prune:* rows instead of passing them to write_discovered tombstones",
    )
    args = parser.parse_args()

    if args.listings_files:
        paths = [Path(p) for p in args.listings_files]
    else:
        today = date.today().isoformat()
        paths = sorted((ROOT / "listings").glob(f"{today}*.json"))

    existing_urls = load_existing_job_urls()
    blocked_urls = pin_qualify_blocked_url_set()
    regions = enabled_regions_from_env()
    log(f"discovery regions: {', '.join(regions)}")

    try:
        skipped = {"test": 0, "existing_url": 0, "blocked_url": 0,
                   "irrelevant_title": 0, "not_relevant": 0, "no_company": 0,
                   "management_track": 0, "contract": 0, "non_us_location": 0,
                   "clearance_or_intel": 0, "excessive_yoe": 0,
                   "citizenship_or_greencard": 0}
        all_listings: list = []
        for p in paths:
            if p.exists():
                all_listings.extend(json.loads(p.read_text()))
        candidates = []
        for item in all_listings:
            drop_reason, enriched = evaluate_listing(
                item,
                existing_urls=existing_urls,
                blocked_urls=blocked_urls,
                regions=regions,
            )
            if drop_reason is None:
                candidates.append(enriched)
                continue
            if drop_reason.startswith("prune:"):
                prune_key = drop_reason.split(":", 1)[1]
                skipped[prune_key] = skipped.get(prune_key, 0) + 1
                if not args.drop_prune:
                    candidates.append(enriched)
                continue
            skipped[drop_reason] = skipped.get(drop_reason, 0) + 1

        qualified, merged_count = deduplicate_candidates(candidates)

        out_path = Path(args.out) if args.out else ROOT / "listings" / f"{date.today().isoformat()}-qualified.json"
        write_listing_text(out_path, json.dumps(qualified, indent=2, default=str))

        log(f"input: {len(all_listings)} listings across {len(paths)} file(s)")
        for reason, count in skipped.items():
            if count:
                log(f"  skipped ({reason}): {count}")
        log(f"  merged as duplicates: {merged_count}")
        log(f"qualified: {len(qualified)} -> {out_path} (total {time.monotonic() - run_start:.1f}s)")
    finally:
        unpin_qualify_blocked_url_set()


if __name__ == "__main__":
    main()
