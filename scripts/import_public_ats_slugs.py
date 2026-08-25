#!/usr/bin/env python3
"""Import public ATS slug directories into ats_companies.json (P0 coverage).

Free sources (default):
  - LastRound AI ATS Company Directory on DataHub (~9,935 GH/Lever/Ashby)
    CSV: ats_vendor, company_name, board_slug, last_crawled
  - elliottdehn/open-jobs ``contributed-slugs.txt`` (``ats,slug`` lines, CC0)
  - optional: open-jobs ``slugs.json`` (large multi-ATS; opt-in)

Paid RapidAPI / Fantastic.jobs is NEVER default — requires ``--allow-paid``.

Workflow:
  1. Snapshot current registry → ``logs/ats_hot_allowlist.json`` (once) so HOT
     Discover can keep fetching the pre-expansion baseline + URL seeds.
  2. Collect candidate (platform, slug) pairs from chosen sources.
  3. Dedupe vs existing registry; skip already-known.
  4. Optional ``--probe`` against live board APIs (gentle concurrency).
     - live → commit candidate
     - 404/ghost → drop (do NOT write tried_and_failed for directory ghosts)
     - 429/transient → queue for retry (never blacklist)
  5. If a probed-live slug was wrongly in tried_and_failed, remove it.

Examples:
  .venv/bin/python3 scripts/import_public_ats_slugs.py --dry-run
  .venv/bin/python3 scripts/import_public_ats_slugs.py --sources lastround \\
      --platforms greenhouse lever ashby --probe --workers 6 --commit
  .venv/bin/python3 scripts/import_public_ats_slugs.py --sources lastround,openjobs_contributed \\
      --probe --max-new 500 --commit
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

# Platforms we can actually board-scrape today (matches scrape_ats.SLUG_PATTERNS).
SUPPORTED = frozenset(sa.SLUG_PATTERNS.keys())
# LastRound only publishes these three.
LASTROUND_PLATFORMS = frozenset({"greenhouse", "lever", "ashby"})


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
            ats: sorted(set(registry.get(ats) or []))
            for ats in sorted(SUPPORTED)
        },
    }
    HOT_ALLOWLIST_FILE.write_text(json.dumps(payload, indent=2) + "\n")
    log(f"wrote HOT allowlist baseline → {HOT_ALLOWLIST_FILE}")


def load_lastround(path: Path | None) -> list[tuple[str, str, str]]:
    """Return (platform, slug, source_tag) from LastRound CSV."""
    if path:
        raw = path.read_bytes()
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
        # Skip Workday/etc. we do not board-scrape
        out.append((plat, slug, "openjobs_contributed"))
    return out


def load_openjobs_slugs_json(path: Path | None) -> list[tuple[str, str, str]]:
    if path:
        data = json.loads(path.read_text(encoding="utf-8"))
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
        help="Comma list: lastround, openjobs_contributed, openjobs_slugs_json",
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=None,
        help=f"Limit platforms (default: all supported). Choices: {sorted(SUPPORTED)}",
    )
    parser.add_argument("--lastround-csv", type=Path, default=None)
    parser.add_argument("--openjobs-contributed", type=Path, default=None)
    parser.add_argument("--openjobs-slugs-json", type=Path, default=None)
    parser.add_argument("--probe", action="store_true", help="Validate via live board API")
    parser.add_argument("--workers", type=int, default=4, help="Probe concurrency (gentle)")
    parser.add_argument("--max-new", type=int, default=0, help="Cap new commits (0=unlimited)")
    parser.add_argument("--dry-run", action="store_true", help="Report only; no writes")
    parser.add_argument("--commit", action="store_true", help="Write ats_companies.json")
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

    if args.include_paid_fantastic and not args.allow_paid:
        raise SystemExit(
            "Fantastic.jobs / RapidAPI is paid. Pass --allow-paid only after Yogesh "
            "approves spend. Default path stays free (LastRound + open-jobs)."
        )
    if args.include_paid_fantastic:
        raise SystemExit("Paid Fantastic.jobs ingest not implemented yet (cost gate).")

    if not args.dry_run and not args.commit:
        raise SystemExit("Pass --dry-run or --commit (refusing accidental no-op).")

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
        candidates.extend(load_lastround(args.lastround_csv))
    if "openjobs_contributed" in sources:
        candidates.extend(load_openjobs_contributed(args.openjobs_contributed))
    if "openjobs_slugs_json" in sources:
        candidates.extend(load_openjobs_slugs_json(args.openjobs_slugs_json))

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

    known = {ats: set(registry.get(ats) or []) for ats in SUPPORTED}
    tried = {
        ats: set((registry.get("tried_and_failed") or {}).get(ats) or [])
        for ats in SUPPORTED
    }

    new_pairs = [(p, s, src) for p, s, src in unique if s not in known[p]]
    already = len(unique) - len(new_pairs)
    log(
        f"candidates={len(unique)} already_known={already} new={len(new_pairs)} "
        f"sources={sorted(sources)} platforms={sorted(platform_filter)}"
    )

    by_plat: dict[str, int] = {}
    for p, _, _ in new_pairs:
        by_plat[p] = by_plat.get(p, 0) + 1
    for p in sorted(by_plat):
        log(f"  new {p}: {by_plat[p]}")

    to_process = new_pairs
    if args.max_new and args.max_new > 0:
        to_process = new_pairs[: args.max_new]
        log(f"max-new cap: processing {len(to_process)} of {len(new_pairs)}")

    live: list[tuple[str, str, str]] = []
    ghosts = 0
    transient = 0
    resurrected = 0  # removed from tried_and_failed after live probe

    if args.probe:
        log(f"probing {len(to_process)} slug(s) workers={args.workers}")
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(probe_one, p, s): (p, s, src)
                for p, s, src in to_process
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
                if done % 50 == 0 or done == len(futs):
                    log(
                        f"  probe progress {done}/{len(futs)} "
                        f"live={len(live)} ghost={ghosts} transient={transient}"
                    )
                # Gentle pacing across the batch
                if done % 20 == 0:
                    time.sleep(0.15)
    else:
        # No probe: treat all as pending commit (caller responsibility).
        live = list(to_process)
        if args.commit:
            log("WARNING: --probe not set; committing unverified directory rows")
        else:
            log("(no --probe; dry-run counts assume all new rows are candidates)")

    log(
        f"result: live_or_commit={len(live)} ghost={ghosts} transient={transient} "
        f"resurrected_from_tried={resurrected}"
    )

    if args.dry_run:
        log("dry-run: no registry write")
        return 0

    # Persist transient queue for COLD retry
    if transient and args.probe:
        queue = []
        if PROBE_QUEUE_FILE.exists():
            try:
                queue = json.loads(PROBE_QUEUE_FILE.read_text()).get("pending") or []
            except json.JSONDecodeError:
                queue = []
        pending_keys = {(p, s) for p, s, *_ in live}
        # Re-queue only transient from this run
        # (rebuild from to_process - live - ghosts approximated via status map)
        # Simpler: append all to_process not in live and not counted only as ghost —
        # we don't have per-slug ghost set; re-probe full to_process minus live.
        live_keys = {(p, s) for p, s, _ in live}
        for p, s, src in to_process:
            if (p, s) in live_keys:
                continue
            queue.append({"ats": p, "slug": s, "source": src, "reason": "retry"})
        # Dedupe queue
        qseen: set[tuple[str, str]] = set()
        qclean = []
        for item in queue:
            key = (item.get("ats"), item.get("slug"))
            if key in qseen or key in pending_keys:
                continue
            qseen.add(key)  # type: ignore[arg-type]
            qclean.append(item)
        PROBE_QUEUE_FILE.write_text(
            json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(), "pending": qclean}, indent=2)
            + "\n"
        )
        log(f"wrote probe retry queue ({len(qclean)}) → {PROBE_QUEUE_FILE}")

    if not args.commit:
        return 0

    added = 0
    for p, s, _src in live:
        if s not in registry[p]:
            registry[p].append(s)
            added += 1
    # Write cleaned tried_and_failed (resurrections)
    taf = registry.setdefault("tried_and_failed", {})
    for ats in SUPPORTED:
        taf[ats] = sorted(tried[ats])

    for ats in SUPPORTED:
        registry[ats] = sorted(set(registry.get(ats) or []))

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
