#!/usr/bin/env python3
"""Informational tier interval floor recommendations from poll activity."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402

# Locked starting params from FINAL_PLAN.md
DEFAULT_FLOORS_S = {
    "ACTIVE": 20 * 60,
    "WARM": 2 * 3600,
    "COLD": 12 * 3600,
    "CEILING": 4 * 3600,
}


def main() -> int:
    metrics = load_metrics()
    unit_stats: dict[str, dict] = defaultdict(lambda: {
        "platform": None,
        "relevant_new": 0,
        "unchanged_streak_max": 0,
        "changed_count": 0,
        "failed_count": 0,
    })

    for row in metrics:
        rtype = row.get("type")
        if rtype == "board":
            uid = str(row.get("unit_id") or "")
            if not uid:
                continue
            st = unit_stats[uid]
            st["platform"] = row.get("platform") or st["platform"]
            st["relevant_new"] += int(row.get("relevant_new") or 0)
            outcome = str(row.get("outcome") or "")
            if outcome == "unchanged":
                streak = int(row.get("unchanged_streak") or 0)
                st["unchanged_streak_max"] = max(st["unchanged_streak_max"], streak)
            elif outcome == "changed":
                st["changed_count"] += 1
            elif outcome == "failed":
                st["failed_count"] += 1
        elif rtype == "yield":
            uid = str(row.get("unit_id") or "")
            if uid:
                unit_stats[uid]["relevant_new"] += int(row.get("relevant_new") or 0)

    tier_counts = {"ACTIVE": 0, "WARM": 0, "COLD": 0}
    suggestions: list[dict] = []

    for uid, st in unit_stats.items():
        rn = st["relevant_new"]
        if rn > 0 or st["changed_count"] > 0:
            tier = "ACTIVE"
        elif st["unchanged_streak_max"] >= 5:
            tier = "COLD"
        else:
            tier = "WARM"
        tier_counts[tier] += 1

        floor_s = DEFAULT_FLOORS_S[tier]
        if st["failed_count"] >= 3:
            suggestions.append({
                "unit_id": uid,
                "platform": st["platform"],
                "suggest": "raise_floor_or_circuit_break",
                "reason": f"{st['failed_count']} failed outcomes in log window",
                "floor_s": floor_s,
            })

    out = {
        "units_observed": len(unit_stats),
        "tier_distribution": tier_counts,
        "default_floors_s": DEFAULT_FLOORS_S,
        "suggestions": suggestions[:50],
        "suggestion_count": len(suggestions),
        "note": (
            "Informational only — floors from plan starting params. "
            "Tune ACTIVE/WARM/COLD after 24–48h production logs."
        ),
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
