#!/usr/bin/env python3
"""Report bucket denials from tick lines (units_deferred_bucket)."""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402


def main() -> int:
    ticks = [r for r in load_metrics() if r.get("type") == "tick"]
    total_deferred = 0
    total_planned = 0
    total_run = 0
    by_host: Counter[str] = Counter()
    by_bucket: Counter[str] = Counter()
    daily: dict[str, int] = defaultdict(int)

    for row in ticks:
        deferred = int(row.get("units_deferred_bucket") or 0)
        planned = int(row.get("units_planned") or 0)
        run = int(row.get("units_run") or 0)
        total_deferred += deferred
        total_planned += planned
        total_run += run

        ts = str(row.get("ts") or "")
        if ts:
            daily[ts[:10]] += deferred

        detail = row.get("deferred_by_host") or row.get("bucket_denials")
        if isinstance(detail, dict):
            for host, n in detail.items():
                by_host[str(host)] += int(n)
        elif isinstance(detail, list):
            for item in detail:
                if isinstance(item, dict):
                    host = str(item.get("host") or item.get("etld1") or "unknown")
                    by_host[host] += int(item.get("count") or 1)

        bucket = row.get("saturated_bucket")
        if bucket:
            by_bucket[str(bucket)] += deferred

    denial_rate = (
        round(100.0 * total_deferred / total_planned, 2) if total_planned else None
    )

    out = {
        "tick_count": len(ticks),
        "units_planned_total": total_planned,
        "units_run_total": total_run,
        "units_deferred_bucket_total": total_deferred,
        "denial_rate_pct_of_planned": denial_rate,
        "deferred_by_day_utc": dict(sorted(daily.items())),
        "deferred_by_host": dict(by_host.most_common(20)),
        "deferred_by_bucket": dict(by_bucket),
        "note": (
            "High denial_rate suggests bucket limits too tight or admission "
            "control backlog — consider widening buckets or tick budget."
        ),
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
