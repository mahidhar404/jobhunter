#!/usr/bin/env python3
"""Recover posted dates from live sources (Built In page / Lever API).

Honest context: a prior mass backfill set ``date_posted_fallback`` from
``discovered_at`` / ``created_at`` (``date_posted_source=discovered_at``) for
thousands of jobs — that is NOT a website scrape. This script upgrades those
rows (and any still-missing exact ``date_posted``) where we can cheaply parse
the real listing:

  - Built In: fetch job page → schema.org datePosted or "Posted/Reposted … ago"
    → ``date_posted`` / ``date_posted_fallback``, source ``builtin_page``
  - Lever: public ``api.lever.co/v0/postings/{slug}/{id}`` ``createdAt``
    → exact ``date_posted``, source ``lever_api``

Does not fill forms, never solves CAPTCHA, never submits. Writes via
``jobs_lock``. Cap concurrency; Built In uses scrape_builtin adaptive pacing.

Usage:
  .venv/bin/python scripts/recover_posted_dates_from_sources.py --dry-run --limit 20
  .venv/bin/python scripts/recover_posted_dates_from_sources.py --sources builtin,lever --limit 100
  .venv/bin/python scripts/recover_posted_dates_from_sources.py --sources lever   # API-only, fast
  .venv/bin/python scripts/recover_posted_dates_from_sources.py --sources builtin --limit 200
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT / "logs"
SUMMARY_PATH = LOGS_DIR / "recover_posted_dates_from_sources_summary.json"

sys.path.insert(0, str(ROOT / "scripts"))
from jobs_lock import locked_jobs_for_read, locked_jobs_for_write  # noqa: E402
from posted_date import apply_posted_dates, extract_date_posted  # noqa: E402

SKIP_STATUSES = {"deleted", "tombstoned"}
LEVER_RE = re.compile(r"jobs\.lever\.co/([^/]+)/([0-9a-f-]+)", re.I)
BUILTIN_JOB_RE = re.compile(r"builtin\.com/job/", re.I)


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _urls(job: dict) -> list[str]:
    out: list[str] = []
    for u in (
        job.get("job_url"),
        job.get("source_url"),
        job.get("apply_url"),
        job.get("job_url_direct"),
    ):
        if u:
            out.append(str(u))
    for u in job.get("alternate_urls") or []:
        if u:
            out.append(str(u))
    return out


def builtin_detail_url(job: dict) -> str | None:
    for url in _urls(job):
        if BUILTIN_JOB_RE.search(url):
            return url.split("?", 1)[0]
    return None


def lever_slug_id(job: dict) -> tuple[str, str] | None:
    for url in _urls(job):
        m = LEVER_RE.search(url)
        if m:
            return m.group(1), m.group(2)
    return None


def needs_source_recovery(job: dict) -> bool:
    """Missing exact date, or only discovery-day fallback — upgradeable."""
    if job.get("status") in SKIP_STATUSES:
        return False
    if str(job.get("date_posted") or "").strip():
        return False
    src = str(job.get("date_posted_source") or "").strip()
    fb = str(job.get("date_posted_fallback") or "").strip()
    if not fb:
        return True
    return src == "discovered_at" or src == ""


def classify_target(job: dict, wanted: set[str]) -> dict | None:
    if not needs_source_recovery(job):
        return None
    if "lever" in wanted:
        lid = lever_slug_id(job)
        if lid:
            return {
                "id": job["id"],
                "kind": "lever",
                "slug": lid[0],
                "posting_id": lid[1],
                "company": job.get("company") or "",
            }
    if "builtin" in wanted:
        url = builtin_detail_url(job)
        if url:
            return {
                "id": job["id"],
                "kind": "builtin",
                "url": url,
                "company": job.get("company") or "",
            }
    return None


def collect_targets(wanted: set[str], *, limit: int, ids: set[str] | None) -> list[dict]:
    with locked_jobs_for_read() as data:
        jobs = data.get("jobs") or []
    targets: list[dict] = []
    for job in jobs:
        if ids is not None and job.get("id") not in ids:
            continue
        t = classify_target(job, wanted)
        if t:
            targets.append(t)
            if limit and len(targets) >= limit:
                break
    return targets


def lever_created_at(slug: str, posting_id: str) -> str | None:
    """Exact YYYY-MM-DD from Lever public API, or None."""
    from scrape_ats import TransientFetchError, _lever_date_posted, fetch_json

    url = f"https://api.lever.co/v0/postings/{slug}/{posting_id}?mode=json"
    try:
        data = fetch_json(url)
    except TransientFetchError:
        return None
    if not isinstance(data, dict):
        return None
    return _lever_date_posted(data)


def recover_lever(target: dict) -> dict[str, Any]:
    exact = lever_created_at(target["slug"], target["posting_id"])
    if not exact:
        return {"id": target["id"], "kind": "lever", "outcome": "no_date"}
    return {
        "id": target["id"],
        "kind": "lever",
        "outcome": "exact",
        "exact": exact,
        "approx": None,
        "source": "lever_api",
    }


def recover_builtin(target: dict) -> dict[str, Any]:
    import scrape_builtin

    html = scrape_builtin.fetch_html(target["url"])
    if not html:
        return {"id": target["id"], "kind": "builtin", "outcome": "fetch_failed"}
    exact, approx = extract_date_posted(html)
    if not exact and not approx:
        return {"id": target["id"], "kind": "builtin", "outcome": "no_date"}
    return {
        "id": target["id"],
        "kind": "builtin",
        "outcome": "exact" if exact else "approx",
        "exact": exact,
        "approx": approx if not exact else None,
        "source": "builtin_page",
    }


def commit_recovery(result: dict) -> bool:
    job_id = result["id"]
    exact = result.get("exact")
    approx = result.get("approx")
    source = result.get("source")
    if not exact and not approx:
        return False
    with locked_jobs_for_write() as data:
        for job in data.get("jobs") or []:
            if job.get("id") != job_id:
                continue
            if job.get("status") in SKIP_STATUSES:
                return False
            if str(job.get("date_posted") or "").strip():
                return False
            return apply_posted_dates(job, exact, approx, source=source)
    return False


def remaining_upgradeable(wanted: set[str]) -> dict[str, int]:
    with locked_jobs_for_read() as data:
        jobs = data.get("jobs") or []
    c: Counter[str] = Counter()
    for job in jobs:
        t = classify_target(job, wanted)
        if t:
            c[t["kind"]] += 1
    return dict(c)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--limit", type=int, default=0, help="Max jobs to attempt (0=all matching)"
    )
    parser.add_argument(
        "--sources",
        default="builtin,lever",
        help="Comma list: builtin,lever (default both)",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=4,
        help="Parallel Lever API workers (Built In stays sequential)",
    )
    parser.add_argument(
        "--id",
        action="append",
        dest="ids",
        metavar="JOB_ID",
        help="Only these job ids (repeatable)",
    )
    parser.add_argument(
        "--builtin-cap",
        type=int,
        default=0,
        help="Optional max Built In fetches this run (0=no extra cap)",
    )
    args = parser.parse_args()

    wanted = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
    unknown = wanted - {"builtin", "lever"}
    if unknown:
        log(f"unknown sources: {sorted(unknown)}")
        return 2
    if not wanted:
        log("no sources selected")
        return 2

    id_set = set(args.ids) if args.ids else None
    targets = collect_targets(wanted, limit=args.limit, ids=id_set)
    if args.builtin_cap and args.builtin_cap > 0:
        bi = [t for t in targets if t["kind"] == "builtin"][: args.builtin_cap]
        lv = [t for t in targets if t["kind"] == "lever"]
        targets = lv + bi

    by_kind = Counter(t["kind"] for t in targets)
    log(
        f"targets: {len(targets)} {dict(by_kind)} "
        f"({'dry-run' if args.dry_run else 'write'})"
    )
    if not targets:
        return 0

    outcomes: Counter[str] = Counter()
    recovered_site = 0
    left_discovered = 0
    errors = 0
    samples: list[dict] = []

    lever_targets = [t for t in targets if t["kind"] == "lever"]
    builtin_targets = [t for t in targets if t["kind"] == "builtin"]

    # --- Lever (API, concurrent) ---
    lever_results: list[dict] = []
    if lever_targets:
        workers = max(1, min(args.concurrency, 8))
        log(f"Lever: {len(lever_targets)} via API (workers={workers})")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(recover_lever, t): t for t in lever_targets}
            for i, fut in enumerate(as_completed(futs), 1):
                try:
                    result = fut.result()
                except Exception as exc:  # noqa: BLE001 — report & continue
                    tid = futs[fut]["id"]
                    result = {"id": tid, "kind": "lever", "outcome": "error", "error": str(exc)}
                lever_results.append(result)
                if i % 25 == 0 or i == len(lever_targets):
                    log(f"  lever progress {i}/{len(lever_targets)}")
                # light pacing so we don't burst the public API
                if i % workers == 0:
                    time.sleep(0.15)

    # --- Built In (sequential + adaptive sleep); commit as we go ---
    builtin_results: list[dict] = []
    if builtin_targets:
        import scrape_builtin

        log(f"Built In: {len(builtin_targets)} via page fetch (sequential)")
        for i, target in enumerate(builtin_targets, 1):
            if i > 1:
                scrape_builtin.adaptive_sleep()
            try:
                result = recover_builtin(target)
            except Exception as exc:  # noqa: BLE001
                result = {
                    "id": target["id"],
                    "kind": "builtin",
                    "outcome": "error",
                    "error": str(exc),
                }
            # Persist immediately so an interrupt keeps already-fetched dates.
            if not args.dry_run and result.get("outcome") in ("exact", "approx"):
                if commit_recovery(result):
                    result["committed"] = True
                else:
                    result["committed"] = False
            builtin_results.append(result)
            kind = result.get("outcome")
            val = result.get("exact") or result.get("approx")
            log(f"  [{i}/{len(builtin_targets)}] {target['id']}: {kind} {val or ''}".rstrip())

    all_results = lever_results + builtin_results

    for result in all_results:
        oc = result.get("outcome") or "unknown"
        outcomes[f"{result.get('kind')}:{oc}"] += 1
        if oc in ("exact", "approx"):
            if args.dry_run:
                outcomes[f"{result['kind']}:would_write"] += 1
                recovered_site += 1
                if len(samples) < 8:
                    samples.append(
                        {
                            "id": result["id"],
                            "kind": result["kind"],
                            "exact": result.get("exact"),
                            "approx": result.get("approx"),
                            "source": result.get("source"),
                        }
                    )
            else:
                # Built In already committed in-loop; Lever (and any missed) here.
                already = result.get("committed")
                ok = already if already is not None else commit_recovery(result)
                if ok:
                    outcomes[f"{result['kind']}:written"] += 1
                    recovered_site += 1
                    if len(samples) < 8:
                        samples.append(
                            {
                                "id": result["id"],
                                "kind": result["kind"],
                                "exact": result.get("exact"),
                                "approx": result.get("approx"),
                                "source": result.get("source"),
                            }
                        )
                else:
                    outcomes[f"{result['kind']}:skipped_changed"] += 1
        elif oc in ("fetch_failed", "error"):
            errors += 1
        elif oc == "no_date":
            left_discovered += 1

    rem = remaining_upgradeable(wanted)
    summary = {
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": args.dry_run,
        "attempted": len(all_results),
        "by_kind_attempted": dict(by_kind),
        "recovered_from_site": recovered_site,
        "left_no_date_on_page": left_discovered,
        "errors": errors,
        "outcomes": dict(outcomes),
        "still_upgradeable": rem,
        "samples": samples,
        "note": (
            "Prior mass fill used discovered_at → date_posted_fallback; "
            "this run scrapes Built In pages / Lever API only where targeted."
        ),
    }
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n")
    log(f"done attempted={summary['attempted']} recovered={recovered_site} "
        f"no_date={left_discovered} errors={errors}")
    log(f"still upgradeable: {rem}")
    log(f"wrote {SUMMARY_PATH}")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
