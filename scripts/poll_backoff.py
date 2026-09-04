#!/usr/bin/env python3
"""Exponential backoff for poll scheduling and transient HTTP retries.

Formula (scheduling): ``min(base * 2^failures, max_interval)`` clamped to floor.
Sleep delays add proportional jitter to avoid thundering herd.

Never disables units or sources — only stretches intervals until success resets.
"""
from __future__ import annotations

import hashlib
import random
import re
import time
from email.utils import parsedate_to_datetime
from typing import Any

MAX_INTERVAL_S = 24 * 3600
JITTER_FRACTION = 0.10
MAX_EXPONENT = 20
TRANSIENT_HTTP_STATUSES = frozenset({429, 503})
PERMANENT_HTTP_STATUSES = frozenset({404, 410})
DEFAULT_HTTP_RETRY_BASE_S = 1.0
MAX_HTTP_RETRIES = 4


def exponential_interval_s(
    base_s: int,
    failures: int,
    *,
    max_s: int = MAX_INTERVAL_S,
    floor_s: int = 0,
) -> int:
    """Next scheduling interval after ``failures`` consecutive misses (no jitter)."""
    failures = max(0, int(failures))
    base = max(1, int(base_s))
    ceiling = max(int(max_s), int(floor_s))
    floor = max(0, int(floor_s))
    exp = min(failures, MAX_EXPONENT)
    raw = min(ceiling, base * (2 ** exp))
    return max(floor, raw)


def jitter_seconds(interval_s: int, seed: str | None = None) -> float:
    """Proportional jitter for sleep delays (not persisted intervals)."""
    spread = max(0.05, float(interval_s) * JITTER_FRACTION)
    if seed:
        h = int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16)
        return spread * (h % 1000) / 1000.0
    return random.uniform(0.0, spread)


def parse_retry_after(headers: Any, attempt: int, base_s: float = DEFAULT_HTTP_RETRY_BASE_S) -> float:
    """Honor Retry-After (seconds or HTTP-date); else exponential backoff + jitter."""
    raw = None
    try:
        raw = headers.get("Retry-After") if headers is not None else None
    except Exception:
        raw = None
    if raw:
        text = str(raw).strip()
        if re.fullmatch(r"\d+", text):
            wait = float(text)
            return wait + jitter_seconds(int(max(1, wait)), seed=f"retry-after:{text}")
        try:
            dt = parsedate_to_datetime(text)
            if dt.tzinfo is None:
                from datetime import timezone

                dt = dt.replace(tzinfo=timezone.utc)
            from datetime import datetime, timezone

            delta = (dt - datetime.now(timezone.utc)).total_seconds()
            if delta > 0:
                return delta + jitter_seconds(int(max(1, delta)), seed=f"retry-after:{text}")
        except (TypeError, ValueError, OverflowError):
            pass
    interval = exponential_interval_s(
        int(max(0.25, base_s)),
        attempt,
        max_s=120,
        floor_s=1,
    )
    return float(interval) + jitter_seconds(interval, seed=f"http:{attempt}")


def is_transient_http_status(status: int) -> bool:
    return int(status) in TRANSIENT_HTTP_STATUSES


def is_permanent_http_status(status: int) -> bool:
    return int(status) in PERMANENT_HTTP_STATUSES


def http_should_retry(status: int, attempt: int) -> bool:
    if is_permanent_http_status(status):
        return False
    if not is_transient_http_status(status):
        return False
    return attempt < MAX_HTTP_RETRIES


def sleep_http_backoff(headers: Any, attempt: int, *, url: str | None = None) -> float:
    wait = parse_retry_after(headers, attempt)
    log_backoff_event(
        kind="http_retry",
        unit_key=url,
        failures=attempt + 1,
        interval_s=int(wait),
        wait_s=wait,
    )
    time.sleep(wait)
    return wait


def log_backoff_event(
    *,
    kind: str,
    unit_key: str | None = None,
    source_id: str | None = None,
    failures: int = 0,
    interval_s: int = 0,
    wait_s: float | None = None,
    tier: str | None = None,
    outcome: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Append a backoff row to poll_metrics.jsonl for tuning."""
    try:
        from poll_log import emit_metrics

        row: dict[str, Any] = {
            "type": "backoff",
            "kind": kind,
            "failures": int(failures),
            "interval_s": int(interval_s),
        }
        if unit_key:
            row["unit_key"] = unit_key
        if source_id:
            row["source_id"] = source_id
        if tier:
            row["tier"] = tier
        if outcome:
            row["outcome"] = outcome
        if wait_s is not None:
            row["wait_s"] = round(float(wait_s), 3)
        if extra:
            row.update(extra)
        emit_metrics(row)
    except Exception:
        pass
