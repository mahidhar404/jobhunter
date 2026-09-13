#!/usr/bin/env python3
"""Aggregate poll metrics into logs/poll_daily_summary.json."""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import (  # noqa: E402
    DAILY_SUMMARY_FILE,
    SCHEMA_VERSION,
    load_metrics,
    load_quota,
    now_iso,
    print_json,
)


def _ts_day(ts: str | None) -> str | None:
    if not ts:
        return None
    return str(ts)[:10]


def _pct(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(100.0 * num / den, 2)


def build_summary() -> dict:
    metrics = load_metrics()
    quota = load_quota()

    by_type: Counter[str] = Counter()
    requests = {"total": 0, "was_304": 0, "bytes_wire": 0, "errors": Counter()}
    ticks = {"count": 0, "tick_ms": [], "units_run": 0, "units_deferred_bucket": 0}
    yield_by_source: Counter[str] = Counter()
    relevant_new_total = 0
    board_outcomes: Counter[str] = Counter()
    timestamps: list[str] = []

    for row in metrics:
        rtype = str(row.get("type") or "unknown")
        by_type[rtype] += 1
        ts = row.get("ts")
        if ts:
            timestamps.append(str(ts))

        if rtype == "request":
            requests["total"] += 1
            if row.get("was_304"):
                requests["was_304"] += 1
            requests["bytes_wire"] += int(row.get("bytes_wire") or 0)
            et = row.get("error_type") or "none"
            if et != "none":
                requests["errors"][str(et)] += 1

        elif rtype == "tick":
            ticks["count"] += 1
            if row.get("tick_ms") is not None:
                ticks["tick_ms"].append(float(row["tick_ms"]))
            ticks["units_run"] += int(row.get("units_run") or 0)
            ticks["units_deferred_bucket"] += int(row.get("units_deferred_bucket") or 0)

        elif rtype == "yield":
            src = str(row.get("source_id") or "unknown")
            n = int(row.get("relevant_new") or 0)
            yield_by_source[src] += n
            relevant_new_total += n

        elif rtype == "board":
            board_outcomes[str(row.get("outcome") or "unknown")] += 1

    tick_ms = ticks.pop("tick_ms")
    tick_stats: dict = {}
    if tick_ms:
        tick_stats = {
            "p50_ms": round(statistics.median(tick_ms), 1),
            "p95_ms": round(
                sorted(tick_ms)[max(0, int(len(tick_ms) * 0.95) - 1)], 1
            ),
            "max_ms": round(max(tick_ms), 1),
        }

    quota_by_provider: Counter[str] = Counter()
    for row in quota:
        quota_by_provider[str(row.get("provider") or "unknown")] += 1

    today = datetime.now(timezone.utc).date().isoformat()
    lines_today = sum(1 for t in timestamps if _ts_day(t) == today)

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "period": {
            "first_ts": min(timestamps) if timestamps else None,
            "last_ts": max(timestamps) if timestamps else None,
            "lines_today_utc": lines_today,
        },
        "counts_by_type": dict(by_type),
        "requests": {
            **requests,
            "errors": dict(requests["errors"]),
            "304_rate_pct": _pct(requests["was_304"], requests["total"]),
        },
        "ticks": {**ticks, **tick_stats},
        "yield": {
            "relevant_new_total": relevant_new_total,
            "by_source": dict(yield_by_source),
        },
        "board_outcomes": dict(board_outcomes),
        "quota_lines_by_provider": dict(quota_by_provider),
    }


def main() -> int:
    summary = build_summary()
    DAILY_SUMMARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    DAILY_SUMMARY_FILE.write_text(
        json.dumps(summary, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    print_json(summary)
    print(f"\nwrote {DAILY_SUMMARY_FILE}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
