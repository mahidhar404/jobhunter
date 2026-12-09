#!/usr/bin/env python3
"""Work-unit catalog, tiering, and adaptive intervals for continuous poll."""
from __future__ import annotations

import functools
import hashlib
import json
import os
import random
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
SCRIPTS = ROOT / "scripts"

# Starting params (tune from logs)
BACKOFF = 1.15
FLOOR_ACTIVE_S = 20 * 60
FLOOR_WARM_S = 60 * 60  # coverage ATS day mean (was 2h)
FLOOR_COLD_S = 12 * 3600
# Coverage stretch cap. WARM leftover 12h parked Workable/Recruitee off the
# 8-slot rotation for days; floor stays 1h overnight and on weekends too.
COVERAGE_TMAX_S = 4 * 3600
# Prior WARM mean — used to snap leftover healthy 2h parks down to FLOOR_WARM_S.
PREV_FLOOR_WARM_S = 2 * 3600
# Per-tier ceilings: must be >= floor so COLD can actually reach FLOOR_COLD_S.
# (Historical bug: global CEILING_S=4h capped COLD below its 12h floor.)
CEILING_ACTIVE_S = 4 * 3600
CEILING_WARM_S = COVERAGE_TMAX_S
CEILING_COLD_S = 24 * 3600
CEILING_S = CEILING_ACTIVE_S  # backward-compat alias (ACTIVE)
UNITS_PER_TICK_DEFAULT = 64
UNITS_PER_TICK = UNITS_PER_TICK_DEFAULT  # overridden by units_per_tick()
# Reserved ATS mix: never "leftover after VIP fills 64".
ATS_VIP_SLOTS = 52
ATS_COVERAGE_SLOTS = 12
# Adaptive max when coverage lag is extreme (poll_adaptive COVERAGE_SLOTS_LEVELS).
ATS_COVERAGE_SLOTS_MAX = 32
# Tier1 (and non-VIP registry) boards not on HOT — rotate into coverage ticks.
COVERAGE_POOL_MAX = 1500
COVERAGE_POOL_ROTATE_DAYS = 7
# Watchdog-only VIP probes (silence recovery) may use at most this many of the
# VIP slots per tick. Interval-due ACTIVE/20m boards fill the rest first so a
# flood of backed-off boards cannot push median cadence from 20m → 2h.
ATS_VIP_WATCHDOG_SLOTS = 8
RAMP_FRACTION = 0.10
RAMP_DURATION_S = 3600
CIRCUIT_FAILURES = 5
CIRCUIT_OPEN_S = 3600
# Pinpoint / Teamtailor: demote true failures faster — don't infinite-fail spam.
FLAKY_ATS_PLATFORMS = frozenset({"pinpoint", "teamtailor"})
FLAKY_CIRCUIT_FAILURES = 3
FLAKY_CIRCUIT_OPEN_S = 12 * 3600
# Coverage ATS (personio/workable/…) per-board 429 — longer than generic 1h
# fail circuit so rate-limited boards stop thrashing the batch.
COVERAGE_ATS_429_CIRCUIT_OPEN_S = 6 * 3600
# Ashby VIP: back off blockers faster than generic VIP (was 5x1h hammer).
# Invalid whitespace slugs demote via http_404 path; rate/challenge -> 24h.
ASHBY_CIRCUIT_FAILURES = 3
ASHBY_CIRCUIT_OPEN_S = 6 * 3600
ASHBY_CHALLENGE_CIRCUIT_OPEN_S = 24 * 3600
# Built In empty-search circuit: after N consecutive failed/empty ticks,
# skip the source for 2–4h (HTTP-only; never re-enable Scrapling/Playwright).
BUILTIN_CIRCUIT_FAILURES = 3
BUILTIN_CIRCUIT_OPEN_S = 3 * 3600
# Login / challenge / 429 on Built In: open circuit immediately (never CAPTCHA).
BUILTIN_BLOCKER_CIRCUIT_OPEN_S = 6 * 3600
BUILTIN_BLOCKER_MARKERS = (
    "builtin_blocker:",
    "login_wall",
    "login wall",
    "login_or_challenge",
    "challenge",
    "captcha",
    "authwall",
    "http 429 exhausted",
    "too many requests",
)
# Dead VIP board listing (HTTP 404/410): drop from hot rotation for a day.
HTTP_404_COOLDOWN_S = 24 * 3600
# Coverage ATS (BambooHR and peers) that fail this many times in a row are not
# a one-hour blip. The 4h coverage tmax clamp makes the generic 1h circuit a
# no-op — it expires before the next due check — so boards dead for weeks kept
# taking coverage slots. Park them for a week, then allow one probe. VIP
# platforms stay on their own short circuits; 404 demote already drops dead VIP.
CHRONIC_FAIL_STREAK = 12
CHRONIC_FAIL_PARK_S = 7 * 24 * 3600
# Skip scheduling boards with N+ consecutive zero-relevant fetches (never ACTIVE).
ZERO_YIELD_SKIP_COLD = 5
ZERO_YIELD_SKIP_WARM = 10
# VIP ATS boards: daytime 15–30m (20m base). Night quiet (opt-in) does NOT ×3 these.
ATS_VIP_PLATFORMS = frozenset({"greenhouse", "lever", "ashby"})
VIP_UNIT_BASE_S = 20 * 60
# Quiet VIP boards stretch, but stay inside a 2h SLA (not WARM/COLD 12–24h).
VIP_BACKOFF_MAX_S = 2 * 3600
# Cheap drips + Built In keep daytime cadence when night quiet is enabled so
# morning recency is not a 6h hole. Scouts / fat HTML aggregators still take ×3.
NIGHT_EXEMPT_SOURCE_IDS = frozenset({"builtin", "rss_feeds", "himalayas"})
# Cheap 20–30m drips (latest-only). Empty stretch caps at 2h.
DRIP_SOURCE_IDS = frozenset({"himalayas", "rss_feeds"})
# JSON poll-mode is already one/few GETs — drip hourly, not 20m full crawls.
SHALLOW_FEED_SOURCE_IDS = frozenset({"jobicy"})
# Fast recency sources ignore peak floor-anchors (own mean cadence).
FAST_POLL_SOURCE_IDS = frozenset({
    "greenhouse", "lever", "ashby", "builtin",
    "adzuna_us", "adzuna", "rss_feeds", "himalayas",
})
SCOUT_SOURCE_ID_SET = frozenset({"indeed", "linkedin"})
_FEED_AND_SCOUT_IDS = frozenset({
    "builtin", "adzuna_us", "adzuna", "expresskaam", "expresskaam_in", "internshala",
    "remoteok", "remotive", "jobicy", "jobright", "rss_feeds", "himalayas",
    "startupjobs", "fourdayweek", "hackernews",
    "indeed", "linkedin",
})
# Two-phase HTML: page-1 on the 1h drip; full pass at T_max / anchor / new IDs.
SHALLOW_FEED_FULL_TMAX_S = 8 * 3600
REMOTEOK_TMAX_S = 12 * 3600
EXPRESSKAAM_TMAX_S = 8 * 3600
ADZUNA_TMAX_S = 10 * 3600  # full K=13 × 45m
DRIP_JITTER_MIN_MULT = 0.5
DRIP_JITTER_MAX_MULT = 1.5
# Weekday merge-queue order only. Not a fetch gate — every wired source
# keeps its interval 24/7, including after 19:00 ET and on weekends.
PEAK_START_HM = (9, 30)
PEAK_END_HM = (19, 0)
# Slow/floor forced-due anchors + up to 20 min deterministic jitter.
FLOOR_ANCHORS_HM: tuple[tuple[int, int], ...] = (
    (9, 10), (12, 15), (15, 40), (18, 20), (20, 10),
)
FLOOR_ANCHOR_JITTER_S = 20 * 60
FLOOR_ANCHOR_WINDOW_S = 3 * 60
# LinkedIn floor-anchor after Indeed (same 15m as select_family_work catch-up).
SCOUT_FLOOR_ANCHOR_STAGGER_S = 15 * 60
# Auto Discover catch-up: 19:00–08:30 ET weekdays only.
CATCHUP_START_HM = (19, 0)
CATCHUP_END_HM = (8, 30)
FRIDAY_FLOOR_CUTOFF_HM = (16, 0)

# Tier-0 hot feeds: never schedule faster than this SLA when backing off.
HOT_TIER0_SOURCE_IDS = frozenset({"linkedin", "builtin", "himalayas"})
FLOOR_TIER0_S = 15 * 60
# Mild backoff cap for tier-0 (failures stretch interval but stay responsive).
TIER0_BACKOFF_MAX_S = 2 * 3600
# Dead RSS/Himalayas stretch toward 2h, not 24h; a hit snaps back to drip.
DRIP_CEILING_S = 2 * 3600
SHALLOW_FEED_CEILING_S = 4 * 3600
# Never solve CAPTCHA; lean poll opens this immediately on challenge markers.
SCOUT_CIRCUIT_OPEN_S = 36 * 3600
SCOUT_CHALLENGE_MARKERS = (
    "429",
    "captcha",
    "challenge",
    "too many requests",
    "blocked",
    "/signup",
    "authwall",
    # Indeed/LinkedIn guest walls — open circuit, never solve CAPTCHA.
    "login_wall",
    "login wall",
)

# Night quiet hours (local wall clock). Opt-in only — default OFF so overnight
# uses the same daytime cadence (Yogesh policy 2026-09-14). When enabled via
# JOBHUNTER_NIGHT_QUIET=1, stretch intervals + cut units/tick without mutating
# stored day-rate state. Quiet while local_hour >= start OR local_hour < end
# (default window 18:00–09:00 America/New_York).
DEFAULT_POLL_TZ = "America/New_York"
NIGHT_QUIET_START_HOUR = 18
NIGHT_QUIET_END_HOUR = 9
NIGHT_INTERVAL_MULTIPLIER = 3.0
NIGHT_UNITS_FRACTION = 0.25


def night_quiet_enabled() -> bool:
    """Kill switch: night quiet is OFF unless JOBHUNTER_NIGHT_QUIET is truthy.

    Accepts 1/true/yes/on (case-insensitive). Unset / 0 / false / empty → OFF.
    """
    raw = (os.environ.get("JOBHUNTER_NIGHT_QUIET") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _is_ats_platform(platform: str | None) -> bool:
    plat = (platform or "").strip().lower()
    if not plat:
        return False
    if plat in ATS_VIP_PLATFORMS:
        return True
    return plat not in _FEED_AND_SCOUT_IDS


def poll_tz() -> ZoneInfo:
    name = (os.environ.get("JOBHUNTER_POLL_TZ") or DEFAULT_POLL_TZ).strip()
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo(DEFAULT_POLL_TZ)


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def units_per_tick() -> int:
    """Per-tick ATS unit budget; env JOBHUNTER_UNITS_PER_TICK overrides default."""
    global UNITS_PER_TICK
    val = _env_int("JOBHUNTER_UNITS_PER_TICK", UNITS_PER_TICK_DEFAULT)
    UNITS_PER_TICK = val
    return val


def _env_float(name: str, default: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def in_night_quiet_hours(now: datetime | None = None) -> bool:
    """True during local quiet window [start, 24) ∪ [0, end).

    Always False unless ``JOBHUNTER_NIGHT_QUIET`` is explicitly enabled.
    """
    if not night_quiet_enabled():
        return False
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(poll_tz())
    start = _env_int("JOBHUNTER_NIGHT_QUIET_START", NIGHT_QUIET_START_HOUR)
    end = _env_int("JOBHUNTER_NIGHT_QUIET_END", NIGHT_QUIET_END_HOUR)
    start = max(0, min(23, start))
    end = max(0, min(23, end))
    hour = local.hour
    if start == end:
        return False  # disabled / no-op window
    if start > end:
        return hour >= start or hour < end
    return start <= hour < end


def night_interval_multiplier(now: datetime | None = None) -> float:
    if not in_night_quiet_hours(now):
        return 1.0
    mult = _env_float("JOBHUNTER_NIGHT_INTERVAL_MULT", NIGHT_INTERVAL_MULTIPLIER)
    return max(1.0, mult)


def night_quiet_exempt(
    *,
    source_id: str | None = None,
    platform: str | None = None,
) -> bool:
    """VIP ATS + Built In + cheap drips keep daytime cadence through quiet hours."""
    plat = (platform or source_id or "").strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        return True
    sid = (source_id or "").strip().lower()
    return sid in NIGHT_EXEMPT_SOURCE_IDS


def effective_interval_s(
    interval_s: int,
    now: datetime | None = None,
    *,
    source_id: str | None = None,
    platform: str | None = None,
) -> int:
    """Apply night multiplier to a base interval without mutating stored state.

    VIP ATS, Built In, and cheap drips (RSS / Himalayas) are exempt — quiet
    hours must not turn a 20–30m drip into a multi-hour morning hole.
    Weekends use the same interval as weekdays (no 4h clamp).
    """
    base = max(1, int(interval_s))
    if night_quiet_exempt(source_id=source_id, platform=platform):
        return base
    mult = night_interval_multiplier(now)
    if mult <= 1.0:
        return base
    return max(base, int(base * mult))


def night_units_limit(base_limit: int, now: datetime | None = None) -> int:
    """Reduce ATS units/tick during quiet hours; restore full budget by day."""
    limit = max(1, int(base_limit))
    if not in_night_quiet_hours(now):
        return limit
    frac = _env_float("JOBHUNTER_NIGHT_UNITS_FRACTION", NIGHT_UNITS_FRACTION)
    frac = min(1.0, max(0.05, frac))
    return max(1, int(limit * frac))

# Poll cruise terms — chosen for ≥~95% unique relevant coverage vs Discover
# full sets (see skyvern_runtime/continuous_poll_discovery_merge/PLAN.md §A).
# Catch-up still uses Discover-depth full term fanout for the off-window.
ADZUNA_CONTINUOUS_TERMS = [
    "machine learning engineer",
    "data engineer",
    "research engineer",
    "generative ai engineer",
    "ml platform engineer",
    "applied scientist",
    "llm engineer",
    "analytics engineer",
    "mlops engineer",
    "ai research scientist",
    # Expanded from prior K=10 (85.6% live) → K=12 (~96% live) → K=13 (CV).
    "data scientist",
    "ai engineer",
    # CV is a real US target family (live 7d Open rows). NLP stays Discover-only
    # so K stays 13 (~10h at 45m) instead of stretching toward 11h.
    "computer vision engineer",
]
# Discover-only Adzuna tail (dropped from poll): nlp.

BUILTIN_CONTINUOUS_TERMS = [
    "data scientist",
    "data engineer",
    "data analyst",
    "ai engineer",
    "research scientist",
    "machine learning engineer",
    # Expanded from prior K=6 (94% live) → K=7 (~97.7% live / 95.6% offline).
    "analytics engineer",
]
# Discover-only Built In tails: applied scientist, mlops, CV, BI, generative ai.
# Lean poll drips 2 terms/tick (round-robin). Was 1 term × 2 pages × days=1 —
# that starved coverage (~36% of same-day search URLs never walked). Still
# avoid the full K=7 × deep crawl in one tick (429 risk).

# Drop devops — RemoteOK devops tag floods SRE/infra unrelated to ML/data.
# Poll also unions untagged /api (see scrape_remoteok.query_urls).
REMOTEOK_CONTINUOUS_TAGS = ("python", "data", "ml", "ai", "datascience")
# data-science alone starved ML/DE titles on engineering boards.
JOBICY_CONTINUOUS_INDUSTRIES = ("data-science", "engineering")

# Scout slow-lane: rotate terms/run through full Discover list (exclusive
# attr is flat; title-proxy core leads so early slices stay high-recall).
# Catch-up / Discover still run all SEARCH_TERMS via scout.py default.
# Do NOT include "staff …" terms — management_track prunes Staff/Principal/Lead
# at dedup, so those queries burn LinkedIn quota for near-zero relevant_new.
SCOUT_CONTINUOUS_TERMS = [
    "data scientist",
    "ai engineer",
    "machine learning engineer",
    "research engineer",
    "applied scientist",
    "data engineer",
    "mlops engineer",
    "generative ai engineer",
    "llm engineer",
    "analytics engineer",
    "ai research scientist",
    "ml platform engineer",
    "computer vision engineer",
    "nlp engineer",
    "applied machine learning",
]
# Toward full bank per peak day at 1h ticks (15 terms / 8 per tick ≈ 2h).
SCOUT_TERMS_PER_RUN_DEFAULT = 8  # clamp 4–10
SCOUT_TERMS_PER_RUN_MIN = 4
SCOUT_TERMS_PER_RUN_MAX = 10
# Depth+date exp 2026-09-17: 15→40 adds ~10–25 URLs/term; 30→40 still +10
# Indeed / +7–10 LinkedIn novel at ~same novel/s. Keep hours_old=24 — LinkedIn
# 72h@30 replaced most of the 24h set (worse fresh density); Indeed 72h@30
# matched 24h@30 (widening alone useless without a higher results cap).
# 2026-09-27: 40→50 — same hourly cadence / 8 terms; extra page depth only.
# Do not raise terms_per_run in the same change (429 risk).
SCOUT_POLL_RESULTS_PER_TERM = 50
SCOUT_LEAN_HOURS_OLD = 24  # LinkedIn f_TPR=r86400; Indeed dateOnIndeed 24h
# Catch-up / post-gap floor when last_ok is stale (was only Monday first-peak).
SCOUT_CATCHUP_HOURS_OLD_CAP = 72
# No Early applicant / Under-10 filter: JobSpy has no f_EA (only easy_apply→f_AL).

INTERVAL_BUILTIN_S = 60 * 60  # was 30m; hourly ticks (peak + night-exempt)
INTERVAL_ADZUNA_TERM_S = 45 * 60
# Cheap drips: Himalayas at floor (15m) for recency; RSS staggered separately.
# Never faster than HOT_TIER0 15m; empty may stretch to DRIP_CEILING.
INTERVAL_DRIP_HIMALAYAS_S = FLOOR_TIER0_S
INTERVAL_DRIP_RSS_S = 30 * 60
INTERVAL_SHALLOW_FEED_S = 60 * 60  # Jobicy --poll-mode (1 JSON GET)
INTERVAL_JOBRIGHT_S = 2 * 3600  # signed-in headless Chromium; VNC only to refresh login
# Remotive: cheap one-GET JSON (peer Jobicy). Mean 1h (was 4h); T_max stays 8h.
INTERVAL_REMOTIVE_S = 60 * 60
# Startup Jobs RSS, 4dayweek JSON, HN jobstories: a few public GETs, no key.
INTERVAL_PUBLIC_BOARD_S = 60 * 60
# RemoteOK: 3 tagged JSON GETs (~1 req/s). Mean 1h (was 4h).
# Empty stays at mean; failures backoff up to REMOTEOK_TMAX_S (12h).
INTERVAL_REMOTEOK_S = 60 * 60
# Indeed + LinkedIn hourly, day and night, including weekends.
INTERVAL_SCOUT_INDEED_S = 60 * 60
INTERVAL_SCOUT_LINKEDIN_S = 60 * 60


def scout_terms_per_run() -> int:
    """How many scout terms to walk per lean-poll run (4–10)."""
    n = _env_int(
        "JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN",
        SCOUT_TERMS_PER_RUN_DEFAULT,
    )
    return max(SCOUT_TERMS_PER_RUN_MIN, min(SCOUT_TERMS_PER_RUN_MAX, n))


def scout_results_per_term() -> int:
    n = _env_int("JOBHUNTER_SCOUT_POLL_RESULTS_PER_TERM", SCOUT_POLL_RESULTS_PER_TERM)
    return max(1, min(60, n))


def scout_circuit_open_s() -> int:
    return max(3600, _env_int("JOBHUNTER_SCOUT_CIRCUIT_OPEN_S", SCOUT_CIRCUIT_OPEN_S))


def scout_error_is_challenge(text: str | None) -> bool:
    """True when stderr/stdout suggests 429 / CAPTCHA / auth challenge."""
    blob = (text or "").lower()
    if not blob:
        return False
    return any(m in blob for m in SCOUT_CHALLENGE_MARKERS)


def builtin_error_is_blocker(text: str | None) -> bool:
    """True when Built In hit login / challenge / CAPTCHA / hard 429."""
    blob = (text or "").lower()
    if not blob:
        return False
    # Builtin child stdout often includes concurrent ATS JSON warnings; those
    # are not Built In login/429 blockers.
    if "ats json fetch failed" in blob and (
        "too many requests" in blob or "error 429" in blob
    ):
        return False
    specific = tuple(
        m for m in BUILTIN_BLOCKER_MARKERS if m != "too many requests"
    )
    if any(m in blob for m in specific):
        return True
    if "too many requests" in blob or "error 429" in blob:
        return (
            "builtin_blocker" in blob
            or "builtin.com" in blob
            or "http 429 exhausted" in blob
        )
    return False


def open_builtin_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    open_s: int | None = None,
    reason: str | None = None,
) -> None:
    """Open Built In circuit immediately on login/challenge (never solves CAPTCHA)."""
    from poll_backoff import log_backoff_event

    secs = (
        BUILTIN_BLOCKER_CIRCUIT_OPEN_S
        if open_s is None
        else max(3600, int(open_s))
    )
    until = (now + timedelta(seconds=secs)).replace(tzinfo=timezone.utc)
    rec["circuit_open_until"] = until.isoformat()
    rec["circuit_reason"] = str(reason or "builtin_blocker")[:300]
    log_backoff_event(
        kind="builtin_circuit_open",
        source_id="builtin",
        failures=int(rec.get("consecutive_failed") or 1),
        interval_s=int(secs),
        outcome="failed",
    )


def builtin_terms_per_run() -> int:
    """How many Built In search terms to walk per lean-poll tick (1–3)."""
    n = _env_int("JOBHUNTER_CONTINUOUS_POLL_BUILTIN_TERMS_PER_RUN", 2)
    return max(1, min(3, n))


def next_builtin_terms(
    state: dict[str, Any],
    *,
    n: int | None = None,
) -> list[str]:
    """Round-robin Built In terms per poll tick; advance persistent cursor."""
    terms = BUILTIN_CONTINUOUS_TERMS
    if not terms:
        return []
    n = builtin_terms_per_run() if n is None else max(1, min(3, int(n)))
    idx = int(state.get("builtin_term_idx") or 0) % len(terms)
    out = [terms[(idx + i) % len(terms)] for i in range(n)]
    state["builtin_term_idx"] = (idx + n) % len(terms)
    # Parallel ATS/feeds/scouts ticks snapshot this cursor. Only a tick that
    # actually advanced it may persist (see continuous_poll._apply_scratch_state).
    state["_builtin_term_idx_dirty"] = True
    return out


def next_scout_terms(
    state: dict[str, Any],
    source_id: str,
    *,
    n: int | None = None,
) -> list[str]:
    """Round-robin ``n`` terms for one scout source; advance persistent cursor."""
    n = (
        scout_terms_per_run()
        if n is None
        else max(1, min(SCOUT_TERMS_PER_RUN_MAX, int(n)))
    )
    terms = SCOUT_CONTINUOUS_TERMS
    if not terms:
        return []
    cursors = state.setdefault("scout_term_idx", {})
    if not isinstance(cursors, dict):
        cursors = {}
        state["scout_term_idx"] = cursors
    idx = int(cursors.get(source_id) or 0) % len(terms)
    out = [terms[(idx + i) % len(terms)] for i in range(n)]
    cursors[source_id] = (idx + n) % len(terms)
    return out


def open_scout_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    open_s: int | None = None,
    reason: str | None = None,
) -> None:
    """Open scout source circuit for open_s (default 36h). Never solves CAPTCHA."""
    secs = scout_circuit_open_s() if open_s is None else max(3600, int(open_s))
    until = (now + timedelta(seconds=secs)).replace(tzinfo=timezone.utc)
    rec["circuit_open_until"] = until.isoformat()
    if reason:
        rec["circuit_reason"] = str(reason)[:300]

SLUG_PATTERNS: dict[str, re.Pattern[str]] = {}


def _load_slug_patterns() -> dict[str, re.Pattern[str]]:
    global SLUG_PATTERNS
    if SLUG_PATTERNS:
        return SLUG_PATTERNS
    try:
        from ats_slug_patterns import SLUG_PATTERNS as _sp
        SLUG_PATTERNS = dict(_sp)
    except Exception:
        pass
    return SLUG_PATTERNS


def unit_key(source_id: str, unit_id: str) -> str:
    return f"{source_id}:{unit_id}"


def parse_unit_key(key: str) -> tuple[str, str]:
    if ":" not in key:
        return key, key
    a, b = key.split(":", 1)
    return a, b


def empty_unit_state(*, interval_s: int = FLOOR_WARM_S) -> dict[str, Any]:
    try:
        from poll_adaptive import empty_ewma
        ewma = empty_ewma()
    except Exception:
        ewma = {
            "relevant_new": None,
            "latency_ms": None,
            "error_rate": None,
            "empty_streak": 0,
        }
    return {
        "last_checked_at": None,
        "interval_s": interval_s,
        "tier": "WARM",
        "outcome": None,
        "consecutive_unchanged": 0,
        "consecutive_failed": 0,
        "last_change_at": None,
        "circuit_open_until": None,
        "fingerprint": None,
        "runs": 0,
        "last_ok_at": None,
        "ewma": ewma,
    }


def jitter_seed_ts(unit: str, interval_s: int, now: datetime) -> str:
    h = int(hashlib.sha256(unit.encode()).hexdigest()[:8], 16)
    offset = h % max(interval_s, 1)
    past = now - timedelta(seconds=offset)
    return past.replace(tzinfo=timezone.utc).isoformat()


def load_hot_slugs() -> list[tuple[str, str]]:
    try:
        from scrape_ats import load_hot_allowlist
        allow = load_hot_allowlist()
    except Exception:
        return []
    out: list[tuple[str, str]] = []
    for plat, slugs in allow.items():
        for slug in slugs:
            out.append((plat, slug))
    return out


_COVERAGE_POOL_CACHE: tuple[Any, list[tuple[str, str]]] | None = None


def load_coverage_pool_slugs(
    *,
    now: datetime | None = None,
    max_n: int | None = None,
) -> list[tuple[str, str]]:
    """Tier1 boards missing from HOT — rotate a capped set into coverage ticks.

    Does not promote into the HOT allowlist (VIP 20m lane stays intact). Day
    buckets rotate so long-tail boards get coverage slots over a week.
    The ranking is reused while the allowlist objects, day bucket, and cap
    stay put. Callers receive a copy.
    """
    try:
        from scrape_ats import load_cold_tier1, load_hot_allowlist
        hot = load_hot_allowlist()
        tier1 = load_cold_tier1()
    except Exception:
        return []
    cap = COVERAGE_POOL_MAX if max_n is None else max(0, int(max_n))
    if cap <= 0:
        return []
    ts = now or datetime.now(timezone.utc)
    day_i = int(ts.astimezone(timezone.utc).timestamp() // 86400)
    rotate = max(1, int(COVERAGE_POOL_ROTATE_DAYS))
    bucket = day_i % rotate
    cache_key = (id(hot), id(tier1), bucket, cap, rotate)
    global _COVERAGE_POOL_CACHE
    if _COVERAGE_POOL_CACHE is not None and _COVERAGE_POOL_CACHE[0] == cache_key:
        return list(_COVERAGE_POOL_CACHE[1])
    missing: list[tuple[str, str]] = []
    for plat, slugs in sorted(tier1.items()):
        hot_set = hot.get(plat) or set()
        for slug in sorted(slugs):
            if slug not in hot_set:
                missing.append((plat, slug))
    if not missing:
        _COVERAGE_POOL_CACHE = (cache_key, [])
        return []
    # Stable shuffle into rotate buckets, then take first ``cap``.
    ranked: list[tuple[int, str, str]] = []
    for plat, slug in missing:
        h = int(hashlib.sha256(f"{plat}:{slug}".encode()).hexdigest()[:8], 16)
        ranked.append((h % rotate, plat, slug))
    ranked.sort(key=lambda t: (0 if t[0] == bucket else 1, t[0], t[1], t[2]))
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for _b, plat, slug in ranked:
        key = (plat, slug)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
        if len(out) >= cap:
            break
    _COVERAGE_POOL_CACHE = (cache_key, out)
    return list(out)


def load_poll_ats_slugs(*, now: datetime | None = None) -> list[tuple[str, str]]:
    """HOT allowlist ∪ rotating coverage pool (deduped)."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for plat, slug in load_hot_slugs():
        key = (plat, slug)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    for plat, slug in load_coverage_pool_slugs(now=now):
        key = (plat, slug)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def build_ats_units() -> list[tuple[str, str, str]]:
    """Return (source_id, unit_id, platform) for ATS boards."""
    units: list[tuple[str, str, str]] = []
    for plat, slug in load_poll_ats_slugs():
        sid = plat if plat in _ats_source_ids() else f"ats-{plat}"
        units.append((plat, slug, plat))
    return units


def _ats_source_ids() -> set[str]:
    try:
        from discovery_sources import ATS_SOURCE_IDS
        return set(ATS_SOURCE_IDS)
    except Exception:
        return set()


_ACTIVE_SLUGS_FROM_DB_CACHE: tuple[
    float, str, int, frozenset[tuple[str, str]]
] | None = None
# utc_day, days, max created_at iso in window, slug set — survives jobs.db mtime bumps
_ACTIVE_SLUGS_WATERMARK: tuple[str, int, str, frozenset[tuple[str, str]]] | None = None


def clear_active_slugs_from_db_cache() -> None:
    global _ACTIVE_SLUGS_FROM_DB_CACHE, _ACTIVE_SLUGS_WATERMARK
    _ACTIVE_SLUGS_FROM_DB_CACHE = None
    _ACTIVE_SLUGS_WATERMARK = None


def _slugs_from_job_url(
    url: str,
    patterns: dict,
    out: set[tuple[str, str]],
) -> None:
    for plat, pat in patterns.items():
        m = pat.search(url)
        if m:
            out.add((plat, m.group(1).lower()))
            return


def _max_created_at_since(conn, cutoff: str) -> str | None:
    try:
        row = conn.execute(
            "SELECT MAX(created_at) AS m FROM jobs WHERE created_at >= ?",
            (cutoff,),
        ).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    val = row[0] if not hasattr(row, "keys") else row["m"]
    return str(val) if val else None


def _scan_active_slugs_rows(
    conn,
    patterns: dict,
    *,
    cutoff: str,
    after: str | None,
    out: set[tuple[str, str]],
) -> str:
    """Regex-scan job rows; return max ``created_at`` seen (or ``after`` / cutoff)."""
    peak = after or cutoff
    if after:
        cur = conn.execute(
            "SELECT job_url, apply_url, created_at FROM jobs "
            "WHERE created_at > ? AND created_at >= ?",
            (after, cutoff),
        )
    else:
        cur = conn.execute(
            "SELECT job_url, apply_url, created_at FROM jobs WHERE created_at >= ?",
            (cutoff,),
        )
    for job_url, apply_url, created_at in cur:
        if created_at and str(created_at) > peak:
            peak = str(created_at)
        url = job_url or apply_url or ""
        if url:
            _slugs_from_job_url(url, patterns, out)
    return peak


def active_slugs_from_db(days: int = 7) -> set[tuple[str, str]]:
    """jobs.db rows created in last N days attributable to platform:slug."""
    global _ACTIVE_SLUGS_FROM_DB_CACHE, _ACTIVE_SLUGS_WATERMARK
    db = ROOT / "data" / "jobs.db"
    if not db.is_file():
        return set()
    try:
        db_mtime = float(db.stat().st_mtime)
    except OSError:
        db_mtime = -1.0
    utc_day = datetime.now(timezone.utc).date().isoformat()
    if _ACTIVE_SLUGS_FROM_DB_CACHE is not None:
        cm, cd, cdays, cached = _ACTIVE_SLUGS_FROM_DB_CACHE
        if cm == db_mtime and cd == utc_day and cdays == days:
            return set(cached)
    patterns = _load_slug_patterns()
    if not patterns:
        return set()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    out: set[tuple[str, str]] = set()
    peak = cutoff
    try:
        try:
            from jobs_db import connect_readonly
            conn = connect_readonly(db)
        except Exception:
            conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            wm = _ACTIVE_SLUGS_WATERMARK
            if wm is not None and wm[0] == utc_day and wm[1] == days:
                db_max = _max_created_at_since(conn, cutoff)
                if db_max is not None and db_max <= wm[2]:
                    cached = wm[3]
                    _ACTIVE_SLUGS_FROM_DB_CACHE = (
                        db_mtime,
                        utc_day,
                        days,
                        cached,
                    )
                    return set(cached)
                if wm[2]:
                    out = set(wm[3])
                    peak = _scan_active_slugs_rows(
                        conn, patterns, cutoff=cutoff, after=wm[2], out=out
                    )
                else:
                    peak = _scan_active_slugs_rows(
                        conn, patterns, cutoff=cutoff, after=None, out=out
                    )
            else:
                peak = _scan_active_slugs_rows(
                    conn, patterns, cutoff=cutoff, after=None, out=out
                )
        finally:
            conn.close()
    except Exception:
        pass
    frozen = frozenset(out)
    _ACTIVE_SLUGS_WATERMARK = (utc_day, days, peak, frozen)
    _ACTIVE_SLUGS_FROM_DB_CACHE = (db_mtime, utc_day, days, frozen)
    return set(frozen)


def active_slugs_from_scrape_log(days: int = 7) -> set[tuple[str, str]]:
    """Parse recent scrape logs for 'got N relevant' with N>0 (pre-skip proxy via log)."""
    # Lightweight: scan logs/ for scrape_ats output is expensive; use activity file
    path = LOGS / "ats_board_activity.json"
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text())
    except Exception:
        return set()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out: set[tuple[str, str]] = set()
    for key, rec in (data.get("boards") or {}).items():
        if not isinstance(rec, dict):
            continue
        if int(rec.get("last_relevant_count") or 0) <= 0:
            continue
        ts = rec.get("last_fetch_at")
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if dt >= cutoff:
            if ":" in key:
                plat, slug = key.split(":", 1)
                out.add((plat, slug))
    return out


_ACTIVE_SET_TTL_S = 45.0
_ACTIVE_SET_CACHE: tuple[float, int, set[tuple[str, str]]] | None = None
_HOT_PAIRS_TTL_S = 1.0
_HOT_PAIRS_CACHE: tuple[tuple[int, int] | None, set[tuple[str, str]]] | None = None
_HOT_PAIRS_STAT_AT = 0.0


def _active_set(days: int = 7) -> set[tuple[str, str]]:
    """Recent active boards. The default window is cached for one poll wake."""
    global _ACTIVE_SET_CACHE
    now = time.monotonic()
    if (
        days == 7
        and _ACTIVE_SET_CACHE is not None
        and _ACTIVE_SET_CACHE[1] == days
        and (now - _ACTIVE_SET_CACHE[0]) < _ACTIVE_SET_TTL_S
    ):
        return _ACTIVE_SET_CACHE[2]
    found = active_slugs_from_db(days) | active_slugs_from_scrape_log(days)
    if days == 7:
        _ACTIVE_SET_CACHE = (now, days, found)
    return found


def _hot_pairs() -> set[tuple[str, str]]:
    """HOT allowlist as pairs. Reloads when the allowlist file changes.

    A due-check calls this once per slug. Stat the file at most once per
    ``_HOT_PAIRS_TTL_S`` so those calls share one token. The next wake is
    longer than that window, so a promotion is visible on the following check.
    """
    global _HOT_PAIRS_CACHE, _HOT_PAIRS_STAT_AT
    now = time.monotonic()
    if (
        _HOT_PAIRS_CACHE is not None
        and (now - _HOT_PAIRS_STAT_AT) < _HOT_PAIRS_TTL_S
    ):
        return _HOT_PAIRS_CACHE[1]
    path = ROOT / "logs" / "ats_hot_allowlist.json"
    try:
        st = path.stat()
        token: tuple[int, int] | None = (int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        token = None
    _HOT_PAIRS_STAT_AT = now
    if _HOT_PAIRS_CACHE is not None and _HOT_PAIRS_CACHE[0] == token:
        return _HOT_PAIRS_CACHE[1]
    pairs = {(p, s.lower()) for p, s in load_hot_slugs()}
    _HOT_PAIRS_CACHE = (token, pairs)
    return pairs


def compute_tier(
    platform: str,
    slug: str,
    *,
    active: set[tuple[str, str]] | None = None,
) -> str:
    active = active if active is not None else _active_set()
    if (platform, slug.lower()) in active:
        return "ACTIVE"
    if (platform, slug.lower()) in _hot_pairs():
        return "WARM"
    return "COLD"


def floor_for_tier(tier: str, platform: str | None = None) -> int:
    plat = (platform or "").strip().lower()
    if plat and plat not in ATS_VIP_PLATFORMS and _is_ats_platform(plat) and tier == "ACTIVE":
        return FLOOR_WARM_S
    if tier == "ACTIVE":
        return FLOOR_ACTIVE_S
    if tier == "WARM":
        return FLOOR_WARM_S
    return FLOOR_COLD_S


def ceiling_for_tier(tier: str, platform: str | None = None) -> int:
    """Upper bound for unchanged backoff; always >= floor_for_tier(tier)."""
    if tier == "ACTIVE":
        ceil = CEILING_ACTIVE_S
    elif tier == "WARM":
        ceil = CEILING_WARM_S
    else:
        ceil = CEILING_COLD_S
    ceil = max(ceil, floor_for_tier(tier, platform))
    plat = (platform or "").strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        floor = unit_backoff_base_s(tier, plat)
        return max(floor, min(ceil, VIP_BACKOFF_MAX_S))
    return ceil


def unit_backoff_base_s(tier: str, platform: str) -> int:
    """Starting interval for exponential unit backoff.

    VIP boards: 20m ACTIVE. Coverage ATS never inherit the VIP 20m floor
    even when jobs.db marks the slug ACTIVE. Greenhouse / Lever ACTIVE are
    15m (``poll_greenhouse`` / ``poll_lever``); Ashby stays on the shared
    VIP base.
    """
    plat = (platform or "").strip().lower()
    if plat == "greenhouse":
        try:
            from poll_greenhouse import unit_base_s as gh_unit_base_s

            return int(gh_unit_base_s(tier))
        except Exception:
            return min(floor_for_tier(tier, plat), VIP_UNIT_BASE_S)
    if plat == "lever":
        try:
            from poll_lever import unit_base_s as lever_unit_base_s

            return int(lever_unit_base_s(tier))
        except Exception:
            return min(floor_for_tier(tier, plat), VIP_UNIT_BASE_S)
    if plat in ATS_VIP_PLATFORMS:
        return min(floor_for_tier(tier, plat), VIP_UNIT_BASE_S)
    if _is_ats_platform(plat) and (tier or "").upper() == "ACTIVE":
        return FLOOR_WARM_S
    return floor_for_tier(tier, plat)


def source_floor_interval_s(source_id: str) -> int:
    """Minimum adaptive interval for tier-0 / cheap drip sources."""
    if source_id in HOT_TIER0_SOURCE_IDS or source_id in DRIP_SOURCE_IDS:
        return FLOOR_TIER0_S
    return 0


def source_backoff_max_s(source_id: str, base_s: int) -> int:
    """Ceiling for per-source adaptive interval — never above T_max.

    Shallow JSON drips (Jobicy) keep full-crawl T_max at 8h, but poll-mode
    empty/hash_skip stretch caps at SHALLOW_FEED_CEILING_S so a quiet streak
    cannot park the cheap GET at the full-crawl SLA.
    """
    _ = base_s
    sid = (source_id or "").strip().lower()
    if sid in SHALLOW_FEED_SOURCE_IDS:
        return min(SHALLOW_FEED_CEILING_S, source_tmax_s(sid))
    return source_tmax_s(sid)


def next_interval(
    current: int,
    outcome: str,
    tier: str,
    *,
    streak: int = 0,
    platform: str | None = None,
) -> int:
    from poll_backoff import exponential_interval_s

    floor = floor_for_tier(tier, platform)
    if platform:
        base = unit_backoff_base_s(tier, platform)
        floor = min(floor, base)
    else:
        base = floor
    ceiling = ceiling_for_tier(tier, platform)
    streak = max(0, int(streak))
    if outcome == "unchanged":
        return exponential_interval_s(base, streak, max_s=ceiling, floor_s=floor)
    if outcome == "changed":
        return floor
    if outcome == "failed":
        return exponential_interval_s(base, streak, max_s=ceiling, floor_s=floor)
    return current


def ramp_limit(state: dict[str, Any], now: datetime) -> int:
    budget = units_per_tick()
    try:
        from poll_adaptive import coverage_tick_bonus, throttle_units_cap

        budget = min(budget, throttle_units_cap(state))
        budget += int(coverage_tick_bonus(state) or 0)
    except Exception:
        pass
    started = state.get("started_at")
    if not started:
        base = budget
    else:
        try:
            st = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
        except ValueError:
            return budget
        if (now - st).total_seconds() > RAMP_DURATION_S:
            base = budget
        else:
            base = max(1, int(budget * RAMP_FRACTION))
    return base


def night_non_vip_cap(total_limit: int, vip_taken: int, now: datetime | None = None) -> int:
    """Night quiet cuts cold/other ATS volume; VIP already counted in vip_taken."""
    remaining = max(0, int(total_limit) - max(0, int(vip_taken)))
    if not in_night_quiet_hours(now):
        return remaining
    return min(remaining, night_units_limit(total_limit, now))


def clear_stale_night_quiet_meta(state: dict[str, Any] | None) -> int:
    """When night quiet is OFF, scrub stale night_quiet flags from poll state."""
    if not isinstance(state, dict):
        return 0
    if night_quiet_enabled():
        return 0
    n = 0
    if state.get("night_quiet"):
        state["night_quiet"] = False
        n += 1
    meta = state.get("_ats_probe_meta")
    if isinstance(meta, dict):
        for flags in meta.values():
            if isinstance(flags, dict) and flags.get("night_quiet"):
                flags["night_quiet"] = False
                n += 1
    return n


def _local_et(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(poll_tz())


def _hm_minutes(hour: int, minute: int) -> int:
    return int(hour) * 60 + int(minute)


def local_minutes(now: datetime | None = None) -> int:
    local = _local_et(now)
    return _hm_minutes(local.hour, local.minute)


def in_peak_hours(now: datetime | None = None) -> bool:
    """Weekday 9:30–19:00 America/New_York. Merge-queue order only, not a fetch gate."""
    local = _local_et(now)
    if local.weekday() >= 5:
        return False
    mins = _hm_minutes(local.hour, local.minute)
    start = _hm_minutes(*PEAK_START_HM)
    end = _hm_minutes(*PEAK_END_HM)
    return start <= mins < end


def is_weekend(now: datetime | None = None) -> bool:
    return _local_et(now).weekday() >= 5


def is_friday_after_floor_cutoff(now: datetime | None = None) -> bool:
    local = _local_et(now)
    if local.weekday() != 4:
        return False
    return (local.hour, local.minute) >= FRIDAY_FLOOR_CUTOFF_HM


def floor_blitz_allowed(now: datetime | None = None) -> bool:
    """No extra floor/anchor blitz Fri ≥16:00 ET or weekend."""
    if is_weekend(now) or is_friday_after_floor_cutoff(now):
        return False
    return True


def auto_catchup_allowed(now: datetime | None = None) -> tuple[bool, str]:
    """Discover catch-up auto-start: weekday 19:00–08:30 ET only.

    Never 9:30–16:30. Never Fri ≥16:00. Never weekend.
    """
    local = _local_et(now)
    if local.weekday() >= 5:
        return False, "weekend"
    if local.weekday() == 4 and (local.hour, local.minute) >= FRIDAY_FLOOR_CUTOFF_HM:
        return False, "friday_afternoon"
    if in_peak_hours(now):
        return False, "peak_hours"
    mins = _hm_minutes(local.hour, local.minute)
    start = _hm_minutes(*CATCHUP_START_HM)
    end = _hm_minutes(*CATCHUP_END_HM)
    if mins >= start or mins < end:
        return True, "off_peak"
    return False, "outside_catchup_window"


def ats_slot_split(
    limit: int,
    coverage_slots: int | None = None,
) -> tuple[int, int]:
    """Return (vip_slots, coverage_slots). Coverage is reserved, not leftover.

    ``coverage_slots`` overrides the default 12 when coverage-lag adaptation
    raises capacity (up to ATS_COVERAGE_SLOTS_MAX). Under a throttled limit,
    adapted targets take a larger share of the tick instead of inventing a
    fake 20m VIP SLA for thousands of boards.
    """
    limit = max(1, int(limit))
    target = (
        ATS_COVERAGE_SLOTS
        if coverage_slots is None
        else max(0, int(coverage_slots))
    )
    target = min(target, ATS_COVERAGE_SLOTS_MAX)
    if limit < 8:
        return limit, 0
    if limit >= UNITS_PER_TICK_DEFAULT:
        cov = min(target, limit - 1)
        return limit - cov, cov
    scaled = max(
        1,
        min(
            target,
            round(target * limit / UNITS_PER_TICK_DEFAULT),
        ),
    )
    # When adapting above default, prefer reallocating share toward coverage.
    if target > ATS_COVERAGE_SLOTS:
        scaled = max(scaled, min(target, limit // 2))
    cov = min(scaled, limit - 1)
    return limit - cov, cov


def source_mean_s(source_id: str) -> int:
    sid = (source_id or "").strip().lower()
    # Greenhouse / Lever watchdog silence uses WARM 20m mean (not ACTIVE 15m)
    # so quiet boards are not force-probed harder than peers.
    if sid == "greenhouse":
        try:
            from poll_greenhouse import warm_base_s

            return int(warm_base_s())
        except Exception:
            return VIP_UNIT_BASE_S
    if sid == "lever":
        try:
            from poll_lever import warm_base_s as lever_warm_base_s

            return int(lever_warm_base_s())
        except Exception:
            return VIP_UNIT_BASE_S
    if sid in ATS_VIP_PLATFORMS:
        return VIP_UNIT_BASE_S
    mapping = {
        "builtin": INTERVAL_BUILTIN_S,
        "adzuna_us": INTERVAL_ADZUNA_TERM_S,
        "adzuna": INTERVAL_ADZUNA_TERM_S,
        "himalayas": INTERVAL_DRIP_HIMALAYAS_S,
        "rss_feeds": INTERVAL_DRIP_RSS_S,
        "jobicy": INTERVAL_SHALLOW_FEED_S,
        "jobright": INTERVAL_JOBRIGHT_S,
        "remotive": INTERVAL_REMOTIVE_S,
        "startupjobs": INTERVAL_PUBLIC_BOARD_S,
        "fourdayweek": INTERVAL_PUBLIC_BOARD_S,
        "hackernews": INTERVAL_PUBLIC_BOARD_S,
        "remoteok": INTERVAL_REMOTEOK_S,
        "expresskaam": 60 * 60,
        "expresskaam_in": 60 * 60,
        "indeed": INTERVAL_SCOUT_INDEED_S,
        "linkedin": INTERVAL_SCOUT_LINKEDIN_S,
        "internshala": 60 * 60,
    }
    if sid in mapping:
        return int(mapping[sid])
    # Other ATS boards: 1h day mean.
    return FLOOR_WARM_S


def source_tmax_s(source_id: str, *, tier: str | None = None) -> int:
    """Coverage ceiling — stretch never exceeds this."""
    sid = (source_id or "").strip().lower()
    t = (tier or "").upper()
    if sid in ATS_VIP_PLATFORMS:
        if t == "COLD":
            return FLOOR_COLD_S
        return VIP_BACKOFF_MAX_S
    mapping = {
        "builtin": DRIP_CEILING_S,
        "adzuna_us": ADZUNA_TMAX_S,
        "adzuna": ADZUNA_TMAX_S,
        "himalayas": DRIP_CEILING_S,
        "rss_feeds": DRIP_CEILING_S,
        "jobicy": SHALLOW_FEED_FULL_TMAX_S,
        "jobright": SHALLOW_FEED_FULL_TMAX_S,
        "remotive": max(INTERVAL_REMOTIVE_S, SHALLOW_FEED_FULL_TMAX_S),
        "startupjobs": max(INTERVAL_PUBLIC_BOARD_S, SHALLOW_FEED_FULL_TMAX_S),
        "fourdayweek": max(INTERVAL_PUBLIC_BOARD_S, SHALLOW_FEED_FULL_TMAX_S),
        "hackernews": max(INTERVAL_PUBLIC_BOARD_S, SHALLOW_FEED_FULL_TMAX_S),
        "remoteok": REMOTEOK_TMAX_S,
        "expresskaam": EXPRESSKAAM_TMAX_S,
        "expresskaam_in": EXPRESSKAAM_TMAX_S,
        "indeed": INTERVAL_SCOUT_INDEED_S,
        "linkedin": INTERVAL_SCOUT_LINKEDIN_S,
        "internshala": 12 * 3600,
    }
    if sid in mapping:
        return int(mapping[sid])
    return COVERAGE_TMAX_S


def coverage_platform_source_interval_s(
    state: dict[str, Any],
    platform: str,
    now: datetime,
) -> int:
    """Source-row interval for coverage ATS must match unit COLD/WARM scheduling.

    Platform ``sources`` rows are stamped once per ats_batch tick; without this
  rollup a 4h COLD board still looks stale at the 1h default.
    """
    plat = (platform or "").strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        return int(source_mean_s(plat))
    units = state.get("units") or {}
    active = _active_set()
    max_iv = FLOOR_WARM_S
    for plat_k, slug in load_poll_ats_slugs(now=now):
        if plat_k != plat:
            continue
        key = f"{plat_k}:{slug}"
        rec = units.get(key) if isinstance(units.get(key), dict) else {}
        tier = compute_tier(plat_k, slug, active=active)
        base = unit_backoff_base_s(tier, plat_k)
        tmax = source_tmax_s(plat_k, tier=tier)
        try:
            stored = int(rec.get("interval_s") or base)
        except (TypeError, ValueError):
            stored = base
        stored = clamp_interval_to_tmax(stored, tmax, floor_s=min(base, tmax))
        iv = effective_interval_s(stored, now, platform=plat_k)
        max_iv = max(max_iv, int(iv))
    return int(max_iv)


def watchdog_threshold_s(mean_s: int, tmax_s: int) -> int:
    return max(1, min(max(1, int(mean_s)) * 3, max(1, int(tmax_s))))


def parse_stamp(value: str | None) -> datetime | None:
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


def last_success_at(rec: dict[str, Any] | None) -> datetime | None:
    rec = rec if isinstance(rec, dict) else {}
    for key in ("last_ok_at", "last_success_at"):
        dt = parse_stamp(rec.get(key) if isinstance(rec.get(key), str) else None)
        if dt is not None:
            return dt
    outcome = rec.get("outcome")
    if outcome in ("changed", "unchanged"):
        return parse_stamp(rec.get("last_checked_at") if isinstance(rec.get("last_checked_at"), str) else None)
    return None


def watchdog_force_due(
    rec: dict[str, Any] | None,
    now: datetime,
    *,
    mean_s: int,
    tmax_s: int,
    interval_s: int | None = None,
) -> bool:
    """True when there has been no success for min(3×mean, T_max) and the last
    probe itself is at least ``max(mean, scheduled interval)`` old — one extra
    probe, not a tight loop that preempts a healthy backoff schedule.

    Encoding/write failures do not stretch; this still recovers hours of silence.
    Pass ``interval_s`` (unit/source scheduled wait) so VIP boards backed off to
    2h are not force-due at 1h (=3×20m mean) and starve the 20m ACTIVE lane.
    """
    rec = rec if isinstance(rec, dict) else {}
    threshold = watchdog_threshold_s(mean_s, tmax_s)
    last_ok = last_success_at(rec)
    last_chk = parse_stamp(rec.get("last_checked_at") if isinstance(rec.get("last_checked_at"), str) else None)
    basis = last_ok or last_chk
    if basis is None:
        return False
    if (now - basis).total_seconds() < threshold:
        return False
    # Never preempt the board's own scheduled interval (backoff-aware floor).
    scheduled = max(1, int(mean_s))
    if interval_s is not None:
        scheduled = max(scheduled, int(interval_s))
    if last_chk is not None and (now - last_chk).total_seconds() < scheduled:
        return False
    return True


def clamp_interval_to_tmax(interval_s: int, tmax_s: int, *, floor_s: int = 1) -> int:
    return max(int(floor_s), min(int(tmax_s), int(interval_s)))


def snap_coverage_intervals(units: dict[str, Any] | None) -> int:
    """Clamp leftover 12h coverage intervals down to today's tmax (4h).

    Also snaps healthy boards still parked at the prior 2h WARM mean down to
    today's 1h floor (fail/circuit backoff above PREV_FLOOR_WARM_S is kept).
    VIP rows are untouched. Returns the number of rows changed.
    """
    n = 0
    for key, rec in (units or {}).items():
        if not isinstance(rec, dict):
            continue
        plat = str(key).split(":", 1)[0].strip().lower()
        if plat in ATS_VIP_PLATFORMS or not _is_ats_platform(plat):
            continue
        tier = str(rec.get("tier") or "WARM").upper()
        tmax = source_tmax_s(plat, tier=tier)
        base = unit_backoff_base_s(tier, plat)
        try:
            stored = int(rec.get("interval_s") or 0)
        except (TypeError, ValueError):
            stored = 0
        snapped = clamp_interval_to_tmax(stored, tmax, floor_s=min(base, tmax))
        try:
            failed = int(rec.get("consecutive_failed") or 0)
        except (TypeError, ValueError):
            failed = 0
        if (
            failed == 0
            and not is_circuit_open(rec, datetime.now(timezone.utc))
            and stored > base
            and stored <= int(PREV_FLOOR_WARM_S)
        ):
            snapped = int(base)
        if snapped != stored:
            rec["interval_s"] = snapped
            n += 1
    return n


def heal_teamtailor_short_slug_circuits(state: dict[str, Any]) -> int:
    """One-shot reopen of Teamtailor boards stored as bare subdomains.

    Those units requested ``https://{slug}/jobs.json`` and opened flaky
    circuits. Full-host rows (``*.teamtailor.com``) are left alone. The flag
    sticks so a later real failure is not cleared on every state load.
    """
    if state.get("teamtailor_short_slug_healed"):
        return 0
    n = 0
    units = state.get("units")
    if isinstance(units, dict):
        for key, rec in units.items():
            if not isinstance(rec, dict):
                continue
            raw_key = str(key)
            if not raw_key.startswith("teamtailor:"):
                continue
            slug = raw_key.split(":", 1)[1]
            if "." in slug:
                continue
            if not rec.get("circuit_open_until") and str(rec.get("outcome") or "") != "failed":
                continue
            rec["circuit_open_until"] = None
            rec["circuit_reason"] = None
            rec["consecutive_failed"] = 0
            n += 1
    state["teamtailor_short_slug_healed"] = True
    return n


def clear_expired_circuits(
    state: dict[str, Any],
    now: datetime | None = None,
) -> int:
    """Null expired ``circuit_open_until`` stamps on sources and units.

    Open-circuit checks already ignore past dates, but leftover mid-life
    stamps inflate dashboards and due-memory overlays. Does not delete units.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    n = 0
    for rec in list((state.get("units") or {}).values()) + list(
        (state.get("sources") or {}).values()
    ):
        if not isinstance(rec, dict) or not rec.get("circuit_open_until"):
            continue
        if is_circuit_open(rec, now):
            continue
        rec["circuit_open_until"] = None
        rec["circuit_reason"] = None
        n += 1
    return n


def is_http_404_demoted(rec: dict[str, Any] | None) -> bool:
    """True after 3 consecutive listing-404/410 circuits (24h each)."""
    try:
        return int((rec or {}).get("http_404_circuits") or 0) >= 3
    except (TypeError, ValueError):
        return False


def open_chronic_fail_circuit(
    rec: dict[str, Any],
    now: datetime,
    *,
    streak: int,
    tier: str,
) -> None:
    """Park a coverage board that has failed for weeks. Does not delete jobs."""
    from poll_backoff import log_backoff_event

    rec["circuit_open_until"] = (
        now + timedelta(seconds=CHRONIC_FAIL_PARK_S)
    ).replace(tzinfo=timezone.utc).isoformat()
    rec["circuit_reason"] = "chronic_failures"
    rec["interval_s"] = int(CHRONIC_FAIL_PARK_S)
    log_backoff_event(
        kind="unit_chronic_fail_park",
        unit_key=rec.get("unit_key"),
        failures=int(streak),
        interval_s=int(CHRONIC_FAIL_PARK_S),
        tier=tier,
        outcome="failed",
    )


def park_chronic_fail_units(
    units: dict[str, Any] | None,
    now: datetime | None = None,
) -> int:
    """Open a week-long circuit for coverage boards already failing chronically.

    A recently checked board (or one sitting in a short 1h circuit) is parked
    immediately so it does not take another coverage slot. Once that park
    expires, last_checked is old and this leaves the board due for one probe.
    VIP rows and non-failed outcomes (quiet empty, 404, 429) are left alone.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    n = 0
    for key, rec in (units or {}).items():
        if not isinstance(rec, dict):
            continue
        plat = str(key).split(":", 1)[0].strip().lower()
        if plat in ATS_VIP_PLATFORMS or not _is_ats_platform(plat):
            continue
        try:
            streak = int(rec.get("consecutive_failed") or 0)
        except (TypeError, ValueError):
            continue
        if streak < CHRONIC_FAIL_STREAK:
            continue
        if str(rec.get("outcome") or "") != "failed":
            continue
        if is_circuit_open(rec, now) and rec.get("circuit_reason") == "chronic_failures":
            continue
        last = parse_stamp(
            rec.get("last_checked_at") if isinstance(rec.get("last_checked_at"), str) else None
        )
        if last is None:
            continue
        age_s = (now - last).total_seconds()
        short_open = is_circuit_open(rec, now)
        if not short_open and age_s > COVERAGE_TMAX_S:
            continue
        tier = str(rec.get("tier") or "WARM")
        open_chronic_fail_circuit(rec, now, streak=streak, tier=tier)
        n += 1
    return n


def ashby_slug_is_pollable(slug: str) -> bool:
    """Ashby-only: reject raw-whitespace board ids (see scrape_ats)."""
    try:
        from scrape_ats import ashby_slug_is_pollable as _ok

        return bool(_ok(slug))
    except Exception:
        s = str(slug or "")
        return bool(s.strip()) and not any(ch.isspace() for ch in s)


def should_skip_ashby_unit(platform: str, slug: str, rec: dict[str, Any] | None = None) -> bool:
    """Ashby-only gate: raw-whitespace board ids never occupy VIP slots."""
    del rec  # reserved for future ashby demote flags
    if (platform or "").strip().lower() != "ashby":
        return False
    return not ashby_slug_is_pollable(slug)


def drip_next_wait_s(
    source_id: str,
    *,
    mean_s: int | None = None,
    rng: random.Random | None = None,
) -> int:
    """Next drip wait: uniform 0.5–1.5× mean, ≥15m floor, ≤ T_max 2h."""
    sid = (source_id or "").strip().lower()
    mean = int(mean_s if mean_s is not None else source_mean_s(sid))
    tmax = source_tmax_s(sid)
    floor = FLOOR_TIER0_S
    lo = max(floor, int(mean * DRIP_JITTER_MIN_MULT))
    hi = min(tmax, max(lo, int(mean * DRIP_JITTER_MAX_MULT)))
    picker = rng if rng is not None else random
    if hi <= lo:
        return lo
    return int(picker.uniform(lo, hi))


@functools.lru_cache(maxsize=8192)
def anchor_offset_s(key: str, day_iso: str) -> int:
    """0–20 min deterministic jitter so anchors are not a :00 metronome."""
    sid = (key or "").strip().lower().split(":", 1)[0]
    if sid == "linkedin":
        return int(anchor_offset_s("indeed", day_iso)) + int(SCOUT_FLOOR_ANCHOR_STAGGER_S)
    h = int(hashlib.sha256(f"{key}:{day_iso}".encode()).hexdigest()[:8], 16)
    return h % (FLOOR_ANCHOR_JITTER_S + 1)


def jittered_anchor_seconds(key: str, day_iso: str) -> list[int]:
    offset = anchor_offset_s(key, day_iso)
    out: list[int] = []
    for hour, minute in FLOOR_ANCHORS_HM:
        out.append(hour * 3600 + minute * 60 + offset)
    return out


def _now_s_could_hit_any_floor_anchor(now_s: int) -> bool:
    """True when ``now_s`` is inside some jittered anchor band (ET seconds since midnight)."""
    w = int(FLOOR_ANCHOR_WINDOW_S)
    jitter = int(FLOOR_ANCHOR_JITTER_S)
    for hour, minute in FLOOR_ANCHORS_HM:
        base = hour * 3600 + minute * 60
        lo = base - w
        hi = base + jitter + w
        if lo <= now_s <= hi:
            return True
    return False


_FLOOR_ANCHOR_CTX: tuple[float, float, dict[str, Any]] | None = None


def _floor_anchor_ctx(now: datetime) -> dict[str, Any]:
    """Blitz gate + ET clock for one due-check; reused for 1s like ``_hot_pairs``."""
    global _FLOOR_ANCHOR_CTX
    now_ts = now.timestamp()
    mono = time.monotonic()
    if (
        _FLOOR_ANCHOR_CTX is not None
        and _FLOOR_ANCHOR_CTX[1] == now_ts
        and (mono - _FLOOR_ANCHOR_CTX[0]) < _HOT_PAIRS_TTL_S
    ):
        return _FLOOR_ANCHOR_CTX[2]
    if not floor_blitz_allowed(now):
        ctx: dict[str, Any] = {"ok": False}
    else:
        local = _local_et(now)
        now_s = local.hour * 3600 + local.minute * 60 + local.second
        ctx = {
            "ok": True,
            "now_s": now_s,
            "day_iso": local.date().isoformat(),
            "bands_ok": _now_s_could_hit_any_floor_anchor(now_s),
        }
    _FLOOR_ANCHOR_CTX = (mono, now_ts, ctx)
    return ctx


def which_floor_anchor(now: datetime, key: str) -> str | None:
    """Return ``09:10`` / ``12:15`` / ``15:40`` when ``now`` is in that jittered window."""
    ctx = _floor_anchor_ctx(now)
    if not ctx.get("ok"):
        return None
    if not ctx.get("bands_ok"):
        return None
    now_s = int(ctx["now_s"])
    day_iso = str(ctx["day_iso"])
    offset = anchor_offset_s(key, day_iso)
    for hour, minute in FLOOR_ANCHORS_HM:
        target = hour * 3600 + minute * 60 + offset
        if abs(now_s - target) <= FLOOR_ANCHOR_WINDOW_S:
            return f"{hour:02d}:{minute:02d}"
    return None


def in_floor_anchor_window(now: datetime, key: str) -> bool:
    """True near a jittered 9:10 / 12:15 / 15:40 ET anchor (slow sources only)."""
    return which_floor_anchor(now, key) is not None


def is_fast_poll_source(source_id: str | None, platform: str | None = None) -> bool:
    sid = (source_id or "").strip().lower()
    plat = (platform or sid).strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        return True
    return sid in FAST_POLL_SOURCE_IDS


def scout_due_now(now: datetime, interval_due: bool, source_id: str) -> bool:
    """Interval (or watchdog) due is enough — day, night, and weekend.

    Peak 9:30–19:00 ET used to hold LinkedIn/Indeed until the next weekday
    window, so scouts went silent after 19:00 and all weekend. Circuits are
    checked by the caller before this runs.
    """
    del now, source_id
    return bool(interval_due)


def wants_full_feed_scrape(
    source_id: str,
    rec: dict[str, Any] | None,
    now: datetime,
) -> bool:
    """Jobicy/Remotive: full crawl only if new IDs pending, T_max, or floor anchor."""
    sid = (source_id or "").strip().lower()
    if sid not in SHALLOW_FEED_SOURCE_IDS:
        return False
    rec = rec if isinstance(rec, dict) else {}
    if rec.get("pending_full_scrape"):
        return True
    last_full = parse_stamp(
        rec.get("last_full_scrape_at") if isinstance(rec.get("last_full_scrape_at"), str) else None
    )
    tmax = source_tmax_s(sid)
    if last_full is None:
        # First full happens at first T_max / anchor, not on the opening page-1 drip.
        if in_floor_anchor_window(now, sid):
            return True
        last_chk = parse_stamp(
            rec.get("last_checked_at") if isinstance(rec.get("last_checked_at"), str) else None
        )
        if last_chk is not None and (now - last_chk).total_seconds() >= tmax:
            return True
        return False
    if (now - last_full).total_seconds() >= tmax:
        return True
    if in_floor_anchor_window(now, sid):
        return True
    return False


def merge_priority(source_id: str | None, family: str | None = None) -> int:
    """Lower is first. Peak 9:30–16:30: VIP → Built In → Adzuna → drips → COLD → scouts."""
    sid = (source_id or "").strip().lower()
    fam = (family or "").strip().lower()
    if sid in ATS_VIP_PLATFORMS or sid == "ats_batch" or fam == "ats":
        return 0
    if sid == "builtin" or fam == "builtin":
        return 1
    if sid in ("adzuna_us", "adzuna"):
        return 2
    if sid in DRIP_SOURCE_IDS:
        return 3
    if sid in SCOUT_SOURCE_ID_SET or fam == "scouts":
        return 5
    return 4


def is_coverage_ats(platform: str, tier: str) -> bool:
    """COLD boards and non-VIP ATS occupy the reserved coverage slots."""
    plat = (platform or "").strip().lower()
    if plat not in ATS_VIP_PLATFORMS:
        return True
    return (tier or "").upper() == "COLD"


def zero_yield_skip_threshold(tier: str) -> int:
    """Max consecutive zero-hit fetches before deferring a board this tick."""
    tier_u = (tier or "").upper()
    if tier_u == "ACTIVE":
        return _env_int("JOBHUNTER_ZERO_YIELD_SKIP_ACTIVE", 0)
    if tier_u == "WARM":
        return _env_int("JOBHUNTER_ZERO_YIELD_SKIP_WARM", ZERO_YIELD_SKIP_WARM)
    return _env_int("JOBHUNTER_ZERO_YIELD_SKIP_COLD", ZERO_YIELD_SKIP_COLD)


def should_skip_zero_yield_unit(platform: str, slug: str, tier: str) -> bool:
    """Defer cold/warm boards with long zero-yield streaks (throttle, not disable)."""
    if (platform or "").strip().lower() in ATS_VIP_PLATFORMS:
        return False
    threshold = zero_yield_skip_threshold(tier)
    if threshold <= 0:
        return False
    try:
        from ats_board_activity import should_skip_cold

        return should_skip_cold(platform, slug, max_zero_hits=threshold)
    except Exception:
        return False


def tier_sort_rank(tier: str) -> int:
    return {"ACTIVE": 0, "WARM": 1, "COLD": 2}.get((tier or "").upper(), 9)


def is_circuit_open(rec: dict[str, Any], now: datetime) -> bool:
    until = rec.get("circuit_open_until")
    if not until:
        return False
    try:
        dt = datetime.fromisoformat(str(until).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return now < dt
    except ValueError:
        return False


def update_unit_after_check(
    rec: dict[str, Any],
    *,
    outcome: str,
    tier: str,
    now: datetime,
    fingerprint: str | None = None,
    platform: str | None = None,
    relevant_new: int = 0,
    latency_ms: float | None = None,
    storm: bool = False,
) -> None:
    from poll_backoff import log_backoff_event

    plat = platform or ""
    rec["last_checked_at"] = now.replace(tzinfo=timezone.utc).isoformat()
    rec["runs"] = int(rec.get("runs") or 0) + 1
    rec["tier"] = tier
    rec["outcome"] = outcome
    if outcome in ("changed", "unchanged"):
        rec["last_ok_at"] = rec["last_checked_at"]
    if fingerprint is not None:
        rec["fingerprint"] = fingerprint
    prev_interval = int(rec.get("interval_s") or unit_backoff_base_s(tier, plat))
    slug = ""
    uk = str(rec.get("unit_key") or "")
    if ":" in uk:
        slug = uk.split(":", 1)[1]
    # Ashby-only: invalid whitespace slug -> permanent demote (same as 3x404).
    if plat == "ashby" and slug and not ashby_slug_is_pollable(slug):
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        rec["http_404_circuits"] = 3
        rec["interval_s"] = ceiling_for_tier(tier, plat)
        rec["circuit_open_until"] = (
            now + timedelta(seconds=HTTP_404_COOLDOWN_S)
        ).replace(tzinfo=timezone.utc).isoformat()
        rec["circuit_reason"] = "ashby_invalid_slug"
        log_backoff_event(
            kind="unit_ashby_invalid_slug",
            unit_key=rec.get("unit_key") or f"ashby:{slug}",
            failures=int(rec["consecutive_failed"]),
            interval_s=int(HTTP_404_COOLDOWN_S),
            tier=tier,
            outcome=outcome or "http_404",
        )
        return
    if outcome == "challenge" and plat == "ashby":
        # Never solve CAPTCHA; Ashby rate/challenge -> day-long unit circuit.
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        rec["consecutive_unchanged"] = 0
        rec["interval_s"] = ceiling_for_tier(tier, plat)
        rec["circuit_open_until"] = (
            now + timedelta(seconds=ASHBY_CHALLENGE_CIRCUIT_OPEN_S)
        ).replace(tzinfo=timezone.utc).isoformat()
        rec["circuit_reason"] = "ashby_challenge"
        log_backoff_event(
            kind="unit_ashby_challenge",
            unit_key=rec.get("unit_key") or "ashby",
            failures=int(rec["consecutive_failed"]),
            interval_s=int(ASHBY_CHALLENGE_CIRCUIT_OPEN_S),
            tier=tier,
            outcome=outcome,
        )
        return
    if outcome == "skipped_304":
        # Cheap If-None-Match: Greenhouse/Lever ACTIVE stay tight; quiet WARM
        # stretches (see poll_greenhouse / poll_lever). Ashby keeps VIP 20m.
        rec["consecutive_failed"] = 0
        rec["http_404_circuits"] = 0
        rec["last_ok_at"] = rec["last_checked_at"]
        if plat == "greenhouse":
            try:
                from poll_greenhouse import interval_after_skipped_304

                rec["interval_s"] = interval_after_skipped_304(rec, tier)
            except Exception:
                rec["interval_s"] = unit_backoff_base_s(tier, plat)
        elif plat == "lever":
            try:
                from poll_lever import interval_after_skipped_304 as lever_304

                rec["interval_s"] = lever_304(rec, tier)
            except Exception:
                rec["interval_s"] = unit_backoff_base_s(tier, plat)
        else:
            if "consecutive_304" in rec:
                rec["consecutive_304"] = 0
            rec["interval_s"] = unit_backoff_base_s(tier, plat)
        try:
            from poll_adaptive import observe_ewma

            observe_ewma(
                rec,
                relevant_new=0,
                latency_ms=latency_ms,
                failed=False,
                empty=False,
            )
            rec["interval_s"] = clamp_interval_to_tmax(
                int(rec.get("interval_s") or 0),
                source_tmax_s(plat, tier=tier),
                floor_s=unit_backoff_base_s(tier, plat),
            )
        except Exception:
            pass
        return
    if outcome in ("http_404", "http_410"):
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        rec["consecutive_unchanged"] = 0
        if "consecutive_304" in rec:
            rec["consecutive_304"] = 0
        rec["http_404_circuits"] = int(rec.get("http_404_circuits") or 0) + 1
        rec["interval_s"] = ceiling_for_tier(tier, plat)
        rec["circuit_open_until"] = (
            now + timedelta(seconds=HTTP_404_COOLDOWN_S)
        ).replace(tzinfo=timezone.utc).isoformat()
        rec["circuit_reason"] = outcome
        log_backoff_event(
            kind="unit_http_404",
            unit_key=rec.get("unit_key") or f"{plat}",
            failures=int(rec["consecutive_failed"]),
            interval_s=int(rec["interval_s"]),
            tier=tier,
            outcome=outcome,
        )
        return
    if outcome == "http_429":
        # Per-board 429 circuit — never family-wide.
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        rec["consecutive_unchanged"] = 0
        if "consecutive_304" in rec:
            rec["consecutive_304"] = 0
        rec["interval_s"] = next_interval(
            prev_interval,
            "failed",
            tier,
            streak=int(rec["consecutive_failed"]),
            platform=plat or None,
        )
        try:
            if plat == "lever":
                from poll_lever import apply_failed_circuit
                apply_failed_circuit(rec, now, rate_limited=True)
            elif plat == "greenhouse":
                from poll_greenhouse import apply_failed_circuit
                apply_failed_circuit(rec, now, rate_limited=True)
            else:
                rec["circuit_open_until"] = (
                    now + timedelta(seconds=COVERAGE_ATS_429_CIRCUIT_OPEN_S)
                ).replace(tzinfo=timezone.utc).isoformat()
                rec["circuit_reason"] = "http_429"
        except Exception:
            open_s = (
                COVERAGE_ATS_429_CIRCUIT_OPEN_S
                if plat not in ("greenhouse", "lever")
                else CIRCUIT_OPEN_S
            )
            rec["circuit_open_until"] = (
                now + timedelta(seconds=open_s)
            ).replace(tzinfo=timezone.utc).isoformat()
            rec["circuit_reason"] = "http_429"
        log_backoff_event(
            kind="unit_http_429",
            unit_key=rec.get("unit_key") or f"{plat}",
            failures=int(rec["consecutive_failed"]),
            interval_s=int(rec.get("interval_s") or 0),
            tier=tier,
            outcome=outcome,
        )
        return
    if relevant_new > 0 or outcome == "changed":
        rec["consecutive_unchanged"] = 0
        rec["consecutive_failed"] = 0
        if "consecutive_304" in rec:
            rec["consecutive_304"] = 0
        rec["http_404_circuits"] = 0
        rec["last_change_at"] = rec["last_checked_at"]
        rec["interval_s"] = next_interval(
            prev_interval, "changed", tier, platform=plat or None,
        )
    elif outcome in ("unchanged", "hash_skip"):
        rec["consecutive_unchanged"] = int(rec.get("consecutive_unchanged") or 0) + 1
        rec["consecutive_failed"] = 0
        if "consecutive_304" in rec:
            rec["consecutive_304"] = 0
        rec["http_404_circuits"] = 0
        streak = int(rec["consecutive_unchanged"])
        rec["interval_s"] = next_interval(
            prev_interval,
            "unchanged",
            tier,
            streak=streak,
            platform=plat or None,
        )
        if rec["interval_s"] > prev_interval:
            log_backoff_event(
                kind="unit_zero_yield",
                unit_key=rec.get("unit_key"),
                failures=streak,
                interval_s=int(rec["interval_s"]),
                tier=tier,
                outcome=outcome,
            )
    else:  # failed
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        if "consecutive_304" in rec:
            rec["consecutive_304"] = 0
        streak = int(rec["consecutive_failed"])
        rec["interval_s"] = next_interval(
            prev_interval,
            "failed",
            tier,
            streak=streak,
            platform=plat or None,
        )
        if rec["interval_s"] > prev_interval:
            log_backoff_event(
                kind="unit_failed",
                unit_key=rec.get("unit_key"),
                failures=streak,
                interval_s=int(rec["interval_s"]),
                tier=tier,
                outcome=outcome,
            )
        if plat == "greenhouse":
            try:
                from poll_greenhouse import apply_failed_circuit, circuit_open_s

                if apply_failed_circuit(rec, now, rate_limited=False):
                    log_backoff_event(
                        kind="unit_gh_circuit",
                        unit_key=rec.get("unit_key") or f"{plat}",
                        failures=streak,
                        interval_s=int(circuit_open_s(rate_limited=False)),
                        tier=tier,
                        outcome=outcome,
                    )
            except Exception:
                if streak >= CIRCUIT_FAILURES:
                    rec["circuit_open_until"] = (
                        now + timedelta(seconds=CIRCUIT_OPEN_S)
                    ).replace(tzinfo=timezone.utc).isoformat()
        elif plat == "lever":
            try:
                from poll_lever import apply_failed_circuit as lever_circuit
                from poll_lever import circuit_open_s as lever_circuit_open_s

                if lever_circuit(rec, now, rate_limited=False):
                    log_backoff_event(
                        kind="unit_lever_circuit",
                        unit_key=rec.get("unit_key") or f"{plat}",
                        failures=streak,
                        interval_s=int(lever_circuit_open_s(rate_limited=False)),
                        tier=tier,
                        outcome=outcome,
                    )
            except Exception:
                if streak >= CIRCUIT_FAILURES:
                    rec["circuit_open_until"] = (
                        now + timedelta(seconds=CIRCUIT_OPEN_S)
                    ).replace(tzinfo=timezone.utc).isoformat()
        elif plat == "ashby":
            if streak >= ASHBY_CIRCUIT_FAILURES:
                rec["circuit_open_until"] = (
                    now + timedelta(seconds=ASHBY_CIRCUIT_OPEN_S)
                ).replace(tzinfo=timezone.utc).isoformat()
                rec["circuit_reason"] = "ashby_failures"
                log_backoff_event(
                    kind="unit_ashby_circuit",
                    unit_key=rec.get("unit_key") or f"{plat}",
                    failures=streak,
                    interval_s=int(ASHBY_CIRCUIT_OPEN_S),
                    tier=tier,
                    outcome=outcome,
                )
        else:
            fail_need = (
                FLAKY_CIRCUIT_FAILURES
                if plat in FLAKY_ATS_PLATFORMS
                else CIRCUIT_FAILURES
            )
            open_s = (
                FLAKY_CIRCUIT_OPEN_S
                if plat in FLAKY_ATS_PLATFORMS
                else CIRCUIT_OPEN_S
            )
            if rec["consecutive_failed"] >= fail_need:
                rec["circuit_open_until"] = (
                    now + timedelta(seconds=open_s)
                ).replace(tzinfo=timezone.utc).isoformat()
                if plat in FLAKY_ATS_PLATFORMS:
                    rec["circuit_reason"] = "flaky_ats_failures"
                    log_backoff_event(
                        kind="unit_flaky_circuit",
                        unit_key=rec.get("unit_key") or f"{plat}",
                        failures=streak,
                        interval_s=int(open_s),
                        tier=tier,
                        outcome=outcome,
                    )
                else:
                    rec["circuit_reason"] = "consecutive_failures"
                    log_backoff_event(
                        kind="unit_fail_circuit",
                        unit_key=rec.get("unit_key") or f"{plat}",
                        failures=streak,
                        interval_s=int(open_s),
                        tier=tier,
                        outcome=outcome,
                    )
        # Week-long park replaces the 1h circuit. Coverage tmax is 4h, so a 1h
        # circuit expires before the next due check and dead boards never leave
        # the hot rotation. VIP platforms keep their own short circuits.
        if (
            plat not in ATS_VIP_PLATFORMS
            and _is_ats_platform(plat)
            and streak >= CHRONIC_FAIL_STREAK
        ):
            open_chronic_fail_circuit(rec, now, streak=streak, tier=tier)
    hit = relevant_new > 0 or outcome == "changed"
    try:
        from poll_adaptive import apply_learned_interval, observe_ewma

        observe_ewma(
            rec,
            relevant_new=int(relevant_new or 0),
            latency_ms=latency_ms,
            failed=outcome in ("failed", "http_429"),
            empty=not hit and outcome not in ("failed", "http_429"),
        )
        if not hit:
            apply_learned_interval(
                rec,
                floor_s=floor_for_tier(tier, plat) if not plat else min(
                    floor_for_tier(tier, plat), unit_backoff_base_s(tier, plat),
                ),
                ceiling_s=ceiling_for_tier(tier, plat),
                base_s=unit_backoff_base_s(tier, plat),
                source_id=plat or None,
                storm=storm,
            )
        floor = unit_backoff_base_s(tier, plat)
        tmax = source_tmax_s(plat, tier=tier)
        if plat and plat not in ATS_VIP_PLATFORMS and _is_ats_platform(plat):
            floor = min(floor, tmax)
        rec["interval_s"] = clamp_interval_to_tmax(
            int(rec.get("interval_s") or 0),
            tmax,
            floor_s=floor,
        )
    except Exception:
        pass


def update_source_after_check(
    rec: dict[str, Any],
    *,
    source_id: str,
    outcome: str,
    now: datetime,
    base_interval_s: int,
    relevant_new: int = 0,
    latency_ms: float | None = None,
    storm: bool = False,
) -> None:
    """Adaptive per-source interval with tier-0 floors and exponential backoff."""
    from poll_backoff import exponential_interval_s, log_backoff_event

    floor = max(int(base_interval_s), source_floor_interval_s(source_id))
    ceiling = source_backoff_max_s(source_id, floor)
    prev = int(rec.get("interval_s") or floor)
    if relevant_new > 0 or outcome == "changed":
        rec["consecutive_unchanged"] = 0
        rec["consecutive_failed"] = 0
        # Built In 429/login circuits must ride out their open window even when
        # the same tick merges a partial listing. Clearing here re-armed thrash
        # (open blocker → relevant_new>0 → circuit None → scrape again).
        keep_blocker = False
        if source_id == "builtin" and is_circuit_open(rec, now):
            reason = str(rec.get("circuit_reason") or "")
            keep_blocker = builtin_error_is_blocker(reason)
        if not keep_blocker:
            rec["circuit_open_until"] = None
            rec["circuit_reason"] = None
        rec["interval_s"] = floor
    elif outcome in ("unchanged", "hash_skip", "skipped_304"):
        rec["consecutive_unchanged"] = int(rec.get("consecutive_unchanged") or 0) + 1
        rec["consecutive_failed"] = 0
        # RemoteOK empty is normal (all-known); do not park toward tmax.
        if source_id == "remoteok":
            rec["interval_s"] = floor
        else:
            streak = int(rec["consecutive_unchanged"])
            rec["interval_s"] = exponential_interval_s(
                floor, streak, max_s=ceiling, floor_s=floor,
            )
            if rec["interval_s"] > prev:
                log_backoff_event(
                    kind="source_zero_yield",
                    source_id=source_id,
                    failures=streak,
                    interval_s=int(rec["interval_s"]),
                    outcome=outcome,
                )
    elif outcome == "failed":
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        streak = int(rec["consecutive_failed"])
        rec["interval_s"] = exponential_interval_s(
            floor, streak, max_s=ceiling, floor_s=floor,
        )
        if rec["interval_s"] > prev:
            log_backoff_event(
                kind="source_failed",
                source_id=source_id,
                failures=streak,
                interval_s=int(rec["interval_s"]),
                outcome=outcome,
            )
        if source_id == "builtin" and streak >= BUILTIN_CIRCUIT_FAILURES:
            rec["circuit_open_until"] = (
                now + timedelta(seconds=BUILTIN_CIRCUIT_OPEN_S)
            ).replace(tzinfo=timezone.utc).isoformat()
            rec["circuit_reason"] = "empty_or_failed_search"
            log_backoff_event(
                kind="builtin_circuit_open",
                source_id=source_id,
                failures=streak,
                interval_s=int(BUILTIN_CIRCUIT_OPEN_S),
                outcome=outcome,
            )
        if source_id in (
            "remoteok", "remotive", "jobicy", "jobright", "rss_feeds",
            "startupjobs", "fourdayweek", "hackernews",
        ) and streak >= 3:
            open_s = 6 * 3600 if source_id == "remoteok" else 3 * 3600
            rec["circuit_open_until"] = (
                now + timedelta(seconds=open_s)
            ).replace(tzinfo=timezone.utc).isoformat()
            rec["circuit_reason"] = "feed_fetch_dead"
            log_backoff_event(
                kind="feed_circuit_open",
                source_id=source_id,
                failures=streak,
                interval_s=int(open_s),
                outcome=outcome,
            )
    hit = relevant_new > 0 or outcome == "changed"
    # RemoteOK: empty/hash_skip stay at mean (lag fix). Failures still stretch
    # via the branch above; skip EWMA pull that would re-park on zero-yield.
    remoteok_keep_mean = (
        source_id == "remoteok"
        and not hit
        and outcome in ("unchanged", "hash_skip", "skipped_304")
    )
    try:
        from poll_adaptive import apply_learned_interval, observe_ewma

        observe_ewma(
            rec,
            relevant_new=int(relevant_new or 0),
            latency_ms=latency_ms,
            failed=outcome == "failed",
            empty=not hit and outcome != "failed",
        )
        if not hit and source_id != "remoteok":
            apply_learned_interval(
                rec,
                floor_s=floor,
                ceiling_s=ceiling,
                base_s=floor,
                source_id=source_id,
                storm=storm,
            )
    except Exception:
        pass
    tmax = source_tmax_s(source_id)
    floor_s = max(int(base_interval_s), source_floor_interval_s(source_id))
    if remoteok_keep_mean:
        rec["interval_s"] = floor_s
    elif source_id in DRIP_SOURCE_IDS and relevant_new > 0:
        rec["interval_s"] = drip_next_wait_s(source_id, mean_s=floor_s)
    elif source_id in DRIP_SOURCE_IDS:
        rec["interval_s"] = clamp_interval_to_tmax(
            int(rec.get("interval_s") or floor_s), tmax, floor_s=FLOOR_TIER0_S,
        )
    else:
        rec["interval_s"] = clamp_interval_to_tmax(
            int(rec.get("interval_s") or floor_s), tmax, floor_s=floor_s,
        )
