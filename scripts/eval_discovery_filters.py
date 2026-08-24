#!/usr/bin/env python3
"""Offline replay of discovery listing filters for tuning / recall estimates.

Replays dedup_listings qualification logic on archived listing JSON and/or
jobs-store URLs (readonly). Reports pass/fail plus drop_reason per row and
aggregate counts.

Usage examples:
  .venv/bin/python3 scripts/eval_discovery_filters.py \\
    --listings listings/2026-08-24-linkedin.json

  .venv/bin/python3 scripts/eval_discovery_filters.py \\
    --listings-glob 'listings/*-linkedin.json' \\
    --title-or-description --scout-cap 60 --json-out /tmp/eval.json

  .venv/bin/python3 scripts/eval_discovery_filters.py --ground-truth-only
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_urls import normalize_url  # noqa: E402
from blocked_urls import load_blocked_url_set  # noqa: E402
from dedup_listings import evaluate_listing, load_existing_job_urls  # noqa: E402
from discovery_filters import enabled_regions_from_env  # noqa: E402
from listing_relevance import is_relevant_listing  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
POSITIVE_STATUSES = frozenset({"applied", "open", "discovered"})
PRUNE_DELETE_REASONS = frozenset({
    "management_track",
    "contract",
    "non_us_location",
    "clearance_or_intel",
    "excessive_yoe",
    "citizenship_or_greencard",
    "staffing",
})


def _listing_url_keys(item: dict) -> set[str]:
    keys: set[str] = set()
    for field in ("job_url", "job_url_direct", "apply_url", "source_url"):
        val = item.get(field)
        if val:
            keys.add(normalize_url(val) or val)
    for val in item.get("alternate_urls") or []:
        if val:
            keys.add(normalize_url(val) or val)
    return keys


def _job_url_keys(job: dict) -> set[str]:
    keys: set[str] = set()
    for field in ("job_url", "apply_url", "source_url"):
        val = job.get(field)
        if val:
            keys.add(normalize_url(val) or val)
    for val in job.get("alternate_urls") or []:
        if val:
            keys.add(normalize_url(val) or val)
    return keys


def load_jobs_readonly() -> list[dict]:
    try:
        from jobs_lock import locked_jobs_for_read, use_jobs_db

        if use_jobs_db() or (ROOT / "jobs.json").exists():
            with locked_jobs_for_read() as data:
                raw = data.get("jobs") if isinstance(data, dict) else None
                return list(raw) if isinstance(raw, list) else []
    except Exception:
        pass
    jobs_path = ROOT / "jobs.json"
    if jobs_path.exists():
        try:
            return json.loads(jobs_path.read_text()).get("jobs") or []
        except (json.JSONDecodeError, OSError):
            return []
    return []


def mine_ground_truth(jobs: list[dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    """Return (positives_by_url, negatives_by_url) keyed by normalized URL."""
    positives: dict[str, dict] = {}
    negatives: dict[str, dict] = {}
    for job in jobs:
        if not isinstance(job, dict):
            continue
        status = str(job.get("status") or "").lower()
        keys = _job_url_keys(job)
        if not keys:
            continue
        if status in POSITIVE_STATUSES:
            label = "positive"
            if not (
                is_relevant_listing(job.get("title"), job.get("description") or "")
                or is_relevant_listing(job.get("title"), job.get("jd") or "")
            ):
                # Still keep as weak positive if title/company look ML-ish — user asked
                # applied/discovered as positives; relevance is evaluated by filters.
                pass
            bucket = positives
        elif status == "deleted":
            reason = (
                job.get("deleted_reason")
                or job.get("prune_reason")
                or job.get("status_detail")
                or ""
            )
            reason_s = str(reason).lower()
            if not any(r in reason_s for r in PRUNE_DELETE_REASONS):
                continue
            label = f"negative:{reason_s.split()[0] if reason_s else 'deleted'}"
            bucket = negatives
        else:
            continue
        meta = {
            "status": status,
            "title": job.get("title"),
            "company": job.get("company"),
            "label": label,
            "deleted_reason": job.get("deleted_reason") or job.get("prune_reason"),
        }
        for key in keys:
            bucket[key] = meta
    return positives, negatives


def expand_listing_paths(patterns: list[str], glob_pattern: str | None) -> list[Path]:
    paths: list[Path] = []
    for raw in patterns:
        p = Path(raw)
        if not p.is_absolute():
            p = ROOT / p
        if p.exists():
            paths.append(p)
    if glob_pattern:
        paths.extend(sorted(ROOT.glob(glob_pattern)))
    # Default: today's listing archives when nothing specified
    if not paths:
        today = date.today().isoformat()
        paths = sorted((ROOT / "listings").glob(f"{today}*.json"))
    return sorted({p.resolve() for p in paths if p.is_file()})


def simulate_scout_cap(
    listings: list[dict],
    cap: int | None,
) -> dict[str, str]:
    """Map normalized job_url → scout_not_fetched when beyond cap per search_term."""
    if not cap or cap <= 0:
        return {}
    by_term: dict[str, list[dict]] = defaultdict(list)
    for item in listings:
        if str(item.get("site") or "").lower() != "linkedin":
            continue
        term = str(item.get("search_term") or "").strip().lower() or "__unknown__"
        by_term[term].append(item)
    dropped: dict[str, str] = {}
    for _term, rows in by_term.items():
        # Preserve file/scrape order as a proxy for JobSpy rank.
        for idx, item in enumerate(rows):
            if idx >= cap:
                for key in _listing_url_keys(item):
                    dropped[key] = "scout_not_fetched"
    return dropped


def eval_listings(
    listings: list[dict],
    *,
    existing_urls: set[str],
    blocked_urls: set[str],
    regions: tuple[str, ...],
    title_only_relevance: bool,
    scout_cap: int | None,
    extra_keywords: list[str] | None,
) -> tuple[list[dict], Counter]:
    scout_drops = simulate_scout_cap(listings, scout_cap)
    reports: list[dict] = []
    reason_counts: Counter = Counter()

    for item in listings:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or ""
        description = item.get("description") or ""
        if extra_keywords:
            blob = f"{title} {description[:500]}".lower()
            if any(kw.lower() in blob for kw in extra_keywords):
                reports.append({
                    "pass": True,
                    "drop_reason": None,
                    "title": title,
                    "company": item.get("company"),
                    "site": item.get("site"),
                    "search_term": item.get("search_term"),
                    "job_url": item.get("job_url"),
                    "via": "extra_keyword",
                })
                reason_counts["pass"] += 1
                continue

        url_keys = _listing_url_keys(item)
        scout_reason = next(
            (scout_drops[k] for k in url_keys if k in scout_drops),
            None,
        )
        if scout_reason:
            reports.append({
                "pass": False,
                "drop_reason": scout_reason,
                "title": title,
                "company": item.get("company"),
                "site": item.get("site"),
                "search_term": item.get("search_term"),
                "job_url": item.get("job_url"),
            })
            reason_counts[scout_reason] += 1
            continue

        drop_reason, _enriched = evaluate_listing(
            item,
            existing_urls=existing_urls,
            blocked_urls=blocked_urls,
            regions=regions,
            title_only_relevance=title_only_relevance,
        )
        passed = drop_reason is None
        report = {
            "pass": passed,
            "drop_reason": drop_reason,
            "title": title,
            "company": item.get("company"),
            "site": item.get("site"),
            "search_term": item.get("search_term"),
            "job_url": item.get("job_url"),
        }
        reports.append(report)
        if passed:
            reason_counts["pass"] += 1
        elif drop_reason:
            reason_counts[drop_reason] += 1

    return reports, reason_counts


def recall_on_ground_truth(
    reports: list[dict],
    positives: dict[str, dict],
    *,
    count_prune_as_miss: bool = False,
) -> dict:
    by_url: dict[str, dict] = {}
    for rep in reports:
        url = rep.get("job_url")
        if url:
            by_url[normalize_url(url) or url] = rep

    matched = 0
    passed = 0
    misses: list[dict] = []
    for key, meta in positives.items():
        rep = by_url.get(key)
        if not rep:
            continue
        matched += 1
        ok = bool(rep.get("pass"))
        dr = rep.get("drop_reason") or ""
        if not ok and dr.startswith("prune:") and not count_prune_as_miss:
            ok = True
        if ok:
            passed += 1
        else:
            misses.append({**meta, "drop_reason": dr, "job_url_key": key})

    recall = (passed / matched) if matched else None
    return {
        "positives_in_store": len(positives),
        "positives_in_listings": matched,
        "passed": passed,
        "recall": recall,
        "misses_sample": misses[:15],
    }


def print_summary_table(reason_counts: Counter, *, title: str) -> None:
    print(title)
    print(f"{'reason':<28} {'count':>8}")
    print("-" * 38)
    for reason, count in reason_counts.most_common():
        print(f"{reason:<28} {count:>8}")
    total = sum(reason_counts.values())
    pass_n = reason_counts.get("pass", 0)
    print("-" * 38)
    print(f"{'total evaluated':<28} {total:>8}")
    if total:
        print(f"{'pass rate':<28} {pass_n / total:>7.1%}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline discovery filter eval")
    parser.add_argument(
        "listings_files", nargs="*",
        help="Listing JSON files (default: listings/<today>*.json)",
    )
    parser.add_argument(
        "--listings-glob",
        help="Glob under repo root, e.g. listings/*-linkedin.json",
    )
    parser.add_argument(
        "--title-only-relevance", action="store_true",
        help="Use title-only is_relevant (legacy behavior)",
    )
    parser.add_argument(
        "--title-or-description", action="store_true",
        help="Explicitly use title OR JD-head relevance (default)",
    )
    parser.add_argument(
        "--extra-keywords", default="",
        help="Comma-separated extra pass keywords (simulation only)",
    )
    parser.add_argument(
        "--scout-cap", type=int, default=None,
        help="Simulate LinkedIn results-per-term cap (scout_not_fetched beyond N)",
    )
    parser.add_argument(
        "--regions", default=None,
        help="Discovery regions (default: JOBHUNTER_DISCOVERY_REGIONS / us)",
    )
    parser.add_argument(
        "--ignore-existing-urls", action="store_true",
        help="Do not drop listings already in jobs store",
    )
    parser.add_argument(
        "--ground-truth-only", action="store_true",
        help="Only print jobs-store ground-truth summary (no listing replay)",
    )
    parser.add_argument(
        "--json-out", default=None,
        help="Write full report JSON to this path",
    )
    parser.add_argument(
        "--compare-title-only", action="store_true",
        help="Print before/after recall: title-only vs title-or-description",
    )
    args = parser.parse_args()

    jobs = load_jobs_readonly()
    positives, negatives = mine_ground_truth(jobs)
    print(
        f"ground truth: {len(positives)} positive URL(s), "
        f"{len(negatives)} negative URL(s) from jobs store "
        f"({len(jobs)} jobs)"
    )

    if args.ground_truth_only:
        return

    paths = expand_listing_paths(args.listings_files, args.listings_glob)
    if not paths:
        print("warn: no listing files found", file=sys.stderr)
        return

    all_listings: list[dict] = []
    for path in paths:
        try:
            data = json.loads(path.read_text())
            if isinstance(data, list):
                all_listings.extend(data)
        except (json.JSONDecodeError, OSError) as exc:
            print(f"warn: skip {path}: {exc}", file=sys.stderr)

    print(f"loaded {len(all_listings)} listing(s) from {len(paths)} file(s)")

    regions = (
        tuple(r.strip().lower() for r in args.regions.split(",") if r.strip())
        if args.regions
        else enabled_regions_from_env()
    )
    existing_urls: set[str] = set()
    if not args.ignore_existing_urls:
        existing_urls = load_existing_job_urls()
    blocked_urls = load_blocked_url_set()
    extra_kw = [k.strip() for k in args.extra_keywords.split(",") if k.strip()]

    title_only = bool(args.title_only_relevance) and not args.title_or_description

    reports, reason_counts = eval_listings(
        all_listings,
        existing_urls=existing_urls,
        blocked_urls=blocked_urls,
        regions=regions,
        title_only_relevance=title_only,
        scout_cap=args.scout_cap,
        extra_keywords=extra_kw or None,
    )
    print_summary_table(reason_counts, title="\nFilter drop reasons:")

    recall = recall_on_ground_truth(reports, positives)
    if recall["recall"] is not None:
        print(
            f"\nRecall on store positives found in listings: "
            f"{recall['passed']}/{recall['positives_in_listings']} "
            f"= {recall['recall']:.1%} "
            f"(matched {recall['positives_in_listings']} of "
            f"{recall['positives_in_store']} positive URLs)"
        )
    else:
        print("\nRecall: no store-positive URLs matched listing archives")

    if args.compare_title_only and not title_only:
        _reports_old, counts_old = eval_listings(
            all_listings,
            existing_urls=existing_urls,
            blocked_urls=blocked_urls,
            regions=regions,
            title_only_relevance=True,
            scout_cap=args.scout_cap,
            extra_keywords=None,
        )
        recall_old = recall_on_ground_truth(_reports_old, positives)
        print(
            f"\nBefore (title-only): recall "
            f"{recall_old['recall']:.1%}"
            if recall_old["recall"] is not None
            else "\nBefore (title-only): recall n/a"
        )
        print(
            f"After (title-or-description): recall "
            f"{recall['recall']:.1%}"
            if recall["recall"] is not None
            else "After: recall n/a"
        )
        print(
            f"not_relevant drops: before {counts_old.get('not_relevant', 0)} "
            f"→ after {reason_counts.get('not_relevant', 0)}"
        )

    payload = {
        "paths": [str(p) for p in paths],
        "listing_count": len(all_listings),
        "reason_counts": dict(reason_counts),
        "recall": recall,
        "config": {
            "title_only_relevance": title_only,
            "scout_cap": args.scout_cap,
            "regions": list(regions),
            "ignore_existing_urls": args.ignore_existing_urls,
            "extra_keywords": extra_kw,
        },
        "reports": reports,
    }
    if args.json_out:
        out = Path(args.json_out)
        out.write_text(json.dumps(payload, indent=2, default=str))
        print(f"\nWrote JSON report → {out}")


if __name__ == "__main__":
    main()
