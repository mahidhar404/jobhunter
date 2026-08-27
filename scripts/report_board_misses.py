#!/usr/bin/env python3
"""Report tier-1 ATS boards with zero relevant hits in the last 30 days."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ats_board_activity as activity  # noqa: E402
import ats_cold_tier1 as tier1_mod  # noqa: E402
import scrape_ats as sa  # noqa: E402

DEFAULT_OUT = ROOT / "logs" / "board_miss_report.json"
LOOKBACK_DAYS = 30


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _load_tier1() -> dict[str, set[str]]:
    path = tier1_mod.COLD_TIER1_FILE
    if not path.exists():
        tier1_mod.ensure_cold_tier1_file(path=path)
    if not path.exists():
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
            str(s).strip().lower() for s in rows if s
        }
    return out


def _in_registry(registry: dict, platform: str, slug: str) -> bool:
    rows = registry.get(platform) or []
    if not isinstance(rows, list):
        return False
    norm = slug.strip().lower()
    return norm in {str(s).strip().lower() for s in rows if s}


def build_miss_report(*, lookback_days: int = LOOKBACK_DAYS) -> dict:
    """Tier-1 slugs in registry with zero relevant hits within lookback window."""
    tier1 = _load_tier1()
    registry = sa.load_registry()
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    misses: list[dict] = []

    for platform, slugs in sorted(tier1.items()):
        for slug in sorted(slugs):
            in_registry = _in_registry(registry, platform, slug)
            rec = activity.get_activity(platform, slug)
            last_fetch = _parse_iso(rec.get("last_fetch_at"))
            last_count = int(rec.get("last_relevant_count") or 0)

            reason = None
            if last_fetch is None:
                reason = "never_fetched"
            elif last_fetch < cutoff:
                reason = "stale_fetch"
            elif last_count == 0:
                reason = "zero_relevant"
            else:
                continue

            misses.append(
                {
                    "platform": platform,
                    "slug": slug,
                    "in_registry": in_registry,
                    "reason": reason,
                    "last_fetch_at": rec.get("last_fetch_at"),
                    "last_relevant_count": last_count,
                    "consecutive_zero_hits": int(rec.get("consecutive_zero_hits") or 0),
                }
            )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "lookback_days": lookback_days,
        "tier1_slug_count": sum(len(v) for v in tier1.values()),
        "miss_count": len(misses),
        "misses": misses,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json-out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Write JSON report (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=LOOKBACK_DAYS,
        help="Days without relevant hits (default: 30)",
    )
    args = parser.parse_args()

    report = build_miss_report(lookback_days=max(1, args.lookback_days))
    print(
        f"board misses: {report['miss_count']} tier-1 slugs "
        f"(lookback={report['lookback_days']}d)"
    )
    for row in report["misses"][:20]:
        print(
            f"  {row['platform']}/{row['slug']}: {row['reason']} "
            f"(last={row['last_relevant_count']})"
        )
    if report["miss_count"] > 20:
        print(f"  ... and {report['miss_count'] - 20} more")

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote → {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
