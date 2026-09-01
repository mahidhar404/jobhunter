#!/usr/bin/env python3
"""Compare Himalayas latest-only vs q= query yield from poll metrics."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import load_metrics, print_json  # noqa: E402


def _himalayas_mode(row: dict) -> str:
    mode = row.get("query_mode") or row.get("himalayas_mode")
    if mode:
        return str(mode)
    url = str(row.get("url_redacted") or "")
    if "himalayas.app" not in url:
        src = str(row.get("source_id") or "")
        if "himalayas" not in src:
            return "other"
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "q" in qs and qs["q"]:
        return "q="
    return "latest"


def _is_himalayas(row: dict) -> bool:
    if str(row.get("source_id") or "") == "himalayas":
        return True
    url = str(row.get("url_redacted") or "")
    return "himalayas.app" in url


def main() -> int:
    metrics = load_metrics()
    him_rows = [r for r in metrics if _is_himalayas(r) and r.get("type") == "yield"]

    by_mode: dict[str, dict] = defaultdict(lambda: {
        "runs": 0,
        "relevant_new": 0,
        "urls_seen": 0,
    })

    for row in him_rows:
        mode = _himalayas_mode(row)
        bucket = by_mode[mode]
        bucket["runs"] += 1
        bucket["relevant_new"] += int(row.get("relevant_new") or 0)
        bucket["urls_seen"] += int(row.get("urls_seen") or 0)

    for mode, stats in by_mode.items():
        runs = stats["runs"]
        stats["avg_relevant_new_per_run"] = (
            round(stats["relevant_new"] / runs, 2) if runs else None
        )

    latest = by_mode.get("latest", {})
    q_mode = by_mode.get("q=", {})
    recommendation = "keep_both"
    if latest.get("relevant_new", 0) == 0 and q_mode.get("relevant_new", 0) > 0:
        recommendation = "drop_latest_only_would_zero_yield"
    elif q_mode.get("relevant_new", 0) == 0 and latest.get("relevant_new", 0) > 0:
        recommendation = "drop_q_would_zero_yield"
    elif (
        q_mode.get("relevant_new", 0) > 0
        and latest.get("relevant_new", 0) > q_mode.get("relevant_new", 0) * 3
    ):
        recommendation = "latest_dominates_consider_trimming_q"

    out = {
        "yield_lines": len(him_rows),
        "by_mode": dict(by_mode),
        "recommendation": recommendation,
        "note": "Informational — decide drop-q from production yield logs.",
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
