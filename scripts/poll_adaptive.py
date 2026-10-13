#!/usr/bin/env python3
"""EWMA learning + global network throttle + coverage-lag adaptation.

Extends ``poll_backoff`` (does not replace it). Per-unit EWMA drives interval
stretch/pull-in; a process-wide throttle scales UNITS_PER_TICK 64→48→32 and
recovers one step at a time. Coverage lag adapts reserved coverage slots and
interval scale (8→32 slots, 1.0→0.25 scale) when Workable / coverage ATS ages
drift past thresholds, then steps back down when lag clears. Step-up holds
while network throttle is stressed. Never disables sources; never invents VIP
20m SLA theater for thousands of boards.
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

# Coverage lag adaptation (persisted like network_throttle).
# Default 12 slots; adaptive max 32 when lag is extreme (not a product default).
# Ladder: 12 → 16 → 24 → 32; scales 1.0 → 0.75 → 0.5 → 0.25
# (240m tmax → 60m at max). Never invents VIP 20m for ~1600 coverage boards.
COVERAGE_SLOTS_DEFAULT = 12
COVERAGE_SLOTS_LEVELS = (12, 16, 24, 32)
# Interval scale on coverage boards (cold tmax 240m → 60m at level 3).
COVERAGE_INTERVAL_SCALE_LEVELS = (1.0, 0.75, 0.5, 0.25)
COVERAGE_INTERVAL_FLOOR_S = 60 * 60  # never pull coverage under 1h
# Lag ladder is fractions of poll_units.COVERAGE_TMAX_S (default 4h).
# Old absolute 24/48/96/168h never fired while p50 sat near tmax (~3h).
LAG_P50_MILD_FRAC = 0.50      # 2h @ 4h tmax — start catch-up
LAG_P50_SEVERE_FRAC = 0.75    # 3h — approaching tmax
LAG_P50_CRITICAL_FRAC = 1.00  # 4h — at/past tmax
LAG_P50_EXTREME_FRAC = 2.00   # 8h — 2×tmax backlog
# Module defaults for imports/tests (recomputed from live tmax in sensors).
LAG_P50_MILD_H = 2.0
LAG_P50_SEVERE_H = 3.0
LAG_P50_CRITICAL_H = 4.0
LAG_P50_EXTREME_H = 8.0
# Share of boards past tmax / 2×tmax (replaces 24h/48h share gates).
LAG_PCT_TMAX_MILD = 0.20
LAG_PCT_TMAX_SEVERE = 0.35
LAG_PCT_TMAX_CRITICAL = 0.50
LAG_PCT_TMAX_EXTREME = 0.65
LAG_PCT_HALF_TMAX_MILD = 0.40
# Backward-compat aliases (old absolute-hour names).
LAG_PCT_48H_MILD = LAG_PCT_TMAX_MILD
LAG_PCT_48H_SEVERE = LAG_PCT_TMAX_SEVERE
LAG_PCT_48H_CRITICAL = LAG_PCT_TMAX_CRITICAL
LAG_PCT_48H_EXTREME = LAG_PCT_TMAX_EXTREME
LAG_PCT_24H_MILD = LAG_PCT_HALF_TMAX_MILD
LAG_CONFIRM_TICKS = 1
COVERAGE_HEALTHY_RECOVER_TICKS = 3
# Expand total tick budget by extra coverage slots only when throttle is calm.
# At max (32−12) → +20 units/tick when units_per_tick ≥ 48.
COVERAGE_BONUS_MIN_THROTTLE = 48


def coverage_tmax_h() -> float:
    """Hours of coverage freshness budget (``poll_units.COVERAGE_TMAX_S``)."""
    try:
        from poll_units import COVERAGE_TMAX_S

        return max(0.25, float(COVERAGE_TMAX_S) / 3600.0)
    except Exception:
        return 4.0


def lag_p50_thresholds_h(tmax_h: float | None = None) -> tuple[float, float, float, float]:
    """Mild / severe / critical / extreme p50 age thresholds in hours."""
    t = float(tmax_h if tmax_h is not None else coverage_tmax_h())
    return (
        LAG_P50_MILD_FRAC * t,
        LAG_P50_SEVERE_FRAC * t,
        LAG_P50_CRITICAL_FRAC * t,
        LAG_P50_EXTREME_FRAC * t,
    )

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


def empty_coverage_adaptation() -> dict[str, Any]:
    return {
        "level": 0,
        "coverage_slots": COVERAGE_SLOTS_DEFAULT,
        "interval_scale": 1.0,
        "p50_age_h": None,
        "pct_over_24h": None,
        "pct_over_48h": None,
        "pct_over_tmax": None,
        "pct_over_2tmax": None,
        "tmax_h": None,
        "units_sampled": 0,
        "lag_streak": 0,
        "healthy_streak": 0,
        "reason": "ok",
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


def family_throttle_inputs(
    family: str,
    results: list[dict[str, Any]] | None,
) -> tuple[int, list[float]]:
    """``(tick_ms, latency_samples)`` for ``apply_network_throttle``.

    ATS ``latency_ms`` is the whole slug-file wall-clock. Comparing a 32–72
    board catch-up batch (~50s) to the 15s family wake false-triggers
    ``tick_overrun``, poisons p95, slams UNITS_PER_TICK 64→32, and zeros
    ``coverage_tick_bonus`` — which is exactly when we need max coverage
    slots. Use per-unit latency instead. Built In HTML crawls are similarly
    expected to exceed 15s; 429/503/connect still stress via error counts.
    """
    rows = [r for r in (results or []) if isinstance(r, dict)]
    fam = (family or "").strip().lower()
    if fam == "ats":
        samples: list[float] = []
        for row in rows:
            raw = row.get("latency_ms")
            if raw is None:
                continue
            try:
                batch_ms = float(raw)
            except (TypeError, ValueError):
                continue
            try:
                n = int(row.get("units") or 0)
            except (TypeError, ValueError):
                n = 0
            samples.append(batch_ms / max(1, n))
        return (int(max(samples)) if samples else 0), samples
    if fam == "builtin":
        return 0, []
    samples = []
    for row in rows:
        raw = row.get("latency_ms")
        if raw is None:
            continue
        try:
            samples.append(float(raw))
        except (TypeError, ValueError):
            continue
    return (int(max(samples)) if samples else 0), samples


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


def _parse_unit_stamp(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _is_coverage_unit_key(key: str, rec: dict[str, Any] | None = None) -> bool:
    """Workable + non-VIP ATS (+ VIP COLD) — the coverage freshness pool."""
    plat = str(key).split(":", 1)[0].strip().lower()
    if not plat:
        return False
    try:
        from poll_units import ATS_VIP_PLATFORMS, _is_ats_platform

        if plat not in ATS_VIP_PLATFORMS:
            return bool(_is_ats_platform(plat))
        tier = str((rec or {}).get("tier") or "").upper()
        return tier == "COLD"
    except Exception:
        # Fallback without poll_units: treat known VIP as non-coverage.
        if plat in ("greenhouse", "lever", "ashby"):
            tier = str((rec or {}).get("tier") or "").upper()
            return tier == "COLD"
        return plat not in {
            "linkedin", "indeed", "builtin", "adzuna", "adzuna_us",
            "rss_feeds", "himalayas", "jobicy", "remotive", "remoteok",
            "expresskaam", "internshala",
        }


def measure_coverage_lag(
    units: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    catalog_keys: set[str] | None = None,
) -> dict[str, Any]:
    """p50 age + % stale among coverage ATS units (Workable + long-tail).

    When ``catalog_keys`` overlaps the unit map, only those scheduled boards
    count — leftover rows from prior coverage-pool weeks must not keep
    adaptation at lag_severe. Open circuits are paused, not scheduler lag.
    If the catalog misses every unit (unit tests with synthetic keys), fall
    back to the full coverage set.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    tmax_h = coverage_tmax_h()
    unit_keys = {str(k) for k, rec in (units or {}).items() if isinstance(rec, dict)}
    catalog = {str(k) for k in catalog_keys} if catalog_keys else None
    use_catalog = bool(catalog and (catalog & unit_keys))
    try:
        from poll_units import is_circuit_open
    except Exception:
        is_circuit_open = None  # type: ignore[assignment]
    ages_h: list[float] = []
    for key, rec in (units or {}).items():
        if not isinstance(rec, dict):
            continue
        key_s = str(key)
        if use_catalog and key_s not in catalog:
            continue
        if not _is_coverage_unit_key(key_s, rec):
            continue
        if is_circuit_open is not None:
            try:
                if is_circuit_open(rec, now):
                    continue
            except Exception:
                pass
        stamp = _parse_unit_stamp(rec.get("last_ok_at")) or _parse_unit_stamp(
            rec.get("last_checked_at")
        )
        if stamp is None:
            ages_h.append(999.0)
            continue
        ages_h.append(max(0.0, (now - stamp).total_seconds() / 3600.0))
    n = len(ages_h)
    if n == 0:
        return {
            "units_sampled": 0,
            "p50_age_h": None,
            "pct_over_24h": 0.0,
            "pct_over_48h": 0.0,
            "pct_over_tmax": 0.0,
            "pct_over_2tmax": 0.0,
            "tmax_h": float(tmax_h),
        }
    ages_h.sort()
    p50 = ages_h[n // 2]
    over_24 = sum(1 for a in ages_h if a > 24.0) / n
    over_48 = sum(1 for a in ages_h if a > 48.0) / n
    over_tmax = sum(1 for a in ages_h if a > tmax_h) / n
    over_2tmax = sum(1 for a in ages_h if a > (2.0 * tmax_h)) / n
    return {
        "units_sampled": n,
        "p50_age_h": float(p50),
        "pct_over_24h": float(over_24),
        "pct_over_48h": float(over_48),
        "pct_over_tmax": float(over_tmax),
        "pct_over_2tmax": float(over_2tmax),
        "tmax_h": float(tmax_h),
    }


def desired_coverage_level(lag: dict[str, Any] | None) -> int:
    """0=default ... 4=extreme. Based on p50 vs tmax and % boards past tmax."""
    stats = lag if isinstance(lag, dict) else {}
    if int(stats.get("units_sampled") or 0) <= 0:
        return 0
    tmax_h = float(stats.get("tmax_h") or coverage_tmax_h())
    mild_h, severe_h, critical_h, extreme_h = lag_p50_thresholds_h(tmax_h)
    p50 = stats.get("p50_age_h")
    p50_f = float(p50) if p50 is not None else None
    # Prefer tmax-relative shares; fall back to legacy 24h/48h fields.
    pct_tmax = stats.get("pct_over_tmax")
    if pct_tmax is None:
        pct_tmax = stats.get("pct_over_24h")
    pct_2tmax = stats.get("pct_over_2tmax")
    if pct_2tmax is None:
        pct_2tmax = stats.get("pct_over_48h")
    pct_tmax_f = float(pct_tmax or 0.0)
    pct_2tmax_f = float(pct_2tmax or 0.0)
    max_level = len(COVERAGE_SLOTS_LEVELS) - 1
    if (p50_f is not None and p50_f >= extreme_h) or pct_2tmax_f >= LAG_PCT_TMAX_EXTREME:
        return min(4, max_level)
    if (p50_f is not None and p50_f >= critical_h) or pct_2tmax_f >= LAG_PCT_TMAX_CRITICAL:
        return min(3, max_level)
    if (p50_f is not None and p50_f >= severe_h) or pct_2tmax_f >= LAG_PCT_TMAX_SEVERE:
        return min(2, max_level)
    if (
        (p50_f is not None and p50_f >= mild_h)
        or pct_2tmax_f >= LAG_PCT_TMAX_MILD
        or pct_tmax_f >= LAG_PCT_HALF_TMAX_MILD
    ):
        return min(1, max_level)
    return 0

def coverage_step_up_held(state: dict[str, Any] | None) -> bool:
    """True when network throttle stress should block coverage step-up.

    Same calm floor as ``coverage_tick_bonus`` (≥48): under the 32-unit stress
    cap we hold the climb and reallocate share instead of expanding slots /
    melting the box. ``stress_streak`` alone does not hold while the cap is
    still ≥48 — throttle has already expressed load via the cap.
    """
    nt = (state or {}).get("network_throttle") if isinstance(state, dict) else None
    if not isinstance(nt, dict):
        return False
    try:
        units = int(nt.get("units_per_tick") or THROTTLE_CEILING)
    except (TypeError, ValueError):
        units = THROTTLE_CEILING
    return units < COVERAGE_BONUS_MIN_THROTTLE


def normalize_coverage_adaptation(raw: dict[str, Any] | None) -> dict[str, Any]:
    ca = empty_coverage_adaptation()
    if isinstance(raw, dict):
        ca.update(raw)
    try:
        level = int(ca.get("level") or 0)
    except (TypeError, ValueError):
        level = 0
    level = max(0, min(len(COVERAGE_SLOTS_LEVELS) - 1, level))
    ca["level"] = level
    ca["coverage_slots"] = int(COVERAGE_SLOTS_LEVELS[level])
    ca["interval_scale"] = float(COVERAGE_INTERVAL_SCALE_LEVELS[level])
    for key in ("lag_streak", "healthy_streak", "units_sampled"):
        try:
            ca[key] = max(0, int(ca.get(key) or 0))
        except (TypeError, ValueError):
            ca[key] = 0
    return ca


def coverage_adaptation_level(state: dict[str, Any] | None) -> int:
    ca = (state or {}).get("coverage_adaptation") if isinstance(state, dict) else None
    if not isinstance(ca, dict):
        return 0
    try:
        return max(0, min(len(COVERAGE_SLOTS_LEVELS) - 1, int(ca.get("level") or 0)))
    except (TypeError, ValueError):
        return 0


def coverage_slots_for(state: dict[str, Any] | None) -> int:
    ca = (state or {}).get("coverage_adaptation") if isinstance(state, dict) else None
    if isinstance(ca, dict):
        try:
            slots = int(ca.get("coverage_slots") or COVERAGE_SLOTS_DEFAULT)
            return max(COVERAGE_SLOTS_DEFAULT, min(COVERAGE_SLOTS_LEVELS[-1], slots))
        except (TypeError, ValueError):
            pass
    return COVERAGE_SLOTS_DEFAULT


def coverage_interval_scale(state: dict[str, Any] | None) -> float:
    ca = (state or {}).get("coverage_adaptation") if isinstance(state, dict) else None
    if isinstance(ca, dict):
        try:
            scale = float(ca.get("interval_scale") or 1.0)
            return max(COVERAGE_INTERVAL_SCALE_LEVELS[-1], min(1.0, scale))
        except (TypeError, ValueError):
            pass
    return 1.0


def scale_coverage_interval_s(interval_s: int, state: dict[str, Any] | None) -> int:
    """Shorten coverage wait when lagging; floor at 1h."""
    scale = coverage_interval_scale(state)
    base = max(1, int(interval_s))
    if scale >= 0.999:
        return base
    return max(COVERAGE_INTERVAL_FLOOR_S, int(base * scale))


def coverage_tick_bonus(state: dict[str, Any] | None) -> int:
    """Extra units/tick so VIP is not starved when coverage slots rise.

    Only expands total budget when network throttle is calm (≥48). Under a
    32-unit stress cap we reallocate share instead of melting the box.
    At max adaptation (32 coverage slots) this is +24 on top of the throttle
    cap so VIP keeps its reserved share of the base tick.
    """
    extra = max(0, coverage_slots_for(state) - COVERAGE_SLOTS_DEFAULT)
    if extra <= 0:
        return 0
    if throttle_units_cap(state) < COVERAGE_BONUS_MIN_THROTTLE:
        return 0
    return extra


def apply_coverage_adaptation(
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    emit: bool = True,
) -> dict[str, Any]:
    """Raise/lower coverage slots + interval scale from lag sensor; persist."""
    now = now or datetime.now(timezone.utc)
    ca = normalize_coverage_adaptation(
        state.get("coverage_adaptation")
        if isinstance(state.get("coverage_adaptation"), dict)
        else None
    )
    state["coverage_adaptation"] = ca
    catalog_keys: set[str] | None = None
    try:
        from poll_units import load_poll_ats_slugs

        catalog_keys = {f"{plat}:{slug}" for plat, slug in load_poll_ats_slugs(now=now)}
    except Exception:
        catalog_keys = None
    lag = measure_coverage_lag(
        state.get("units"), now=now, catalog_keys=catalog_keys
    )
    desired = desired_coverage_level(lag)
    prev_level = int(ca.get("level") or 0)
    throttle_hold = coverage_step_up_held(state)

    ca["p50_age_h"] = lag.get("p50_age_h")
    ca["pct_over_24h"] = lag.get("pct_over_24h")
    ca["pct_over_48h"] = lag.get("pct_over_48h")
    ca["pct_over_tmax"] = lag.get("pct_over_tmax")
    ca["pct_over_2tmax"] = lag.get("pct_over_2tmax")
    ca["tmax_h"] = lag.get("tmax_h")
    ca["units_sampled"] = int(lag.get("units_sampled") or 0)

    if desired > prev_level:
        ca["healthy_streak"] = 0
        if throttle_hold:
            # Respect network_throttle: hold climb while stressed / capped.
            ca["lag_streak"] = 0
        else:
            ca["lag_streak"] = int(ca.get("lag_streak") or 0) + 1
            if int(ca["lag_streak"]) >= LAG_CONFIRM_TICKS:
                ca["level"] = min(len(COVERAGE_SLOTS_LEVELS) - 1, prev_level + 1)
                ca["lag_streak"] = 0
    elif desired < prev_level:
        ca["healthy_streak"] = int(ca.get("healthy_streak") or 0) + 1
        ca["lag_streak"] = 0
        if int(ca["healthy_streak"]) >= COVERAGE_HEALTHY_RECOVER_TICKS:
            ca["level"] = max(0, prev_level - 1)
            ca["healthy_streak"] = 0
    else:
        if desired == 0:
            ca["healthy_streak"] = int(ca.get("healthy_streak") or 0) + 1
            ca["lag_streak"] = 0
            if (
                prev_level > 0
                and int(ca["healthy_streak"]) >= COVERAGE_HEALTHY_RECOVER_TICKS
            ):
                ca["level"] = max(0, prev_level - 1)
                ca["healthy_streak"] = 0
        else:
            # Lag still warrants current level — hold, reset opposing streak.
            ca["lag_streak"] = 0
            ca["healthy_streak"] = 0

    level = int(ca["level"])
    ca["coverage_slots"] = int(COVERAGE_SLOTS_LEVELS[level])
    ca["interval_scale"] = float(COVERAGE_INTERVAL_SCALE_LEVELS[level])
    reasons: list[str] = []
    peak = max(desired, level)
    if peak >= 4:
        reasons.append("lag_extreme")
    elif peak >= 3:
        reasons.append("lag_critical")
    elif peak >= 2:
        reasons.append("lag_severe")
    elif peak >= 1:
        reasons.append("lag_mild")
    if level > prev_level:
        reasons.append("step_up")
    elif level < prev_level:
        reasons.append("step_down")
    elif desired > prev_level and throttle_hold:
        reasons.append("throttle_hold")
    ca["reason"] = ",".join(reasons) if reasons else "ok"
    ca["updated_at"] = now.astimezone(timezone.utc).isoformat()

    if emit:
        try:
            from poll_log import emit_metrics

            emit_metrics({
                "type": "coverage_adaptation",
                "coverage_slots": int(ca["coverage_slots"]),
                "level": int(ca["level"]),
                "prev_level": prev_level,
                "interval_scale": float(ca["interval_scale"]),
                "reason": ca["reason"],
                "p50_age_h": ca.get("p50_age_h"),
                "pct_over_24h": ca.get("pct_over_24h"),
                "pct_over_48h": ca.get("pct_over_48h"),
                "pct_over_tmax": ca.get("pct_over_tmax"),
                "pct_over_2tmax": ca.get("pct_over_2tmax"),
                "tmax_h": ca.get("tmax_h"),
                "units_sampled": int(ca.get("units_sampled") or 0),
                "lag_streak": int(ca.get("lag_streak") or 0),
                "healthy_streak": int(ca.get("healthy_streak") or 0),
            })
        except Exception:
            pass
        if level != prev_level:
            log_backoff_event(
                kind="coverage_adaptation",
                failures=int(ca.get("lag_streak") or 0),
                interval_s=int(ca["coverage_slots"]),
                extra={
                    "reason": ca["reason"],
                    "prev_level": prev_level,
                    "level": level,
                    "interval_scale": ca["interval_scale"],
                },
            )
    return ca
