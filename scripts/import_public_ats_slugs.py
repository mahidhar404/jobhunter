#!/usr/bin/env python3
"""Import public ATS slug directories into ats_companies.json (P0 coverage).

Free sources (default):
  - LastRound AI ATS Company Directory on DataHub (~9,935 GH/Lever/Ashby)
    CSV: ats_vendor, company_name, board_slug, last_crawled  (CC BY 4.0)
  - elliottdehn/open-jobs ``contributed-slugs.txt`` (``ats,slug`` lines, CC0)
  - optional: open-jobs ``slugs.json`` (large multi-ATS; opt-in; CC0)
  - optional: kalil0321/ats-scrapers ``ats-companies/*.csv`` (MIT)
  - optional: Feashliaa/job-board-aggregator ``data/*_companies.json`` (MIT)

Paid RapidAPI / Fantastic.jobs is NEVER default — requires ``--allow-paid``.

Local cache (preferred after scout):
  ``data/ats_slug_imports/`` — pass ``--cache-dir`` or rely on defaults when
  files exist so dry-runs stay offline.
  Slug-scout CSVs: ``data/ats_slug_imports/slugscout/`` (pre-verified live boards).

Workflow:
  1. Snapshot current registry → ``logs/ats_hot_allowlist.json`` (once) so HOT
     Discover can keep fetching the pre-expansion baseline + URL seeds.
  2. Collect candidate (platform, slug) pairs from chosen sources.
  3. Dedupe vs existing registry (case-insensitive); skip already-known.
  4. Optional ``--probe`` against live board APIs (gentle concurrency).
     - live → commit candidate
     - 404/ghost → drop (do NOT write tried_and_failed for directory ghosts)
     - 429/transient → queue for retry (never blacklist)
  5. If a probed-live slug was wrongly in tried_and_failed, remove it.

Examples:
  .venv/bin/python3 scripts/import_public_ats_slugs.py --dry-run
  .venv/bin/python3 scripts/import_public_ats_slugs.py --dry-run \\
      --sources lastround,openjobs_slugs_json,kalil,feashliaa --cache-dir data/ats_slug_imports
  .venv/bin/python3 scripts/import_public_ats_slugs.py --sources lastround \\
      --platforms greenhouse lever ashby --probe --workers 6 --commit
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
REGISTRY_FILE = ROOT / "ats_companies.json"
HOT_ALLOWLIST_FILE = LOGS / "ats_hot_allowlist.json"
PROBE_QUEUE_FILE = LOGS / "ats_slug_probe_queue.json"
IMPORT_LOG_FILE = LOGS / "ats_slug_import_log.json"
TIER1_FILE = LOGS / "ats_cold_tier1.json"
DEFAULT_CACHE_DIR = ROOT / "data" / "ats_slug_imports"
SLUGSCOUT_AI_CSV = "ats_slugs_AI_ML_DS_USA.csv"
SLUGSCOUT_LIVE_CSV = "ats_slugs_all_live_boards.csv"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_ats as sa  # noqa: E402

LASTROUND_CSV_URL = (
    "https://datahub.io/lastroundai-hiring-data/lastroundai-hiring-data/"
    "_r/-/ats-directory/lastroundai-ats-company-directory-2026-08.csv"
)
OPENJOBS_CONTRIBUTED_URL = (
    "https://raw.githubusercontent.com/elliottdehn/open-jobs/main/contributed-slugs.txt"
)
OPENJOBS_SLUGS_JSON_URL = (
    "https://raw.githubusercontent.com/elliottdehn/open-jobs/main/slugs.json"
)
KALIL_CSV_BASE = (
    "https://raw.githubusercontent.com/kalil0321/ats-scrapers/main/ats-companies"
)
FEASHLIAA_JSON_BASE = (
    "https://raw.githubusercontent.com/Feashliaa/job-board-aggregator/main/data"
)

# Platforms we can actually board-scrape today (matches scrape_ats.SLUG_PATTERNS).
SUPPORTED = frozenset(sa.SLUG_PATTERNS.keys())
# LastRound only publishes these three.
LASTROUND_PLATFORMS = frozenset({"greenhouse", "lever", "ashby"})
# Feashliaa publishes company JSON lists for these (subset we care about).
FEASHLIAA_FILES = {
    "greenhouse": "greenhouse_companies.json",
    "lever": "lever_companies.json",
    "ashby": "ashby_companies.json",
    "bamboohr": "bamboohr_companies.json",
}


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def _http_get(url: str, *, timeout: int = 120) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "job-hunter-agent/1.0 (ats-slug-import)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def _is_slugscout_provenance(src: str) -> bool:
    return (src or "").startswith("slugscout_")


def _normalize_platform(raw: str) -> str | None:
    p = (raw or "").strip().lower()
    aliases = {
        "gh": "greenhouse",
        "greenhous": "greenhouse",
        "boards.greenhouse.io": "greenhouse",
        "ashbyhq": "ashby",
        "smartrecruiters.com": "smartrecruiters",
    }
    p = aliases.get(p, p)
    return p if p in SUPPORTED else None


def _resolve_path(explicit: Path | None, cache_dir: Path | None, *names: str) -> Path | None:
    """Prefer explicit path, then first existing name under cache_dir."""
    if explicit is not None:
        return explicit
    if cache_dir is None:
        return None
    for name in names:
        p = cache_dir / name
        if p.exists():
            return p
    return None


def _tier1_slug_count(path: Path = TIER1_FILE) -> int:
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text())
        return sum(
            len(v)
            for v in (data.get("slugs") or {}).values()
            if isinstance(v, list)
        )
    except (OSError, json.JSONDecodeError):
        return 0


def refresh_cold_tier1_from_csv(
    *,
    csv_path: Path | None,
    cache_dir: Path | None,
) -> int:
    """Rewrite tier1 from full slugscout AI CSV (supported platforms only)."""
    from ats_cold_tier1 import slugs_from_slugscout_csv, write_cold_tier1

    old_n = _tier1_slug_count()
    resolved = _resolve_path(
        csv_path,
        cache_dir,
        "slugscout/ats_slugs_AI_ML_DS_USA.csv",
        SLUGSCOUT_AI_CSV,
    )
    if resolved is None or not resolved.exists():
        raise SystemExit(
            "tier1 refresh: slugscout AI CSV not found — pass --slugscout-ai-csv "
            f"or place {SLUGSCOUT_AI_CSV} under cache-dir/slugscout/"
        )
    log(f"refresh-tier1: loading full scout CSV → {resolved}")
    slugs = slugs_from_slugscout_csv(resolved)
    write_cold_tier1(slugs)
    new_n = sum(len(v) for v in slugs.values())
    log(f"refreshed tier1 cold schedule: {old_n} → {new_n} slugs → {TIER1_FILE}")
    return new_n


def snapshot_hot_allowlist(registry: dict) -> None:
    """Preserve pre-expansion baseline for HOT Discover delta-fetch."""
    LOGS.mkdir(parents=True, exist_ok=True)
    if HOT_ALLOWLIST_FILE.exists():
        return
    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Baseline registry snapshot before public-directory import. "
            "HOT fetch should use this ∪ URL-extracted seeds; COLD uses full registry."
        ),
        "slugs": {
            ats: sorted({_normalize_slug(s) for s in (registry.get(ats) or []) if s})
            for ats in sorted(SUPPORTED)
        },
    }
    HOT_ALLOWLIST_FILE.write_text(json.dumps(payload, indent=2) + "\n")
    log(f"wrote HOT allowlist baseline → {HOT_ALLOWLIST_FILE}")


def load_lastround(path: Path | None) -> list[tuple[str, str, str]]:
    """Return (platform, slug, source_tag) from LastRound CSV."""
    if path:
        raw = path.read_bytes()
        log(f"loading LastRound from cache: {path}")
    else:
        log(f"fetching LastRound CSV: {LASTROUND_CSV_URL}")
        raw = _http_get(LASTROUND_CSV_URL)
    text = raw.decode("utf-8", errors="replace")
    rows = csv.DictReader(text.splitlines())
    out: list[tuple[str, str, str]] = []
    for row in rows:
        plat = _normalize_platform(row.get("ats_vendor") or "")
        slug = _normalize_slug(row.get("board_slug") or "")
        if not plat or not slug or plat not in LASTROUND_PLATFORMS:
            continue
        out.append((plat, slug, "lastround"))
    return out


def load_openjobs_contributed(path: Path | None) -> list[tuple[str, str, str]]:
    if path:
        text = path.read_text(encoding="utf-8", errors="replace")
        log(f"loading open-jobs contributed from cache: {path}")
    else:
        log(f"fetching open-jobs contributed-slugs: {OPENJOBS_CONTRIBUTED_URL}")
        text = _http_get(OPENJOBS_CONTRIBUTED_URL).decode("utf-8", errors="replace")
    out: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "," not in line:
            continue
        ats_raw, slug_raw = line.split(",", 1)
        plat = _normalize_platform(ats_raw)
        slug = _normalize_slug(slug_raw)
        if not plat or not slug:
            continue
        out.append((plat, slug, "openjobs_contributed"))
    return out


def load_openjobs_slugs_json(path: Path | None) -> list[tuple[str, str, str]]:
    if path:
        data = json.loads(path.read_text(encoding="utf-8"))
        log(f"loading open-jobs slugs.json from cache: {path}")
    else:
        log(f"fetching open-jobs slugs.json: {OPENJOBS_SLUGS_JSON_URL}")
        data = json.loads(_http_get(OPENJOBS_SLUGS_JSON_URL).decode("utf-8"))
    ats_map = data.get("ats") if isinstance(data, dict) else None
    if not isinstance(ats_map, dict):
        raise SystemExit("open-jobs slugs.json: missing ats map")
    out: list[tuple[str, str, str]] = []
    for ats_raw, slugs in ats_map.items():
        plat = _normalize_platform(str(ats_raw))
        if not plat or not isinstance(slugs, list):
            continue
        for s in slugs:
            slug = _normalize_slug(str(s))
            if slug:
                out.append((plat, slug, "openjobs_slugs_json"))
    return out


def load_kalil(cache_dir: Path | None, platforms: set[str]) -> list[tuple[str, str, str]]:
    """Load kalil0321/ats-scrapers CSVs (name,slug,url)."""
    out: list[tuple[str, str, str]] = []
    for plat in sorted(platforms):
        if plat not in SUPPORTED:
            continue
        local = None
        if cache_dir is not None:
            cand = cache_dir / "kalil-ats-companies" / f"{plat}.csv"
            if cand.exists():
                local = cand
        if local:
            text = local.read_text(encoding="utf-8", errors="replace")
            log(f"loading kalil {plat} from cache: {local}")
        else:
            url = f"{KALIL_CSV_BASE}/{plat}.csv"
            log(f"fetching kalil CSV: {url}")
            try:
                text = _http_get(url).decode("utf-8", errors="replace")
            except Exception as exc:  # noqa: BLE001 — soft-skip missing ATS file
                log(f"  skip kalil/{plat}: {exc}")
                continue
        for row in csv.DictReader(text.splitlines()):
            slug = _normalize_slug(row.get("slug") or "")
            if not slug:
                # legacy two-column: treat url/name as slug fallback carefully
                slug = _normalize_slug(row.get("url") or "")
                if "/" in slug:
                    slug = ""
            if slug:
                out.append((plat, slug, "kalil"))
    return out


def load_feashliaa(cache_dir: Path | None, platforms: set[str]) -> list[tuple[str, str, str]]:
    """Load Feashliaa company JSON lists (plain slug arrays)."""
    out: list[tuple[str, str, str]] = []
    for plat, fname in FEASHLIAA_FILES.items():
        if plat not in platforms:
            continue
        local = None
        if cache_dir is not None:
            cand = cache_dir / "feashliaa" / fname
            if cand.exists():
                local = cand
        if local:
            data = json.loads(local.read_text(encoding="utf-8"))
            log(f"loading Feashliaa {plat} from cache: {local}")
        else:
            url = f"{FEASHLIAA_JSON_BASE}/{fname}"
            log(f"fetching Feashliaa JSON: {url}")
            data = json.loads(_http_get(url).decode("utf-8"))
        if not isinstance(data, list):
            continue
        for s in data:
            slug = _normalize_slug(str(s))
            if slug:
                out.append((plat, slug, "feashliaa"))
    return out


def load_slugscout_csv(
    path: Path | None,
    provenance: str,
    *,
    cache_dir: Path | None,
    default_filename: str,
) -> list[tuple[str, str, str]]:
    """Load slug-scout CSV (platform,slug,...). Pre-verified boards; unsupported ATS dropped."""
    if path is None and cache_dir is not None:
        cand = cache_dir / "slugscout" / default_filename
        if cand.exists():
            path = cand
    if path is None:
        raise SystemExit(
            f"slugscout CSV not found for {provenance}: pass explicit --slugscout-*-csv "
            f"or place {default_filename} under cache-dir/slugscout/"
        )
    log(f"loading slugscout from cache: {path} (provenance={provenance})")
    text = path.read_text(encoding="utf-8", errors="replace")
    rows = csv.DictReader(text.splitlines())
    out: list[tuple[str, str, str]] = []
    unsupported = 0
    for row in rows:
        slug = _normalize_slug(row.get("slug") or "")
        if not slug:
            continue
        plat = _normalize_platform(row.get("platform") or "")
        if not plat:
            unsupported += 1
            continue
        out.append((plat, slug, provenance))
    if unsupported:
        log(f"  slugscout dropped unsupported platform rows: {unsupported}")
    log(f"  slugscout loaded supported rows: {len(out)}")
    return out


def probe_one(ats: str, slug: str) -> str:
    """Return live | ghost | transient."""
    try:
        ok = sa.probe_slug(ats, slug)
        return "live" if ok else "ghost"
    except sa.TransientFetchError:
        return "transient"
    except Exception:
        return "transient"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        default="lastround,openjobs_contributed",
        help=(
            "Comma list: lastround, openjobs_contributed, openjobs_slugs_json, "
            "kalil, feashliaa, slugscout_ai, slugscout_live"
        ),
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=None,
        help=f"Limit platforms (default: all supported). Choices: {sorted(SUPPORTED)}",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help=f"Local scout cache (default if present: {DEFAULT_CACHE_DIR})",
    )
    parser.add_argument("--lastround-csv", type=Path, default=None)
    parser.add_argument("--openjobs-contributed", type=Path, default=None)
    parser.add_argument("--openjobs-slugs-json", type=Path, default=None)
    parser.add_argument("--slugscout-ai-csv", type=Path, default=None)
    parser.add_argument("--slugscout-live-csv", type=Path, default=None)
    parser.add_argument("--probe", action="store_true", help="Validate via live board API")
    parser.add_argument("--workers", type=int, default=4, help="Probe concurrency (gentle)")
    parser.add_argument("--max-new", type=int, default=0, help="Cap new commits (0=unlimited)")
    parser.add_argument("--dry-run", action="store_true", help="Report only; no writes")
    parser.add_argument("--commit", action="store_true", help="Write ats_companies.json")
    parser.add_argument(
        "--snapshot-only",
        action="store_true",
        help="Only write logs/ats_hot_allowlist.json from current registry (if missing), then exit",
    )
    parser.add_argument(
        "--refresh-tier1",
        action="store_true",
        help=(
            "Rewrite logs/ats_cold_tier1.json from full slugscout AI CSV "
            "(supported platforms only; does not shrink from NEW-only import batches)"
        ),
    )
    parser.add_argument(
        "--allow-paid",
        action="store_true",
        help="Required to enable any paid RapidAPI path (none implemented yet)",
    )
    parser.add_argument(
        "--include-paid-fantastic",
        action="store_true",
        help="Placeholder: refused unless --allow-paid (Yogesh must approve spend)",
    )
    args = parser.parse_args()

    if args.snapshot_only:
        registry = sa.load_registry()
        if HOT_ALLOWLIST_FILE.exists():
            log(f"HOT allowlist already present → {HOT_ALLOWLIST_FILE}")
            return 0
        snapshot_hot_allowlist(registry)
        if not HOT_ALLOWLIST_FILE.exists():
            raise SystemExit(f"failed to write {HOT_ALLOWLIST_FILE}")
        log(f"snapshot-only done → {HOT_ALLOWLIST_FILE}")
        return 0

    if args.include_paid_fantastic and not args.allow_paid:
        raise SystemExit(
            "Fantastic.jobs / RapidAPI is paid. Pass --allow-paid only after Yogesh "
            "approves spend. Default path stays free (LastRound + open-jobs + kalil + Feashliaa)."
        )
    if args.include_paid_fantastic:
        raise SystemExit("Paid Fantastic.jobs ingest not implemented yet (cost gate).")

    if (
        not args.dry_run
        and not args.commit
        and not args.snapshot_only
        and not args.refresh_tier1
    ):
        raise SystemExit(
            "Pass --dry-run, --commit, --snapshot-only, or --refresh-tier1 "
            "(refusing accidental no-op)."
        )

    cache_dir = args.cache_dir
    if cache_dir is None and DEFAULT_CACHE_DIR.is_dir():
        cache_dir = DEFAULT_CACHE_DIR
    if cache_dir is not None:
        cache_dir = cache_dir.resolve()
        log(f"cache-dir: {cache_dir}")

    if args.refresh_tier1:
        refresh_cold_tier1_from_csv(
            csv_path=args.slugscout_ai_csv,
            cache_dir=cache_dir,
        )
        if not args.dry_run and not args.commit:
            return 0

    sources = {s.strip() for s in args.sources.split(",") if s.strip()}
    platform_filter = set(args.platforms) if args.platforms else set(SUPPORTED)
    for p in platform_filter:
        if p not in SUPPORTED:
            raise SystemExit(f"unsupported platform: {p}")

    registry = sa.load_registry()
    if not args.dry_run:
        snapshot_hot_allowlist(registry)

    candidates: list[tuple[str, str, str]] = []
    if "lastround" in sources:
        path = _resolve_path(
            args.lastround_csv,
            cache_dir,
            "lastroundai-ats-company-directory-2026-08.csv",
        )
        candidates.extend(load_lastround(path))
    if "openjobs_contributed" in sources:
        path = _resolve_path(
            args.openjobs_contributed,
            cache_dir,
            "open-jobs-contributed-slugs.txt",
        )
        candidates.extend(load_openjobs_contributed(path))
    if "openjobs_slugs_json" in sources:
        path = _resolve_path(
            args.openjobs_slugs_json,
            cache_dir,
            "open-jobs-slugs.json",
        )
        candidates.extend(load_openjobs_slugs_json(path))
    if "kalil" in sources:
        candidates.extend(load_kalil(cache_dir, platform_filter))
    if "feashliaa" in sources:
        candidates.extend(load_feashliaa(cache_dir, platform_filter))
    if "slugscout_ai" in sources:
        candidates.extend(
            load_slugscout_csv(
                args.slugscout_ai_csv,
                "slugscout_ai_ml_ds",
                cache_dir=cache_dir,
                default_filename=SLUGSCOUT_AI_CSV,
            )
        )
    if "slugscout_live" in sources:
        candidates.extend(
            load_slugscout_csv(
                args.slugscout_live_csv,
                "slugscout_live",
                cache_dir=cache_dir,
                default_filename=SLUGSCOUT_LIVE_CSV,
            )
        )

    # Dedupe candidates; keep first source tag
    seen: set[tuple[str, str]] = set()
    unique: list[tuple[str, str, str]] = []
    for plat, slug, src in candidates:
        if plat not in platform_filter:
            continue
        key = (plat, slug)
        if key in seen:
            continue
        seen.add(key)
        unique.append((plat, slug, src))

    known = {
        ats: {_normalize_slug(s) for s in (registry.get(ats) or []) if s}
        for ats in SUPPORTED
    }
    tried = {
        ats: {_normalize_slug(s) for s in ((registry.get("tried_and_failed") or {}).get(ats) or []) if s}
        for ats in SUPPORTED
    }

    new_pairs = [(p, s, src) for p, s, src in unique if s not in known[p]]
    already = len(unique) - len(new_pairs)
    in_failed = sum(1 for p, s, _ in new_pairs if s in tried[p])
    new_excl_failed = [(p, s, src) for p, s, src in new_pairs if s not in tried[p]]
    log(
        f"candidates={len(unique)} already_known={already} new={len(new_pairs)} "
        f"new_excl_tried_and_failed={len(new_excl_failed)} overlap_tried_and_failed={in_failed} "
        f"sources={sorted(sources)} platforms={sorted(platform_filter)}"
    )

    by_plat: dict[str, dict[str, int]] = {}
    for p, s, _ in new_pairs:
        bucket = by_plat.setdefault(p, {"new": 0, "in_failed": 0})
        bucket["new"] += 1
        if s in tried[p]:
            bucket["in_failed"] += 1
    for p in sorted(by_plat):
        b = by_plat[p]
        log(
            f"  new {p}: {b['new']} "
            f"(excl_failed={b['new'] - b['in_failed']}, in_failed={b['in_failed']})"
        )

    to_process = new_pairs
    if args.max_new and args.max_new > 0:
        to_process = new_pairs[: args.max_new]
        log(f"max-new cap: processing {len(to_process)} of {len(new_pairs)}")

    live: list[tuple[str, str, str]] = []
    ghosts = 0
    transient = 0
    transient_pairs: list[tuple[str, str, str]] = []
    resurrected = 0  # removed from tried_and_failed after live probe

    slugscout_trusted = [(p, s, src) for p, s, src in to_process if _is_slugscout_provenance(src)]
    to_probe = [(p, s, src) for p, s, src in to_process if not _is_slugscout_provenance(src)]
    if slugscout_trusted:
        log(f"slugscout pre-verified: {len(slugscout_trusted)} row(s) skip probe")

    if args.probe:
        log(f"probing {len(to_probe)} slug(s) workers={args.workers}")
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(probe_one, p, s): (p, s, src)
                for p, s, src in to_probe
            }
            done = 0
            for fut in as_completed(futs):
                p, s, src = futs[fut]
                status = fut.result()
                done += 1
                if status == "live":
                    live.append((p, s, src))
                    if s in tried[p]:
                        tried[p].discard(s)
                        resurrected += 1
                elif status == "ghost":
                    ghosts += 1
                else:
                    transient += 1
                    transient_pairs.append((p, s, src))
                if done % 50 == 0 or done == len(futs):
                    log(
                        f"  probe progress {done}/{len(futs)} "
                        f"live={len(live)} ghost={ghosts} transient={transient}"
                    )
                # Gentle pacing across the batch
                if done % 20 == 0:
                    time.sleep(0.15)
        live = slugscout_trusted + live
    else:
        # No probe: treat all as pending commit (caller responsibility).
        live = list(to_process)
        all_slugscout = bool(to_process) and all(
            _is_slugscout_provenance(src) for _, _, src in to_process
        )
        if args.commit and not all_slugscout:
            raise SystemExit(
                "refusing --commit without --probe for non-slugscout sources"
            )
        elif args.commit and all_slugscout:
            log("commit: slugscout provenance only — pre-verified, probe skipped")
        else:
            log("(no --probe; dry-run counts assume all new rows are candidates)")

    log(
        f"result: live_or_commit={len(live)} ghost={ghosts} transient={transient} "
        f"resurrected_from_tried={resurrected}"
    )

    if args.dry_run:
        log("dry-run: no registry write")
        # Tier1 schedule = full scout AI/ML CSV (not "NEW this run"). Never
        # shrink an existing file from a partial dry-run mid-commit.
        if "slugscout_ai" in sources and not args.refresh_tier1:
            from ats_cold_tier1 import ensure_cold_tier1_file, write_cold_tier1, slugs_from_slugscout_csv

            if TIER1_FILE.exists():
                log(
                    f"tier1 cold schedule already present ({_tier1_slug_count()} slugs) "
                    f"→ {TIER1_FILE} (pass --refresh-tier1 to rewrite from CSV)"
                )
            else:
                csv_path = _resolve_path(
                    getattr(args, "slugscout_ai_csv", None),
                    cache_dir,
                    "slugscout/ats_slugs_AI_ML_DS_USA.csv",
                    SLUGSCOUT_AI_CSV,
                )
                if csv_path and csv_path.exists():
                    write_cold_tier1(slugs_from_slugscout_csv(csv_path))
                else:
                    ensure_cold_tier1_file()
                log(f"wrote tier1 cold schedule ({_tier1_slug_count()} slugs) → {TIER1_FILE}")
        return 0

    # Persist transient queue for COLD retry (429/5xx/timeouts only — not ghosts)
    if transient_pairs and args.probe:
        queue = []
        if PROBE_QUEUE_FILE.exists():
            try:
                queue = json.loads(PROBE_QUEUE_FILE.read_text()).get("pending") or []
            except json.JSONDecodeError:
                queue = []
        live_keys = {(p, s) for p, s, _ in live}
        for p, s, src in transient_pairs:
            if (p, s) in live_keys:
                continue
            queue.append(
                {"ats": p, "slug": s, "source": src, "reason": "transient"}
            )
        # Dedupe queue
        qseen: set[tuple[str, str]] = set()
        qclean = []
        for item in queue:
            key = (item.get("ats"), item.get("slug"))
            if key in qseen or key in live_keys:
                continue
            qseen.add(key)  # type: ignore[arg-type]
            qclean.append(item)
        PROBE_QUEUE_FILE.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "pending": qclean,
                },
                indent=2,
            )
            + "\n"
        )
        log(f"wrote probe retry queue ({len(qclean)}) → {PROBE_QUEUE_FILE}")

    if not args.commit:
        return 0

    added = 0
    for p, s, _src in live:
        # store normalized lowercase for consistency
        existing = {_normalize_slug(x) for x in (registry.get(p) or [])}
        if s not in existing:
            registry.setdefault(p, []).append(s)
            added += 1
    # Write cleaned tried_and_failed (resurrections)
    taf = registry.setdefault("tried_and_failed", {})
    for ats in SUPPORTED:
        taf[ats] = sorted(tried[ats])

    for ats in SUPPORTED:
        registry[ats] = sorted({_normalize_slug(s) for s in (registry.get(ats) or []) if s})

    sa.save_registry(registry)
    log(f"committed {added} new slug(s) → {REGISTRY_FILE}")

    IMPORT_LOG_FILE.write_text(
        json.dumps(
            {
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "sources": sorted(sources),
                "platforms": sorted(platform_filter),
                "probed": bool(args.probe),
                "candidates": len(unique),
                "new_seen": len(new_pairs),
                "new_excl_tried_and_failed": len(new_excl_failed),
                "committed": added,
                "ghosts": ghosts,
                "transient": transient,
                "resurrected": resurrected,
            },
            indent=2,
        )
        + "\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
