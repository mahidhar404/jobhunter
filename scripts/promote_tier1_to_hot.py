#!/usr/bin/env python3
"""Promote tier1 COLD slugs missing from the HOT allowlist.

Reads logs/ats_cold_tier1.json and logs/ats_hot_allowlist.json, finds slugs
present in tier1 but not HOT, and appends them via ats_hot_allowlist_promote.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
TIER1_FILE = LOGS / "ats_cold_tier1.json"
HOT_ALLOWLIST = LOGS / "ats_hot_allowlist.json"

DEFAULT_PLATFORMS = [
    "greenhouse",
    "lever",
    "ashby",
    "smartrecruiters",
    "workable",
    "rippling",
    "breezy",
    "bamboohr",
    "teamtailor",
    "jazzhr",
    "pinpoint",
    "recruitee",
    "personio",
]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ats_hot_allowlist_promote as promote  # noqa: E402


def _load_slug_sets(path: Path) -> dict[str, set[str]]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    slugs = data.get("slugs") if isinstance(data, dict) else None
    if not isinstance(slugs, dict):
        return {}
    out: dict[str, set[str]] = {}
    for plat, rows in slugs.items():
        if not isinstance(rows, list):
            continue
        out[str(plat).strip().lower()] = {
            str(s).strip().lower() for s in rows if str(s).strip()
        }
    return out


def find_missing_pairs(
    tier1: dict[str, set[str]],
    hot: dict[str, set[str]],
    platforms: list[str],
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for plat in platforms:
        for slug in sorted(tier1.get(plat, set()) - hot.get(plat, set())):
            pairs.append((plat, slug))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Promote tier1 slugs missing from HOT allowlist.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print summary only; do not write allowlist.",
    )
    parser.add_argument(
        "--max-slugs",
        type=int,
        default=500,
        help="Maximum slugs to promote (default: 500).",
    )
    parser.add_argument(
        "--platforms",
        default=",".join(DEFAULT_PLATFORMS),
        help="Comma-separated platform priority list.",
    )
    args = parser.parse_args()

    platforms = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]
    tier1 = _load_slug_sets(TIER1_FILE)
    hot = _load_slug_sets(HOT_ALLOWLIST)
    missing = find_missing_pairs(tier1, hot, platforms)
    if args.max_slugs > 0:
        missing = missing[: args.max_slugs]

    tier1_total = sum(len(v) for v in tier1.values())
    hot_total = sum(len(v) for v in hot.values())
    overlap = sum(
        len(tier1.get(p, set()) & hot.get(p, set())) for p in set(tier1) | set(hot)
    )

    print(
        f"tier1={tier1_total} hot={hot_total} overlap={overlap} "
        f"missing_selected={len(missing)} dry_run={args.dry_run}",
        flush=True,
    )

    if args.dry_run or not missing:
        by_plat: dict[str, int] = {}
        for plat, _slug in missing:
            by_plat[plat] = by_plat.get(plat, 0) + 1
        for plat in platforms:
            if plat in by_plat:
                print(f"  would promote {plat}: {by_plat[plat]}", flush=True)
        return 0

    added = promote.promote_slugs(missing)
    print(f"promoted {len(added)} slug(s) → {promote.ALLOWLIST_FILE}", flush=True)
    by_plat_added: dict[str, int] = {}
    for plat, _slug in added:
        by_plat_added[plat] = by_plat_added.get(plat, 0) + 1
    for plat in platforms:
        if plat in by_plat_added:
            print(f"  added {plat}: {by_plat_added[plat]}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
