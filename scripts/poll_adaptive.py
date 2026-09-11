#!/usr/bin/env python3
"""EWMA learning + global network throttle for continuous poll.

Extends ``poll_backoff`` (does not replace it). Per-unit EWMA drives interval
stretch/pull-in; a process-wide throttle scales UNITS_PER_TICK 64→48→32 and
recovers one step at a time. Never disables sources.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from poll_backoff import exponential_interval_s, log_backoff_event

EWMA_ALPHA = 0.30
THROTTLE_LEVELS = (64, 48, 32)
THROTTLE_FLOOR = 32
THROTTLE_CEILING = 64
LATENCY_WINDOW = 12
P95_RISE_RATIO = 1.35
HEALTHY_RECOVER_TICKS = 2
LATENCY_STRETCH_MS = 15_000
HOT_SLA_MAX_S = 30 * 60
HOT_TIER0_SOURCE_IDS = frozenset({"linkedin", "builtin", "himalayas"})
FLOOR_TIER0_S = 15 * 60
TIER0_BACKOFF_MAX_S = 2 * 3600
# Cheap drips: empty/unchanged may stretch to 2h (not the 30m hot SLA).
DRIP_SOURCE_IDS = frozenset({"rss_feeds", "himalayas"})
DRIP_CEILING_S = 2 * 3600
SEVERE_429_THRESHOLD = 3

_TRANSIENT_MARKERS = ("429", "503", "too many requests", "service unavailable")
_CONNECT_MARKERS = (
    "connection refused",
    "connection reset",
    "connect timeout",
    "connecterror",
    "name or service not known",
    "nodename nor servname",
    "network is unreachable",
    "timed out",
    "timeout",
)


def ewma_update(prev: float | None, sample: float, alpha: float = EWMA_ALPHA) -> float:
    """Standard EWMA; first sample seeds the average."""
    if prev is None:
        return float(sample)
    a = min(1.0, max(0.0, float(alpha)))
    return a * float(sample) + (1.0 - a) * float(prev)


def empty_ewma() -> dict[str, Any]:
    return {
        "relevant_new": None,
        "latency_ms": None,
        "error_rate": None,
        "empty_streak": 0,
    }


def empty_network_throttle() -> dict[str, Any]:
    return {
        "units_per_tick": THROTTLE_CEILING,
        "healthy_streak": 0,
        "stress_streak": 0,
        "p95_latency_ms": None,
        "ewma_latency_ms": None,
        "ewma_error_rate": None,
        "latency_window": [],
        "reason": "ok",
        "prefer_hot": False,
        "severe_429_storm": False,
        "updated_at": None,
    }


def ensure_ewma(rec: dict[str, Any]) -> dict[str, Any]:
    raw = rec.get("ewma")
    if not isinstance(raw, dict):
        raw = empty_ewma()
        rec["ewma"] = raw
    for key, default in empty_ewma().items():
        raw.setdefault(key, default)
    return raw


def observe_ewma(
    rec: dict[str, Any],
    *,
    relevant_new: int = 0,
    latency_ms: float | None = None,
    failed: bool = False,
    empty: bool | None = None,
) -> dict[str, Any]:
    """Update per-unit/source EWMA signals in-place.

    ``empty=False`` is cheap recency (HTTP 304): do not treat as an empty body.
    """
    ewma = ensure_ewma(rec)
    ewma["relevant_new"] = ewma_update(ewma.get("relevant_new"), float(max(0, relevant_new)))
    if latency_ms is not None:
        ewma["latency_ms"] = ewma_update(ewma.get("latency_ms"), float(max(0.0, latency_ms)))
    ewma["error_rate"] = ewma_update(ewma.get("error_rate"), 1.0 if failed else 0.0)
    if empty is False:
        ewma["empty_streak"] = 0
    elif int(relevant_new or 0) > 0:
        ewma["empty_streak"] = 0
    else:
        ewma["empty_streak"] = int(ewma.get("empty_streak") or 0) + 1
    return ewma


def p95_ms(samples: list[float]) -> float | None:
    vals = [float(x) for x in samples if x is not None]
    if not vals:
        return None
    vals.sort()
    idx = min(len(vals) - 1, max(0, int(math.ceil(0.95 * len(vals)) - 1)))
    return vals[idx]


def throttle_step_down(current: int) -> int:
    cur = int(current)
    lower = [n for n in THROTTLE_LEVELS if n < cur]
    return max(THROTTLE_FLOOR, max(lower) if lower else THROTTLE_FLOOR)


def throttle_step_up(current: int) -> int:
    cur = int(current)
    higher = [n for n in THROTTLE_LEVELS if n > cur]
    return min(THROTTLE_CEILING, min(higher) if higher else THROTTLE_CEILING)


def _clamp_units_per_tick(value: Any) -> int:
    try:
        val = int(value)
    except (TypeError, ValueError):
        val = THROTTLE_CEILING
    return max(THROTTLE_FLOOR, min(THROTTLE_CEILING, val))


def throttle_units_cap(state: dict[str, Any] | None) -> int:
    nt = (state or {}).get("network_throttle") if isinstance(state, dict) else None
    if not isinstance(nt, dict):
        return THROTTLE_CEILING
    return _clamp_units_per_tick(nt.get("units_per_tick") or THROTTLE_CEILING)


def normalize_network_throttle(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Fill defaults, clamp legacy budgets (e.g. 160), and keep prefer_hot in sync."""
    nt = empty_network_throttle()
    if isinstance(raw, dict):
        nt.update(raw)
    nt["units_per_tick"] = _clamp_units_per_tick(nt.get("units_per_tick") or THROTTLE_CEILING)
    nt["prefer_hot"] = nt["units_per_tick"] < THROTTLE_CEILING
    try:
        nt["healthy_streak"] = max(0, int(nt.get("healthy_streak") or 0))
    except (TypeError, ValueError):
        nt["healthy_streak"] = 0
    try:
        nt["stress_streak"] = max(0, int(nt.get("stress_streak") or 0))
    except (TypeError, ValueError):
        nt["stress_streak"] = 0
    window = nt.get("latency_window")
    cleaned: list[float] = []
    if isinstance(window, list):
        for sample in window:
            if sample is None:
                continue
            try:
                cleaned.append(float(sample))
            except (TypeError, ValueError):
                continue
    nt["latency_window"] = cleaned
    return nt


def prefer_hot_tier(state: dict[str, Any] | None) -> bool:
    """True while the persisted cap is below 64. Ignore a stale prefer_hot flag."""
    return throttle_units_cap(state) < THROTTLE_CEILING


def severe_429_storm(state: dict[str, Any] | None) -> bool:
    nt = (state or {}).get("network_throttle") if isinstance(state, dict) else None
    return bool(isinstance(nt, dict) and nt.get("severe_429_storm"))


def hot_sla_ceiling_s(source_id: str | None, base_s: int, *, storm: bool) -> int:
    """Hot sources stay in 15–30m unless a 429 storm (then up to 2h)."""
    sid = (source_id or "").strip().lower()
    if sid not in HOT_TIER0_SOURCE_IDS:
        return max(int(base_s), 1)
    if storm:
        return TIER0_BACKOFF_MAX_S
    if int(base_s) <= HOT_SLA_MAX_S:
        return HOT_SLA_MAX_S
    return min(TIER0_BACKOFF_MAX_S, max(int(base_s), HOT_SLA_MAX_S))


def learned_interval_s(
    ewma: dict[str, Any] | None,
    *,
    floor_s: int,
    ceiling_s: int,
    base_s: int,
    source_id: str | None = None,
    storm: bool = False,
) -> int:
    """Map EWMA signals → interval using ``poll_backoff.exponential_interval_s``."""
    stats = ewma if isinstance(ewma, dict) else empty_ewma()
    empty_streak = max(0, int(stats.get("empty_streak") or 0))
    error_rate = float(stats.get("error_rate") or 0.0)
    relevant = float(stats.get("relevant_new") or 0.0)
    latency = stats.get("latency_ms")

    failures = empty_streak
    if error_rate >= 0.25:
        failures += 1
    if error_rate >= 0.60:
        failures += 1

    floor = max(0, int(floor_s))
    ceiling = max(floor, int(ceiling_s))
    base = max(1, int(base_s))
    interval = exponential_interval_s(base, failures, max_s=ceiling, floor_s=floor)

    if relevant >= 1.0:
        interval = floor
    elif relevant >= 0.40:
        interval = max(floor, int((interval + floor) / 2))

    if latency is not None and float(latency) >= LATENCY_STRETCH_MS:
        interval = min(ceiling, int(interval * 1.15))

    sid = (source_id or "").strip().lower()
    if sid in DRIP_SOURCE_IDS or sid == "builtin":
        # Floor 15m; empty/hash_skip stretch to 2h (Built In must not stay
        # glued at the 30m hot SLA after dozens of unchanged crawls).
        interval = max(FLOOR_TIER0_S, min(DRIP_CEILING_S, interval))
    elif sid in HOT_TIER0_SOURCE_IDS:
        interval = max(FLOOR_TIER0_S, min(hot_sla_ceiling_s(sid, base, storm=storm), interval))

    return max(floor, min(ceiling, interval))


def apply_learned_interval(
    rec: dict[str, Any],
    *,
    floor_s: int,
    ceiling_s: int,
    base_s: int,
    source_id: str | None = None,
    storm: bool = False,
) -> int:
    ewma = ensure_ewma(rec)
    interval = learned_interval_s(
        ewma,
        floor_s=floor_s,
        ceiling_s=ceiling_s,
        base_s=base_s,
        source_id=source_id,
        storm=storm,
    )
    rec["interval_s"] = interval
    return interval


def classify_error_text(text: str | None) -> tuple[int, int, int]:
    """Return (http_429, http_503, connect) counts from one blob."""
    blob = (text or "").lower()
    if not blob:
        return 0, 0, 0
    n429 = 1 if ("429" in blob or "too many requests" in blob) else 0
    n503 = 1 if ("503" in blob or "service unavailable" in blob) else 0
    nconn = 1 if any(m in blob for m in _CONNECT_MARKERS) else 0
    if n429 or n503:
        return n429, n503, nconn
    if any(m in blob for m in _TRANSIENT_MARKERS):
        return n429, n503, nconn
    return n429, n503, nconn


def summarize_tick_errors(results: list[dict[str, Any]] | None) -> dict[str, int]:
    http_429 = http_503 = connect = failed = 0
    for row in results or []:
        if not isinstance(row, dict):
            continue
        if not row.get("ok", True):
            failed += 1
        blob = " ".join(
            str(row.get(k) or "")
            for k in ("error", "merge_detail", "stderr")
        )
        a, b, c = classify_error_text(blob)
        http_429 += a
        http_503 += b
        connect += c
        http_429 += int(row.get("http_429") or 0)
        http_503 += int(row.get("http_503") or 0)
        connect += int(row.get("connect_errors") or 0)
    return {
        "http_429": http_429,
        "http_503": http_503,
        "connect": connect,
        "failed": failed,
    }


def classify_tick_stress(
    *,
    tick_ms: int,
    tick_interval_s: float,
    p95_now: float | None,
    prev_p95: float | None,
    http_429: int = 0,
    http_503: int = 0,
    connect_errors: int = 0,
) -> tuple[bool, list[str], bool]:
    reasons: list[str] = []
    interval_ms = max(1.0, float(tick_interval_s) * 1000.0)
    if int(tick_ms) > interval_ms:
        reasons.append("tick_overrun")
    if int(http_429) > 0:
        reasons.append("http_429")
    if int(http_503) > 0:
        reasons.append("http_503")
    if int(connect_errors) > 0:
        reasons.append("connect")
    if (
        p95_now is not None
        and prev_p95 is not None
        and float(prev_p95) > 0
        and float(p95_now) > float(prev_p95) * P95_RISE_RATIO
    ):
        reasons.append("p95_rising")
    storm = int(http_429) >= SEVERE_429_THRESHOLD
    return bool(reasons), reasons, storm


def apply_network_throttle(
    state: dict[str, Any],
    *,
    tick_ms: int,
    tick_interval_s: float,
    latency_samples: list[float] | None = None,
    http_429: int = 0,
    http_503: int = 0,
    connect_errors: int = 0,
    emit: bool = True,
) -> dict[str, Any]:
    """Scale UNITS_PER_TICK one step on stress; recover one step after healthy ticks."""
    nt = normalize_network_throttle(
        state.get("network_throttle") if isinstance(state.get("network_throttle"), dict) else None
    )
    state["network_throttle"] = nt

    window = [float(x) for x in (nt.get("latency_window") or []) if x is not None]
    for sample in latency_samples or []:
        if sample is not None:
            window.append(float(sample))
    window = window[-LATENCY_WINDOW:]
    nt["latency_window"] = window

    prev_p95 = nt.get("p95_latency_ms")
    p95_now = p95_ms(window)
    if p95_now is not None:
        nt["p95_latency_ms"] = p95_now
        nt["ewma_latency_ms"] = ewma_update(nt.get("ewma_latency_ms"), p95_now)

    err_rate_sample = 1.0 if (http_429 or http_503 or connect_errors) else 0.0
    nt["ewma_error_rate"] = ewma_update(nt.get("ewma_error_rate"), err_rate_sample)

    stressed, reasons, storm = classify_tick_stress(
        tick_ms=tick_ms,
        tick_interval_s=tick_interval_s,
        p95_now=p95_now,
        prev_p95=float(prev_p95) if prev_p95 is not None else None,
        http_429=http_429,
        http_503=http_503,
        connect_errors=connect_errors,
    )

    prev_units = throttle_units_cap({"network_throttle": nt})
    if stressed:
        nt["stress_streak"] = int(nt.get("stress_streak") or 0) + 1
        nt["healthy_streak"] = 0
        nt["units_per_tick"] = throttle_step_down(prev_units)
    else:
        nt["healthy_streak"] = int(nt.get("healthy_streak") or 0) + 1
        nt["stress_streak"] = 0
        if int(nt["healthy_streak"]) >= HEALTHY_RECOVER_TICKS:
            nxt = throttle_step_up(prev_units)
            nt["units_per_tick"] = nxt
            if nxt > prev_units:
                nt["healthy_streak"] = 0

    nt["units_per_tick"] = _clamp_units_per_tick(nt["units_per_tick"])
    nt["prefer_hot"] = nt["units_per_tick"] < THROTTLE_CEILING
    nt["severe_429_storm"] = bool(storm)
    nt["reason"] = ",".join(reasons) if reasons else "ok"
    nt["updated_at"] = datetime.now(timezone.utc).isoformat()

    if emit:
        try:
            from poll_log import emit_metrics

            emit_metrics({
                "type": "network_throttle",
                "units_per_tick": int(nt["units_per_tick"]),
                "prev_units_per_tick": prev_units,
                "reason": nt["reason"],
                "stressed": stressed,
                "prefer_hot": bool(nt["prefer_hot"]),
                "severe_429_storm": bool(nt["severe_429_storm"]),
                "p95_latency_ms": nt.get("p95_latency_ms"),
                "tick_ms": int(tick_ms),
                "healthy_streak": int(nt.get("healthy_streak") or 0),
                "stress_streak": int(nt.get("stress_streak") or 0),
                "http_429": int(http_429),
                "http_503": int(http_503),
                "connect_errors": int(connect_errors),
            })
        except Exception:
            pass
        if int(nt["units_per_tick"]) != prev_units:
            log_backoff_event(
                kind="network_throttle",
                failures=int(nt.get("stress_streak") or 0),
                interval_s=int(nt["units_per_tick"]),
                extra={
                    "reason": nt["reason"],
                    "prev_units_per_tick": prev_units,
                },
            )
    return nt
