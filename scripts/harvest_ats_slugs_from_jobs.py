#!/usr/bin/env python3
"""Harvest ATS board slugs from stored jobs (SQLite or jobs.json).

Reads apply_url / job_url / alternate_urls, extracts (platform, slug) via
scrape_ats.SLUG_PATTERNS, and reports NEW slugs vs ats_companies.json.

Default is dry-run (report only). Use --commit to append NEW slugs to the
registry (never deletes). Use --promote to also append-only into
logs/ats_hot_allowlist.json (or scripts/ats_hot_allowlist_promote.py when present).

Examples:
  .venv/bin/python3 scripts/harvest_ats_slugs_from_jobs.py
  .venv/bin/python3 scripts/harvest_ats_slugs_from_jobs.py --limit 5000
  .venv/bin/python3 scripts/harvest_ats_slugs_from_jobs.py --commit
  .venv/bin/python3 scripts/harvest_ats_slugs_from_jobs.py --commit --promote
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
HOT_ALLOWLIST_FILE = LOGS / "ats_hot_allowlist.json"
PROMOTE_HELPER = Path(__file__).resolve().parent / "ats_hot_allowlist_promote.py"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_ats as sa  # noqa: E402
from jobs_lock import locked_jobs_for_read  # noqa: E402

SUPPORTED = frozenset(sa.SLUG_PATTERNS.keys())
URL_FIELDS = ("apply_url", "job_url", "job_url_direct")


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def extract_from_url(url: str) -> list[tuple[str, str]]:
    """Return (platform, slug) pairs found in a single URL."""
    if not url:
        return []
    out: list[tuple[str, str]] = []
    for ats, pattern in sa.SLUG_PATTERNS.items():
        m = pattern.search(url)
        if not m:
            continue
        slug = _normalize_slug(m.group(1))
        if slug:
            out.append((ats, slug))
    return out


def extract_from_job(job: dict) -> list[tuple[str, str]]:
    """Extract slugs from apply_url, job_url, and alternate_urls."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    urls: list[str] = []
    for field in URL_FIELDS:
        val = job.get(field)
        if isinstance(val, str) and val.strip():
            urls.append(val.strip())
    alt = job.get("alternate_urls")
    if isinstance(alt, list):
        for u in alt:
            if isinstance(u, str) and u.strip():
                urls.append(u.strip())
    for url in urls:
        for pair in extract_from_url(url):
            if pair not in seen:
                seen.add(pair)
                out.append(pair)
    return out


def known_slugs(registry: dict) -> dict[str, set[str]]:
    return {
        ats: {_normalize_slug(s) for s in (registry.get(ats) or []) if s}
        for ats in SUPPORTED
    }


def append_to_hot_allowlist(pairs: list[tuple[str, str]]) -> int:
    """Append-only promote into logs/ats_hot_allowlist.json."""
    if not pairs:
        return 0
    if PROMOTE_HELPER.is_file():
        spec = importlib.util.spec_from_file_location(
            "ats_hot_allowlist_promote", PROMOTE_HELPER
        )
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            promote = getattr(mod, "promote_slugs", None)
            if callable(promote):
                return len(promote(pairs))

    LOGS.mkdir(parents=True, exist_ok=True)
    if HOT_ALLOWLIST_FILE.exists():
        try:
            data = json.loads(HOT_ALLOWLIST_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
    else:
        data = {}
    slugs = data.setdefault("slugs", {})
    if not isinstance(slugs, dict):
        slugs = {}
        data["slugs"] = slugs
    added = 0
    for ats, slug in pairs:
        bucket = slugs.setdefault(ats, [])
        if not isinstance(bucket, list):
            bucket = list(bucket) if bucket else []
            slugs[ats] = bucket
        norm = sorted({_normalize_slug(s) for s in bucket if s})
        if slug not in norm:
            bucket.append(slug)
            added += 1
    for ats in list(slugs.keys()):
        if isinstance(slugs[ats], list):
            slugs[ats] = sorted({_normalize_slug(s) for s in slugs[ats] if s})
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    HOT_ALLOWLIST_FILE.write_text(json.dumps(data, indent=2) + "\n")
    return added


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report NEW counts only (default when --commit omitted)",
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Append NEW slugs to ats_companies.json",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Also append NEW slugs to hot allowlist (append-only)",
    )
    parser.add_argument("--limit", type=int, default=0, help="Max jobs to scan (0=all)")
    args = parser.parse_args()

    if args.commit:
        args.dry_run = False
    elif not args.dry_run:
        args.dry_run = True

    registry = sa.load_registry()
    known = known_slugs(registry)

    seen_new: set[tuple[str, str]] = set()
    jobs_scanned = 0
    with locked_jobs_for_read() as data:
        jobs = data.get("jobs") if isinstance(data, dict) else []
        if not isinstance(jobs, list):
            jobs = []
        for job in jobs:
            if args.limit and jobs_scanned >= args.limit:
                break
            if not isinstance(job, dict):
                continue
            jobs_scanned += 1
            for ats, slug in extract_from_job(job):
                if ats not in SUPPORTED:
                    continue
                if slug in known[ats]:
                    continue
                seen_new.add((ats, slug))

    by_plat: dict[str, int] = {}
    for ats, _slug in seen_new:
        by_plat[ats] = by_plat.get(ats, 0) + 1

    log(f"jobs_scanned={jobs_scanned} new_slugs={len(seen_new)}")
    for ats in sorted(by_plat):
        log(f"  NEW {ats}: {by_plat[ats]}")

    if args.dry_run:
        log("dry-run: no registry write")
        return 0

    pairs = sorted(seen_new)
    added = 0
    for ats, slug in pairs:
        if slug not in known[ats]:
            registry.setdefault(ats, []).append(slug)
            known[ats].add(slug)
            added += 1
    for ats in SUPPORTED:
        registry[ats] = sorted({_normalize_slug(s) for s in (registry.get(ats) or []) if s})

    sa.save_registry(registry)
    log(f"committed {added} new slug(s) → {sa.REGISTRY_FILE}")

    if args.promote and pairs:
        promoted = append_to_hot_allowlist(pairs)
        log(f"promoted {promoted} slug(s) → {HOT_ALLOWLIST_FILE}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
