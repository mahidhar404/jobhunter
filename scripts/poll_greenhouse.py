#!/usr/bin/env python3
"""Greenhouse-owned continuous-poll knobs (VIP peer; do not touch Lever/Ashby).

Goals
-----
* Keep Greenhouse as fresh as safely possible inside the 15–30m VIP SLA.
* Prefer ACTIVE boards; stretch quiet WARM boards on cheap 304s so they do
  not starve Lever / Ashby / coverage ATS of VIP slots.
* Back off per-unit on fail / 429 / circuit — never open a Greenhouse
  family-wide / source-level circuit from these helpers.

Wired from ``poll_units`` + a tiny GH-gated branch in ``_due_ats_units``.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Sequence

PLATFORM = "greenhouse"

# ACTIVE: 15m floor (still inside VIP 15–30m band). WARM stays 20m base.
GH_ACTIVE_BASE_S = 15 * 60
GH_WARM_BASE_S = 20 * 60
# Quiet WARM 304 stretch — free VIP slots without parking past ~45m.
GH_304_STRETCH_AFTER = 2
GH_304_MAX_S = 45 * 60
# Force unconditional listing GET after this many consecutive 304s.
# Greenhouse weak ETags can 304 while unknown relevant jobs remain (incomplete
# ingest) or while the job-id set changed — without a body GET we never heal.
GH_FORCE_BODY_AFTER_304 = 6
# Unit circuits only (never family-wide). Faster than global CIRCUIT_FAILURES=5.
GH_CIRCUIT_FAILURES = 3
GH_CIRCUIT_OPEN_S = 30 * 60
GH_429_CIRCUIT_OPEN_S = 45 * 60
# Of VIP interval-due slots, cap Greenhouse WARM so peers keep room.
# ACTIVE Greenhouse is never capped by this share.
GH_VIP_WARM_SHARE = 0.40
GH_VIP_WARM_FLOOR = 8


def is_greenhouse(platform: str | None) -> bool:
    return (platform or "").strip().lower() == PLATFORM


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def active_base_s() -> int:
    return max(10 * 60, _env_int("JOBHUNTER_GH_ACTIVE_BASE_S", GH_ACTIVE_BASE_S))


def warm_base_s() -> int:
    return max(15 * 60, _env_int("JOBHUNTER_GH_WARM_BASE_S", GH_WARM_BASE_S))


def unit_base_s(tier: str) -> int:
    """Starting interval for a Greenhouse unit (ACTIVE tighter than WARM)."""
    if (tier or "").upper() == "ACTIVE":
        return active_base_s()
    return warm_base_s()


def warm_304_max_s() -> int:
    return max(warm_base_s(), _env_int("JOBHUNTER_GH_304_MAX_S", GH_304_MAX_S))


def force_body_after_304() -> int:
    """Consecutive listing 304s before the next Greenhouse GET drops validators."""
    return max(2, _env_int("JOBHUNTER_GH_FORCE_BODY_AFTER_304", GH_FORCE_BODY_AFTER_304))


def should_force_listing_body(entry: dict[str, Any] | None) -> bool:
    """True when conditional GET would mask a Greenhouse miss.

    * pending fingerprint != promoted fingerprint → prior body never ingested
    * etag_useless_streak (GH 304 counter) >= force threshold → heal sticky ETag
    * disable_etag already set → keep forcing body
    """
    if not isinstance(entry, dict):
        return False
    if entry.get("disable_etag"):
        return True
    pending = (entry.get("pending_fingerprint") or "").strip()
    fp = (entry.get("fingerprint") or "").strip()
    if pending and fp and pending != fp:
        return True
    try:
        streak = int(entry.get("etag_useless_streak") or 0)
    except (TypeError, ValueError):
        streak = 0
    return streak >= force_body_after_304()


def circuit_failures() -> int:
    return max(2, _env_int("JOBHUNTER_GH_CIRCUIT_FAILURES", GH_CIRCUIT_FAILURES))


def circuit_open_s(*, rate_limited: bool = False) -> int:
    if rate_limited:
        return max(15 * 60, _env_int("JOBHUNTER_GH_429_CIRCUIT_OPEN_S", GH_429_CIRCUIT_OPEN_S))
    return max(15 * 60, _env_int("JOBHUNTER_GH_CIRCUIT_OPEN_S", GH_CIRCUIT_OPEN_S))


def vip_warm_share() -> float:
    return min(0.75, max(0.15, _env_float("JOBHUNTER_GH_VIP_WARM_SHARE", GH_VIP_WARM_SHARE)))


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
    after = max(1, _env_int("JOBHUNTER_GH_304_STRETCH_AFTER", GH_304_STRETCH_AFTER))
    if streak < after:
        return base
    steps = streak - after + 1
    # 20m → 30m → 45m (cap); never jumps to VIP 2h park on 304 alone.
    stretched = int(round(base * (1.5 ** steps)))
    return max(base, min(warm_304_max_s(), stretched))


def open_unit_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    rate_limited: bool = False,
    reason: str | None = None,
) -> None:
    """Open a per-board Greenhouse circuit. Never touches family/source state."""
    secs = circuit_open_s(rate_limited=rate_limited)
    until = (now + timedelta(seconds=secs)).replace(tzinfo=timezone.utc)
    rec["circuit_open_until"] = until.isoformat()
    rec["circuit_reason"] = (reason or ("http_429" if rate_limited else "gh_unit_failures"))[:300]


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
        open_unit_circuit(rec, now, rate_limited=False, reason="gh_unit_failures")
        return True
    return False


def select_vip_interval_due(
    rows: Sequence[tuple[Any, ...]],
    vip_slots: int,
) -> list[tuple[Any, ...]]:
    """Fill VIP interval-due slots with a Greenhouse WARM share cap.

    ``rows`` are ``(tier_rank, last_checked, plat, slug)`` already sorted
    ACTIVE-first. Non-Greenhouse rows and Greenhouse ACTIVE are uncapped;
    Greenhouse WARM/COLD are limited to ``vip_warm_share`` of ``vip_slots``.
    """
    cap = max(1, int(vip_slots))
    warm_cap = max(
        GH_VIP_WARM_FLOOR,
        int(round(cap * vip_warm_share())),
    )
    warm_cap = min(warm_cap, cap)
    out: list[tuple[Any, ...]] = []
    gh_warm = 0
    for row in rows:
        if len(out) >= cap:
            break
        if len(row) < 4:
            continue
        tier_rank, _last, plat, _slug = row[0], row[1], row[2], row[3]
        plat_l = str(plat or "").strip().lower()
        if plat_l == PLATFORM and int(tier_rank) > 0:
            if gh_warm >= warm_cap:
                continue
            gh_warm += 1
        out.append(tuple(row))
    return out


def should_defer_warm_304(
    rec: dict[str, Any] | None,
    tier: str,
    *,
    elapsed_s: float | None,
    tmax_s: int,
) -> bool:
    """Defer quiet GH WARM mid-stretch when somehow still interval-due early.

    Never defers past ``tmax_s`` (coverage floor). ACTIVE never deferred.
    """
    if (tier or "").upper() == "ACTIVE":
        return False
    if not isinstance(rec, dict):
        return False
    streak = int(rec.get("consecutive_304") or 0)
    after = max(1, _env_int("JOBHUNTER_GH_304_STRETCH_AFTER", GH_304_STRETCH_AFTER))
    if streak < after:
        return False
    if elapsed_s is None:
        return False
    if elapsed_s >= int(tmax_s):
        return False
    # Defer only when last check is still inside the stretched wait.
    try:
        want = int(rec.get("interval_s") or warm_base_s())
    except (TypeError, ValueError):
        want = warm_base_s()
    return elapsed_s < want
