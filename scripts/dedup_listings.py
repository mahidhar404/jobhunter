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
import json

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
from blocked_urls import block_keys_for_url, load_blocked_url_set  # noqa: E402
from discovery_filters import (  # noqa: E402
    auto_delete_reason,
    enabled_regions_from_env,
)
from jd_fingerprint import item_jd_fingerprint  # noqa: E402
from dedup_jobs import exact_url_overlap, is_fresher  # noqa: E402
from posting_identity import ats_org_key, posting_key, same_ats_org  # noqa: E402
from listing_relevance import is_relevant_listing  # noqa: E402
from text_normalize import normalize_company, normalize_title  # noqa: E402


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


def load_existing_job_urls(*, jobs_path: Path | None = None) -> set[str]:
    """Normalized URL set from the active jobs store (SQLite or JSON).

    Prefer ``locked_jobs_for_read()`` when SQLite is SoT so discovery dedup
    does not rely on a stale ``jobs.json`` export.
    """
    jobs: list = []
    if jobs_path is not None:
        if jobs_path.exists():
            try:
                jobs = json.loads(jobs_path.read_text()).get("jobs") or []
            except (json.JSONDecodeError, OSError):
                jobs = []
    else:
        try:
            from jobs_lock import locked_jobs_for_read, use_jobs_db
            if use_jobs_db():
                with locked_jobs_for_read() as data:
                    raw = data.get("jobs") if isinstance(data, dict) else None
                    jobs = list(raw) if isinstance(raw, list) else []
            elif JOBS_FILE.exists():
                jobs = json.loads(JOBS_FILE.read_text()).get("jobs") or []
        except Exception:
            if JOBS_FILE.exists():
                try:
                    jobs = json.loads(JOBS_FILE.read_text()).get("jobs") or []
                except (json.JSONDecodeError, OSError):
                    jobs = []
    existing: set[str] = set()
    try:
        from known_job_urls import add_url_keys
    except Exception:
        add_url_keys = None  # type: ignore[assignment]
    try:
        from posting_identity import owned_job_urls
    except Exception:
        owned_job_urls = None  # type: ignore[assignment]
    for job in jobs:
        if not isinstance(job, dict):
            continue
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

    if not company or str(company).lower() == "nan":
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
    for u in (url, direct_url, apply_url):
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
    )
    if prune_reason:
        return (f"prune:{prune_reason}", enriched)
    if not is_relevant_listing(
        title,
        description,
        title_only=title_only_relevance,
    ):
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

    all_listings = []
    for p in paths:
        if p.exists():
            all_listings.extend(json.loads(p.read_text()))

    existing_urls = load_existing_job_urls()
    # User-deleted apply links must never re-enter the qualified set.
    blocked_urls = load_blocked_url_set()

    # Enabled discovery regions (US default; India opt-in) — set by the
    # dashboard via JOBHUNTER_DISCOVERY_REGIONS before spawning this step.
    regions = enabled_regions_from_env()
    log(f"discovery regions: {', '.join(regions)}")

    skipped = {"test": 0, "existing_url": 0, "blocked_url": 0,
               "irrelevant_title": 0, "not_relevant": 0, "no_company": 0,
               "management_track": 0, "contract": 0, "non_us_location": 0,
               "clearance_or_intel": 0, "excessive_yoe": 0,
               "citizenship_or_greencard": 0}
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


if __name__ == "__main__":
    main()
