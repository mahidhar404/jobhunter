#!/usr/bin/env python3
"""Work-unit catalog, tiering, and adaptive intervals for continuous poll."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
SCRIPTS = ROOT / "scripts"

# Starting params (tune from logs)
BACKOFF = 1.15
FLOOR_ACTIVE_S = 20 * 60
FLOOR_WARM_S = 2 * 3600
FLOOR_COLD_S = 12 * 3600
CEILING_S = 4 * 3600
UNITS_PER_TICK = 120
RAMP_FRACTION = 0.10
RAMP_DURATION_S = 3600
CIRCUIT_FAILURES = 5
CIRCUIT_OPEN_S = 3600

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
]

BUILTIN_CONTINUOUS_TERMS = [
    "data scientist",
    "data engineer",
    "data analyst",
    "ai engineer",
    "research scientist",
    "machine learning engineer",
]

REMOTEOK_CONTINUOUS_TAGS = ("python", "data", "devops", "ml")
JOBICY_CONTINUOUS_INDUSTRIES = ("data-science", "engineering", "admin")

INTERVAL_BUILTIN_S = 45 * 60
INTERVAL_ADZUNA_TERM_S = 45 * 60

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


def next_interval(
    current: int,
    outcome: str,
    tier: str,
) -> int:
    floor = floor_for_tier(tier)
    if outcome == "unchanged":
        return min(CEILING_S, max(floor, int(current * BACKOFF)))
    if outcome == "changed":
        return max(floor, int(current / BACKOFF))
    return current  # failed — do not backoff


def ramp_limit(state: dict[str, Any], now: datetime) -> int:
    started = state.get("started_at")
    if not started:
        return UNITS_PER_TICK
    try:
        st = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
        if st.tzinfo is None:
            st = st.replace(tzinfo=timezone.utc)
    except ValueError:
        return UNITS_PER_TICK
    if (now - st).total_seconds() > RAMP_DURATION_S:
        return UNITS_PER_TICK
    return max(1, int(UNITS_PER_TICK * RAMP_FRACTION))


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
) -> None:
    rec["last_checked_at"] = now.replace(tzinfo=timezone.utc).isoformat()
    rec["runs"] = int(rec.get("runs") or 0) + 1
    rec["tier"] = tier
    rec["outcome"] = outcome
    if fingerprint is not None:
        rec["fingerprint"] = fingerprint
    if outcome == "unchanged":
        rec["consecutive_unchanged"] = int(rec.get("consecutive_unchanged") or 0) + 1
        rec["consecutive_failed"] = 0
        rec["interval_s"] = next_interval(int(rec.get("interval_s") or floor_for_tier(tier)), "unchanged", tier)
    elif outcome == "changed":
        rec["consecutive_unchanged"] = 0
        rec["consecutive_failed"] = 0
        rec["last_change_at"] = rec["last_checked_at"]
        rec["interval_s"] = next_interval(int(rec.get("interval_s") or floor_for_tier(tier)), "changed", tier)
    else:  # failed
        rec["consecutive_failed"] = int(rec.get("consecutive_failed") or 0) + 1
        if rec["consecutive_failed"] >= CIRCUIT_FAILURES:
            rec["circuit_open_until"] = (
                now + timedelta(seconds=CIRCUIT_OPEN_S)
            ).replace(tzinfo=timezone.utc).isoformat()
