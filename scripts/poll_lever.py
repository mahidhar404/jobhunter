#!/usr/bin/env python3
"""Lever-owned continuous-poll knobs (VIP peer; do not touch Greenhouse/Ashby).

Goals
-----
* Pull newest Lever postings as fresh as safely possible inside the VIP
  15–30m band (ACTIVE 15m; WARM 20m base).
* Stretch quiet WARM boards on cheap 304s so they do not starve ACTIVE Lever
  / Greenhouse / Ashby / coverage ATS of VIP slots — never park past ~60m
  and never past unit ``t_max`` (coverage preserved).
* Back off per-unit on 429 / fail circuits — never open a Lever family-wide
  / source-level circuit from these helpers. Host pause lives in scrape_ats.

Wired from ``poll_units`` + a tiny Lever-gated branch in ``_due_ats_units``.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

PLATFORM = "lever"

# ACTIVE: 15m floor (still inside VIP 15–30m). WARM stays 20m base.
LEVER_ACTIVE_BASE_S = 15 * 60
LEVER_WARM_BASE_S = 20 * 60
# Quiet WARM 304 stretch — free VIP slots without parking past ~60m.
LEVER_304_STRETCH_AFTER = 2
LEVER_304_MAX_S = 60 * 60
# Unit circuits only (never family-wide).
LEVER_CIRCUIT_FAILURES = 3
LEVER_CIRCUIT_OPEN_S = 30 * 60
LEVER_429_CIRCUIT_OPEN_S = 45 * 60


def is_lever(platform: str | None) -> bool:
    return (platform or "").strip().lower() == PLATFORM


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def active_base_s() -> int:
    return max(10 * 60, _env_int("JOBHUNTER_LEVER_ACTIVE_BASE_S", LEVER_ACTIVE_BASE_S))


def warm_base_s() -> int:
    return max(15 * 60, _env_int("JOBHUNTER_LEVER_WARM_BASE_S", LEVER_WARM_BASE_S))


def unit_base_s(tier: str) -> int:
    """Starting interval for a Lever unit (ACTIVE tighter than WARM)."""
    if (tier or "").upper() == "ACTIVE":
        return active_base_s()
    return warm_base_s()


def warm_304_max_s() -> int:
    return max(warm_base_s(), _env_int("JOBHUNTER_LEVER_304_MAX_S", LEVER_304_MAX_S))


def circuit_failures() -> int:
    return max(2, _env_int("JOBHUNTER_LEVER_CIRCUIT_FAILURES", LEVER_CIRCUIT_FAILURES))


def circuit_open_s(*, rate_limited: bool = False) -> int:
    if rate_limited:
        return max(
            15 * 60,
            _env_int("JOBHUNTER_LEVER_429_CIRCUIT_OPEN_S", LEVER_429_CIRCUIT_OPEN_S),
        )
    return max(15 * 60, _env_int("JOBHUNTER_LEVER_CIRCUIT_OPEN_S", LEVER_CIRCUIT_OPEN_S))


def reset_304_streak(rec: dict[str, Any]) -> None:
    if "consecutive_304" in rec:
        rec["consecutive_304"] = 0


def interval_after_skipped_304(rec: dict[str, Any], tier: str) -> int:
    """Cheap If-None-Match: ACTIVE stays tight; quiet WARM stretches.

    Increments ``consecutive_304`` on the unit record.
    """
    base = unit_base_s(tier)
    streak = int(rec.get("consecutive_304") or 0) + 1
    rec["consecutive_304"] = streak
    if (tier or "").upper() == "ACTIVE":
        return base
    after = max(1, _env_int("JOBHUNTER_LEVER_304_STRETCH_AFTER", LEVER_304_STRETCH_AFTER))
    if streak < after:
        return base
    steps = streak - after + 1
    # 20m → 30m → 45m → 60m (cap); never jumps to VIP 2h park on 304 alone.
    stretched = int(round(base * (1.5 ** steps)))
    return max(base, min(warm_304_max_s(), stretched))


def open_unit_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    rate_limited: bool = False,
    reason: str | None = None,
) -> None:
    """Open a per-board Lever circuit. Never touches family/source state."""
    secs = circuit_open_s(rate_limited=rate_limited)
    until = (now + timedelta(seconds=secs)).replace(tzinfo=timezone.utc)
    rec["circuit_open_until"] = until.isoformat()
    rec["circuit_reason"] = (
        reason or ("http_429" if rate_limited else "lever_unit_failures")
    )[:300]


def apply_failed_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    rate_limited: bool = False,
) -> bool:
    """Return True when a unit circuit was opened this call."""
    need = circuit_failures()
    # Single 429 opens immediately — back off that board without family halt.
    if rate_limited:
        open_unit_circuit(rec, now, rate_limited=True, reason="http_429")
        return True
    if int(rec.get("consecutive_failed") or 0) >= need:
        open_unit_circuit(rec, now, rate_limited=False, reason="lever_unit_failures")
        return True
    return False


def should_defer_warm_304(
    rec: dict[str, Any] | None,
    tier: str,
    *,
    elapsed_s: float | None,
    tmax_s: int,
) -> bool:
    """Defer quiet Lever WARM mid-stretch when somehow still interval-due early.

    Never defers past ``tmax_s`` (coverage floor). ACTIVE never deferred.
    """
    if (tier or "").upper() == "ACTIVE":
        return False
    if not isinstance(rec, dict):
        return False
    streak = int(rec.get("consecutive_304") or 0)
    after = max(1, _env_int("JOBHUNTER_LEVER_304_STRETCH_AFTER", LEVER_304_STRETCH_AFTER))
    if streak < after:
        return False
    if elapsed_s is None:
        return False
    if elapsed_s >= int(tmax_s):
        return False
    try:
        want = int(rec.get("interval_s") or warm_base_s())
    except (TypeError, ValueError):
        want = warm_base_s()
    return elapsed_s < want
