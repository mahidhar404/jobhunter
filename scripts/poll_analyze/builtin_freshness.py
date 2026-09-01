#!/usr/bin/env python3
"""Built In per-term yield and robots_allowed rate from poll metrics."""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402

BUILTIN_MARKERS = ("builtin", "built_in", "built-in")


def _is_builtin(row: dict) -> bool:
    for key in ("source_id", "platform", "host"):
        val = str(row.get(key) or "").lower()
        if any(m in val for m in BUILTIN_MARKERS):
            return True
    url = str(row.get("url_redacted") or "")
    return "builtin.com" in url


def main() -> int:
    metrics = load_metrics()
    builtin_rows = [r for r in metrics if _is_builtin(r)]

    by_term: dict[str, dict] = defaultdict(lambda: {
        "yield_runs": 0,
        "relevant_new": 0,
        "urls_seen": 0,
        "requests": 0,
        "robots_allowed_true": 0,
        "robots_allowed_false": 0,
        "robots_allowed_unknown": 0,
    })

    for row in builtin_rows:
        term = str(row.get("term") or row.get("search_term") or "unknown")
        bucket = by_term[term]
        rtype = row.get("type")

        if rtype == "yield":
            bucket["yield_runs"] += 1
            bucket["relevant_new"] += int(row.get("relevant_new") or 0)
            bucket["urls_seen"] += int(row.get("urls_seen") or 0)
            ra = row.get("robots_allowed")
            if ra is True:
                bucket["robots_allowed_true"] += 1
            elif ra is False:
                bucket["robots_allowed_false"] += 1
            else:
                bucket["robots_allowed_unknown"] += 1
        elif rtype == "request":
            bucket["requests"] += 1
            ra = row.get("robots_allowed")
            if ra is True:
                bucket["robots_allowed_true"] += 1
            elif ra is False:
                bucket["robots_allowed_false"] += 1

    for term, stats in by_term.items():
        known = stats["robots_allowed_true"] + stats["robots_allowed_false"]
        stats["robots_allowed_rate_pct"] = (
            round(100.0 * stats["robots_allowed_true"] / known, 2) if known else None
        )
        runs = stats["yield_runs"]
        stats["avg_relevant_new_per_run"] = (
            round(stats["relevant_new"] / runs, 2) if runs else None
        )

    total_new = sum(s["relevant_new"] for s in by_term.values())
    total_known = sum(
        s["robots_allowed_true"] + s["robots_allowed_false"] for s in by_term.values()
    )
    total_allowed = sum(s["robots_allowed_true"] for s in by_term.values())

    out = {
        "builtin_lines": len(builtin_rows),
        "relevant_new_total": total_new,
        "robots_allowed_rate_pct": (
            round(100.0 * total_allowed / total_known, 2) if total_known else None
        ),
        "by_term": dict(by_term),
        "note": (
            "Log robots_allowed=false on disallowed search URLs per plan. "
            "Drop or rotate low-yield terms from recommendations."
        ),
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
