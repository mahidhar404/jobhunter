#!/usr/bin/env python3
"""Scrape full-time AI/ML/DS/DE job postings via JobSpy.

Usage: python3 scout.py [--out PATH] [--regions us,india]

Default ``--results-per-term`` is 60 (was 40). Override via
``JOBHUNTER_SCOUT_RESULTS_PER_TERM`` or the CLI flag.

Recency: ``--hours-old N`` maps to JobSpy ``hours_old`` —
LinkedIn guest search ``f_TPR=r{N*3600}`` (N=24 → past 24 hours) and
Indeed GraphQL ``dateOnIndeed`` start ``{N}h``. Continuous lean poll
passes ``--hours-old 24``; Discover/catch-up may pass off-duration×24.

Not supported: LinkedIn "Early applicant" / Under 10 applicants
(``f_EA``). JobSpy only exposes ``easy_apply`` → ``f_AL`` (Easy Apply);
we do not set either for scout (never automate LinkedIn apply).

Hard rule: this script is **HTTP/JobSpy only**. It must never open Chrome,
Playwright, or LinkedIn CDP — lean poll and Discover scouts share that gate.
"""
import argparse
import gc
import json
import multiprocessing
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

# Fail closed if someone wires a browser stack into scout by mistake.
for _blocked in ("playwright", "selenium"):
    if _blocked in sys.modules:
        raise SystemExit(f"scout.py refuses browser module {_blocked!r} (JobSpy HTTP only)")

from jobspy import scrape_jobs

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_filters import enabled_regions_from_env, normalize_regions  # noqa: E402
from known_job_urls import listing_is_known, load_skip_urls_file  # noqa: E402
from apply_urls import normalize_url  # noqa: E402
from scout_paging import install_jobspy_paging_fixes  # noqa: E402

install_jobspy_paging_fixes()

# Never inherit CDP opt-in into JobSpy guest scrapes.
os.environ["LINKEDIN_ALLOW_CDP"] = "0"

# JobSpy query params per enabled region. Keep in sync with
# discovery_filters region ids. LinkedIn India is brittle/low-priority
# (guest scrape often blocked); the Easy-Apply skip is JobSpy's default
# behavior and is preserved (we never automate LinkedIn apply).
REGION_QUERY = {
    "us": {"location": "United States", "country_indeed": "USA"},
    "india": {"location": "India", "country_indeed": "india"},
}


def log(msg: str, *, err: bool = False) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", file=sys.stderr if err else sys.stdout, flush=True)

SEARCH_TERMS = [
    "machine learning engineer",
    "ai engineer",
    "data scientist",
    "data engineer",
    "mlops engineer",
    "applied scientist",
    "computer vision engineer",
    "nlp engineer",
    "research engineer",
    "generative ai engineer",
    "llm engineer",
    "analytics engineer",
    "ai research scientist",
    "ml platform engineer",
    # No "staff …" — discovery_filters management_track prunes Staff+ titles.
    "applied machine learning",
]

DEFAULT_RESULTS_PER_TERM = 60

# Scraped one site at a time (not a single combined site_name=[...] call) -
# a combined call was observed to hang indefinitely on Indeed while LinkedIn
# scraping ran fine. Each call also gets its own hard timeout so one stuck
# term/site is skipped instead of hanging the whole run.
#
# Each site-call runs in a child PROCESS, not a thread: jobspy calls have
# been observed hanging past future.result(timeout=...) and threads can
# neither be killed nor abandoned (the ThreadPoolExecutor shutdown would
# block forever on the still-running worker, poisoning its slot for every
# later term). terminate() reaps a hung child for real.
SITES = ["indeed", "linkedin"]  # zip_recruiter/glassdoor dropped: reliably 403/400 without proxies
PER_CALL_TIMEOUT_S = 90


def _cell_bool(value) -> bool:
    """True only for an explicit JobSpy/pandas truthy flag. NaN is false."""
    if value is True:
        return True
    if value is False or value is None:
        return False
    try:
        import pandas as pd

        if pd.isna(value):
            return False
    except Exception:
        pass
    return str(value).strip().lower() in ("1", "true", "yes")


def _cell_str(value) -> str | None:
    """Coerce a JobSpy/pandas cell to str, mapping NaN/NaT/nullish → None."""
    if value is None:
        return None
    try:
        # pandas NA / NaT / float nan — avoid str(nan) == "nan" in listings JSON.
        import pandas as pd

        if pd.isna(value):
            return None
    except Exception:
        pass
    text = str(value).strip()
    if not text or text.lower() in ("nan", "nat", "none", "null"):
        return None
    return text


def scrape_one(
    site: str,
    term: str,
    results_wanted: int,
    *,
    region: str = "us",
    hours_old: int | None = None,
    linkedin_fetch_description: bool | None = None,
):
    q = REGION_QUERY.get(region, REGION_QUERY["us"])
    fetch_desc = (
        bool(linkedin_fetch_description)
        if linkedin_fetch_description is not None
        else (site == "linkedin")
    )
    kwargs = dict(
        site_name=[site],
        search_term=term,
        location=q["location"],
        results_wanted=results_wanted,
        job_type="fulltime",
        country_indeed=q["country_indeed"],
        linkedin_fetch_description=fetch_desc,
    )
    if hours_old:
        kwargs["hours_old"] = int(hours_old)
    return scrape_jobs(**kwargs)


def _scrape_one_child(
    site, term, results_wanted, out_queue, *, region, hours_old, linkedin_fetch_description,
):
    """Child-process target: scrape and pass rows back as plain JSON dicts
    (the pandas DataFrame itself must not cross the pipe)."""
    try:
        df = scrape_one(
            site,
            term,
            results_wanted,
            region=region,
            hours_old=hours_old,
            linkedin_fetch_description=linkedin_fetch_description,
        )
        out_queue.put({"rows": df.to_dict(orient="records")})
    except BaseException as exc:
        out_queue.put({"error": f"{type(exc).__name__}: {exc}"})


_MP_CTX = multiprocessing.get_context("spawn")


def _reap_child(proc) -> None:
    """Hard-stop a child: terminate(), then kill() if it ignores that."""
    proc.terminate()
    proc.join(timeout=5)
    if proc.is_alive():
        proc.kill()
        proc.join(timeout=5)


def collect_child_result(
    site: str, term: str, region: str, proc, q
) -> list[dict]:
    """Wait PER_CALL_TIMEOUT_S for the child's rows; reap + raise TimeoutError otherwise.

    Threads cannot be killed or abandoned, so a hung jobspy call would wedge
    its worker slot forever and block pool shutdown at scope exit. A child
    PROCESS that misses the deadline gets terminated for real: memory is
    reclaimed, later terms are never poisoned, and process exit never blocks.
    """
    try:
        payload = q.get(timeout=PER_CALL_TIMEOUT_S)
    except Exception:
        payload = None
    if not isinstance(payload, dict):
        # No result within PER_CALL_TIMEOUT_S (or the child died silently).
        _reap_child(proc)
        raise TimeoutError(
            f"{site}/{term} [{region}] no result after {PER_CALL_TIMEOUT_S}s"
        )
    # Result arrived; give the child a moment to exit, then reap it hard.
    proc.join(timeout=10)
    if proc.is_alive():
        _reap_child(proc)
    if "error" in payload:
        raise RuntimeError(payload["error"])
    return payload.get("rows") or []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument(
        "--results-per-term",
        type=int,
        default=int(os.environ.get("JOBHUNTER_SCOUT_RESULTS_PER_TERM", DEFAULT_RESULTS_PER_TERM)),
    )
    parser.add_argument(
        "--sites", nargs="+", choices=SITES, default=None,
        help="Subset of JobSpy sites to scrape (default: all).",
    )
    parser.add_argument(
        "--regions", default=None,
        help="Comma-separated regions to query (us,india). Default: "
             "JOBHUNTER_DISCOVERY_REGIONS env / US-only.",
    )
    parser.add_argument(
        "--hours-old", type=int, default=None,
        help="JobSpy recency window in hours (adaptive Discover: days * 24).",
    )
    parser.add_argument(
        "--terms", nargs="+", default=None,
        help="Subset of search terms (default: full SEARCH_TERMS). "
             "Continuous lean poll rotates 2–4 terms per run.",
    )
    parser.add_argument(
        "--no-linkedin-description",
        action="store_true",
        help="Skip LinkedIn per-job description fetch (lean poll / peeks).",
    )
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys already in jobs.json / blocked / prior listings. "
             "JobSpy still queries aggregators (no per-URL skip inside JobSpy); "
             "known URLs are dropped before write.",
    )
    args = parser.parse_args()

    sites = list(args.sites) if args.sites else list(SITES)
    if not sites:
        raise SystemExit("no --sites selected")

    search_terms = list(args.terms) if args.terms else list(SEARCH_TERMS)
    if not search_terms:
        raise SystemExit("no --terms selected")
    linkedin_fetch_description = not bool(args.no_linkedin_description)

    regions = normalize_regions(args.regions) if args.regions else enabled_regions_from_env()
    if not regions:
        regions = ("us",)

    out_path = Path(args.out) if args.out else Path(__file__).parent.parent / "listings" / f"{date.today().isoformat()}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    skip_keys = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    if skip_keys:
        log(f"skip-urls: {len(skip_keys)} known key(s) (filter after JobSpy; cannot skip JobSpy network)")

    from scout_yield import write_scout_yield_summary

    run_start = time.monotonic()
    if args.hours_old:
        log(f"regions: {', '.join(regions)}; hours_old={args.hours_old}")
    else:
        log(f"regions: {', '.join(regions)}")
    seen_urls: set[str] = set()
    all_listings: list[dict] = []
    skipped_known = 0
    soft_fail_count = 0  # timeouts / exceptions — empty+soft-fail → exit 2
    term_stats: dict[str, dict[str, int]] = {}

    def _term_bucket(term: str) -> dict[str, int]:
        bucket = term_stats.setdefault(
            term,
            {"listing_new": 0, "skipped_known": 0, "jobspy_rows": 0, "soft_fails": 0},
        )
        return bucket
    # Seed from an existing out file so a region-gap re-run (US after an
    # India-only pass) does not clobber prior-region rows still on disk /
    # not yet merged.
    if out_path.is_file():
        try:
            prior = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            prior = None
        if isinstance(prior, list):
            for row in prior:
                if not isinstance(row, dict):
                    continue
                url = _cell_str(row.get("job_url"))
                if not url:
                    continue
                url_key = normalize_url(url) or url
                if url_key in seen_urls:
                    continue
                seen_urls.add(url_key)
                all_listings.append(row)
            if all_listings:
                log(f"seeded {len(all_listings)} existing listing(s) from {out_path.name}")
    # Both sites for one term run concurrently (previously max_workers=1
    # combined with waiting on each future immediately meant only one call
    # was ever in flight at a time regardless of pool size). Terms stay
    # sequential - a bigger jump in concurrency risks tripping site-side
    # rate limits this hasn't been tested against. Each call is a child
    # process with its own hard timeout, so at most len(sites) children
    # exist at once and none can outlive PER_CALL_TIMEOUT_S.
    for term in search_terms:
        # US then India (when enabled): separate JobSpy passes, one shared
        # in-memory list, one file write per term → no US/IN clobber.
        for region in regions:
            for site in sites:
                log(f"scraping {site}: {term} [{region}]...")
            # One child PROCESS per site; both run concurrently, terms stay
            # sequential. A hung call is terminated at its hard deadline
            # instead of poisoning a worker slot for every later term.
            pending = []
            for site in sites:
                q = _MP_CTX.Queue()
                proc = _MP_CTX.Process(
                    target=_scrape_one_child,
                    args=(site, term, args.results_per_term, q),
                    kwargs={
                        "region": region,
                        "hours_old": args.hours_old,
                        "linkedin_fetch_description": (
                            linkedin_fetch_description if site == "linkedin" else False
                        ),
                    },
                    daemon=True,
                )
                pending.append((site, proc, q))
            for _site, proc, _q in pending:
                proc.start()
            for site, proc, q in pending:
                call_site_start = time.monotonic()
                try:
                    rows = collect_child_result(site, term, region, proc, q)
                except TimeoutError:
                    soft_fail_count += 1
                    _term_bucket(term)["soft_fails"] += 1
                    log(f"warn: {site}/{term} [{region}] timed out after {PER_CALL_TIMEOUT_S}s, skipping", err=True)
                    continue
                except Exception as exc:  # one site/term failing shouldn't kill the whole run
                    soft_fail_count += 1
                    _term_bucket(term)["soft_fails"] += 1
                    log(f"warn: scrape failed for {site}/{term!r} [{region}]: {exc}", err=True)
                    continue

                added = 0
                _term_bucket(term)["jobspy_rows"] += len(rows)
                for row in rows:
                    url = _cell_str(row.get("job_url"))
                    if not url:
                        continue
                    url_key = normalize_url(url) or url
                    if url_key in seen_urls:
                        continue
                    direct = _cell_str(row.get("job_url_direct"))
                    listing = {
                        "job_url": url,
                        "job_url_direct": direct,
                    }
                    if listing_is_known(listing, skip_keys):
                        skipped_known += 1
                        _term_bucket(term)["skipped_known"] += 1
                        continue
                    seen_urls.add(url_key)
                    listing = {
                        "title": _cell_str(row.get("title")),
                        "company": _cell_str(row.get("company")),
                        "site": _cell_str(row.get("site")) or site,
                        "job_url": url,
                        "job_url_direct": direct,
                        "description": _cell_str(row.get("description")) or "",
                        "date_posted": _cell_str(row.get("date_posted")),
                        "job_type": _cell_str(row.get("job_type")),
                        "location": _cell_str(row.get("location")),
                        "search_term": term,
                    }
                    # JobSpy's easy_apply flag stays on the listing. Ingest tags
                    # it Easy Apply and keeps the row. It does not delete.
                    if _cell_bool(row.get("easy_apply")):
                        listing["easy_apply"] = True
                    all_listings.append(listing)
                    added += 1
                    _term_bucket(term)["listing_new"] += 1
                site_elapsed = time.monotonic() - call_site_start
                log(f"  got {added} new results from {site}/{term} [{region}] in {site_elapsed:.1f}s")

        # Flush to disk after each term so partial results survive a crash
        out_path.write_text(json.dumps(all_listings, indent=2, default=str))
        log(f"  flushed {len(all_listings)} total listings -> {out_path.name}")

        # Hint to reclaim DataFrames and scraper memory before next term
        gc.collect()

    if skipped_known:
        log(f"skipped {skipped_known} already-known URL(s)")
    duration_s = round(time.monotonic() - run_start, 2)
    log(f"done: {len(all_listings)} listings -> {out_path} (total {duration_s}s)")
    write_scout_yield_summary(
        out_path,
        {
            "terms_run": list(search_terms),
            "regions": list(regions),
            "sites": list(sites),
            "hours_old": int(args.hours_old) if args.hours_old else None,
            "results_per_term": int(args.results_per_term),
            "total_listing_rows": len(all_listings),
            "skipped_known_total": skipped_known,
            "soft_fail_count": soft_fail_count,
            "term_stats": term_stats,
            "duration_s": duration_s,
        },
    )
    # 0 listings after timeouts/errors is not a successful complete — exit 2
    # so discovery marks the source failed and resume will re-run it.
    # Clean empty (all known / genuinely no hits, no errors) stays exit 0.
    if not all_listings and soft_fail_count > 0:
        log(
            f"soft-fail: 0 listings after {soft_fail_count} timeout/error(s)",
            err=True,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
