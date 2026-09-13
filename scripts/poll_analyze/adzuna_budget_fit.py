#!/usr/bin/env python3
"""Recommend Adzuna poll cadence from poll_quota.jsonl usage."""
from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_quota, print_json  # noqa: E402

# Documented Adzuna limits (from exp_plan_validation builtin_adzuna)
DOC_LIMITS = {"per_min": 25, "per_day": 250, "per_week": 1000, "per_month": 2500}
SUSTAINABLE_DAILY = round(DOC_LIMITS["per_month"] / 30.4, 1)
DISCOVER_BUDGET = 25
POLL_BUDGET_TARGET = 45
K_TERMS = 10


def _today_utc() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def main() -> int:
    quota = load_quota()
    today = _today_utc()

    calls_today = 0
    by_term: Counter[str] = Counter()
    max_calls_today_field = 0

    for row in quota:
        if str(row.get("provider") or "") != "adzuna" and row.get("type") != "quota":
            continue
        ts = str(row.get("ts") or "")
        if not ts.startswith(today):
            continue
        calls_today += 1
        term = str(row.get("term") or "unknown")
        by_term[term] += 1
        max_calls_today_field = max(max_calls_today_field, int(row.get("calls_today") or 0))

    observed = max(calls_today, max_calls_today_field)
    total_with_discover = observed + DISCOVER_BUDGET
    headroom = SUSTAINABLE_DAILY - total_with_discover

    ticks_per_day = 24 * 60 // 45  # ~32 at 45m cadence
    recommended_cadence_min = 45
    if observed > POLL_BUDGET_TARGET * 1.2:
        recommended_cadence_min = 60
    elif observed < POLL_BUDGET_TARGET * 0.5 and headroom > 20:
        recommended_cadence_min = 30

    out = {
        "date_utc": today,
        "calls_today_observed": observed,
        "by_term_today": dict(by_term),
        "documented_limits": DOC_LIMITS,
        "sustainable_daily_from_monthly_cap": SUSTAINABLE_DAILY,
        "discover_budget_assumed": DISCOVER_BUDGET,
        "poll_budget_target": POLL_BUDGET_TARGET,
        "total_with_discover": total_with_discover,
        "headroom_vs_monthly_cap": round(headroom, 1),
        "recommended": {
            "cadence_minutes": recommended_cadence_min,
            "terms_in_rotation": K_TERMS,
            "full_sweep_hours": round(K_TERMS * recommended_cadence_min / 60, 1),
            "projected_poll_calls_per_day": round(24 * 60 / recommended_cadence_min, 1),
            "verdict": (
                "within_budget" if total_with_discover <= SUSTAINABLE_DAILY
                else "over_monthly_sustainable_rate"
            ),
        },
        "note": "Recommend only — does not change poller state.",
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
