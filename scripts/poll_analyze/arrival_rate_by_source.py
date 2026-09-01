#!/usr/bin/env python3
"""Estimate new-job arrival rate (λ) per source from metrics + jobs.db."""
from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "poll_analyze"))

from poll_analyze import jobs_db_path, load_metrics, print_json  # noqa: E402


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    text = str(ts).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _hours_span(rows: list[dict]) -> float:
    times = [_parse_ts(r.get("ts")) for r in rows]
    times = [t for t in times if t]
    if len(times) < 2:
        return 24.0
    span = (max(times) - min(times)).total_seconds() / 3600.0
    return max(span, 1.0)


def _db_arrivals(db_path: Path, since_iso: str | None) -> Counter[str]:
    counts: Counter[str] = Counter()
    conn = sqlite3.connect(str(db_path))
    try:
        if since_iso:
            cur = conn.execute(
                "SELECT source, COUNT(*) FROM jobs "
                "WHERE created_at >= ? GROUP BY source",
                (since_iso,),
            )
        else:
            cur = conn.execute(
                "SELECT source, COUNT(*) FROM jobs GROUP BY source"
            )
        for source, n in cur:
            if source:
                counts[str(source)] += int(n)
    finally:
        conn.close()
    return counts


def main() -> int:
    metrics = load_metrics()
    yield_rows = [r for r in metrics if r.get("type") == "yield"]
    hours = _hours_span(yield_rows or metrics)

    poll_new: Counter[str] = Counter()
    for row in yield_rows:
        src = str(row.get("source_id") or "unknown")
        poll_new[src] += int(row.get("relevant_new") or 0)

    first_ts = None
    for row in metrics:
        ts = row.get("ts")
        if ts:
            first_ts = str(ts) if first_ts is None else min(first_ts, str(ts))

    db_path = jobs_db_path()
    db_new: Counter[str] = Counter()
    if db_path:
        db_new = _db_arrivals(db_path, first_ts)

    sources = sorted(set(poll_new) | set(db_new))
    by_source = {}
    for src in sources:
        poll_n = poll_new.get(src, 0)
        db_n = db_new.get(src, 0)
        by_source[src] = {
            "poll_relevant_new": poll_n,
            "poll_lambda_per_hour": round(poll_n / hours, 4),
            "db_created": db_n,
            "db_lambda_per_hour": round(db_n / hours, 4),
        }

    out = {
        "hours_observed": round(hours, 2),
        "first_ts": first_ts,
        "jobs_db": str(db_path) if db_path else None,
        "by_source": by_source,
        "note": "Informational only — compare poll yield vs jobs.db ingest rate.",
    }
    print_json(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
