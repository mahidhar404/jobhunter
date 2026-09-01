#!/usr/bin/env python3
"""Staggered continuous discovery polling (opt-in foundation).

Default **OFF**. Enable with ``JOBHUNTER_CONTINUOUS_POLL=1`` or run
``scripts/run_continuous_poll_supervised.sh`` explicitly. Quitting OmniDex
does not start this — it is a separate supervised process, like the phone
dashboard.

Goals (v1):
  * Pick due sources by interval; run **one** scrape per tick
  * Adaptive CLI flags per bucket (Adzuna max_days_old + early-stop,
    scout hours_old, Built In daysSinceUpdated, Expresskaam postedAfter,
    Himalayas latest early-stop, feeds skip-known, ATS skip-urls)
  * Persist ``last_checked_at`` (and optional ATS fingerprint stub) in
    ``logs/continuous_poll_state.json``
  * US-only unless India enabled; always skip Hirist/Cutshort
  * Manual Discover remains the full catch-up path

Does **not** submit applications, solve CAPTCHAs, or touch fastfill.
Fingerprint-delta short-circuit for ATS boards is phased (state field ready).
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
LOGS = ROOT / "logs"
LISTINGS = ROOT / "listings"
LISTINGS_POLL = LISTINGS / "poll"
STATE_FILE = LOGS / "continuous_poll_state.json"
SKIP_URLS_FILE = LOGS / "continuous_poll_skip_urls.json"
SLUG_BATCH_FILE = LOGS / "continuous_poll_slug_batch.json"
POLL_SOURCES_FILE = LOGS / "continuous_poll_sources.json"
DISCOVERY_SETTINGS_FILE = LOGS / "discovery_settings.json"
DISCOVERY_CHECKPOINT_FILE = LOGS / "discovery_checkpoint.json"

STATE_VERSION = 2
SKIP_URLS_CACHE_TTL_S = 900
_skip_urls_cache: dict[str, Any] = {"path": None, "built_at": 0.0, "jobs_mtime": 0.0}

sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "dashboard"))

from discovery_complete import DISCOVERY_ACTIVE_STATUSES  # noqa: E402
from discovery_sources import (  # noqa: E402
    ATS_SOURCE_IDS,
    BROKEN_SOURCE_IDS,
    DISCOVERY_SOURCE_DEFS,
    EXPRESSKAAM_SCRIPT,
    INDIA_ONLY_SOURCE_IDS,
    INDIA_SOURCE_SCRIPTS,
    SCOUT_SOURCE_IDS,
    US_FEED_SOURCE_SCRIPTS,
    US_FEED_SOURCE_IDS,
    adzuna_api_keys_present,
)

POLL_SOURCE_LABELS = {sid: label for sid, label in DISCOVERY_SOURCE_DEFS}

# ---------------------------------------------------------------------------
# Intervals (seconds) — staggered through the day
# ATS VIP/hot 30m–2h; aggregators 2–6h. Documented in TOOLS.md.
# ---------------------------------------------------------------------------

# Technique buckets for docs / adaptive flags (not separate schedulers).
BUCKET_A = "A"  # Adzuna: max_days_old + sort_by=date + early-stop
BUCKET_B = "B"  # Indeed/LinkedIn hours_old; Built In; Expresskaam
BUCKET_C = "C"  # Himalayas latest early-stop
BUCKET_D = "D"  # ATS: skip-urls (+ fingerprint delta later)
BUCKET_E = "E"  # feeds: light dumps + skip-known

# VIP ATS platforms get tighter intervals (HOT Discover allowlist peers).
ATS_VIP_IDS = frozenset({"greenhouse", "lever", "ashby"})

DEFAULT_INTERVALS_S: dict[str, int] = {
    # Bucket B — Chrome-heavy; off by default via CONTINUOUS_POLL_SCOUT
    "indeed": 4 * 3600,
    "linkedin": 4 * 3600,
    "builtin": 45 * 60,
    "expresskaam": 4 * 3600,
    # Bucket A
    "adzuna_us": 2 * 3600,
    "adzuna": 4 * 3600,
    # Bucket C
    "himalayas": 2 * 3600,
    # Bucket E
    "remoteok": 4 * 3600,
    "remotive": 4 * 3600,
    "jobicy": 6 * 3600,
    "rss_feeds": 6 * 3600,
    # Bucket D — VIP 1h, other ATS 2h
    **{sid: 3600 for sid in ATS_VIP_IDS},
    **{
        sid: 2 * 3600
        for sid in ATS_SOURCE_IDS
        if sid not in ATS_VIP_IDS
    },
    # India-only (only when India region on)
    "internshala": 6 * 3600,
}

SOURCE_BUCKET: dict[str, str] = {
    "adzuna_us": BUCKET_A,
    "adzuna": BUCKET_A,
    "indeed": BUCKET_B,
    "linkedin": BUCKET_B,
    "builtin": BUCKET_B,
    "expresskaam": BUCKET_B,
    "himalayas": BUCKET_C,
    **{sid: BUCKET_D for sid in ATS_SOURCE_IDS},
    "remoteok": BUCKET_E,
    "remotive": BUCKET_E,
    "jobicy": BUCKET_E,
    "rss_feeds": BUCKET_E,
    "internshala": BUCKET_E,
}

# Always skipped — public APIs dead/gated (see discovery_sources.BROKEN_SOURCE_DETAIL).
ALWAYS_SKIP_IDS = frozenset(BROKEN_SOURCE_IDS) | frozenset({"hirist", "cutshort"})

DEFAULT_TICK_S = 60
DEFAULT_STAGGER_S = 15  # pause between source runs when catching up
POLL_LOOKBACK_DAYS_FLOOR = 1
POLL_LOOKBACK_DAYS_CAP = 3  # continuous is tighter than Discover's 7–10


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    dt = dt or _now_utc()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def parse_iso(value: str | None) -> datetime | None:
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


def env_truthy(name: str, default: str = "") -> bool:
    v = (os.environ.get(name) or default).strip().lower()
    return v in ("1", "true", "yes", "on")


def continuous_poll_enabled() -> bool:
    """Master switch — default OFF."""
    return env_truthy("JOBHUNTER_CONTINUOUS_POLL", "0")


def continuous_poll_scout_enabled() -> bool:
    """Indeed/LinkedIn in continuous mode — default OFF (Chrome/rate limits)."""
    return env_truthy("JOBHUNTER_CONTINUOUS_POLL_SCOUT", "0")


def continuous_poll_merge_enabled() -> bool:
    """After scrape, dedup + write_discovered — default ON."""
    return env_truthy("JOBHUNTER_CONTINUOUS_POLL_MERGE", "1")


def python_bin() -> str:
    venv = ROOT / ".venv" / "bin" / "python3"
    if venv.is_file():
        return str(venv)
    return sys.executable


# ---------------------------------------------------------------------------
# State persistence
# ---------------------------------------------------------------------------

def empty_source_state() -> dict[str, Any]:
    return {
        "last_checked_at": None,
        "last_ok_at": None,
        "last_error": None,
        "last_exit_code": None,
        "listings_path": None,
        "fingerprint": None,  # ATS id-delta (phased)
        "runs": 0,
    }


def default_state() -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "updated_at": None,
        "started_at": None,
        "sources": {},
        "units": {},
    }


def _migrate_state(raw: dict[str, Any]) -> dict[str, Any]:
    out = default_state()
    for key in ("updated_at", "started_at"):
        if raw.get(key):
            out[key] = raw.get(key)
    if not out.get("started_at"):
        out["started_at"] = _iso()
    sources = raw.get("sources")
    if isinstance(sources, dict):
        for sid, rec in sources.items():
            if not isinstance(sid, str) or not isinstance(rec, dict):
                continue
            row = empty_source_state()
            row.update({k: rec.get(k) for k in row if k in rec})
            out["sources"][sid] = row
    units = raw.get("units")
    if isinstance(units, dict):
        out["units"] = dict(units)
    for k, v in raw.items():
        if k not in out and k != "version":
            out[k] = v
    return out


def load_state(path: Path | None = None) -> dict[str, Any]:
    path = path or STATE_FILE
    if not path.is_file():
        return default_state()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_state()
    if not isinstance(raw, dict):
        return default_state()
    return _migrate_state(raw)


def save_state(
    state: dict[str, Any],
    path: Path | None = None,
    *,
    _lock_held: bool = False,
) -> None:
    path = path or STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(state)
    payload["version"] = STATE_VERSION
    payload["updated_at"] = _iso()
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch(exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")

    def _write() -> None:
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    if _lock_held:
        try:
            _write()
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        return

    with open(lock, "r+") as lockfile:
        fcntl.flock(lockfile.fileno(), fcntl.LOCK_EX)
        try:
            _write()
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            fcntl.flock(lockfile.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def state_lock(path: Path | None = None) -> Iterator[dict[str, Any]]:
    """Hold flock across load→mutate→save for one tick."""
    path = path or STATE_FILE
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch(exist_ok=True)
    with open(lock, "r+") as lockfile:
        fcntl.flock(lockfile.fileno(), fcntl.LOCK_EX)
        state = load_state(path)
        try:
            yield state
            save_state(state, path, _lock_held=True)
        finally:
            fcntl.flock(lockfile.fileno(), fcntl.LOCK_UN)


def source_record(state: dict[str, Any], source_id: str) -> dict[str, Any]:
    sources = state.setdefault("sources", {})
    rec = sources.get(source_id)
    if not isinstance(rec, dict):
        rec = empty_source_state()
        sources[source_id] = rec
    return rec


def mark_checked(
    state: dict[str, Any],
    source_id: str,
    *,
    ok: bool,
    exit_code: int | None = None,
    error: str | None = None,
    listings_path: str | None = None,
    fingerprint: str | None = None,
    outcome: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Update last_checked_at (+ ok/error/outcome fields) for one source."""
    now = now or _now_utc()
    rec = source_record(state, source_id)
    stamp = _iso(now)
    rec["last_checked_at"] = stamp
    rec["runs"] = int(rec.get("runs") or 0) + 1
    rec["last_exit_code"] = exit_code
    rec["last_error"] = error
    if outcome is not None:
        rec["outcome"] = outcome
    if listings_path is not None:
        rec["listings_path"] = listings_path
    if fingerprint is not None:
        rec["fingerprint"] = fingerprint
    if ok:
        rec["last_ok_at"] = stamp
    return rec


# ---------------------------------------------------------------------------
# Due-source selection
# ---------------------------------------------------------------------------

def load_discover_india() -> bool:
    if env_truthy("JOBHUNTER_CONTINUOUS_POLL_INDIA", ""):
        return True
    try:
        raw = json.loads(DISCOVERY_SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return False
    if not isinstance(raw, dict):
        return False
    return bool(raw.get("discover_india"))


def load_enabled_discover_sources() -> dict[str, bool] | None:
    """Return discover_sources map from settings, or None if unavailable."""
    try:
        raw = json.loads(DISCOVERY_SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if not isinstance(raw, dict):
        return None
    src = raw.get("discover_sources")
    return src if isinstance(src, dict) else None


def pollable_source_ids() -> list[str]:
    """Sources the dashboard can toggle (always-skip boards omitted)."""
    return catalog_source_ids(india=True, scout=True)


def default_poll_sources_map(
    *,
    india: bool | None = None,
    scout: bool | None = None,
) -> dict[str, bool]:
    """ON for sources the poller already schedules; scout/India stay OFF."""
    india = False if india is None else bool(india)
    scout = continuous_poll_scout_enabled() if scout is None else bool(scout)
    on = set(catalog_source_ids(india=india, scout=scout))
    return {sid: sid in on for sid in pollable_source_ids()}


def _normalize_poll_sources_map(raw: dict[str, Any] | None) -> dict[str, bool]:
    out = default_poll_sources_map()
    if not isinstance(raw, dict):
        return out
    known = set(out)
    for sid, val in raw.items():
        if sid in known:
            out[sid] = bool(val)
    return out


def load_poll_sources_map(path: Path | None = None) -> dict[str, bool]:
    """Persisted per-source poll enablement; missing keys use defaults."""
    path = path or POLL_SOURCES_FILE
    if not path.is_file():
        return default_poll_sources_map()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_poll_sources_map()
    if not isinstance(raw, dict):
        return default_poll_sources_map()
    stored = raw.get("sources") if "sources" in raw else raw
    return _normalize_poll_sources_map(stored if isinstance(stored, dict) else None)


def save_poll_sources_map(
    patch: dict[str, Any],
    path: Path | None = None,
) -> dict[str, bool]:
    """Merge ``patch`` into the persisted poll-source map. Does not delete state."""
    path = path or POLL_SOURCES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(path.suffix + ".lock")
    lock.touch(exist_ok=True)
    known = set(pollable_source_ids())
    with open(lock, "r+") as lockfile:
        fcntl.flock(lockfile.fileno(), fcntl.LOCK_EX)
        try:
            current = load_poll_sources_map(path)
            for sid, val in (patch or {}).items():
                if sid in known:
                    current[sid] = bool(val)
            payload = {
                "version": 1,
                "updated_at": _iso(),
                "sources": current,
            }
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, path)
        finally:
            fcntl.flock(lockfile.fileno(), fcntl.LOCK_UN)
    return current


def poll_sources_catalog(
    *,
    india: bool | None = None,
    poll_sources: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """Dashboard rows: id, label, enabled, kind, available."""
    india = load_discover_india() if india is None else bool(india)
    enabled = poll_sources if poll_sources is not None else load_poll_sources_map()
    rows: list[dict[str, Any]] = []
    for sid in pollable_source_ids():
        if sid in SCOUT_SOURCE_IDS:
            kind = "scout"
        elif sid in ATS_SOURCE_IDS:
            kind = "ats"
        elif sid in INDIA_ONLY_SOURCE_IDS:
            kind = "india"
        else:
            kind = "feed"
        available = not (sid in INDIA_ONLY_SOURCE_IDS and not india)
        rows.append({
            "id": sid,
            "label": POLL_SOURCE_LABELS.get(sid, sid),
            "enabled": bool(enabled.get(sid, False)),
            "kind": kind,
            "available": available,
        })
    return rows


def poll_sources_api_get(path: Path | None = None) -> dict[str, Any]:
    enabled = load_poll_sources_map(path)
    return {
        "ok": True,
        "enabled": enabled,
        "sources": poll_sources_catalog(poll_sources=enabled),
    }


def poll_sources_api_save(
    payload: dict[str, Any] | None,
    path: Path | None = None,
) -> dict[str, Any]:
    payload = payload if isinstance(payload, dict) else {}
    patch: dict[str, Any] = {}
    sid = payload.get("id") or payload.get("source") or payload.get("source_id")
    if isinstance(sid, str) and sid.strip() and "enabled" in payload:
        patch[sid.strip()] = payload.get("enabled")
    raw = (
        payload.get("enabled")
        if isinstance(payload.get("enabled"), dict)
        else None
    )
    if raw is None:
        raw = payload.get("sources") or payload.get("poll_sources")
    if isinstance(raw, dict):
        patch.update(raw)
    if not patch:
        raise ValueError("expected {id, enabled} or {enabled: {id: bool}}")
    known = set(pollable_source_ids())
    unknown = [k for k in patch if k not in known]
    if unknown and len(patch) == 1:
        raise ValueError(f"unknown poll source: {unknown[0]}")
    saved = save_poll_sources_map(patch, path)
    return {
        "ok": True,
        "enabled": saved,
        "sources": poll_sources_catalog(poll_sources=saved),
    }


def discovery_is_running(checkpoint_path: Path | None = None) -> str | None:
    """Return active Discover status if poll should yield, else None."""
    path = checkpoint_path or DISCOVERY_CHECKPOINT_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if not isinstance(raw, dict):
        return None
    status = raw.get("status")
    if status in DISCOVERY_ACTIVE_STATUSES:
        return str(status)
    return None


def catalog_source_ids(*, india: bool = False, scout: bool = False) -> list[str]:
    """Ordered list of sources continuous poll may schedule."""
    ids: list[str] = []
    # Light API / feed first in catalog order for fair stagger when all due.
    for sid in (
        "adzuna_us",
        "himalayas",
        "remoteok",
        "remotive",
        "jobicy",
        "rss_feeds",
        "expresskaam",
        "builtin",
        *ATS_VIP_IDS,
        *[s for s in ATS_SOURCE_IDS if s not in ATS_VIP_IDS],
    ):
        if sid not in ALWAYS_SKIP_IDS and sid not in ids:
            ids.append(sid)
    if scout:
        for sid in SCOUT_SOURCE_IDS:
            if sid not in ids:
                ids.insert(0, sid)  # still gated by intervals
    if india:
        for sid in ("adzuna", "internshala"):
            if sid not in ALWAYS_SKIP_IDS and sid not in ids:
                ids.append(sid)
    return ids


def enabled_poll_sources(
    *,
    india: bool | None = None,
    scout: bool | None = None,
    discover_sources: dict[str, bool] | None = None,
    poll_sources: dict[str, bool] | None = None,
) -> list[str]:
    """Sources eligible for this tick.

    ``poll_sources`` is the dashboard per-source ON/OFF map (missing keys use
    defaults: currently-polled ON, scout/India OFF). ``scout`` remains an
    env default for that map; an explicit True in ``poll_sources`` opts a
    scout source in. India-only boards still require the India region.
    ``discover_sources`` is ignored (manual Discover checkboxes are separate).
    """
    india = load_discover_india() if india is None else india
    if poll_sources is None:
        poll_sources = load_poll_sources_map()
    else:
        poll_sources = _normalize_poll_sources_map(poll_sources)
    _ = scout, discover_sources  # kept for call-site compat
    out: list[str] = []
    for sid in catalog_source_ids(india=True, scout=True):
        if sid in ALWAYS_SKIP_IDS:
            continue
        if sid in INDIA_ONLY_SOURCE_IDS and not india:
            continue
        if not poll_sources.get(sid, False):
            continue
        if sid in ("adzuna_us", "adzuna") and not adzuna_api_keys_present():
            continue
        out.append(sid)
    return out


def is_due(
    source_id: str,
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    intervals: dict[str, int] | None = None,
) -> bool:
    now = now or _now_utc()
    intervals = intervals or DEFAULT_INTERVALS_S
    interval = int(intervals.get(source_id, 4 * 3600))
    rec = (state.get("sources") or {}).get(source_id) or {}
    last = parse_iso(rec.get("last_checked_at") if isinstance(rec, dict) else None)
    if last is None:
        return True
    return (now - last).total_seconds() >= interval


def due_sources(
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    intervals: dict[str, int] | None = None,
    enabled: list[str] | None = None,
) -> list[str]:
    """Return enabled sources that are past their interval, oldest-first.

    Never-checked sources sort first (None last_checked), then by
    last_checked_at ascending so stale buckets catch up before fresh ones.
    """
    now = now or _now_utc()
    intervals = intervals or DEFAULT_INTERVALS_S
    enabled = enabled if enabled is not None else enabled_poll_sources()
    due: list[tuple[datetime, str]] = []
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    for sid in enabled:
        if not is_due(sid, state, now=now, intervals=intervals):
            continue
        rec = (state.get("sources") or {}).get(sid) or {}
        last = parse_iso(rec.get("last_checked_at") if isinstance(rec, dict) else None)
        due.append((last or epoch, sid))
    due.sort(key=lambda t: t[0])
    return [sid for _, sid in due]


def lookback_days_for_source(
    source_id: str,
    state: dict[str, Any],
    *,
    now: datetime | None = None,
) -> int:
    """Tight continuous lookback from last_checked (floor 1, cap 3)."""
    now = now or _now_utc()
    rec = (state.get("sources") or {}).get(source_id) or {}
    last = parse_iso(rec.get("last_checked_at") if isinstance(rec, dict) else None)
    if last is None:
        days = POLL_LOOKBACK_DAYS_CAP
    else:
        gap = max(0, int((now - last).total_seconds() // 86400))
        days = gap + 1
    return max(POLL_LOOKBACK_DAYS_FLOOR, min(POLL_LOOKBACK_DAYS_CAP, days))


# ---------------------------------------------------------------------------
# Scrape command builders + runner
# ---------------------------------------------------------------------------

def listing_path_for(source_id: str, day: str | None = None) -> Path:
    day = day or date.today().isoformat()
    LISTINGS_POLL.mkdir(parents=True, exist_ok=True)
    if source_id in ATS_SOURCE_IDS:
        return LISTINGS_POLL / f"{day}-ats-{source_id}-poll.json"
    if source_id == "adzuna_us":
        return LISTINGS_POLL / f"{day}-adzuna-us-poll.json"
    return LISTINGS_POLL / f"{day}-{source_id}-poll.json"


def _jobs_db_mtime() -> float:
    db = ROOT / "data" / "jobs.db"
    try:
        return db.stat().st_mtime if db.is_file() else 0.0
    except OSError:
        return 0.0


def prepare_skip_urls(path: Path | None = None, *, force: bool = False) -> Path | None:
    """Build skip-urls file; cache rebuild for SKIP_URLS_CACHE_TTL_S or jobs.db mtime."""
    global _skip_urls_cache
    path = path or SKIP_URLS_FILE
    now = time.time()
    mtime = _jobs_db_mtime()
    if (
        not force
        and _skip_urls_cache.get("path") == path
        and path.is_file()
        and (now - float(_skip_urls_cache.get("built_at") or 0)) < SKIP_URLS_CACHE_TTL_S
        and float(_skip_urls_cache.get("jobs_mtime") or 0) == mtime
    ):
        return path
    try:
        from known_job_urls import load_known_url_keys, write_skip_urls_file
    except ImportError:
        return None
    try:
        known = load_known_url_keys()
        write_skip_urls_file(path, known)
        _skip_urls_cache = {"path": path, "built_at": now, "jobs_mtime": mtime}
        return path
    except Exception as e:
        print(f"continuous_poll: warn skip-urls build failed: {e}", flush=True)
        return path if path.is_file() else None


def build_scrape_cmd(
    source_id: str,
    listing: Path,
    *,
    lookback_days: int,
    skip_urls: Path | None,
    slug_file: Path | None = None,
    adzuna_term: str | None = None,
) -> list[str]:
    py = python_bin()
    hours_old = max(24, int(lookback_days) * 24)

    if source_id in SCOUT_SOURCE_IDS:
        cmd = [
            py, "-u", str(SCRIPTS / "scout.py"),
            "--sites", source_id,
            "--out", str(listing),
            "--hours-old", str(hours_old),
            "--regions", "us",
        ]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id in ATS_SOURCE_IDS:
        cmd = [
            py, "-u", str(SCRIPTS / "scrape_ats.py"),
            "--out", str(listing),
            "--no-guess",
        ]
        if slug_file is not None:
            cmd.extend(["--slug-file", str(slug_file)])
        else:
            cmd.extend(["--platforms", source_id])
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id == "builtin":
        from poll_units import BUILTIN_CONTINUOUS_TERMS
        cmd = [
            py, "-u", str(SCRIPTS / "scrape_builtin.py"),
            "--out", str(listing),
            "--days-since-updated", "1",
            "--max-pages-per-term", "2",
            "--terms", *BUILTIN_CONTINUOUS_TERMS,
        ]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id == "expresskaam":
        cmd = [
            py, "-u", str(EXPRESSKAAM_SCRIPT),
            "--out", str(listing),
            "--country", "United States",
            "--job-category", "Technology",
            "--days", "1",
        ]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id in ("adzuna_us", "adzuna"):
        from poll_units import ADZUNA_CONTINUOUS_TERMS
        country = "us" if source_id == "adzuna_us" else "in"
        script = (
            US_FEED_SOURCE_SCRIPTS["adzuna_us"]
            if country == "us"
            else INDIA_SOURCE_SCRIPTS["adzuna"]
        )
        terms = [adzuna_term] if adzuna_term else ADZUNA_CONTINUOUS_TERMS[:1]
        cmd = [
            py, "-u", str(script),
            "--country", country,
            "--out", str(listing),
            "--max-days", "1",
            "--terms", *terms,
        ]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id == "internshala":
        script = INDIA_SOURCE_SCRIPTS["internshala"]
        cmd = [py, "-u", str(script), "--out", str(listing)]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    if source_id in US_FEED_SOURCE_IDS and source_id in US_FEED_SOURCE_SCRIPTS:
        script = US_FEED_SOURCE_SCRIPTS[source_id]
        cmd = [py, "-u", str(script), "--out", str(listing), "--poll-mode"]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        return cmd

    raise ValueError(f"unsupported continuous-poll source: {source_id}")


def _listing_nonempty(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw or raw in ("[]", "{}"):
            return False
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return False
    if isinstance(data, list):
        return len(data) > 0
    return bool(data)


def merge_listing(listing: Path) -> tuple[bool, str]:
    """dedup_listings → write_discovered_jobs for one poll listing."""
    if not _listing_nonempty(listing):
        return True, "empty listing — skip merge"
    day = date.today().isoformat()
    qualified = LISTINGS_POLL / f"{day}-qualified-poll-{listing.stem}.json"
    py = python_bin()
    dedup = subprocess.run(
        [py, "-u", str(SCRIPTS / "dedup_listings.py"), str(listing), "--out", str(qualified)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if dedup.returncode != 0:
        return False, f"dedup_listings exit={dedup.returncode}: {(dedup.stderr or dedup.stdout)[-400:]}"
    if not _listing_nonempty(qualified):
        return True, "no qualified rows after dedup"
    write = subprocess.run(
        [py, "-u", str(SCRIPTS / "write_discovered_jobs.py"), str(qualified)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if write.returncode != 0:
        return False, f"write_discovered exit={write.returncode}: {(write.stderr or write.stdout)[-400:]}"
    return True, (write.stdout or "").strip().splitlines()[-1] if write.stdout else "merged"


RunResult = dict[str, Any]


def run_one_source(
    source_id: str,
    state: dict[str, Any],
    *,
    dry_run: bool = False,
    merge: bool | None = None,
    skip_urls: Path | None = None,
    now: datetime | None = None,
    run_cmd: Callable[..., subprocess.CompletedProcess] | None = None,
) -> RunResult:
    """Scrape one due source; update state. Returns a result dict."""
    now = now or _now_utc()
    merge = continuous_poll_merge_enabled() if merge is None else merge
    lookback = lookback_days_for_source(source_id, state, now=now)
    listing = listing_path_for(source_id)
    bucket = SOURCE_BUCKET.get(source_id, "?")
    interval = DEFAULT_INTERVALS_S.get(source_id, 4 * 3600)

    result: RunResult = {
        "source_id": source_id,
        "bucket": bucket,
        "lookback_days": lookback,
        "interval_s": interval,
        "listing": str(listing),
        "dry_run": dry_run,
        "ok": False,
    }

    try:
        cmd = build_scrape_cmd(
            source_id, listing, lookback_days=lookback, skip_urls=skip_urls,
        )
    except ValueError as e:
        mark_checked(state, source_id, ok=False, error=str(e), now=now)
        result["error"] = str(e)
        return result

    result["cmd"] = cmd
    print(
        f"continuous_poll: [{bucket}] {source_id} lookback={lookback}d "
        f"interval={interval // 60}m → {listing.name}",
        flush=True,
    )
    if dry_run:
        result["ok"] = True
        result["skipped"] = "dry_run"
        return result

    LISTINGS.mkdir(parents=True, exist_ok=True)
    runner = run_cmd or (
        lambda c: subprocess.run(c, cwd=str(ROOT), capture_output=True, text=True)
    )
    try:
        proc = runner(cmd)
    except OSError as e:
        mark_checked(
            state, source_id, ok=False, error=str(e),
            listings_path=str(listing), now=now,
        )
        result["error"] = str(e)
        return result

    exit_code = int(proc.returncode)
    result["exit_code"] = exit_code
    ok = exit_code == 0
    outcome = "failed"
    err = None
    if not ok:
        err = ((proc.stderr or proc.stdout or "")[-500:] or f"exit {exit_code}")
        print(f"continuous_poll: {source_id} scrape failed: {err}", flush=True)
    else:
        outcome = "changed" if _listing_nonempty(listing) else "unchanged"

    merge_msg = None
    if ok and merge:
        merge_ok, merge_msg = merge_listing(listing)
        result["merge_ok"] = merge_ok
        result["merge_detail"] = merge_msg
        if not merge_ok:
            ok = False
            outcome = "failed"
            err = merge_msg
            print(f"continuous_poll: {source_id} merge failed: {merge_msg}", flush=True)
        elif merge_msg and "empty" in merge_msg:
            outcome = "unchanged"

    mark_checked(
        state,
        source_id,
        ok=ok,
        exit_code=exit_code,
        error=err,
        listings_path=str(listing),
        outcome=outcome,
        now=now,
    )
    result["ok"] = ok
    if merge_msg:
        print(f"continuous_poll: {source_id} {merge_msg}", flush=True)
    return result


def _ensure_units(state: dict[str, Any], now: datetime) -> None:
    """Seed unit rows from HOT allowlist with jitter."""
    from poll_units import (
        compute_tier,
        empty_unit_state,
        floor_for_tier,
        jitter_seed_ts,
        load_hot_slugs,
        _active_set,
    )

    units = state.setdefault("units", {})
    active = _active_set()
    for plat, slug in load_hot_slugs():
        key = f"{plat}:{slug}"
        if key not in units:
            tier = compute_tier(plat, slug, active=active)
            rec = empty_unit_state(interval_s=floor_for_tier(tier))
            rec["tier"] = tier
            rec["last_checked_at"] = jitter_seed_ts(key, rec["interval_s"], now)
            units[key] = rec


def _due_ats_units(
    state: dict[str, Any],
    now: datetime,
    limit: int,
    enabled: list[str] | set[str] | None = None,
) -> list[tuple[str, str]]:
    from poll_units import (
        compute_tier,
        floor_for_tier,
        is_circuit_open,
        load_hot_slugs,
        _active_set,
    )

    enabled_set = set(enabled) if enabled is not None else None
    units = state.get("units") or {}
    active = _active_set()
    due: list[tuple[datetime, str, str]] = []
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    for plat, slug in load_hot_slugs():
        if enabled_set is not None and plat not in enabled_set:
            continue
        key = f"{plat}:{slug}"
        rec = units.get(key) if isinstance(units.get(key), dict) else {}
        if is_circuit_open(rec, now):
            continue
        tier = compute_tier(plat, slug, active=active)
        interval = int(rec.get("interval_s") or floor_for_tier(tier))
        last = parse_iso(rec.get("last_checked_at"))
        if last is not None and (now - last).total_seconds() < interval:
            continue
        due.append((last or epoch, plat, slug))
    due.sort(key=lambda t: t[0])
    return [(p, s) for _, p, s in due[:limit]]


def _next_adzuna_term(state: dict[str, Any]) -> str:
    from poll_units import ADZUNA_CONTINUOUS_TERMS

    idx = int(state.get("adzuna_term_idx") or 0)
    term = ADZUNA_CONTINUOUS_TERMS[idx % len(ADZUNA_CONTINUOUS_TERMS)]
    state["adzuna_term_idx"] = (idx + 1) % len(ADZUNA_CONTINUOUS_TERMS)
    return term


def run_ats_batch(
    state: dict[str, Any],
    tasks: list[tuple[str, str]],
    *,
    dry_run: bool = False,
    skip_urls: Path | None = None,
    now: datetime | None = None,
) -> RunResult:
    """Fetch a batch of ATS boards via --slug-file."""
    now = now or _now_utc()
    listing = LISTINGS_POLL / f"{date.today().isoformat()}-ats-batch-poll.json"
    slug_file = SLUG_BATCH_FILE
    slug_file.parent.mkdir(parents=True, exist_ok=True)
    slug_file.write_text(
        json.dumps([f"{p}:{s}" for p, s in tasks]) + "\n",
        encoding="utf-8",
    )
    result: RunResult = {
        "source_id": "ats_batch",
        "bucket": "D",
        "listing": str(listing),
        "dry_run": dry_run,
        "ok": False,
        "units": len(tasks),
    }
    try:
        cmd = build_scrape_cmd(
            "greenhouse", listing, lookback_days=1, skip_urls=skip_urls, slug_file=slug_file,
        )
    except ValueError as e:
        result["error"] = str(e)
        return result
    result["cmd"] = cmd
    if dry_run:
        result["ok"] = True
        return result
    LISTINGS_POLL.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    ok = proc.returncode == 0
    merge_ok, merge_msg = (True, "")
    if ok:
        merge_ok, merge_msg = merge_listing(listing)
        ok = merge_ok
    outcome = "changed" if ok and _listing_nonempty(listing) else ("unchanged" if ok else "failed")
    from poll_units import compute_tier, update_unit_after_check

    units = state.setdefault("units", {})
    for plat, slug in tasks:
        key = f"{plat}:{slug}"
        rec = units.setdefault(key, {})
        tier = compute_tier(plat, slug)
        update_unit_after_check(rec, outcome=outcome, tier=tier, now=now)
        units[key] = rec
        if ok and outcome == "changed":
            try:
                from http_cache import promote_fingerprint
                from scrape_ats import PROBE_URLS
                url = PROBE_URLS.get(plat, "").format(slug=slug)
                if url:
                    promote_fingerprint(url)
            except Exception:
                pass
    result["ok"] = ok
    result["merge_detail"] = merge_msg
    return result


def poll_once(
    *,
    dry_run: bool = False,
    max_sources: int = 1,
    state_path: Path | None = None,
    force_enabled: bool = False,
) -> list[RunResult]:
    """Select due sources/units and run up to budget."""
    tick_start = time.monotonic()
    if not force_enabled and not continuous_poll_enabled() and not dry_run:
        print(
            "continuous_poll: disabled "
            "(set JOBHUNTER_CONTINUOUS_POLL=1 or pass --force)",
            flush=True,
        )
        return []

    discover_status = discovery_is_running()
    if discover_status:
        print(f"continuous_poll: Discover is {discover_status} — yielding this tick", flush=True)
        try:
            from poll_log import emit_metrics
            emit_metrics({"type": "yield", "discover_status": discover_status})
        except Exception:
            pass
        return []

    results: list[RunResult] = []
    now = _now_utc()
    with state_lock(state_path) as state:
        from poll_units import UNITS_PER_TICK, ramp_limit

        _ensure_units(state, now)
        enabled = enabled_poll_sources()
        skip = None if dry_run else prepare_skip_urls(force=False)
        unit_limit = ramp_limit(state, now) if not dry_run else UNITS_PER_TICK
        ats_tasks = _due_ats_units(state, now, unit_limit, enabled=enabled)
        if ats_tasks:
            results.append(
                run_ats_batch(state, ats_tasks, dry_run=dry_run, skip_urls=skip, now=now)
            )
        due = due_sources(state, enabled=enabled)
        # ATS batch is a separate multi-board unit and must not consume the
        # aggregator/feed budget — otherwise max_sources=1 starves non-ATS
        # forever while HOT ATS units remain continuously due.
        due_non_ats = [sid for sid in due if sid not in ATS_SOURCE_IDS]
        slots = max_sources
        for i, sid in enumerate(due_non_ats[:slots]):
            if i > 0 and not dry_run:
                time.sleep(DEFAULT_STAGGER_S)
            adzuna_term = _next_adzuna_term(state) if sid == "adzuna_us" else None
            lookback = lookback_days_for_source(sid, state, now=now)
            listing = listing_path_for(sid)
            try:
                cmd = build_scrape_cmd(
                    sid, listing, lookback_days=lookback, skip_urls=skip,
                    adzuna_term=adzuna_term,
                )
            except ValueError:
                continue
            if dry_run:
                results.append({"source_id": sid, "cmd": cmd, "ok": True, "dry_run": True})
                continue
            proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
            ok = proc.returncode == 0
            outcome = "failed" if not ok else ("changed" if _listing_nonempty(listing) else "unchanged")
            if ok and continuous_poll_merge_enabled():
                merge_ok, _ = merge_listing(listing)
                if not merge_ok:
                    ok = False
                    outcome = "failed"
            mark_checked(state, sid, ok=ok, exit_code=proc.returncode, outcome=outcome, now=now)
            results.append({"source_id": sid, "ok": ok, "outcome": outcome})

    tick_ms = int((time.monotonic() - tick_start) * 1000)
    try:
        from poll_log import emit_metrics
        emit_metrics({
            "type": "tick",
            "tick_ms": tick_ms,
            "units_scheduled": len(results),
            "units_completed": sum(1 for r in results if r.get("ok")),
            "discover_yielded": False,
        })
    except Exception:
        pass
    return results


def run_loop(
    *,
    tick_s: float = DEFAULT_TICK_S,
    max_sources_per_tick: int = 1,
    state_path: Path | None = None,
    once: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> None:
    if not force and not continuous_poll_enabled() and not dry_run:
        raise SystemExit(
            "continuous_poll refused: set JOBHUNTER_CONTINUOUS_POLL=1 "
            "or pass --force (opt-in; keeps OmniDex quit behavior clear)"
        )
    print(
        f"continuous_poll: start tick={tick_s}s "
        f"sources/tick={max_sources_per_tick} "
        f"scout={'on' if continuous_poll_scout_enabled() else 'off'} "
        f"india={'on' if load_discover_india() else 'off'} "
        f"state={state_path or STATE_FILE}",
        flush=True,
    )
    while True:
        try:
            poll_once(
                dry_run=dry_run,
                max_sources=max_sources_per_tick,
                state_path=state_path,
                force_enabled=force or dry_run,
            )
        except Exception as e:
            print(f"continuous_poll: tick error: {e}", flush=True)
        if once or dry_run:
            break
        time.sleep(max(5.0, float(tick_s)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Opt-in staggered continuous discovery poller",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Run one tick (due sources) then exit",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print due sources / cmds without scraping or requiring env",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Run even without JOBHUNTER_CONTINUOUS_POLL=1",
    )
    parser.add_argument(
        "--max-sources", type=int, default=1,
        help="Max sources to scrape per tick (default 1)",
    )
    parser.add_argument(
        "--tick-s", type=float, default=DEFAULT_TICK_S,
        help="Seconds between ticks in loop mode (default 60)",
    )
    parser.add_argument(
        "--state", type=Path, default=None,
        help="Override state file path",
    )
    parser.add_argument(
        "--status", action="store_true",
        help="Print enabled/due sources and exit",
    )
    args = parser.parse_args(argv)

    if args.status:
        state = load_state(args.state)
        enabled = enabled_poll_sources()
        due = due_sources(state, enabled=enabled)
        print(f"enabled={len(enabled)} due={len(due)}")
        print(f"JOBHUNTER_CONTINUOUS_POLL={int(continuous_poll_enabled())}")
        print(f"scout={int(continuous_poll_scout_enabled())} india={int(load_discover_india())}")
        for sid in enabled:
            rec = (state.get("sources") or {}).get(sid) or {}
            last = rec.get("last_checked_at") or "never"
            iv = DEFAULT_INTERVALS_S.get(sid, 0) // 60
            flag = "DUE" if sid in due else "ok"
            print(f"  [{flag}] {sid:18} every {iv:4}m  last={last}  bucket={SOURCE_BUCKET.get(sid)}")
        return 0

    run_loop(
        tick_s=args.tick_s,
        max_sources_per_tick=max(1, args.max_sources),
        state_path=args.state,
        once=args.once,
        dry_run=args.dry_run,
        force=args.force,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
