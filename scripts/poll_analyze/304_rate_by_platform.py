#!/usr/bin/env python3
"""304 rate (%) by platform from request lines in poll_metrics.jsonl."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402


def main() -> int:
    requests = [r for r in load_metrics() if r.get("type") == "request"]
    stats: dict[str, dict] = defaultdict(lambda: {"total": 0, "was_304": 0})

    for row in requests:
        platform = str(row.get("platform") or row.get("source_id") or "unknown")
        stats[platform]["total"] += 1
        if row.get("was_304"):
            stats[platform]["was_304"] += 1

    by_platform = {}
    for platform, s in sorted(stats.items()):
        total = s["total"]
        n304 = s["was_304"]
        by_platform[platform] = {
            "requests": total,
            "was_304": n304,
            "304_rate_pct": round(100.0 * n304 / total, 2) if total else None,
        }

    total_all = sum(s["total"] for s in stats.values())
    n304_all = sum(s["was_304"] for s in stats.values())

    out = {
        "requests_total": total_all,
        "was_304_total": n304_all,
        "304_rate_pct_total": round(100.0 * n304_all / total_all, 2) if total_all else None,
        "by_platform": by_platform,
        "go_no_go_target_pct": 70,
        "note": "VIP ATS (greenhouse/lever/ashby/smartrecruiters) target >70% 304_rate.",
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
