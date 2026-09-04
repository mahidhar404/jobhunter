#!/usr/bin/env python3
"""Work-unit catalog, tiering, and adaptive intervals for continuous poll."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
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
FLOOR_WARM_S = 2 * 3600
FLOOR_COLD_S = 12 * 3600
# Per-tier ceilings: must be >= floor so COLD can actually reach FLOOR_COLD_S.
# (Historical bug: global CEILING_S=4h capped COLD below its 12h floor.)
CEILING_ACTIVE_S = 4 * 3600
CEILING_WARM_S = 12 * 3600
CEILING_COLD_S = 24 * 3600
CEILING_S = CEILING_ACTIVE_S  # backward-compat alias (ACTIVE)
UNITS_PER_TICK_DEFAULT = 64
UNITS_PER_TICK = UNITS_PER_TICK_DEFAULT  # overridden by units_per_tick()
RAMP_FRACTION = 0.10
RAMP_DURATION_S = 3600
CIRCUIT_FAILURES = 5
CIRCUIT_OPEN_S = 3600
# Skip scheduling boards with N+ consecutive zero-relevant fetches (never ACTIVE).
ZERO_YIELD_SKIP_COLD = 5
ZERO_YIELD_SKIP_WARM = 10
# VIP ATS boards: daytime 15–30m (20m base). Night quiet does NOT ×3 these.
ATS_VIP_PLATFORMS = frozenset({"greenhouse", "lever", "ashby"})
VIP_UNIT_BASE_S = 20 * 60
# Quiet VIP boards stretch, but stay inside a 2h SLA (not WARM/COLD 12–24h).
VIP_BACKOFF_MAX_S = 2 * 3600
# Cheap drips + Built In keep daytime cadence overnight so morning recency
# is not a 6h hole. Scouts / fat HTML aggregators still take ×3.
NIGHT_EXEMPT_SOURCE_IDS = frozenset({"builtin", "rss_feeds", "himalayas"})
# Cheap 20–30m drips (latest-only / one RSS pass). Empty stretch caps at 2h.
DRIP_SOURCE_IDS = frozenset({"rss_feeds", "himalayas"})
# JSON poll-mode is already one/few GETs — drip hourly, not 20m full crawls.
SHALLOW_FEED_SOURCE_IDS = frozenset({"jobicy", "remotive"})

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
)

# Night quiet hours (local wall clock). Stretch intervals + cut units/tick so
# overnight polling is quieter without changing stored day-rate state.
# Quiet while local_hour >= start OR local_hour < end (default 18:00–09:00).
DEFAULT_POLL_TZ = "America/New_York"
NIGHT_QUIET_START_HOUR = 18
NIGHT_QUIET_END_HOUR = 9
NIGHT_INTERVAL_MULTIPLIER = 3.0
NIGHT_UNITS_FRACTION = 0.25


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
    """True during local quiet window [start, 24) ∪ [0, end)."""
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
    # Expanded from prior K=10 (85.6% live) → K=12 (~96% live).
    "data scientist",
    "ai engineer",
]
# Discover-only Adzuna tails (dropped from poll): computer vision, nlp.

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

# Drop devops — RemoteOK devops tag floods SRE/infra unrelated to ML/data.
REMOTEOK_CONTINUOUS_TAGS = ("python", "data", "ml")
# Drop engineering + admin (DevOps) — those industries pull generic SWE/ops.
JOBICY_CONTINUOUS_INDUSTRIES = ("data-science",)

# Scout slow-lane: rotate 2–4 terms/run through full Discover list (exclusive
# attr is flat; title-proxy core leads so early slices stay high-recall).
# Catch-up / Discover still run all SEARCH_TERMS via scout.py default.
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
    "staff machine learning engineer",
    "applied machine learning",
]
SCOUT_TERMS_PER_RUN_DEFAULT = 3  # clamp 2–4
SCOUT_POLL_RESULTS_PER_TERM = 15  # modest vs Discover default 60
SCOUT_LEAN_HOURS_OLD = 24  # lean poll: past day only (Indeed + LinkedIn)
# No Early applicant / Under-10 filter: JobSpy has no f_EA (only easy_apply→f_AL).

INTERVAL_BUILTIN_S = 30 * 60
INTERVAL_ADZUNA_TERM_S = 45 * 60
# Cheap drips: stagger Himalayas vs RSS; never faster than HOT_TIER0 15m.
INTERVAL_DRIP_HIMALAYAS_S = 20 * 60
INTERVAL_DRIP_RSS_S = 25 * 60
INTERVAL_SHALLOW_FEED_S = 60 * 60  # Jobicy/Remotive --poll-mode (1 JSON GET)
# Stagger Indeed vs LinkedIn so they rarely fire on the same tick.
INTERVAL_SCOUT_INDEED_S = 3 * 3600
INTERVAL_SCOUT_LINKEDIN_S = 4 * 3600


def scout_terms_per_run() -> int:
    """How many scout terms to walk per lean-poll run (2–4)."""
    n = _env_int("JOBHUNTER_CONTINUOUS_POLL_SCOUT_TERMS_PER_RUN", SCOUT_TERMS_PER_RUN_DEFAULT)
    return max(2, min(4, n))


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


def next_scout_terms(
    state: dict[str, Any],
    source_id: str,
    *,
    n: int | None = None,
) -> list[str]:
    """Round-robin ``n`` terms for one scout source; advance persistent cursor."""
    n = scout_terms_per_run() if n is None else max(2, min(4, int(n)))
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
        import scrape_ats as sa
        SLUG_PATTERNS = dict(sa.SLUG_PATTERNS)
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


def build_ats_units() -> list[tuple[str, str, str]]:
    """Return (source_id, unit_id, platform) for ATS boards."""
    units: list[tuple[str, str, str]] = []
    for plat, slug in load_hot_slugs():
        sid = plat if plat in _ats_source_ids() else f"ats-{plat}"
        units.append((plat, slug, plat))
    return units


def _ats_source_ids() -> set[str]:
    try:
        from discovery_sources import ATS_SOURCE_IDS
        return set(ATS_SOURCE_IDS)
    except Exception:
        return set()


def active_slugs_from_db(days: int = 7) -> set[tuple[str, str]]:
    """jobs.db rows created in last N days attributable to platform:slug."""
    db = ROOT / "data" / "jobs.db"
    if not db.is_file():
        return set()
    patterns = _load_slug_patterns()
    if not patterns:
        return set()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    out: set[tuple[str, str]] = set()
    try:
        conn = sqlite3.connect(str(db))
        cur = conn.execute(
            "SELECT job_url, apply_url, created_at FROM jobs WHERE created_at >= ?",
            (cutoff,),
        )
        for job_url, apply_url, _ in cur:
            url = job_url or apply_url or ""
            for plat, pat in patterns.items():
                m = pat.search(url)
                if m:
                    slug = m.group(1).lower()
                    out.add((plat, slug))
                    break
        conn.close()
    except Exception:
        pass
    return out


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


def _active_set(days: int = 7) -> set[tuple[str, str]]:
    return active_slugs_from_db(days) | active_slugs_from_scrape_log(days)


def compute_tier(
    platform: str,
    slug: str,
    *,
    active: set[tuple[str, str]] | None = None,
) -> str:
    active = active if active is not None else _active_set()
    if (platform, slug.lower()) in active:
        return "ACTIVE"
    hot = {(p, s.lower()) for p, s in load_hot_slugs()}
    if (platform, slug.lower()) in hot:
        return "WARM"
    return "COLD"


def floor_for_tier(tier: str) -> int:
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
    ceil = max(ceil, floor_for_tier(tier))
    plat = (platform or "").strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        floor = unit_backoff_base_s(tier, plat)
        return max(floor, min(ceil, VIP_BACKOFF_MAX_S))
    return ceil


def unit_backoff_base_s(tier: str, platform: str) -> int:
    """Starting interval for exponential unit backoff (VIP boards default 1h)."""
    floor = floor_for_tier(tier)
    plat = (platform or "").strip().lower()
    if plat in ATS_VIP_PLATFORMS:
        return min(floor, VIP_UNIT_BASE_S)
    return floor


def source_floor_interval_s(source_id: str) -> int:
    """Minimum adaptive interval for tier-0 / cheap drip sources."""
    if source_id in HOT_TIER0_SOURCE_IDS or source_id in DRIP_SOURCE_IDS:
        return FLOOR_TIER0_S
    return 0


def source_backoff_max_s(source_id: str, base_s: int) -> int:
    """Ceiling for per-source adaptive interval."""
    from poll_backoff import MAX_INTERVAL_S

    if source_id in DRIP_SOURCE_IDS:
        return DRIP_CEILING_S
    if source_id in SHALLOW_FEED_SOURCE_IDS:
        return SHALLOW_FEED_CEILING_S
    if source_id in HOT_TIER0_SOURCE_IDS:
        return max(source_floor_interval_s(source_id), TIER0_BACKOFF_MAX_S)
    return MAX_INTERVAL_S


def next_interval(
    current: int,
    outcome: str,
    tier: str,
    *,
    streak: int = 0,
    platform: str | None = None,
) -> int:
    from poll_backoff import exponential_interval_s

    floor = floor_for_tier(tier)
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
        from poll_adaptive import throttle_units_cap

        budget = min(budget, throttle_units_cap(state))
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
    if fingerprint is not None:
        rec["fingerprint"] = fingerprint
    prev_interval = int(rec.get("interval_s") or unit_backoff_base_s(tier, plat))
    if relevant_new > 0 or outcome == "changed":
        rec["consecutive_unchanged"] = 0
        rec["consecutive_failed"] = 0
        if relevant_new > 0 or outcome == "changed":
            rec["last_change_at"] = rec["last_checked_at"]
        rec["interval_s"] = next_interval(
            prev_interval, "changed", tier, platform=plat or None,
        )
    elif outcome == "unchanged":
        rec["consecutive_unchanged"] = int(rec.get("consecutive_unchanged") or 0) + 1
        rec["consecutive_failed"] = 0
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
        if rec["consecutive_failed"] >= CIRCUIT_FAILURES:
            rec["circuit_open_until"] = (
                now + timedelta(seconds=CIRCUIT_OPEN_S)
            ).replace(tzinfo=timezone.utc).isoformat()
    try:
        from poll_adaptive import apply_learned_interval, observe_ewma

        observe_ewma(
            rec,
            relevant_new=max(int(relevant_new or 0), 1 if outcome == "changed" else 0),
            latency_ms=latency_ms,
            failed=outcome == "failed",
        )
        apply_learned_interval(
            rec,
            floor_s=floor_for_tier(tier) if not plat else min(
                floor_for_tier(tier), unit_backoff_base_s(tier, plat),
            ),
            ceiling_s=ceiling_for_tier(tier, plat),
            base_s=unit_backoff_base_s(tier, plat),
            source_id=plat or None,
            storm=storm,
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
        rec["interval_s"] = floor
    elif outcome == "unchanged":
        rec["consecutive_unchanged"] = int(rec.get("consecutive_unchanged") or 0) + 1
        rec["consecutive_failed"] = 0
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
    try:
        from poll_adaptive import apply_learned_interval, observe_ewma

        observe_ewma(
            rec,
            relevant_new=max(int(relevant_new or 0), 1 if outcome == "changed" else 0),
            latency_ms=latency_ms,
            failed=outcome == "failed",
        )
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
