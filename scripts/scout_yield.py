#!/usr/bin/env python3
"""Scout per-term yield sidecar + poll_metrics emission (foundation for #11)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def scout_yield_path(listing: Path) -> Path:
    """Sidecar next to a scout listing JSON (``foo.json`` → ``foo.scout_yield.json``)."""
    listing = Path(listing)
    return listing.parent / f"{listing.stem}.scout_yield.json"


def write_scout_yield_summary(listing: Path, payload: dict[str, Any]) -> None:
    """Persist yield summary; never raises into scrapers."""
    try:
        body = dict(payload)
        body.setdefault("schema_version", SCHEMA_VERSION)
        path = scout_yield_path(listing)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body, default=str, indent=2), encoding="utf-8")
    except OSError:
        pass


def read_scout_yield_summary(listing: Path) -> dict[str, Any] | None:
    path = scout_yield_path(listing)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def emit_scout_yield_metrics(
    *,
    source_id: str,
    listing: Path,
    scout_terms: list[str] | None = None,
    merge_relevant_new: int = 0,
    outcome: str | None = None,
    latency_ms: int | None = None,
    metrics_path: Path | None = None,
) -> None:
    """Append per-term + run-aggregate rows to poll_metrics.jsonl. No-op on missing sidecar."""
    summary = read_scout_yield_summary(listing)
    if not summary:
        return
    try:
        from poll_log import emit_metrics
    except ImportError:
        return

    term_stats = summary.get("term_stats") if isinstance(summary.get("term_stats"), dict) else {}
    terms_run = list(scout_terms or summary.get("terms_run") or [])
    oc = str(outcome or "unknown")

    for term in terms_run:
        stats = term_stats.get(term) if isinstance(term_stats.get(term), dict) else {}
        row: dict[str, Any] = {
            "type": "yield",
            "family": "scouts",
            "source_id": source_id,
            "yield_kind": "scout_term",
            "scout_term": term,
            "listing_new": int(stats.get("listing_new") or 0),
            "skipped_known": int(stats.get("skipped_known") or 0),
            "jobspy_rows": int(stats.get("jobspy_rows") or 0),
            "relevant_new": 0,
            "outcome": oc,
        }
        if latency_ms is not None:
            row["latency_ms"] = int(latency_ms)
        emit_metrics(row, path=metrics_path)

    aggregate: dict[str, Any] = {
        "type": "yield",
        "family": "scouts",
        "source_id": source_id,
        "yield_kind": "scout_run",
        "scout_terms": terms_run,
        "listing_rows": int(summary.get("total_listing_rows") or 0),
        "skipped_known_total": int(summary.get("skipped_known_total") or 0),
        "relevant_new": int(merge_relevant_new or 0),
        "outcome": oc,
    }
    if latency_ms is not None:
        aggregate["latency_ms"] = int(latency_ms)
    if summary.get("hours_old") is not None:
        aggregate["hours_old"] = int(summary.get("hours_old") or 0)
    emit_metrics(aggregate, path=metrics_path)