#!/usr/bin/env python3
"""Staggered continuous discovery polling (opt-in foundation).

Default **OFF**. Enable with ``JOBHUNTER_CONTINUOUS_POLL=1`` or run
``scripts/run_continuous_poll_supervised.sh`` explicitly. Quitting OmniDex
does not start this — it is a separate supervised process, like the phone
dashboard.

Goals:
  * Independent fetch workers per source family (ATS / Built In / feeds / scouts)
    run at the same time — Built In does not wait for an ATS batch
  * Each family adapts its own interval / batch / backoff from yield and errors
  * Workers enqueue listings; **one** merge writer owns ``jobs.db``
  * VIP Greenhouse / Lever / Ashby stay ~20m; Built In + LinkedIn/Indeed 1h.
    Every wired source keeps that interval 24/7 (no peak window, no weekend
    skip). Night quiet is OFF by default (``JOBHUNTER_NIGHT_QUIET=0``).
    Rate-limit circuits still pause a source.
  * Yield merge only while Discover is actually writing (not stranded incomplete)

Does **not** submit applications, solve CAPTCHAs, or touch fastfill.
Fingerprint-delta short-circuit for ATS boards is phased (state field ready).
"""
from __future__ import annotations

import argparse
import atexit
import contextlib
import hashlib
import itertools
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator


def release_child_output_heap() -> None:
    """Return captured scrape output to the OS.

    ``capture_output=True`` holds the full child stream. Callers keep a short
    tail. glibc otherwise leaves that high-water mark in the poll RSS.
    """
    try:
        import gc

        # Young generation only. The child stdout string was just dropped, so
        # generation 0 frees it. A full collection walks the resident URL set
        # and was the poll GIL hot frame (15/45) without changing fetches.
        gc.collect(0)
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        return


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from jobhunter.platform.lock import LOCK_EX, LOCK_UN, flock, try_flock  # noqa: E402
from jobhunter.platform.spawn import hidden_child_kwargs  # noqa: E402
SCRIPTS = ROOT / "scripts"
LOGS = ROOT / "logs"
LISTINGS = ROOT / "listings"
LISTINGS_POLL = LISTINGS / "poll"
# After a successful merge, idle ticks delete listing files older than two
# days in batches and run a passive WAL checkpoint. The flag survives until
# a batch actually starts so a busy retention thread is not forgotten.
_retention_due = False
_retention_running = False
_retention_lock = threading.Lock()
_retention_last_mono = 0.0
_RETENTION_INTERVAL_S = 10.0
STATE_FILE = LOGS / "continuous_poll_state.json"
SKIP_URLS_FILE = LOGS / "continuous_poll_skip_urls.json"
SLUG_BATCH_FILE = LOGS / "continuous_poll_slug_batch.json"
ADZUNA_FETCH_GATE_FILE = LOGS / "adzuna_us_fetch_gate.json"
ADZUNA_IN_FETCH_GATE_FILE = LOGS / "adzuna_in_fetch_gate.json"
BUILTIN_SEARCH_FP_FILE = LOGS / "builtin_search_fp.json"
POLL_SOURCES_FILE = LOGS / "continuous_poll_sources.json"
DISCOVERY_SETTINGS_FILE = LOGS / "discovery_settings.json"
DISCOVERY_CHECKPOINT_FILE = LOGS / "discovery_checkpoint.json"

STATE_VERSION = 2
SKIP_URLS_CACHE_TTL_S = 900
_skip_urls_cache: dict[str, Any] = {"path": None, "built_at": 0.0, "jobs_mtime": 0.0}

sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "dashboard"))

from discovery_complete import (  # noqa: E402
    DISCOVERY_ACTIVE_STATUSES,
    DISCOVERY_LIVE_STATUSES,
)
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
from poll_units import (  # noqa: E402
    INTERVAL_ADZUNA_TERM_S,
    INTERVAL_BUILTIN_S,
    INTERVAL_DRIP_HIMALAYAS_S,
    INTERVAL_DRIP_RSS_S,
    INTERVAL_REMOTEOK_S,
    INTERVAL_PUBLIC_BOARD_S,
    INTERVAL_REMOTIVE_S,
    INTERVAL_SCOUT_INDEED_S,
    INTERVAL_SCOUT_LINKEDIN_S,
    INTERVAL_SHALLOW_FEED_S,
    INTERVAL_JOBRIGHT_S,
)

POLL_SOURCE_LABELS = {sid: label for sid, label in DISCOVERY_SOURCE_DEFS}

# ---------------------------------------------------------------------------
# Intervals (seconds) — staggered through the day
# Himalayas 15m drip; RSS 30m drip (→2h empty); RemoteOK 4h (tmax 12h);
# shallow JSON ~1h; Indeed 3h; LinkedIn + Built In 1h. ATS VIP 20m; Adzuna 45m.
# ---------------------------------------------------------------------------

# Technique buckets for docs / adaptive flags (not separate schedulers).
BUCKET_A = "A"  # Adzuna: max_days_old + sort_by=date + early-stop
BUCKET_B = "B"  # Indeed/LinkedIn hours_old; Built In; Expresskaam
BUCKET_C = "C"  # Himalayas latest early-stop
BUCKET_D = "D"  # ATS: skip-urls (+ fingerprint delta later)
BUCKET_E = "E"  # feeds: light dumps + skip-known

# VIP ATS platforms get tighter intervals (HOT Discover allowlist peers).
ATS_VIP_IDS = frozenset({"greenhouse", "lever", "ashby"})
# Built In is its own family so ATS never starves it.
VIP_ONLY_FEED_IDS = frozenset({"builtin"})
# Independent fetch loops inside the one supervisor poll process.
SOURCE_FAMILIES: tuple[str, ...] = ("ats", "builtin", "feeds", "scouts")
FAMILY_WAKE_S: dict[str, float] = {
    "ats": 15.0,
    "builtin": 15.0,
    "feeds": 30.0,
    "scouts": 60.0,
}
FEEDS_FAMILY_IDS = frozenset(US_FEED_SOURCE_IDS) | frozenset({"expresskaam", "expresskaam_in", "internshala", "adzuna"})
_STATE_MU = threading.Lock()
_MERGE_SENTINEL = object()
_merge_seq = itertools.count()
# Survives a failed state.json persist (Windows msvcrt EDEADLK / Errno 36)
# so hash_skip / last_checked still gate the next family wake.
_DUE_MEMORY: dict[str, dict[str, Any]] = {}
_DUE_MEMORY_MU = threading.Lock()
_LOCK_CONTENTION_ERRNOS = frozenset({11, 16, 35, 36})
# Windows msvcrt LK_LOCK waits ~10s then EDEADLK; poll instead, then retry.
STATE_LOCK_ACQUIRE_S = 8.0
STATE_LOCK_POLL_S = 0.05
STATE_LOCK_RETRY_ATTEMPTS = 12
STATE_LOCK_RETRY_DELAY_S = 0.05

DEFAULT_INTERVALS_S: dict[str, int] = {
    # Bucket B — Scout slow-lane (ON by default via CONTINUOUS_POLL_SCOUT);
    # Indeed + LinkedIn 1h (Indeed was 3h); LinkedIn still peak-gated.
    "indeed": INTERVAL_SCOUT_INDEED_S,
    "linkedin": INTERVAL_SCOUT_LINKEDIN_S,
    "builtin": INTERVAL_BUILTIN_S,
    "expresskaam": 60 * 60,  # JSON paginates 1d window — mean 1h (was 4h)
    # Bucket A — 1 term/tick, round-robin ~45m (INTERVAL_ADZUNA_TERM_S)
    "adzuna_us": INTERVAL_ADZUNA_TERM_S,
    "adzuna": INTERVAL_ADZUNA_TERM_S,
    # Bucket C — Himalayas drip (--poll-mode; latest + q= SEARCH_QUERIES)
    "himalayas": INTERVAL_DRIP_HIMALAYAS_S,
    # Bucket E — RSS 30m drip (->2h empty); Remotive/Jobicy/RemoteOK 60m
    # (RemoteOK was 4h); full crawl T_max stays higher for blockers.
    "remoteok": INTERVAL_REMOTEOK_S,
    "remotive": INTERVAL_REMOTIVE_S,
    "jobicy": INTERVAL_SHALLOW_FEED_S,
    "jobright": INTERVAL_JOBRIGHT_S,
    "rss_feeds": INTERVAL_DRIP_RSS_S,
    "startupjobs": INTERVAL_PUBLIC_BOARD_S,
    "fourdayweek": INTERVAL_PUBLIC_BOARD_S,
    "hackernews": INTERVAL_PUBLIC_BOARD_S,
    # Bucket D — VIP 20m (night-exempt), other ATS 1h (was 2h; night ×3 + adaptive)
    **{sid: 20 * 60 for sid in ATS_VIP_IDS},
    **{
        sid: 60 * 60
        for sid in ATS_SOURCE_IDS
        if sid not in ATS_VIP_IDS
    },
    # India-only (only when India region on)
    "internshala": 60 * 60,
    "expresskaam_in": 60 * 60,
}

SOURCE_BUCKET: dict[str, str] = {
    "adzuna_us": BUCKET_A,
    "adzuna": BUCKET_A,
    "indeed": BUCKET_B,
    "linkedin": BUCKET_B,
    "builtin": BUCKET_B,
    "expresskaam": BUCKET_B,
    "expresskaam_in": BUCKET_B,
    "himalayas": BUCKET_C,
    **{sid: BUCKET_D for sid in ATS_SOURCE_IDS},
    "remoteok": BUCKET_E,
    "remotive": BUCKET_E,
    "jobicy": BUCKET_E,
    "jobright": BUCKET_E,
    "rss_feeds": BUCKET_E,
    "startupjobs": BUCKET_E,
    "fourdayweek": BUCKET_E,
    "hackernews": BUCKET_E,
    "internshala": BUCKET_E,
}

# Always skipped — public APIs dead/gated (see discovery_sources.BROKEN_SOURCE_DETAIL).
ALWAYS_SKIP_IDS = frozenset(BROKEN_SOURCE_IDS)

# Encoding-era Windows write failures stretched these SOURCE intervals to 24h.
# Heal source-level interval_s / fail-backoff only — never VIP unit EWMA.
SOURCE_INTERVAL_HEAL_IDS = frozenset({
    "indeed",
    "remoteok",
    "remotive",
    "jobicy",
    "jobright",
    "rss_feeds",
    "startupjobs",
    "fourdayweek",
    "hackernews",
    "expresskaam",
    "expresskaam_in",
    "himalayas",
    "adzuna_us",
    "adzuna",
    "internshala",
})
_ENCODING_POISON_MARKERS = (
    "charmap",
    "unicodeencode",
    "unicodedecode",
    "codec can't encode",
    "codec can't decode",
    "unexpected keyword argument 'encoding'",
    'unexpected keyword argument "encoding"',
    "write_listing_text",
)

DEFAULT_TICK_S = 60
DEFAULT_STAGGER_S = 15  # pause between source runs when catching up
POLL_LOOKBACK_DAYS_FLOOR = 1
POLL_LOOKBACK_DAYS_CAP = 3  # continuous is tighter than Discover's 7–10
# Built In harvest window is Past month (daysSinceUpdated=30). A 1–10 day
# window omitted live reposts such as Comcast Machine Learning Engineer 2
# (datePosted 21 days, "Reposted 22 Days Ago"), which is on page 3 of the
# 30-day "machine learning engineer" search and absent from the 10-day set.
# Page cap 25 covers that page and the ~20-day cluster seen around page 15
# of a 30-day data-engineer search. Early-stop and the 429 circuit still
# bound a tick. Pages past 25 of a ~40-page month are the residual.
BUILTIN_POLL_MAX_PAGES = 25
BUILTIN_POLL_DAYS = 30
BUILTIN_POLL_DAYS_FLOOR = BUILTIN_POLL_DAYS  # tests and callers read the floor


def _is_lock_contention(exc: BaseException) -> bool:
    """True for flock/msvcrt deadlock or busy (Windows Errno 36 ~10s timeout)."""
    if not isinstance(exc, OSError):
        return False
    if getattr(exc, "errno", None) in _LOCK_CONTENTION_ERRNOS:
        return True
    msg = str(exc).lower()
    return "deadlock" in msg or "resource deadlock" in msg or "locked" in msg


def _due_memory_key(kind: str, ident: str) -> str:
    return f"{kind}:{ident}"


def _overlay_live_circuit(rec: dict[str, Any], mem: dict[str, Any]) -> None:
    """Copy a circuit stamp only while it is still open. Expired leftovers stay off disk."""
    until = mem.get("circuit_open_until")
    if until is None:
        return
    try:
        from poll_units import is_circuit_open

        live = is_circuit_open({"circuit_open_until": until}, _now_utc())
    except Exception:
        live = bool(until)
    if not live:
        return
    rec["circuit_open_until"] = until
    if mem.get("circuit_reason") is not None:
        rec["circuit_reason"] = mem["circuit_reason"]


def capture_due_memory(scratch: dict[str, Any]) -> None:
    """Keep last_checked / interval in process memory even if persist fails."""
    stamp: dict[str, dict[str, Any]] = {}
    for sid, rec in (scratch.get("sources") or {}).items():
        if not isinstance(rec, dict) or not rec.get("last_checked_at"):
            continue
        stamp[_due_memory_key("source", str(sid))] = {
            "last_checked_at": rec.get("last_checked_at"),
            "interval_s": rec.get("interval_s"),
            "outcome": rec.get("outcome"),
            "fingerprint": rec.get("fingerprint"),
            "search_fingerprint": rec.get("search_fingerprint"),
            "circuit_open_until": rec.get("circuit_open_until"),
            "circuit_reason": rec.get("circuit_reason"),
        }
    for key, rec in (scratch.get("units") or {}).items():
        if not isinstance(rec, dict) or not rec.get("last_checked_at"):
            continue
        stamp[_due_memory_key("unit", str(key))] = {
            "last_checked_at": rec.get("last_checked_at"),
            "interval_s": rec.get("interval_s"),
            "outcome": rec.get("outcome"),
            "circuit_open_until": rec.get("circuit_open_until"),
        }
    if not stamp:
        return
    with _DUE_MEMORY_MU:
        _DUE_MEMORY.update(stamp)


def apply_due_memory(state: dict[str, Any]) -> None:
    """Overlay in-memory last_checked onto disk state when overlay is newer.

    Upserts missing source/unit keys so a persist-fail + Off/Recover cannot
    treat Adzuna/feeds as ``last_checked is None`` (always due).
    """
    with _DUE_MEMORY_MU:
        overlay = dict(_DUE_MEMORY)
    if not overlay:
        return
    sources = state.setdefault("sources", {})
    for mem_key, mem in overlay.items():
        if not str(mem_key).startswith("source:"):
            continue
        sid = str(mem_key).split(":", 1)[1]
        rec = sources.get(sid)
        if not isinstance(rec, dict):
            rec = empty_source_state()
            sources[sid] = rec
        disk = str(rec.get("last_checked_at") or "")
        mem_ts = str(mem.get("last_checked_at") or "")
        if mem_ts and (not disk or mem_ts >= disk):
            rec["last_checked_at"] = mem_ts
            if mem.get("interval_s") is not None:
                rec["interval_s"] = mem["interval_s"]
            if mem.get("outcome") is not None:
                rec["outcome"] = mem["outcome"]
            if mem.get("fingerprint") is not None:
                rec["fingerprint"] = mem["fingerprint"]
            if mem.get("search_fingerprint") is not None:
                rec["search_fingerprint"] = mem["search_fingerprint"]
            _overlay_live_circuit(rec, mem)
    units = state.setdefault("units", {})
    for mem_key, mem in overlay.items():
        if not str(mem_key).startswith("unit:"):
            continue
        key = str(mem_key).split(":", 1)[1]
        rec = units.get(key)
        if not isinstance(rec, dict):
            rec = {}
            units[key] = rec
        disk = str(rec.get("last_checked_at") or "")
        mem_ts = str(mem.get("last_checked_at") or "")
        if mem_ts and (not disk or mem_ts >= disk):
            rec["last_checked_at"] = mem_ts
            if mem.get("interval_s") is not None:
                rec["interval_s"] = mem["interval_s"]
            if mem.get("outcome") is not None:
                rec["outcome"] = mem["outcome"]
            _overlay_live_circuit(rec, mem)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    dt = dt or _now_utc()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _atomic_json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _adzuna_gate_path(source_id: str = "adzuna_us") -> Path:
    return ADZUNA_IN_FETCH_GATE_FILE if source_id == "adzuna" else ADZUNA_FETCH_GATE_FILE


def claim_adzuna_fetch_gate(
    now: datetime | None = None,
    *,
    min_gap_s: int | None = None,
    source_id: str = "adzuna_us",
) -> bool:
    """Write-at-start 45m sidecar so Off/Recover cannot 1/min-burst Adzuna."""
    now = now or _now_utc()
    gap = int(min_gap_s if min_gap_s is not None else INTERVAL_ADZUNA_TERM_S)
    path = _adzuna_gate_path(source_id)
    last = None
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                until = parse_iso(raw.get("circuit_open_until"))
                if until is not None and now < until:
                    return False
                last = parse_iso(raw.get("claimed_at") or raw.get("ts"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        last = None
    if last is not None and (now - last).total_seconds() < gap:
        return False
    payload = {
        "claimed_at": _iso(now),
        "ts": _iso(now),
        "min_gap_s": gap,
    }
    try:
        existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if isinstance(existing, dict) and existing.get("circuit_open_until"):
            payload["circuit_open_until"] = existing["circuit_open_until"]
            payload["circuit_reason"] = existing.get("circuit_reason")
    except (OSError, json.JSONDecodeError):
        pass
    _atomic_json_write(path, payload)
    return True


def _redact_adzuna_circuit_reason(reason: str | None) -> str:
    """Never persist Adzuna app_id/app_key from failed request URLs."""
    text = str(reason or "adzuna_503")
    try:
        import re as _re

        from poll_log import redact_url

        text = redact_url(text)
        text = _re.sub(
            r"(?i)(app_id|app_key)=[^&\s\"']+",
            lambda m: f"{m.group(1)}=REDACTED",
            text,
        )
    except Exception:
        pass
    return text[:300]


def open_adzuna_fetch_circuit(
    now: datetime | None = None,
    *,
    open_s: int = 3600,
    reason: str | None = None,
    source_id: str = "adzuna_us",
) -> None:
    now = now or _now_utc()
    until = now + timedelta(seconds=max(2700, int(open_s)))
    payload = {
        "claimed_at": _iso(now),
        "ts": _iso(now),
        "circuit_open_until": _iso(until),
        "circuit_reason": _redact_adzuna_circuit_reason(reason),
        "min_gap_s": INTERVAL_ADZUNA_TERM_S,
    }
    try:
        _atomic_json_write(_adzuna_gate_path(source_id), payload)
    except OSError:
        pass


def read_builtin_search_fp() -> str | None:
    path = BUILTIN_SEARCH_FP_FILE
    try:
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(raw, dict):
        fp = raw.get("search_fingerprint") or raw.get("fingerprint")
        return str(fp) if fp else None
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def write_builtin_search_fp(fingerprint: str | None) -> None:
    if not fingerprint:
        return
    try:
        _atomic_json_write(
            BUILTIN_SEARCH_FP_FILE,
            {"search_fingerprint": str(fingerprint), "updated_at": _iso()},
        )
    except OSError:
        pass


def _builtin_blocker_reason(blob: str, err: str | None) -> str:
    """Short circuit reason that still counts as a Built In blocker."""
    low = (blob or "").lower()
    if "http 429 exhausted" in low or "error 429" in low:
        return "http 429 exhausted"
    if "captcha" in low:
        return "builtin_blocker:captcha"
    if "login_wall" in low or "login wall" in low:
        return "builtin_blocker:login_wall"
    marker = "builtin_blocker:"
    idx = low.find(marker)
    if idx >= 0:
        return blob[idx:idx + 180]
    return (err or blob)[:300]


def _maybe_open_builtin_blocker_circuit(
    state: dict[str, Any],
    now: datetime,
    *,
    err: str | None,
    proc: subprocess.CompletedProcess | None,
) -> None:
    """Open Built In circuit immediately on login/challenge/CAPTCHA/429 markers."""
    try:
        from poll_units import builtin_error_is_blocker, open_builtin_circuit

        blob = " ".join(
            str(x)
            for x in (
                err,
                getattr(proc, "stderr", None) if proc is not None else None,
                getattr(proc, "stdout", None) if proc is not None else None,
            )
            if x
        )
        if not builtin_error_is_blocker(blob):
            return
        rec = source_record(state, "builtin")
        # The stored reason has to itself match builtin_error_is_blocker.
        # A 300-char head of a long crawl log does not, and a partial merge
        # then clears the circuit and the next tick re-hammers.
        open_builtin_circuit(rec, now, reason=_builtin_blocker_reason(blob, err))
        print(
            f"continuous_poll: builtin circuit OPEN (blocker) until "
            f"{rec.get('circuit_open_until')}",
            flush=True,
        )
    except Exception as e:
        print(f"continuous_poll: warn builtin circuit update failed: {e}", flush=True)


def ensure_source_clocks(state: dict[str, Any], now: datetime | None = None) -> None:
    """Jitter-seed missing scout/feed last_checked so Recover is not due-now."""
    from poll_units import jitter_seed_ts

    now = now or _now_utc()
    sources = state.setdefault("sources", {})
    seed_ids = (
        list(DEFAULT_INTERVALS_S.keys())
    )
    for sid in seed_ids:
        rec = sources.get(sid)
        if not isinstance(rec, dict):
            rec = empty_source_state()
            sources[sid] = rec
        if rec.get("last_checked_at"):
            continue
        interval = int(rec.get("interval_s") or DEFAULT_INTERVALS_S.get(sid) or 4 * 3600)
        rec["interval_s"] = interval
        rec["last_checked_at"] = jitter_seed_ts(sid, interval, now)


def scout_catchup_hours_old(rec: dict[str, Any] | None, now: datetime | None = None) -> int:
    """Widen hours_old from last_ok when stale (cap SCOUT_CATCHUP_HOURS_OLD_CAP)."""
    from poll_units import SCOUT_CATCHUP_HOURS_OLD_CAP, SCOUT_LEAN_HOURS_OLD

    now = now or _now_utc()
    rec = rec if isinstance(rec, dict) else {}
    last = parse_iso(rec.get("last_ok_at") if isinstance(rec.get("last_ok_at"), str) else None)
    if last is None:
        last = parse_iso(
            rec.get("last_checked_at") if isinstance(rec.get("last_checked_at"), str) else None
        )
    if last is None:
        return int(SCOUT_LEAN_HOURS_OLD)
    gap_h = max(0.0, (now - last).total_seconds() / 3600.0)
    if gap_h <= float(SCOUT_LEAN_HOURS_OLD):
        return int(SCOUT_LEAN_HOURS_OLD)
    return min(
        int(SCOUT_CATCHUP_HOURS_OLD_CAP),
        max(int(SCOUT_LEAN_HOURS_OLD), int(gap_h) + 1),
    )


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
    """Indeed/LinkedIn lean slow-lane — default ON (sparse terms + long interval)."""
    return env_truthy("JOBHUNTER_CONTINUOUS_POLL_SCOUT", "1")


def continuous_poll_merge_enabled() -> bool:
    """After scrape, dedup + write_discovered — default ON."""
    return env_truthy("JOBHUNTER_CONTINUOUS_POLL_MERGE", "1")


def poll_merge_inproc_enabled() -> bool:
    """Call dedup/write_discovered in-process (no per-chunk Python spawn)."""
    return env_truthy("JOBHUNTER_POLL_MERGE_INPROC", "0")


def python_bin() -> str:
    from jobhunter.platform.paths import python_bin as _jh_python_bin

    return str(_jh_python_bin())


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
        "fingerprint": None,  # ATS id-delta / listing JSON
        "search_fingerprint": None,  # Built In search-URL set
        "runs": 0,
        "circuit_open_until": None,
        "circuit_reason": None,
        "interval_s": None,
        "consecutive_unchanged": 0,
        "consecutive_failed": 0,
        "outcome": None,
        "ewma": None,
    }


def is_encoding_poison_error(error: str | None) -> bool:
    """True when a scrape/write died on Windows encoding, not source health."""
    blob = (error or "").lower()
    if not blob:
        return False
    return any(m in blob for m in _ENCODING_POISON_MARKERS)


def _stored_interval_s(rec: dict[str, Any]) -> int | None:
    raw = rec.get("interval_s") if isinstance(rec, dict) else None
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def source_interval_is_poisoned(source_id: str, rec: dict[str, Any]) -> bool:
    """Encoding-era 24h / failed-stretch SOURCE rows that should snap to default."""
    default = DEFAULT_INTERVALS_S.get(source_id)
    if default is None or not isinstance(rec, dict):
        return False
    stored = _stored_interval_s(rec)
    failed = int(rec.get("consecutive_failed") or 0)
    encoding = is_encoding_poison_error(rec.get("last_error"))
    stretched = stored is not None and stored > int(default)
    hit_cap = stored is not None and stored >= 24 * 3600
    if source_id == "linkedin":
        # Snap former 4h (or any above-default) parks back to DEFAULT (1h).
        return bool(stretched)
    # Himalayas / RSS: keep drip recency on empty/hash_skip (heal mild stretch),
    # but never wipe failed/429 backoff — blockers must stick up to drip ceiling.
    if source_id in ("himalayas", "rss_feeds"):
        if encoding or hit_cap:
            return True
        if failed > 0:
            return False
        return bool(stretched)
    # RemoteOK: same idea — preserve fail backoff up to 12h tmax; heal only
    # encoding poison / 24h parks (empty stays at 1h mean via update path).
    if source_id == "remoteok":
        if encoding or hit_cap:
            return True
        if failed > 0:
            return False
        return bool(stretched)
    # Coverage ATS source rows: snap leftover >4h parks only; COLD unit cadence
    # legitimately parks the platform row at COVERAGE_TMAX_S.
    if source_id in ATS_SOURCE_IDS and source_id not in ATS_VIP_IDS:
        from poll_units import COVERAGE_TMAX_S

        if encoding or hit_cap:
            return True
        if failed > 0:
            return False
        if stored is not None and int(stored) <= int(COVERAGE_TMAX_S):
            return False
        return bool(stretched)
    if source_id not in SOURCE_INTERVAL_HEAL_IDS:
        return False
    return bool(hit_cap or stretched or failed > 0 or encoding)


def sync_coverage_platform_source_intervals(
    state: dict[str, Any],
    now: datetime | None = None,
) -> list[str]:
    """Raise coverage ATS ``sources.*.interval_s`` to match unit COLD parks."""
    from poll_units import ATS_VIP_PLATFORMS, coverage_platform_source_interval_s

    now = now or _now_utc()
    sources = state.get("sources")
    if not isinstance(sources, dict):
        return []
    synced: list[str] = []
    for sid, rec in sources.items():
        if not isinstance(sid, str) or not isinstance(rec, dict):
            continue
        if sid not in ATS_SOURCE_IDS or sid in ATS_VIP_PLATFORMS:
            continue
        rollup = coverage_platform_source_interval_s(state, sid, now)
        prev = int(rec.get("interval_s") or 0)
        if int(rollup) > prev:
            rec["interval_s"] = int(rollup)
            synced.append(sid)
    return synced


def heal_poisoned_source_intervals(state: dict[str, Any]) -> list[str]:
    """Reset poisoned feed/scout SOURCE intervals to DEFAULT_INTERVALS_S.

    Clears source-level fail/empty backoff so the next check cannot immediately
    re-stretch to 86400s. Does **not** touch ``state['units']`` (VIP EWMA).
    """
    sources = state.get("sources")
    if not isinstance(sources, dict):
        return []
    healed: list[str] = []
    for sid, rec in list(sources.items()):
        if not isinstance(sid, str) or not isinstance(rec, dict):
            continue
        if not source_interval_is_poisoned(sid, rec):
            continue
        default = int(DEFAULT_INTERVALS_S.get(sid, 4 * 3600))
        rec["interval_s"] = default
        rec["consecutive_failed"] = 0
        rec["consecutive_unchanged"] = 0
        ewma = rec.get("ewma")
        if isinstance(ewma, dict):
            ewma["error_rate"] = 0.0
            ewma["empty_streak"] = 0
        healed.append(sid)
    return healed


def heal_vip_304_parked_intervals(state: dict[str, Any]) -> int:
    """One-time reset of leftover Saturday VIP ``interval_s=t_max`` parks.

    304/empty-as-304 snapped VIP boards to 2h. New 304s keep mean 20m; this
    migrate makes leftover 7200 rows due again. Coverage ATS is untouched.
    """
    if state.get("vip_304_interval_healed"):
        return 0
    from poll_units import ATS_VIP_PLATFORMS, VIP_BACKOFF_MAX_S, VIP_UNIT_BASE_S

    n = 0
    units = state.get("units")
    if not isinstance(units, dict):
        state["vip_304_interval_healed"] = True
        return 0
    parked_outcomes = frozenset({"skipped_304", "unchanged", "hash_skip", ""})
    for key, rec in units.items():
        if not isinstance(rec, dict):
            continue
        plat = str(key).split(":", 1)[0].strip().lower()
        if plat not in ATS_VIP_PLATFORMS:
            continue
        try:
            stored = int(rec.get("interval_s") or 0)
        except (TypeError, ValueError):
            stored = 0
        if stored < VIP_BACKOFF_MAX_S:
            continue
        outcome = str(rec.get("outcome") or "")
        if outcome not in parked_outcomes:
            continue
        rec["interval_s"] = VIP_UNIT_BASE_S
        rec["consecutive_unchanged"] = 0
        ewma = rec.get("ewma")
        if isinstance(ewma, dict):
            ewma["empty_streak"] = 0
        n += 1
    state["vip_304_interval_healed"] = True
    return n


def default_state() -> dict[str, Any]:
    try:
        from poll_adaptive import empty_coverage_adaptation, empty_network_throttle
        throttle = empty_network_throttle()
        coverage_adapt = empty_coverage_adaptation()
    except Exception:
        throttle = {
            "units_per_tick": 64,
            "healthy_streak": 0,
            "stress_streak": 0,
            "reason": "ok",
            "prefer_hot": False,
            "severe_429_storm": False,
            "latency_window": [],
        }
        coverage_adapt = {
            "level": 0,
            "coverage_slots": 12,
            "interval_scale": 1.0,
            "reason": "ok",
            "lag_streak": 0,
            "healthy_streak": 0,
        }
    return {
        "version": STATE_VERSION,
        "updated_at": None,
        "started_at": None,
        "sources": {},
        "units": {},
        "network_throttle": throttle,
        "coverage_adaptation": coverage_adapt,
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
        heal_poisoned_source_intervals(out)
    units = raw.get("units")
    if isinstance(units, dict):
        out["units"] = dict(units)
        try:
            from poll_units import park_chronic_fail_units, snap_coverage_intervals

            snap_coverage_intervals(out["units"])
            park_chronic_fail_units(out["units"])
        except Exception:
            pass
    for k, v in raw.items():
        if k not in out and k != "version":
            out[k] = v
    nt = raw.get("network_throttle")
    try:
        from poll_adaptive import normalize_network_throttle

        out["network_throttle"] = normalize_network_throttle(
            nt if isinstance(nt, dict) else None
        )
    except Exception:
        if isinstance(nt, dict):
            merged = out.get("network_throttle")
            if isinstance(merged, dict):
                merged.update(nt)
            else:
                out["network_throttle"] = nt
    ca = raw.get("coverage_adaptation")
    try:
        from poll_adaptive import normalize_coverage_adaptation

        out["coverage_adaptation"] = normalize_coverage_adaptation(
            ca if isinstance(ca, dict) else None
        )
    except Exception:
        if isinstance(ca, dict):
            merged = out.get("coverage_adaptation")
            if isinstance(merged, dict):
                merged.update(ca)
            else:
                out["coverage_adaptation"] = ca
    try:
        from poll_units import clear_stale_night_quiet_meta

        clear_stale_night_quiet_meta(out)
    except Exception:
        pass
    try:
        from poll_units import heal_teamtailor_short_slug_circuits

        heal_teamtailor_short_slug_circuits(out)
    except Exception:
        pass
    try:
        from poll_units import clear_expired_circuits

        clear_expired_circuits(out)
    except Exception:
        pass
    return out


# Parsed state keyed by path. Identity is (mtime_ns, size). The cached object
# is never mutated; every load returns a detached copy run through migrate.
_STATE_PARSE_CACHE: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {}

# Authoritative in-memory state buffer keyed by str(path) to coalesce frequent
# family_tick and merge-yield rewrites of the ~1.9 MB state JSON.
DEFAULT_STATE_FLUSH_INTERVAL_S = 60.0
_STATE_BUFFER_MU = threading.RLock()
_STATE_BUFFERS: dict[str, dict[str, Any]] = {}


def state_flush_interval_s() -> float:
    raw = os.environ.get("JOBHUNTER_STATE_FLUSH_INTERVAL_S")
    if raw is None or not str(raw).strip():
        return DEFAULT_STATE_FLUSH_INTERVAL_S
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return DEFAULT_STATE_FLUSH_INTERVAL_S


def _reset_state_buffers() -> None:
    """Clear in-memory state buffers (for tests)."""
    with _STATE_BUFFER_MU:
        _STATE_BUFFERS.clear()


def _state_file_ident(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _detach_parsed_state(raw: dict[str, Any]) -> dict[str, Any]:
    """One-level copy so a caller can mutate units without poisoning the cache."""
    out: dict[str, Any] = {}
    for key, val in raw.items():
        if key in ("units", "sources", "_ats_probe_meta") and isinstance(val, dict):
            out[key] = {
                k: (dict(v) if isinstance(v, dict) else v) for k, v in val.items()
            }
        elif key == "network_throttle" and isinstance(val, dict):
            nt = dict(val)
            window = nt.get("latency_window")
            if isinstance(window, list):
                nt["latency_window"] = list(window)
            out[key] = nt
        elif isinstance(val, dict):
            out[key] = dict(val)
        elif isinstance(val, list):
            out[key] = list(val)
        else:
            out[key] = val
    return out


def _remember_state_parse(path: Path, raw: dict[str, Any]) -> None:
    ident = _state_file_ident(path)
    if ident is None or not isinstance(raw, dict):
        _STATE_PARSE_CACHE.pop(str(path), None)
        return
    _STATE_PARSE_CACHE[str(path)] = (ident, raw)


def load_state(path: Path | None = None) -> dict[str, Any]:
    path = path or STATE_FILE
    if not path.is_file():
        _STATE_PARSE_CACHE.pop(str(path), None)
        return default_state()
    ident = _state_file_ident(path)
    cached = _STATE_PARSE_CACHE.get(str(path))
    if ident is not None and cached is not None and cached[0] == ident:
        return _migrate_state(_detach_parsed_state(cached[1]))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_state()
    if not isinstance(raw, dict):
        return default_state()
    if ident is not None:
        _STATE_PARSE_CACHE[str(path)] = (ident, raw)
    return _migrate_state(_detach_parsed_state(raw))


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
        # Compact JSON: same object, ~25% fewer bytes on the multi-MB unit map.
        tmp.write_text(
            json.dumps(payload, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
        try:
            _remember_state_parse(path, _detach_parsed_state(payload))
        except Exception:
            _STATE_PARSE_CACHE.pop(str(path), None)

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
        flock(lockfile, LOCK_EX)
        try:
            _write()
            with _STATE_BUFFER_MU:
                _STATE_BUFFERS.pop(str(path), None)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            flock(lockfile, LOCK_UN)


@contextlib.contextmanager
def _state_flock(path: Path) -> Iterator[None]:
    """Acquire non-blocking polled flock on ``<path>.lock``."""
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch(exist_ok=True)
    deadline = time.monotonic() + STATE_LOCK_ACQUIRE_S
    with open(lock, "r+") as lockfile:
        acquired = False
        while True:
            if try_flock(lockfile, exclusive=True):
                acquired = True
                break
            if time.monotonic() >= deadline:
                raise OSError(36, "Resource deadlock avoided")
            time.sleep(STATE_LOCK_POLL_S)
        if not acquired:
            raise OSError(36, "Resource deadlock avoided")
        try:
            yield
        finally:
            flock(lockfile, LOCK_UN)


def _load_or_refresh_buffer_locked(path: Path) -> dict[str, Any]:
    """Return authoritative in-memory buffer entry for ``path``.

    Caller MUST hold ``_STATE_BUFFER_MU``. Detects external disk writes via
    ``(mtime_ns, size)`` and merges any pending in-memory dirty records on top.
    """
    key = str(path)
    buf = _STATE_BUFFERS.get(key)
    cur_ident = _state_file_ident(path)
    if buf is not None and buf.get("disk_ident") == cur_ident:
        return buf
    with _state_flock(path):
        disk_state = load_state(path)
        new_ident = _state_file_ident(path)
    if buf is not None and buf.get("dirty"):
        _apply_scratch_state(disk_state, buf["state"])
        buf["state"] = disk_state
        buf["disk_ident"] = new_ident
        return buf
    entry = {
        "path": path,
        "state": disk_state,
        "dirty": False,
        "last_flush_mono": time.monotonic() if new_ident is not None else 0.0,
        "disk_ident": new_ident,
    }
    _STATE_BUFFERS[key] = entry
    return entry


def flush_state(
    path: Path | None = None,
    *,
    force: bool = True,
) -> bool:
    """Flush buffered dirty state for ``path`` to disk atomically.

    Returns True if a disk write was performed, False if clean or not yet due.
    """
    target = path or STATE_FILE
    key = str(target)
    with _STATE_BUFFER_MU:
        buf = _STATE_BUFFERS.get(key)
        if buf is None or not buf.get("dirty"):
            return False
        if not force:
            interval = state_flush_interval_s()
            if interval > 0.0 and (time.monotonic() - float(buf.get("last_flush_mono") or 0.0)) < interval:
                return False
        with _state_flock(target):
            cur_ident = _state_file_ident(target)
            if cur_ident != buf.get("disk_ident") and target.is_file():
                disk_state = load_state(target)
                _apply_scratch_state(disk_state, buf["state"])
                buf["state"] = disk_state
            save_state(buf["state"], target, _lock_held=True)
            buf["dirty"] = False
            buf["last_flush_mono"] = time.monotonic()
            buf["disk_ident"] = _state_file_ident(target)
        return True


def flush_all_states(*, force: bool = True) -> int:
    """Flush all buffered dirty state files. Returns count flushed."""
    flushed = 0
    with _STATE_BUFFER_MU:
        paths = [buf["path"] for buf in list(_STATE_BUFFERS.values())]
    for p in paths:
        try:
            if flush_state(p, force=force):
                flushed += 1
        except Exception:
            pass
    return flushed


def _atexit_flush_states() -> None:
    try:
        flush_all_states(force=True)
    except Exception:
        pass


atexit.register(_atexit_flush_states)


@contextlib.contextmanager
def state_lock(
    path: Path | None = None,
    *,
    save: bool = True,
    defer_save: bool = False,
) -> Iterator[dict[str, Any]]:
    """Hold lock across load->mutate->[save].

    ``save=False`` returns a detached snapshot from the authoritative in-memory
    buffer (or disk) without rewriting JSON.
    ``save=True, defer_save=True`` mutates the authoritative in-memory buffer,
    marks it dirty, and flushes atomically to disk at most once per
    ``state_flush_interval_s()`` (default 60 s). Call ``flush_state`` on clean
    shutdown/SIGTERM so no buffered state is lost.
    ``save=True, defer_save=False`` writes atomically immediately under flock.
    """
    path = path or STATE_FILE
    if not save:
        with _STATE_BUFFER_MU:
            buf = _load_or_refresh_buffer_locked(path)
            snapshot = _migrate_state(_detach_parsed_state(buf["state"]))
        yield snapshot
        return

    if defer_save:
        with _STATE_BUFFER_MU:
            buf = _load_or_refresh_buffer_locked(path)
            state = buf["state"]
            yield state
            state["version"] = STATE_VERSION
            state["updated_at"] = _iso()
            buf["dirty"] = True
            interval = state_flush_interval_s()
            now_mono = time.monotonic()
            if interval <= 0.0 or (now_mono - float(buf.get("last_flush_mono") or 0.0)) >= interval:
                with _state_flock(path):
                    cur_ident = _state_file_ident(path)
                    if cur_ident != buf.get("disk_ident") and path.is_file():
                        disk_state = load_state(path)
                        _apply_scratch_state(disk_state, state)
                        buf["state"] = disk_state
                        state = disk_state
                    save_state(state, path, _lock_held=True)
                    buf["dirty"] = False
                    buf["last_flush_mono"] = time.monotonic()
                    buf["disk_ident"] = _state_file_ident(path)
        return

    with _STATE_BUFFER_MU:
        with _state_flock(path):
            key = str(path)
            buf = _STATE_BUFFERS.get(key)
            cur_ident = _state_file_ident(path)
            if buf is not None and buf.get("dirty") and buf.get("disk_ident") == cur_ident:
                state = _migrate_state(_detach_parsed_state(buf["state"]))
            else:
                state = load_state(path)
                if buf is not None and buf.get("dirty"):
                    _apply_scratch_state(state, buf["state"])
            yield state
            save_state(state, path, _lock_held=True)
            _STATE_BUFFERS[key] = {
                "path": path,
                "state": _detach_parsed_state(state),
                "dirty": False,
                "last_flush_mono": time.monotonic(),
                "disk_ident": _state_file_ident(path),
            }


def _with_state_lock(
    path: Path | None,
    *,
    save: bool,
    fn: Callable[[dict[str, Any]], Any],
    defer_save: bool = False,
    attempts: int = STATE_LOCK_RETRY_ATTEMPTS,
    delay_s: float = STATE_LOCK_RETRY_DELAY_S,
) -> Any:
    """Run ``fn(state)`` under ``state_lock``; retry contention instead of skip."""
    last: OSError | None = None
    for i in range(max(1, int(attempts))):
        try:
            with state_lock(path, save=save, defer_save=defer_save) as state:
                return fn(state)
        except OSError as exc:
            if not _is_lock_contention(exc):
                raise
            last = exc
            if i >= attempts - 1:
                raise
            time.sleep(delay_s)
    if last is not None:
        raise last
    raise OSError(36, "Resource deadlock avoided")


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
    relevant_new: int = 0,
    base_interval_s: int | None = None,
    now: datetime | None = None,
    latency_ms: float | None = None,
) -> dict[str, Any]:
    """Update last_checked_at (+ ok/error/outcome fields) for one source."""
    now = now or _now_utc()
    with _STATE_MU:
        rec = source_record(state, source_id)
        return _mark_checked_unlocked(
            rec,
            state,
            source_id,
            ok=ok,
            exit_code=exit_code,
            error=error,
            listings_path=listings_path,
            fingerprint=fingerprint,
            outcome=outcome,
            relevant_new=relevant_new,
            base_interval_s=base_interval_s,
            now=now,
            latency_ms=latency_ms,
        )


def _mark_checked_unlocked(
    rec: dict[str, Any],
    state: dict[str, Any],
    source_id: str,
    *,
    ok: bool,
    exit_code: int | None = None,
    error: str | None = None,
    listings_path: str | None = None,
    fingerprint: str | None = None,
    outcome: str | None = None,
    relevant_new: int = 0,
    base_interval_s: int | None = None,
    now: datetime,
    latency_ms: float | None = None,
) -> dict[str, Any]:
    stamp = _iso(now)
    rec["last_checked_at"] = stamp
    rec["runs"] = int(rec.get("runs") or 0) + 1
    rec["last_exit_code"] = exit_code
    rec["last_error"] = error
    if listings_path is not None:
        rec["listings_path"] = listings_path
    if fingerprint is not None:
        rec["fingerprint"] = fingerprint
    if outcome is None:
        if ok and int(relevant_new or 0) > 0:
            outcome = "changed"
        elif ok:
            outcome = "unchanged"
        else:
            outcome = "failed"
    rec["outcome"] = outcome
    if ok:
        rec["last_ok_at"] = stamp
    base_iv = int(
        base_interval_s
        if base_interval_s is not None
        else DEFAULT_INTERVALS_S.get(source_id, 4 * 3600)
    )
    if not ok and is_encoding_poison_error(error):
        rec["consecutive_failed"] = 0
        rec["consecutive_unchanged"] = 0
        rec["interval_s"] = base_iv
        print(
            f"continuous_poll: {source_id} encoding/write glitch — "
            f"interval kept at {base_iv}s (no fail-stretch)",
            flush=True,
        )
        return rec
    try:
        from poll_units import update_source_after_check
        from poll_adaptive import severe_429_storm
        update_source_after_check(
            rec,
            source_id=source_id,
            outcome=outcome,
            now=now,
            base_interval_s=base_iv,
            relevant_new=int(relevant_new or 0),
            latency_ms=latency_ms,
            storm=severe_429_storm(state),
        )
    except Exception as e:
        print(f"continuous_poll: warn source backoff update failed: {e}", flush=True)
    if not ok and source_id in SCOUT_SOURCE_IDS:
        # 429 / CAPTCHA / challenge -> open circuit 24–48h; never solve CAPTCHA.
        try:
            from poll_units import open_scout_circuit, scout_error_is_challenge
            if scout_error_is_challenge(error):
                open_scout_circuit(rec, now, reason=error)
                print(
                    f"continuous_poll: {source_id} scout circuit OPEN "
                    f"until {rec.get('circuit_open_until')} (challenge/rate)",
                    flush=True,
                )
        except Exception as e:
            print(f"continuous_poll: warn scout circuit update failed: {e}", flush=True)
    if not ok and source_id == "himalayas":
        # Cheap public JSON API: park at drip ceiling on 429/challenge, not 36h.
        try:
            from poll_units import (
                DRIP_CEILING_S,
                open_scout_circuit,
                scout_error_is_challenge,
            )
            if scout_error_is_challenge(error):
                open_scout_circuit(
                    rec, now, open_s=DRIP_CEILING_S, reason=error,
                )
                print(
                    f"continuous_poll: himalayas circuit OPEN "
                    f"until {rec.get('circuit_open_until')} (challenge/rate)",
                    flush=True,
                )
        except Exception as e:
            print(f"continuous_poll: warn himalayas circuit update failed: {e}", flush=True)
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


def _discovery_regions_for_poll() -> str:
    """Comma-separated enabled regions for poll merge/scout (respects discover_india)."""
    regs = ["us"]
    if load_discover_india():
        regs.append("india")
    else:
        raw_env = (os.environ.get("JOBHUNTER_DISCOVERY_REGIONS") or "").strip().lower()
        if "india" in [x.strip() for x in raw_env.split(",") if x.strip()]:
            regs.append("india")
    return ",".join(regs)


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
    """ON for sources the poller schedules; India stays OFF unless region on.

    Scout (Indeed/LinkedIn) follows ``JOBHUNTER_CONTINUOUS_POLL_SCOUT``
    (default ON) as a slow lane.
    """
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
    """Persisted per-source poll enablement; missing keys use defaults.

    Version < 2 + scout env ON migrates Indeed/LinkedIn to ON once (old
    defaults wrote them False).
    """
    path = path or POLL_SOURCES_FILE
    if not path.is_file():
        return default_poll_sources_map(india=load_discover_india())
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_poll_sources_map()
    if not isinstance(raw, dict):
        return default_poll_sources_map()
    version = int(raw.get("version") or 1)
    stored = raw.get("sources") if "sources" in raw else raw
    out = _normalize_poll_sources_map(stored if isinstance(stored, dict) else None)
    if version < 2 and continuous_poll_scout_enabled():
        for sid in SCOUT_SOURCE_IDS:
            out[sid] = True
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 2,
                "updated_at": _iso(),
                "sources": out,
            }
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass
    return out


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
        flock(lockfile, LOCK_EX)
        try:
            current = load_poll_sources_map(path)
            for sid, val in (patch or {}).items():
                if sid in known:
                    current[sid] = bool(val)
            payload = {
                "version": 2,
                "updated_at": _iso(),
                "sources": current,
            }
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, path)
        finally:
            flock(lockfile, LOCK_UN)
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
    """Legacy helper: return checkpoint status if ∈ ACTIVE (includes incomplete).

    Prefer ``discovery_blocks_poll`` for yield decisions — bare ``incomplete``
    must not starve the poller forever.
    """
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


def _pause_file_active(pause_path: Path | None = None) -> bool:
    path = pause_path or (LOGS / "continuous_poll_discovery_pause.json")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return False
    return bool(isinstance(raw, dict) and raw.get("active"))


def heal_stale_discovery_pause(
    *,
    pause_path: Path | None = None,
    checkpoint_path: Path | None = None,
    now: datetime | None = None,
) -> bool:
    """Clear orphaned pause_active when Discover is not live.

    Returns True when a pause file was cleared. Lean poll must not yield forever
    on a leftover pause after WSL reboot / hung catch-up / dashboard crash.
    """
    path = pause_path or (LOGS / "continuous_poll_discovery_pause.json")
    if not _pause_file_active(path):
        return False
    ck_path = checkpoint_path or DISCOVERY_CHECKPOINT_FILE
    try:
        raw = json.loads(ck_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        raw = None
    # Live Discover (running/completing + fresh heartbeat) still owns pause.
    if isinstance(raw, dict):
        status = raw.get("status")
        if status in DISCOVERY_LIVE_STATUSES and _checkpoint_heartbeat_fresh(
            raw, now=now,
        ):
            return False
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        print(f"continuous_poll: warn clearing stale pause: {e}", flush=True)
        return False
    print(
        "continuous_poll: cleared orphaned pause_active "
        "(Discover not live) — continuing",
        flush=True,
    )
    return True


def _checkpoint_heartbeat_fresh(
    raw: dict,
    *,
    now: datetime | None = None,
    max_age_s: int = 15 * 60,
) -> bool:
    """True if checkpoint looks like a live Discover session (recent stamp)."""
    now = now or _now_utc()
    for key in ("updated_at", "heartbeat_at", "started_at"):
        ts = raw.get(key)
        if not ts or not isinstance(ts, str):
            continue
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if (now - dt).total_seconds() <= max_age_s:
            return True
    return False


def discovery_blocks_poll(
    checkpoint_path: Path | None = None,
    *,
    pause_path: Path | None = None,
    discovery_running_flag: bool | None = None,
    now: datetime | None = None,
) -> str | None:
    """Return a reason string if poll should yield this tick, else None.

    Yields when:
      * pause file active (Discover/catch-up owns pipeline), or
      * caller says discovery_running_flag=True, or
      * disk status is running/completing **and** heartbeat is fresh

    Does **not** yield on stranded ``incomplete`` alone (P0).
    """
    if discovery_running_flag:
        return "discovery_running"
    if _pause_file_active(pause_path):
        return "pause_active"

    path = checkpoint_path or DISCOVERY_CHECKPOINT_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    if not isinstance(raw, dict):
        return None
    status = raw.get("status")
    if status in DISCOVERY_LIVE_STATUSES and _checkpoint_heartbeat_fresh(raw, now=now):
        return str(status)
    # Bare incomplete / stale running without heartbeat -> do not block.
    return None


MERGE_CHUNK_ROWS = 250


def _chunk_qualified_listing(path: Path, chunk_s: int = MERGE_CHUNK_ROWS) -> list[Path]:
    """Split a large qualified listing so one merge cannot 502 the dashboard."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return [path]
    if not isinstance(data, list) or len(data) <= chunk_s:
        return [path]
    out: list[Path] = []
    for i in range(0, len(data), chunk_s):
        dest = path.with_name(f"{path.stem}-chunk{i // chunk_s}{path.suffix}")
        dest.write_text(json.dumps(data[i:i + chunk_s], indent=2) + "\n", encoding="utf-8")
        out.append(dest)
    return out


def _maintenance_merge_helpers():
    try:
        from maintenance_priority import maintenance_slot, nice_prefix
        return maintenance_slot, nice_prefix
    except ImportError:
        @contextlib.contextmanager
        def maintenance_slot(_name: str = ""):
            yield

        def nice_prefix(argv: list[str]) -> list[str]:
            return list(argv)

        return maintenance_slot, nice_prefix


def _merge_listing_finalize(out_text: str) -> tuple[bool, str, int]:
    """Shared post-write path: batch pipeline, skip-urls, metrics."""
    last = out_text.strip().splitlines()[-1] if out_text.strip() else "merged"
    relevant_new = _parse_merge_relevant_new(out_text)
    try:
        from poll_batch_pipeline import parse_added_job_ids, run_poll_batch_pipeline

        added_ids = parse_added_job_ids(out_text)
        if relevant_new <= 0 and added_ids:
            relevant_new = len(added_ids)
        if added_ids:
            try:
                skip_added = refresh_poll_skip_urls_after_merge(added_ids)
                if skip_added > 0:
                    last = f"{last}; skip_urls+={skip_added}"
            except Exception as e:
                print(
                    f"continuous_poll: skip-urls after merge warn: {e}",
                    flush=True,
                )
            try:
                from dedup_jobs import merge_reposts_for_ids

                repost_summary = merge_reposts_for_ids(added_ids)
                last = f"{last}; repost_merged={repost_summary.get('merged', 0)}"
            except Exception as e:
                print(f"continuous_poll: incremental repost warn: {e}", flush=True)
            pipe = run_poll_batch_pipeline(added_ids)
            defer = pipe.get("deferred_enrichment") or {}
            if defer.get("deferred"):
                last = (
                    f"{last}; batch_pipeline n={len(added_ids)} "
                    f"jd_deferred pid={defer.get('pid')}"
                )
            else:
                last = (
                    f"{last}; batch_pipeline n={len(added_ids)} "
                    f"prune={pipe.get('prune', {}).get('moved', 0)}"
                )
    except Exception as e:
        print(f"continuous_poll: batch pipeline warn: {e}", flush=True)
    return True, last, relevant_new


def _merge_listing_inproc(listing: Path, qualified: Path) -> tuple[bool, str, int]:
    """In-process dedup + write (no interpreter spawn per chunk)."""
    import io
    from contextlib import redirect_stderr, redirect_stdout

    from dedup_listings import qualify_listing_files
    from write_discovered_jobs import _log_ingest_stats, run_ingest_qualified

    maintenance_slot, _nice = _maintenance_merge_helpers()
    out_parts: list[str] = []
    prev_regions = os.environ.get("JOBHUNTER_DISCOVERY_REGIONS")
    os.environ["JOBHUNTER_DISCOVERY_REGIONS"] = _discovery_regions_for_poll()
    try:
        with maintenance_slot("poll-merge"):
            try:
                n_qual, _merged = qualify_listing_files(
                    [listing], qualified, drop_prune=True,
                )
            except Exception as exc:
                return False, f"dedup_listings inproc: {exc}", 0
            if n_qual <= 0 or not _listing_nonempty(qualified):
                return True, "no qualified rows after dedup", 0
            chunks = _chunk_qualified_listing(qualified)
            for chunk in chunks:
                buf = io.StringIO()
                t0 = time.monotonic()
                try:
                    with redirect_stdout(buf), redirect_stderr(buf):
                        stats, _tb = run_ingest_qualified([chunk], drop_prune=True)
                        _log_ingest_stats(stats, t0)
                except Exception as exc:
                    return False, f"write_discovered inproc: {exc}", 0
                captured = buf.getvalue()
                if captured:
                    out_parts.append(captured[-8000:])
                buf.close()
        out_text = "\n".join(out_parts)
        out_parts.clear()
        return _merge_listing_finalize(out_text)
    finally:
        if prev_regions is None:
            os.environ.pop("JOBHUNTER_DISCOVERY_REGIONS", None)
        else:
            os.environ["JOBHUNTER_DISCOVERY_REGIONS"] = prev_regions
        release_child_output_heap()


def _merge_listing_subprocess(listing: Path, qualified: Path) -> tuple[bool, str, int]:
    """Legacy path: separate Python children for dedup and each write chunk."""
    py = python_bin()
    maintenance_slot, nice_prefix = _maintenance_merge_helpers()
    dedup_argv = nice_prefix(
        [py, "-u", str(SCRIPTS / "dedup_listings.py"), str(listing), "--out", str(qualified), "--drop-prune"],
    )
    merge_env = os.environ.copy()
    merge_env["JOBHUNTER_DISCOVERY_REGIONS"] = _discovery_regions_for_poll()
    out_parts: list[str] = []
    write = None
    try:
        with maintenance_slot("poll-merge"):
            dedup = subprocess.run(
                dedup_argv,
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                env=merge_env,
                **hidden_child_kwargs(),
            )
            dedup_code = dedup.returncode
            dedup_tail = (dedup.stderr or dedup.stdout or "")[-400:]
            dedup = None
            if dedup_code != 0:
                return False, f"dedup_listings exit={dedup_code}: {dedup_tail}", 0
            if not _listing_nonempty(qualified):
                return True, "no qualified rows after dedup", 0
            chunks = _chunk_qualified_listing(qualified)
            for chunk in chunks:
                write = subprocess.run(
                    nice_prefix(
                        [py, "-u", str(SCRIPTS / "write_discovered_jobs.py"), str(chunk), "--drop-prune"],
                    ),
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    env=merge_env,
                    **hidden_child_kwargs(),
                )
                if write.returncode != 0:
                    return (
                        False,
                        f"write_discovered exit={write.returncode}: {(write.stderr or write.stdout)[-400:]}",
                        0,
                    )
                if write.stdout:
                    out_parts.append(write.stdout[-4000:])
                if write.stderr:
                    out_parts.append(write.stderr[-8000:])
                write = None
        out_text = "\n".join(out_parts)
        out_parts.clear()
        return _merge_listing_finalize(out_text)
    finally:
        release_child_output_heap()


def merge_listing(listing: Path) -> tuple[bool, str, int]:
    """dedup_listings -> write_discovered_jobs for one poll listing.

    On success with new ``added_id`` lines, runs the per-N pipeline for those jobs.
    Apply-URL resolve does not run on the tick (drip handles it). JD backfill
    (+ tag/prune) is deferred off the tick by default. Set
    ``JOBHUNTER_POLL_DEFER_JD=0`` for synchronous JD on the tick.

    Set ``JOBHUNTER_POLL_MERGE_INPROC=1`` to run dedup/write in-process.

    Returns ``(ok, detail, relevant_new)`` where ``relevant_new`` is the count
    of newly added job ids (0 when none / skipped / failed before write).
    """
    if not _listing_nonempty(listing):
        return True, "empty listing — skip merge", 0
    day = date.today().isoformat()
    qualified = LISTINGS_POLL / f"{day}-qualified-poll-{listing.stem}.json"
    if poll_merge_inproc_enabled():
        return _merge_listing_inproc(listing, qualified)
    return _merge_listing_subprocess(listing, qualified)


_ADDED_COUNT_RE = re.compile(r"\badded:\s*(\d+)\b", re.IGNORECASE)
_ADDED_ID_LINE_RE = re.compile(r"\badded_id:\s*(\S+)")


def _parse_merge_relevant_new(text: str | None) -> int:
    """Count newly written jobs from write_discovered stdout/stderr.

    Prefers the summary ``added: N`` line (true inserts). Falls back to distinct
    ``added_id:`` lines when the summary is missing so probe metrics stay honest.
    """
    if not text:
        return 0
    # Last summary wins when chunked merges emit multiple ``added:`` lines.
    counts = [int(m.group(1)) for m in _ADDED_COUNT_RE.finditer(text)]
    if counts:
        return int(sum(counts))
    seen: set[str] = set()
    for m in _ADDED_ID_LINE_RE.finditer(text):
        jid = (m.group(1) or "").strip()
        if jid:
            seen.add(jid)
    return len(seen)


def _emit_relevant_metrics(
    *,
    source_id: str | None = None,
    platform: str | None = None,
    unit_id: str | None = None,
    outcome: str | None = None,
    relevant_new: int = 0,
    extra: dict[str, Any] | None = None,
) -> None:
    """Write a board/source metrics row with ``relevant_new`` for analyze tools."""
    try:
        from poll_log import emit_metrics
        row: dict[str, Any] = {
            "type": "board",
            "outcome": outcome or "unknown",
            "relevant_new": int(relevant_new or 0),
        }
        if source_id:
            row["source_id"] = source_id
        if platform:
            row["platform"] = platform
        if unit_id:
            row["unit_id"] = unit_id
        if extra:
            row.update(extra)
        emit_metrics(row)
    except Exception:
        pass


def seed_poll_freshness_after_catchup(
    *,
    state_path: Path | None = None,
    source_ids: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Bump last_checked_at for poll sources/units covered by catch-up.

    Prevents same-hour double-scrape when lean poll starts after catch-up.
    """
    now = now or _now_utc()
    ts = _iso(now)
    with state_lock(state_path) as state:
        sources = state.setdefault("sources", {})
        enabled = source_ids or enabled_poll_sources()
        for sid in enabled:
            if sid in ATS_SOURCE_IDS:
                continue
            rec = source_record(state, sid)
            rec["last_checked_at"] = ts
            rec["outcome"] = rec.get("outcome") or "unchanged"
            sources[sid] = rec
        # Advance Adzuna term cursor past a full rotation so catch-up fanout
        # is not immediately repeated term-by-term.
        try:
            from poll_units import ADZUNA_CONTINUOUS_TERMS
            state["adzuna_term_idx"] = 0
            state["catchup_adzuna_done_at"] = ts
            _ = ADZUNA_CONTINUOUS_TERMS
        except Exception:
            pass
        units = state.setdefault("units", {})
        from poll_units import (
            compute_tier,
            empty_unit_state,
            load_poll_ats_slugs,
            unit_backoff_base_s,
            _active_set,
        )
        hot_plats: set[str] = set()
        try:
            active = _active_set()
            for plat, slug in load_poll_ats_slugs():
                hot_plats.add(plat)
                key = f"{plat}:{slug}"
                u = units.get(key) or empty_unit_state()
                tier = compute_tier(plat, slug, active=active)
                u["last_checked_at"] = ts
                u["outcome"] = u.get("outcome") or "unchanged"
                u["tier"] = tier
                # A catch-up just covered this board. Seed its normal tier
                # cadence; never use the removed "HOT" pseudo-tier, which
                # silently mapped to the COLD 12-hour floor.
                u["interval_s"] = unit_backoff_base_s(tier, plat)
                units[key] = u
        except Exception:
            pass
        # Board rows for ATS platforms covered by hot+coverage seed (avoid last=never).
        for plat in sorted(hot_plats):
            if plat not in ATS_SOURCE_IDS:
                continue
            rec = source_record(state, plat)
            rec["last_checked_at"] = ts
            rec["outcome"] = rec.get("outcome") or "unchanged"
            sources[plat] = rec
        state["last_catchup_seeded_at"] = ts
    return {"ok": True, "seeded_at": ts}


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
        "jobright",
        "rss_feeds",
        "startupjobs",
        "fourdayweek",
        "hackernews",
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
        for sid in ("adzuna", "internshala", "expresskaam_in"):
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
    defaults: currently-polled ON, scout follows CONTINUOUS_POLL_SCOUT default
    ON). ``scout`` remains an env default for that map; an explicit False in
    ``poll_sources`` opts a scout source out. India-only boards still require
    the India region. ``discover_sources`` is ignored (manual Discover
    checkboxes are separate).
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


def source_due_info(
    source_id: str,
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    intervals: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Due decision plus flags for probe logs (watchdog / anchor / T_max)."""
    now = now or _now_utc()
    intervals = intervals or DEFAULT_INTERVALS_S
    base = int(intervals.get(source_id, 4 * 3600))
    info: dict[str, Any] = {
        "due": False,
        "watchdog": False,
        "anchor": None,
        "interval_s": base,
        "mean_s": base,
        "t_max_s": base,
        "night_quiet": False,
    }
    try:
        from poll_units import (
            ATS_VIP_PLATFORMS,
            SCOUT_SOURCE_ID_SET,
            clamp_interval_to_tmax,
            coverage_platform_source_interval_s,
            effective_interval_s,
            in_night_quiet_hours,
            is_circuit_open,
            is_fast_poll_source,
            scout_due_now,
            source_floor_interval_s,
            source_mean_s,
            source_tmax_s,
            watchdog_force_due,
            which_floor_anchor,
        )
        rec = (state.get("sources") or {}).get(source_id) or {}
        mean = source_mean_s(source_id)
        tmax = source_tmax_s(source_id)
        stored = rec.get("interval_s") if isinstance(rec, dict) else None
        interval = int(stored) if stored else base
        interval = max(interval, source_floor_interval_s(source_id), base)
        interval = clamp_interval_to_tmax(interval, tmax, floor_s=source_floor_interval_s(source_id) or 1)
        interval = effective_interval_s(interval, now, source_id=source_id)
        if (
            source_id in ATS_SOURCE_IDS
            and source_id not in ATS_VIP_PLATFORMS
        ):
            interval = max(interval, coverage_platform_source_interval_s(state, source_id, now))
        info.update(
            interval_s=interval,
            mean_s=mean,
            t_max_s=tmax,
            night_quiet=in_night_quiet_hours(now),
        )
        if isinstance(rec, dict) and is_circuit_open(rec, now):
            return info
        last = parse_iso(rec.get("last_checked_at") if isinstance(rec, dict) else None)
        elapsed = None if last is None else (now - last).total_seconds()
        interval_due = last is None or elapsed >= interval or elapsed >= tmax
        watchdog = watchdog_force_due(
            rec if isinstance(rec, dict) else {},
            now,
            mean_s=mean,
            tmax_s=tmax,
            interval_s=interval,
        )
        due = bool(interval_due or watchdog)
        anchor = None
        if not is_fast_poll_source(source_id):
            anchor = which_floor_anchor(now, source_id)
            if anchor and not due:
                due = last is None or (elapsed or 0) >= mean
        if source_id in SCOUT_SOURCE_ID_SET:
            due = scout_due_now(now, due, source_id)
            if not due:
                anchor = None
                watchdog = False
        # Log true force only (not interval-due boards that also look "silent").
        info.update(
            due=due,
            watchdog=bool(watchdog and due and not interval_due),
            anchor=anchor if due else None,
        )
        return info
    except Exception:
        rec = (state.get("sources") or {}).get(source_id) or {}
        last = parse_iso(rec.get("last_checked_at") if isinstance(rec, dict) else None)
        info["due"] = last is None or (now - last).total_seconds() >= base
        return info


def is_due(
    source_id: str,
    state: dict[str, Any],
    *,
    now: datetime | None = None,
    intervals: dict[str, int] | None = None,
) -> bool:
    return bool(source_due_info(source_id, state, now=now, intervals=intervals)["due"])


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


def prepare_skip_urls(
    path: Path | None = None,
    *,
    force: bool = False,
    allow_db: bool = True,
    readonly: bool = False,
) -> Path | None:
    """Refresh optional skip-urls file from SQLite url_keys — never hydrate jobs.

    ATS may pass ``allow_db=True`` (normal store read). Scouts/builtin must
    pass ``allow_db=False`` so fetch workers never open ``jobs.db`` (ATS merge
    holds that lock; Windows msvcrt then kills scouts). Feeds/Adzuna pass
    ``readonly=True``: sqlite ``mode=ro``, no ``write_serial``, so Adzuna
    early-stop sees a fresh skip set without taking the write lock.

    Do not rebuild a 166k-key dict from ``load_all_as_dict`` every tick.
    File age (not jobs.db mtime) gates the optional cache.
    """
    global _skip_urls_cache
    path = path or SKIP_URLS_FILE
    now = time.time()
    file_age_ok = False
    if path.is_file():
        try:
            file_age_ok = (now - path.stat().st_mtime) < SKIP_URLS_CACHE_TTL_S
        except OSError:
            file_age_ok = False
    if (
        not force
        and _skip_urls_cache.get("path") == path
        and path.is_file()
        and (now - float(_skip_urls_cache.get("built_at") or 0)) < SKIP_URLS_CACHE_TTL_S
    ):
        return path
    if not force and file_age_ok:
        _skip_urls_cache = {"path": path, "built_at": now, "jobs_mtime": 0.0}
        return path
    if not allow_db and not readonly:
        if path.is_file():
            return path
        return None
    try:
        from known_job_urls import refresh_skip_url_cache
    except ImportError:
        return path if path.is_file() else None
    try:
        refresh_skip_url_cache(
            path,
            readonly=bool(readonly),
            allow_write=bool(allow_db) and not readonly,
        )
        _skip_urls_cache = {"path": path, "built_at": now, "jobs_mtime": 0.0}
        return path if path.is_file() else None
    except Exception as e:
        print(f"continuous_poll: warn skip-urls build failed: {e}", flush=True)
        return path if path.is_file() else None


def refresh_poll_skip_urls_after_merge(job_ids: list[str]) -> int:
    """Append URL keys for new inserts so the next scout/fetch sees them.

    Merge writer owns jobs.db; uses a non-blocking skip-url sidecar lock so
    health/rebuild jobs are not fought. Falls back to full rebuild when the
    cache file is missing.
    """
    global _skip_urls_cache
    ids = [str(x) for x in (job_ids or []) if x]
    if not ids:
        return 0
    path = SKIP_URLS_FILE
    try:
        from known_job_urls import append_skip_urls_from_job_ids
    except ImportError:
        return -1
    if not path.is_file():
        refreshed = prepare_skip_urls(path, force=True, allow_db=True)
        return 0 if refreshed else -1
    added = append_skip_urls_from_job_ids(path, ids, skip_if_locked=True)
    if added >= 0:
        now = time.time()
        _skip_urls_cache = {"path": path, "built_at": now, "jobs_mtime": 0.0}
        if added > 0:
            print(
                f"continuous_poll: skip-urls +{added} after merge "
                f"({len(ids)} job(s))",
                flush=True,
            )
    elif added == -1:
        print(
            "continuous_poll: skip-urls incremental skipped (lock busy or db busy)",
            flush=True,
        )
    return added


def poll_scrape_env(source_id: str, env: dict[str, str] | None = None) -> dict[str, str]:
    """Env for a poll scrape subprocess. Built In stays HTTP-only (no Scrapling/PW)."""
    out = dict(os.environ if env is None else env)
    out.setdefault("PYTHONUTF8", "1")
    if source_id in SCOUT_SOURCE_IDS:
        out["LINKEDIN_ALLOW_CDP"] = "0"
        out.pop("JOBHUNTER_LINKEDIN_CDP", None)
    if source_id == "builtin":
        # scrape_builtin treats SCRAPLING=0 as no browser/Playwright too.
        out["JOBHUNTER_SCRAPLING"] = "0"
    return out


def build_scrape_cmd(
    source_id: str,
    listing: Path,
    *,
    lookback_days: int,
    skip_urls: Path | None,
    slug_file: Path | None = None,
    adzuna_term: str | None = None,
    hours_old: int | None = None,
    scout_terms: list[str] | None = None,
    builtin_terms: list[str] | None = None,
    poll_mode: bool | None = None,
    prev_fingerprint: str | None = None,
    search_fp_out: Path | None = None,
) -> list[str]:
    py = python_bin()
    # lookback_days: Expresskaam (--days 2–3); Adzuna (--max-days 1–3 from
    # lookback). Scout/builtin still pin lean recency (24h / 1d). Catch-up
    # Discover still uses off-duration×24 via dashboard/server.py.

    if source_id in SCOUT_SOURCE_IDS:
        from poll_units import (
            SCOUT_CONTINUOUS_TERMS,
            SCOUT_LEAN_HOURS_OLD,
            scout_results_per_term,
            scout_terms_per_run,
        )
        # Lean continuous Scout: always past 24h -> LinkedIn f_TPR=r86400,
        # Indeed dateOnIndeed start=24h. Optional hours_old override is for
        # explicit callers only (e.g. future catch-up-through-poll).
        # Early applicant / Under-10 (LinkedIn f_EA): NOT set — JobSpy has no
        # param; only easy_apply->f_AL exists, and we do not automate Easy Apply.
        scout_hours = (
            int(hours_old) if hours_old is not None else int(SCOUT_LEAN_HOURS_OLD)
        )
        terms = list(scout_terms) if scout_terms else None
        if not terms:
            terms = list(SCOUT_CONTINUOUS_TERMS[: scout_terms_per_run()])
        scout_regions = (
            "us,india"
            if source_id == "indeed" and load_discover_india()
            else "us"
        )
        cmd = [
            py, "-u", str(SCRIPTS / "scout.py"),
            "--sites", source_id,
            "--out", str(listing),
            "--hours-old", str(max(1, scout_hours)),
            "--regions", scout_regions,
            "--results-per-term", str(scout_results_per_term()),
            "--terms", *terms,
        ]
        if source_id == "linkedin":
            # Lean poll: JobSpy HTTP only — never Chrome/CDP resolve.
            cmd.append("--no-linkedin-description")
            # Defense in depth: scout subprocess must not inherit CDP opt-in.
            # continuous_poll never flips poll On; sticky Off stays sticky.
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
        terms = list(builtin_terms) if builtin_terms else list(BUILTIN_CONTINUOUS_TERMS[:1])
        # Past month every tick. lookback_days stays 1–3 for other sources;
        # using it here dropped 21-day Built In reposts.
        days = BUILTIN_POLL_DAYS
        cmd = [
            py, "-u", str(SCRIPTS / "scrape_builtin.py"),
            "--out", str(listing),
            "--days-since-updated", str(days),
            "--max-pages-per-term", str(BUILTIN_POLL_MAX_PAGES),
            "--terms", *terms,
        ]
        if skip_urls is not None:
            cmd.extend(["--skip-urls", str(skip_urls)])
        if prev_fingerprint:
            cmd.extend(["--prev-fingerprint", str(prev_fingerprint)])
        if search_fp_out is not None:
            cmd.extend(["--search-fp-out", str(search_fp_out)])
        return cmd

    if source_id in ("expresskaam", "expresskaam_in"):
        ek_country = "India" if source_id == "expresskaam_in" else "United States"
        cmd = [
            py, "-u", str(EXPRESSKAAM_SCRIPT),
            "--out", str(listing),
            "--country", ek_country,
            "--job-category", "Technology",
            # Scraper floors a healthy 2 up to 3 (see POLL_DAYS_FLOOR).
            "--days", str(max(2, min(3, int(lookback_days or 2)))),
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
        # Wire max_days_old to continuous lookback (floor 1, cap 3) so a gap
        # after 503/circuit does not permanently miss jobs that aged past 1d.
        max_days = max(1, min(3, int(lookback_days or 1)))
        cmd = [
            py, "-u", str(script),
            "--country", country,
            "--out", str(listing),
            "--max-days", str(max_days),
            "--max-pages", "2",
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
        from poll_units import SHALLOW_FEED_SOURCE_IDS

        script = US_FEED_SOURCE_SCRIPTS[source_id]
        cmd = [py, "-u", str(script), "--out", str(listing)]
        use_poll = True if poll_mode is None else bool(poll_mode)
        if source_id in SHALLOW_FEED_SOURCE_IDS and poll_mode is False:
            use_poll = False
        if use_poll:
            cmd.append("--poll-mode")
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


def listing_url_fingerprint(path: Path) -> str | None:
    """Order-independent hash of listing URLs. None if the file is unreadable."""
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    rows = data if isinstance(data, list) else []
    ids: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = row.get("job_url") or row.get("url") or row.get("guid")
        aid = row.get("adzuna_id") or row.get("id")
        if str(row.get("site") or "").lower().startswith("adzuna") or row.get("adzuna_id"):
            if aid:
                ids.append(f"adzuna:{aid}")
                continue
        if aid and "adzuna" in str(url or "").lower():
            ids.append(f"adzuna:{aid}")
            continue
        if url:
            ids.append(str(url))
    from incremental_scrape import listings_fingerprint

    return listings_fingerprint(ids)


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
    scout_terms: list[str] | None = None,
    adzuna_term: str | None = None,
    builtin_terms: list[str] | None = None,
    hours_old: int | None = None,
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

    if source_id in ("adzuna_us", "adzuna") and not dry_run:
        if not claim_adzuna_fetch_gate(now, source_id=source_id):
            mark_checked(
                state, source_id, ok=True, outcome="unchanged", now=now,
                listings_path=str(listing),
            )
            result["ok"] = True
            result["skipped"] = "adzuna_gate"
            result["outcome"] = "unchanged"
            result["latency_ms"] = 0
            return result
        # Advance term only after the fetch gate is claimed so gate skips and
        # cross-family clobbers cannot burn K=12 coverage.
        if not adzuna_term:
            adzuna_term = _next_adzuna_term(state, source_id=source_id)
        result["adzuna_term"] = adzuna_term
    elif source_id in ("adzuna_us", "adzuna") and dry_run and not adzuna_term:
        adzuna_term = _next_adzuna_term(state, source_id=source_id)
        result["adzuna_term"] = adzuna_term

    due_info = source_due_info(source_id, state, now=now)
    full_feed = False
    try:
        from poll_units import SHALLOW_FEED_SOURCE_IDS, wants_full_feed_scrape

        rec0 = source_record(state, source_id)
        full_feed = wants_full_feed_scrape(source_id, rec0, now)
    except Exception:
        full_feed = False
    poll_mode = False if full_feed else None
    try:
        prev_fp = None
        search_fp_out = None
        if source_id == "builtin":
            rec_bi = source_record(state, source_id)
            prev_fp = rec_bi.get("search_fingerprint") or read_builtin_search_fp()
            search_fp_out = BUILTIN_SEARCH_FP_FILE
            if not builtin_terms:
                from poll_units import next_builtin_terms
                builtin_terms = next_builtin_terms(state)
        cmd = build_scrape_cmd(
            source_id, listing, lookback_days=lookback, skip_urls=skip_urls,
            scout_terms=scout_terms, adzuna_term=adzuna_term,
            builtin_terms=builtin_terms,
            poll_mode=poll_mode,
            hours_old=hours_old,
            prev_fingerprint=str(prev_fp) if prev_fp else None,
            search_fp_out=search_fp_out,
        )
    except ValueError as e:
        mark_checked(state, source_id, ok=False, error=str(e), now=now)
        result["error"] = str(e)
        return result

    result["cmd"] = cmd
    if scout_terms:
        result["scout_terms"] = list(scout_terms)
    if builtin_terms:
        result["builtin_terms"] = list(builtin_terms)
    print(
        f"continuous_poll: [{bucket}] {source_id} lookback={lookback}d "
        f"interval={interval // 60}m -> {listing.name}",
        flush=True,
    )
    t0 = time.monotonic()
    if dry_run:
        result["ok"] = True
        result["skipped"] = "dry_run"
        result["latency_ms"] = 0
        return result

    LISTINGS.mkdir(parents=True, exist_ok=True)

    def _default_runner(c: list[str]) -> subprocess.CompletedProcess:
        env = poll_scrape_env(source_id, os.environ.copy())
        return subprocess.run(
            c,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            env=env,
            **hidden_child_kwargs(),
        )

    runner = run_cmd or _default_runner
    try:
        proc = runner(cmd)
    except OSError as e:
        mark_checked(
            state, source_id, ok=False, error=str(e),
            listings_path=str(listing), now=now,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )
        result["error"] = str(e)
        result["latency_ms"] = int((time.monotonic() - t0) * 1000)
        return result

    exit_code = int(proc.returncode)
    result["exit_code"] = exit_code
    ok = exit_code == 0
    outcome = "failed"
    err = None
    fingerprint = None
    hash_unchanged = False
    if not ok:
        err = ((proc.stderr or proc.stdout or "")[-500:] or f"exit {exit_code}")
        result["stderr"] = err
        print(f"continuous_poll: {source_id} scrape failed: {err}", flush=True)
        if source_id in ("adzuna_us", "adzuna"):
            open_adzuna_fetch_circuit(now, open_s=3600, reason=err, source_id=source_id)
            try:
                from poll_units import open_scout_circuit
                open_scout_circuit(
                    source_record(state, source_id), now, open_s=3600, reason="adzuna_503",
                )
            except Exception:
                pass
        if source_id == "builtin":
            _maybe_open_builtin_blocker_circuit(
                state, now, err=err, proc=proc,
            )
    else:
        fingerprint = listing_url_fingerprint(listing)
        prev_fp = source_record(state, source_id).get("fingerprint")
        hash_unchanged = (
            bool(fingerprint)
            and bool(prev_fp)
            and fingerprint == prev_fp
        )
        if source_id == "builtin":
            search_fp = read_builtin_search_fp()
            rec_bi = source_record(state, source_id)
            prev_search = rec_bi.get("search_fingerprint") or prev_fp
            if search_fp:
                rec_bi["search_fingerprint"] = search_fp
                write_builtin_search_fp(search_fp)
                if prev_search and search_fp == prev_search:
                    hash_unchanged = True
            fingerprint = search_fp or fingerprint
        if hash_unchanged:
            outcome = "hash_skip"
        else:
            outcome = "changed" if _listing_nonempty(listing) else "unchanged"
        # Built In empty `[]` is a dead crawl (0 search URLs), not a quiet
        # unchanged / hash_skip. Mark failed so backoff stretches and we
        # skip merge. Covers exit 0 + empty after recycle, and hash_skip
        # when the on-disk listing is still empty [].
        if source_id == "builtin" and not _listing_nonempty(listing):
            ok = False
            outcome = "failed"
            # Search may have found URLs while detail/ATS resolve yielded 0
            # usable external apply links — don't blame "0 search URLs".
            search_fp = source_record(state, source_id).get("search_fingerprint") or read_builtin_search_fp()
            if search_fp or exit_code == 0:
                err = "empty listing — 0 usable external apply URLs"
            else:
                err = "empty listing — 0 search URLs"
            hash_unchanged = False
        if source_id == "builtin":
            _maybe_open_builtin_blocker_circuit(
                state, now, err=err, proc=proc,
            )

    merge_msg = None
    relevant_new = 0
    if ok and merge and hash_unchanged:
        merge_msg = "unchanged listing hash — skip merge"
        result["merge_ok"] = True
        result["merge_detail"] = merge_msg
        result["relevant_new"] = 0
        result["merge_skipped"] = "listing_hash"
    elif ok and merge:
        merge_ok, merge_msg, relevant_new = merge_listing(listing)
        result["merge_ok"] = merge_ok
        result["merge_detail"] = merge_msg
        result["relevant_new"] = relevant_new
        if not merge_ok:
            ok = False
            outcome = "failed"
            err = merge_msg
            print(f"continuous_poll: {source_id} merge failed: {merge_msg}", flush=True)
        elif merge_ok:
            # A non-empty scrape can still produce no newly-added jobs when
            # all rows are known or filtered. Back off based on merge yield,
            # not raw listing size.
            outcome = "changed" if relevant_new > 0 else "unchanged"

    interval = DEFAULT_INTERVALS_S.get(source_id, 4 * 3600)
    latency_ms = int((time.monotonic() - t0) * 1000)
    result["latency_ms"] = latency_ms
    log_outcome = outcome
    backoff_outcome = "unchanged" if outcome in ("hash_skip", "skipped_304") else outcome
    mark_checked(
        state,
        source_id,
        ok=ok,
        exit_code=exit_code,
        error=err,
        listings_path=str(listing),
        fingerprint=fingerprint if ok else None,
        outcome=backoff_outcome,
        relevant_new=relevant_new,
        base_interval_s=interval,
        now=now,
        latency_ms=latency_ms,
    )
    rec = source_record(state, source_id)
    try:
        from poll_units import SHALLOW_FEED_SOURCE_IDS, DRIP_SOURCE_IDS, source_mean_s

        if source_id in SHALLOW_FEED_SOURCE_IDS:
            if full_feed and ok:
                rec["last_full_scrape_at"] = _iso(now)
                rec["pending_full_scrape"] = False
            elif ok and relevant_new > 0 and not full_feed:
                rec["pending_full_scrape"] = True
        mean_s = int(due_info.get("mean_s") or source_mean_s(source_id))
        next_iv = int(rec.get("interval_s") or interval)
        jitter_s = None
        if source_id in DRIP_SOURCE_IDS:
            jitter_s = next_iv - mean_s
    except Exception:
        mean_s = int(due_info.get("mean_s") or interval)
        next_iv = int(rec.get("interval_s") or interval)
        jitter_s = None
    family = "scouts" if source_id in SCOUT_SOURCE_IDS else (
        "builtin" if source_id == "builtin" else "feeds"
    )
    search_stage = None
    detail_stage = None
    if source_id == "builtin":
        if not _listing_nonempty(listing):
            search_stage = "failed"
            detail_stage = "skipped"
        elif log_outcome == "hash_skip":
            search_stage = "hash_skip"
            detail_stage = "skipped"
        else:
            search_stage = "ok"
            detail_stage = log_outcome
        rec["search_stage"] = search_stage
        rec["detail_stage"] = detail_stage
        result["search_stage"] = search_stage
        result["detail_stage"] = detail_stage
    try:
        from poll_log import emit_probe

        extra = None
        if search_stage is not None:
            extra = {
                "search_stage": search_stage,
                "detail_stage": detail_stage,
            }
        emit_probe(
            family=family,
            source_id=source_id,
            outcome=log_outcome,
            relevant_new=relevant_new,
            latency_ms=latency_ms,
            was_304=False,
            interval_s=next_iv,
            mean_s=mean_s,
            t_max_s=due_info.get("t_max_s"),
            jitter_s=jitter_s,
            anchor=due_info.get("anchor"),
            watchdog=bool(due_info.get("watchdog")),
            night_quiet=bool(due_info.get("night_quiet")),
            merge_queued=bool(ok and merge and not hash_unchanged and relevant_new >= 0 and not result.get("merge_skipped")),
            merge_ok=result.get("merge_ok") if "merge_ok" in result else None,
            extra=extra,
        )
    except Exception:
        pass
    if ok:
        _emit_relevant_metrics(
            source_id=source_id,
            platform=source_id,
            outcome=log_outcome,
            relevant_new=relevant_new,
        )
    if source_id in SCOUT_SOURCE_IDS:
        try:
            from scout_yield import emit_scout_yield_metrics

            emit_scout_yield_metrics(
                source_id=source_id,
                listing=listing,
                scout_terms=result.get("scout_terms"),
                merge_relevant_new=relevant_new,
                outcome=log_outcome,
                latency_ms=latency_ms if ok else None,
            )
        except Exception:
            pass
    result["ok"] = ok
    result["outcome"] = log_outcome
    if merge_msg:
        print(f"continuous_poll: {source_id} {merge_msg}", flush=True)
    # capture_output=True high-water; same pattern as ATS batch path below.
    proc = None
    release_child_output_heap()
    return result


def _ensure_units(state: dict[str, Any], now: datetime) -> None:
    """Seed unit rows from HOT allowlist + coverage pool with jitter."""
    from poll_units import (
        compute_tier,
        empty_unit_state,
        jitter_seed_ts,
        load_poll_ats_slugs,
        unit_backoff_base_s,
        _active_set,
    )

    units = state.setdefault("units", {})
    active = _active_set()
    for plat, slug in load_poll_ats_slugs(now=now):
        key = f"{plat}:{slug}"
        if key not in units:
            tier = compute_tier(plat, slug, active=active)
            rec = empty_unit_state(interval_s=unit_backoff_base_s(tier, plat))
            rec["tier"] = tier
            rec["last_checked_at"] = jitter_seed_ts(key, rec["interval_s"], now)
            units[key] = rec


def _due_ats_units(
    state: dict[str, Any],
    now: datetime,
    limit: int,
    enabled: list[str] | set[str] | None = None,
    prefer_hot: bool = False,
    vip_only: bool = False,
) -> tuple[list[tuple[str, str]], int]:
    from poll_units import (
        ATS_VIP_PLATFORMS,
        ATS_VIP_WATCHDOG_SLOTS,
        ats_slot_split,
        compute_tier,
        effective_interval_s,
        in_night_quiet_hours,
        is_circuit_open,
        is_coverage_ats,
        load_poll_ats_slugs,
        source_mean_s,
        source_tmax_s,
        should_skip_zero_yield_unit,
        is_http_404_demoted,
        clamp_interval_to_tmax,
        clear_stale_night_quiet_meta,
        should_skip_ashby_unit,
        tier_sort_rank,
        unit_backoff_base_s,
        watchdog_force_due,
        which_floor_anchor,
        _active_set,
    )
    try:
        from poll_adaptive import (
            coverage_adaptation_level,
            coverage_slots_for,
            scale_coverage_interval_s,
        )
    except Exception:
        coverage_adaptation_level = lambda _s: 0  # noqa: E731
        coverage_slots_for = lambda _s: 12  # noqa: E731
        scale_coverage_interval_s = lambda iv, _s: iv  # noqa: E731

    clear_stale_night_quiet_meta(state)
    enabled_set = set(enabled) if enabled is not None else None
    units = state.get("units") or {}
    active = _active_set()
    # VIP: prefer interval-due (20m ACTIVE lane) over watchdog-only recovery.
    vip_interval_due: list[tuple[int, datetime, str, str]] = []
    vip_watchdog_due: list[tuple[int, datetime, str, str]] = []
    # (last_ok, cold_rank, age_desc_proxy via last_ok asc, plat, slug)
    coverage_due: list[tuple[datetime, int, str, str]] = []
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    meta: dict[str, dict[str, Any]] = {}
    night = in_night_quiet_hours(now)
    adapt_level = int(coverage_adaptation_level(state) or 0)

    for plat, slug in load_poll_ats_slugs(now=now):
        if enabled_set is not None and plat not in enabled_set:
            continue
        key = f"{plat}:{slug}"
        rec = units.get(key) if isinstance(units.get(key), dict) else {}
        if is_circuit_open(rec, now):
            continue
        if is_http_404_demoted(rec):
            continue
        if should_skip_ashby_unit(plat, slug, rec):
            continue
        tier = compute_tier(plat, slug, active=active)
        mean = source_mean_s(plat)
        tmax = source_tmax_s(plat, tier=tier)
        base = unit_backoff_base_s(tier, plat)
        try:
            stored = int(rec.get("interval_s") or base)
        except (TypeError, ValueError):
            stored = base
        stored = clamp_interval_to_tmax(stored, tmax, floor_s=min(base, tmax))
        if rec is units.get(key) and isinstance(rec, dict):
            rec["interval_s"] = stored
        interval = effective_interval_s(
            stored,
            now,
            platform=plat,
        )
        coverage = is_coverage_ats(plat, tier)
        if coverage and adapt_level > 0:
            interval = scale_coverage_interval_s(interval, state)
            tmax = scale_coverage_interval_s(tmax, state)
            mean = scale_coverage_interval_s(mean, state)
        # Zero-yield skip defers quiet WARM/COLD — but never past t_max.
        # Skipping before due/watchdog parked ~80% of coverage at multi-day
        # ages and made oldest-first a no-op on the stale pool.
        if should_skip_zero_yield_unit(plat, slug, tier):
            last_probe = parse_iso(rec.get("last_checked_at")) or parse_iso(
                rec.get("last_ok_at")
            )
            if last_probe is not None and (now - last_probe).total_seconds() < tmax:
                continue
        last = parse_iso(rec.get("last_checked_at"))
        elapsed = None if last is None else (now - last).total_seconds()
        interval_due = last is None or (elapsed is not None and (elapsed >= interval or elapsed >= tmax))
        # Greenhouse / Lever: defer quiet WARM mid-304-stretch (never past t_max).
        if (
            interval_due
            and plat in ("greenhouse", "lever")
            and not is_coverage_ats(plat, tier)
        ):
            try:
                if plat == "lever":
                    from poll_lever import should_defer_warm_304
                else:
                    from poll_greenhouse import should_defer_warm_304

                if should_defer_warm_304(
                    rec, tier, elapsed_s=elapsed, tmax_s=int(tmax)
                ):
                    interval_due = False
            except Exception:
                pass
        watchdog = watchdog_force_due(
            rec,
            now,
            mean_s=mean,
            tmax_s=tmax,
            interval_s=interval,
        )
        anchor = None if (plat in ATS_VIP_PLATFORMS and not coverage) else which_floor_anchor(now, key)
        due = interval_due or watchdog
        if coverage and anchor and not due:
            due = last is None or (elapsed or 0) >= mean
        if not due:
            continue
        if coverage and night and not watchdog and not (elapsed is not None and elapsed >= tmax):
            continue
        last_ok = parse_iso(rec.get("last_ok_at")) or last or epoch
        # True force only — interval-due boards that also pass the silence
        # threshold must not inflate the "watchdog ate the budget" metric.
        watchdog_only = bool(watchdog and not interval_due)
        flags = {
            "coverage_slot": False,
            "watchdog": watchdog_only,
            "anchor": anchor if due else None,
            "mean_s": mean,
            "t_max_s": tmax,
            "night_quiet": night,
            "interval_due": bool(interval_due),
        }
        if coverage:
            coverage_due.append((last_ok, 0 if tier == "COLD" else 1, plat, slug))
            meta[key] = flags
        elif plat in ATS_VIP_PLATFORMS:
            row = (tier_sort_rank(tier), last or epoch, plat, slug)
            if interval_due:
                vip_interval_due.append(row)
            else:
                vip_watchdog_due.append(row)
            meta[key] = flags

    vip_interval_due.sort(key=lambda t: (t[0], t[1]))
    vip_watchdog_due.sort(key=lambda t: (t[0], t[1]))
    # Least-recent last_success first; COLD before other ATS (oldest-not-probed).
    coverage_due.sort(key=lambda t: (t[0], t[1]))
    if vip_only:
        coverage_due = []

    cap = max(1, int(limit))
    cov_target = int(coverage_slots_for(state) or 8)
    vip_slots, cov_slots = ats_slot_split(cap, coverage_slots=cov_target)
    if night:
        cov_slots = min(cov_slots, 2)
    wd_cap = min(ATS_VIP_WATCHDOG_SLOTS, vip_slots)
    # Fill VIP slots: interval-due first, then a capped watchdog recovery slice.
    # Greenhouse WARM share is capped so Lever/Ashby/coverage are not starved
    # by GH 304 spam (ACTIVE Greenhouse remains uncapped inside the helper).
    try:
        from poll_greenhouse import select_vip_interval_due

        vip_sel = select_vip_interval_due(vip_interval_due, vip_slots)
    except Exception:
        vip_sel = list(vip_interval_due[:vip_slots])
    wd_room = min(wd_cap, max(0, vip_slots - len(vip_sel)))
    if wd_room > 0:
        vip_sel.extend(vip_watchdog_due[:wd_room])
    cov_sel = coverage_due[:cov_slots]
    remainder = vip_slots - len(vip_sel)
    extra: list[tuple[datetime, int, str, str]] = []
    if remainder > 0 and not vip_only:
        taken = {(p, s) for _, _, p, s in cov_sel}
        pool = [row for row in coverage_due if (row[2], row[3]) not in taken]
        # When coverage lag adaptation is active, keep oldest/cold — do not
        # drop COLD in favor of warm leftovers.
        if prefer_hot and adapt_level <= 0:
            warmish = [row for row in pool if row[1] <= 1]
            if warmish:
                pool = warmish
        extra = pool[:remainder]

    selected: list[tuple[str, str]] = []
    for _, _, p, s in vip_sel:
        selected.append((p, s))
    for _, _, p, s in cov_sel:
        key = f"{p}:{s}"
        if key in meta:
            meta[key]["coverage_slot"] = True
        selected.append((p, s))
    for _, _, p, s in extra:
        selected.append((p, s))

    state["_ats_probe_meta"] = meta
    n_vip = len(vip_sel)
    n_cov = len(cov_sel)
    n_vip_wd = sum(
        1
        for _, _, p, s in vip_sel
        if meta.get(f"{p}:{s}", {}).get("watchdog")
    )
    print(
        f"continuous_poll: ats_batch vip={n_vip} coverage={n_cov} "
        f"watchdog_only={n_vip_wd} total={len(selected)} "
        f"reserved={vip_slots}+{cov_slots} adapt_level={adapt_level}",
        flush=True,
    )
    deferred = max(
        0,
        len(vip_interval_due) + len(vip_watchdog_due) + len(coverage_due) - len(selected),
    )
    return selected, deferred


def _rollup_platform_outcome(plat_outcomes: list[str]) -> str:
    """Board-list rollup for ATS platform source rows.

    All-304 / unchanged is OK (update last_ok, clear fail streak) — never mark
    the platform failed for cheap If-None-Match hits.
    """
    if not plat_outcomes:
        return "failed"
    if any(o == "changed" for o in plat_outcomes):
        return "changed"
    okish = ("unchanged", "skipped_304", "hash_skip")
    if any(o in okish for o in plat_outcomes):
        if all(o == "skipped_304" for o in plat_outcomes):
            return "skipped_304"
        return "unchanged"
    if any(o in ("http_404", "http_410") for o in plat_outcomes):
        return "http_404"
    # Per-board 429/challenge circuits — do not poison the whole VIP source.
    if all(o in ("http_429", "challenge", "failed") for o in plat_outcomes) and any(
        o in ("http_429", "challenge") for o in plat_outcomes
    ):
        return "failed"
    return "failed"


def _next_adzuna_term(state: dict[str, Any], *, source_id: str = "adzuna_us") -> str:
    from poll_units import ADZUNA_CONTINUOUS_TERMS

    idx_key = "adzuna_in_term_idx" if source_id == "adzuna" else "adzuna_term_idx"
    dirty_key = "_adzuna_in_term_idx_dirty" if source_id == "adzuna" else "_adzuna_term_idx_dirty"
    idx = int(state.get(idx_key) or 0)
    term = ADZUNA_CONTINUOUS_TERMS[idx % len(ADZUNA_CONTINUOUS_TERMS)]
    state[idx_key] = (idx + 1) % len(ADZUNA_CONTINUOUS_TERMS)
    state[dirty_key] = True
    return term


def run_ats_batch(
    state: dict[str, Any],
    tasks: list[tuple[str, str]],
    *,
    dry_run: bool = False,
    skip_urls: Path | None = None,
    now: datetime | None = None,
    merge: bool | None = None,
    probe_meta: dict[str, Any] | None = None,
) -> RunResult:
    """Fetch a batch of ATS boards via --slug-file."""
    now = now or _now_utc()
    merge = continuous_poll_merge_enabled() if merge is None else bool(merge)
    listing = LISTINGS_POLL / (
        f"{date.today().isoformat()}-ats-batch-poll-{time.time_ns()}.json"
    )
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
    t0 = time.monotonic()
    proc = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True, **hidden_child_kwargs()
    )
    batch_latency_ms = int((time.monotonic() - t0) * 1000)
    result["latency_ms"] = batch_latency_ms
    ok = proc.returncode == 0
    board_outcomes: dict[str, str] = {}
    try:
        from scrape_ats import board_outcomes_path

        op = board_outcomes_path(listing)
        if op.is_file():
            raw_out = json.loads(op.read_text(encoding="utf-8"))
            if isinstance(raw_out, dict):
                board_outcomes = {
                    str(k): str(v)
                    for k, v in raw_out.items()
                    if str(v) in (
                        "changed", "unchanged", "failed", "http_404",
                        "skipped_304", "http_410", "challenge", "http_429",
                    )
                }
    except Exception:
        board_outcomes = {}
    any_changed = any(v == "changed" for v in board_outcomes.values())
    merge_ok, merge_msg, batch_relevant_new = (True, "", 0)
    if ok and merge and any_changed:
        merge_ok, merge_msg, batch_relevant_new = merge_listing(listing)
        ok = merge_ok
    elif ok and merge:
        merge_msg = "unchanged — skip merge"
    elif ok and not merge:
        merge_msg = "merge paused (Discover writing)"
    # Prefer per-board outcomes from scrape_ats sidecar. Falling back to a
    # single batch-wide "changed" poisoned backoff for every quiet board.

    from poll_units import compute_tier, update_unit_after_check
    from poll_adaptive import severe_429_storm

    units = state.setdefault("units", {})
    batch_new = int(batch_relevant_new or 0)
    changed_keys = [
        f"{p}:{s}" for p, s in tasks if board_outcomes.get(f"{p}:{s}") == "changed"
    ]
    # Spread merge yield across changed boards so probe rows are analyzable
    # (avoid parking the entire batch count on the first changed unit only).
    per_changed = (batch_new // len(changed_keys)) if (batch_new > 0 and changed_keys) else 0
    extra_first = (batch_new - per_changed * len(changed_keys)) if (batch_new > 0 and changed_keys) else 0
    assigned_new = 0
    per_unit_ms = batch_latency_ms / max(1, len(tasks))
    storm = severe_429_storm(state)
    plat_relevant: dict[str, int] = {}
    for plat, slug in tasks:
        key = f"{plat}:{slug}"
        if key in board_outcomes:
            outcome = board_outcomes[key]
        elif ok:
            # Sidecar missing (older scraper): do not mark every unit changed
            # just because the batch listing has any row — default unchanged.
            outcome = "unchanged"
        else:
            outcome = "failed"
        rec = units.setdefault(key, {})
        rec["unit_key"] = key
        tier = compute_tier(plat, slug)
        unit_new = 0
        if outcome == "changed" and batch_new > 0 and key in changed_keys:
            unit_new = per_changed
            if extra_first and key == changed_keys[0]:
                unit_new += extra_first
            assigned_new += unit_new
        plat_relevant[plat] = int(plat_relevant.get(plat) or 0) + int(unit_new)
        update_unit_after_check(
            rec,
            outcome=outcome,
            tier=tier,
            now=now,
            platform=plat,
            relevant_new=unit_new,
            latency_ms=per_unit_ms,
            storm=storm,
        )
        units[key] = rec
        _emit_relevant_metrics(
            source_id=plat,
            platform=plat,
            unit_id=key,
            outcome=outcome,
            relevant_new=unit_new,
        )
        flags = (probe_meta if probe_meta is not None else (state.get("_ats_probe_meta") or {})).get(key) or {}
        try:
            from poll_log import emit_probe
            from poll_units import source_mean_s, source_tmax_s

            emit_probe(
                family="ats",
                source_id=plat,
                unit_id=key,
                outcome=outcome,
                relevant_new=unit_new,
                latency_ms=int(per_unit_ms),
                was_304=outcome == "skipped_304",
                interval_s=int(rec.get("interval_s") or 0),
                mean_s=int(flags.get("mean_s") or source_mean_s(plat)),
                t_max_s=int(flags.get("t_max_s") or source_tmax_s(plat, tier=tier)),
                anchor=flags.get("anchor"),
                coverage_slot=bool(flags.get("coverage_slot")),
                watchdog=bool(flags.get("watchdog")),
                night_quiet=bool(flags.get("night_quiet")),
                merge_queued=bool(outcome == "changed" and merge),
                merge_ok=bool(merge_ok) if outcome == "changed" else None,
            )
        except Exception:
            pass
        # Promote pending listing fingerprints after a successful board check
        # (changed or unchanged). Skip on failed so merge/fetch errors do not
        # lock in a stale pending hash.
        if outcome in ("changed", "unchanged"):
            try:
                from http_cache import promote_fingerprint
                from scrape_ats import PROBE_URLS
                url = PROBE_URLS.get(plat, "").format(slug=slug)
                if url:
                    promote_fingerprint(url)
            except Exception:
                pass
    # Stamp ATS platform board rows so --status last= reflects unit batches
    # (units update state.units; without this, sources stay last=never).
    from poll_units import ATS_VIP_PLATFORMS, coverage_platform_source_interval_s

    for plat in sorted({p for p, _ in tasks}):
        if plat not in ATS_SOURCE_IDS:
            continue
        plat_outcomes = [
            board_outcomes.get(f"{p}:{s}")
            or ("unchanged" if ok else "failed")
            for p, s in tasks
            if p == plat
        ]
        plat_outcome = _rollup_platform_outcome(plat_outcomes)
        mark_checked(
            state,
            plat,
            ok=plat_outcome not in ("failed", "http_404", "http_410"),
            exit_code=0 if plat_outcome not in ("failed", "http_404", "http_410") else (proc.returncode if proc else 1),
            listings_path=str(listing),
            outcome=plat_outcome,
            relevant_new=int(plat_relevant.get(plat) or 0),
            now=now,
        )
        if plat not in ATS_VIP_PLATFORMS:
            try:
                rollup = coverage_platform_source_interval_s(state, plat, now)
                srec = source_record(state, plat)
                srec["interval_s"] = max(int(srec.get("interval_s") or 0), int(rollup))
            except Exception:
                pass
    # If merge added jobs but no board was marked changed, emit a batch rollup.
    if batch_new and assigned_new < batch_new:
        _emit_relevant_metrics(
            source_id="ats_batch",
            platform="ats",
            unit_id="ats_batch",
            outcome="changed" if ok else "failed",
            relevant_new=int(batch_new - assigned_new),
        )
    result["ok"] = ok
    result["merge_detail"] = merge_msg
    result["relevant_new"] = int(batch_relevant_new or 0)
    result["board_outcomes"] = board_outcomes
    err_blob = (proc.stderr or proc.stdout or "")[-800:]
    proc = None
    release_child_output_heap()
    if err_blob:
        result["stderr"] = err_blob
        if not ok:
            result["error"] = err_blob
    return result


def poll_parallel_enabled() -> bool:
    """Independent family fetches in one poll process (default ON)."""
    return env_truthy("JOBHUNTER_POLL_PARALLEL", "1")


def family_ids_for(family: str) -> frozenset[str]:
    if family == "builtin":
        return VIP_ONLY_FEED_IDS
    if family == "feeds":
        return FEEDS_FAMILY_IDS
    if family == "scouts":
        return frozenset(SCOUT_SOURCE_IDS)
    return frozenset(ATS_SOURCE_IDS)


def result_should_enqueue(result: dict[str, Any] | None) -> bool:
    """True when a fetch produced listings the merge writer should ingest."""
    if not result or not result.get("ok") or result.get("dry_run"):
        return False
    listing = result.get("listing")
    if not listing:
        return False
    if result.get("source_id") == "ats_batch":
        outcomes = result.get("board_outcomes") or {}
        return any(v == "changed" for v in outcomes.values())
    return _listing_nonempty(Path(str(listing)))


def enqueue_merge_result(merge_q: queue.Queue | None, result: dict[str, Any]) -> None:
    if merge_q is None or not result_should_enqueue(result):
        return
    payload = {
        "listing": result.get("listing"),
        "source_id": result.get("source_id"),
        "family": result.get("family"),
        "board_outcomes": result.get("board_outcomes"),
    }
    try:
        from poll_units import in_peak_hours, merge_priority

        pri = merge_priority(result.get("source_id"), result.get("family"))
        if in_peak_hours():
            merge_q.put((pri, next(_merge_seq), payload))
            return
    except Exception:
        pass
    merge_q.put(payload)


def _unpack_merge_item(item: Any) -> dict[str, Any] | None:
    if item is _MERGE_SENTINEL or item is None:
        return None
    if isinstance(item, dict):
        return item
    if isinstance(item, tuple) and len(item) == 3:
        payload = item[2]
        return payload if isinstance(payload, dict) else None
    return None


def record_merge_writer_yield(
    item: dict[str, Any],
    *,
    relevant_new: int,
    merge_ok: bool,
    state_path: Path | None = None,
    now: datetime | None = None,
) -> None:
    """Persist merge ``relevant_new`` onto probe/board metrics and backoff state.

    Parallel families fetch with ``merge=False`` so fetch-time probes are 0.
    Empty VIP backoff must use this count, not a missing field.
    """
    n = max(0, int(relevant_new or 0))
    sid = str(item.get("source_id") or "unknown")
    family = item.get("family")
    outcome = "changed" if n > 0 else "unchanged"
    outcomes = item.get("board_outcomes") if isinstance(item.get("board_outcomes"), dict) else {}
    changed_keys = [k for k, v in outcomes.items() if v == "changed"]
    try:
        from poll_log import emit_probe

        emit_probe(
            family=str(family) if family else None,
            source_id=sid,
            outcome=outcome,
            relevant_new=n,
            merge_ok=merge_ok,
            extra={"merge_writer": True},
        )
    except Exception:
        pass
    # Attribute ATS batch inserts to platforms (ashby/greenhouse/…) so daily
    # rollups are not stuck at relevant_new=0 while ats_batch absorbs all yield.
    if sid == "ats_batch" and changed_keys and n > 0:
        per = n // len(changed_keys)
        extra = n - per * len(changed_keys)
        plat_new: dict[str, int] = {}
        for i, key in enumerate(changed_keys):
            plat = str(key).split(":", 1)[0].strip().lower() or "ats"
            unit_new = per + (extra if i == 0 else 0)
            plat_new[plat] = int(plat_new.get(plat) or 0) + unit_new
            _emit_relevant_metrics(
                source_id=plat,
                platform=plat,
                unit_id=key,
                outcome="changed" if unit_new > 0 else "unchanged",
                relevant_new=unit_new,
                extra={"merge_writer": True},
            )
        for plat, pn in plat_new.items():
            try:
                from poll_log import emit_probe

                emit_probe(
                    family=str(family) if family else "ats",
                    source_id=plat,
                    outcome="changed" if pn > 0 else "unchanged",
                    relevant_new=pn,
                    merge_ok=merge_ok,
                    extra={"merge_writer": True, "ats_batch_split": True},
                )
            except Exception:
                pass
    else:
        _emit_relevant_metrics(
            source_id=sid,
            platform="ats" if sid == "ats_batch" else sid,
            outcome=outcome,
            relevant_new=n,
            extra={"merge_writer": True},
        )
    if state_path is None:
        return
    now = now or _now_utc()
    try:
        with state_lock(state_path, save=True, defer_save=True) as state:
            apply_merge_yield_to_state(state, item, n, now=now)
            capture_due_memory(_scratch_from_state(state))
    except OSError as exc:
        if not _is_lock_contention(exc):
            raise
        print(
            f"continuous_poll: merge yield state persist skipped: {exc}",
            flush=True,
        )


def apply_merge_yield_to_state(
    state: dict[str, Any],
    item: dict[str, Any],
    relevant_new: int,
    *,
    now: datetime,
) -> None:
    """Correct interval/EWMA from actual inserts without bumping run counts."""
    from poll_units import (
        compute_tier,
        next_interval,
        source_floor_interval_s,
        source_tmax_s,
        unit_backoff_base_s,
        update_source_after_check,
    )
    from poll_adaptive import apply_learned_interval, observe_ewma
    from poll_backoff import exponential_interval_s

    n = max(0, int(relevant_new or 0))
    outcomes = item.get("board_outcomes") if isinstance(item.get("board_outcomes"), dict) else {}
    units = state.setdefault("units", {})
    changed_keys = [k for k, v in outcomes.items() if v == "changed"]
    if changed_keys:
        per = (n // len(changed_keys)) if n else 0
        extra = (n - per * len(changed_keys)) if n else 0
        for i, key in enumerate(changed_keys):
            plat, _, _slug = str(key).partition(":")
            rec = units.get(key)
            if not isinstance(rec, dict):
                rec = {}
                units[key] = rec
            unit_new = per + (extra if i == 0 else 0)
            tier = compute_tier(plat, _slug)
            plat_l = (plat or "").strip().lower()
            if unit_new > 0:
                rec["consecutive_unchanged"] = 0
                rec["consecutive_failed"] = 0
                rec["outcome"] = "changed"
                rec["last_change_at"] = now.replace(tzinfo=timezone.utc).isoformat()
                rec["interval_s"] = next_interval(
                    int(rec.get("interval_s") or unit_backoff_base_s(tier, plat_l)),
                    "changed",
                    tier,
                    platform=plat_l,
                )
            else:
                rec["consecutive_unchanged"] = max(int(rec.get("consecutive_unchanged") or 0), 1)
                rec["outcome"] = "unchanged"
                rec["interval_s"] = next_interval(
                    int(rec.get("interval_s") or unit_backoff_base_s(tier, plat_l)),
                    "unchanged",
                    tier,
                    streak=int(rec["consecutive_unchanged"]),
                    platform=plat_l,
                )
            try:
                observe_ewma(rec, relevant_new=unit_new, failed=False)
                apply_learned_interval(
                    rec,
                    floor_s=unit_backoff_base_s(tier, plat_l),
                    ceiling_s=source_tmax_s(plat_l, tier=tier),
                    base_s=unit_backoff_base_s(tier, plat_l),
                    source_id=plat_l,
                )
            except Exception:
                pass
            units[key] = rec
        return

    sid = str(item.get("source_id") or "")
    if not sid or sid == "ats_batch" or sid in ATS_SOURCE_IDS:
        return
    rec = source_record(state, sid)
    base = DEFAULT_INTERVALS_S.get(sid, 4 * 3600)
    if n > 0:
        update_source_after_check(
            rec,
            source_id=sid,
            outcome="changed",
            now=now,
            base_interval_s=base,
            relevant_new=n,
        )
    else:
        floor = max(int(base), source_floor_interval_s(sid))
        rec["consecutive_unchanged"] = max(int(rec.get("consecutive_unchanged") or 0), 1)
        rec["outcome"] = "unchanged"
        rec["interval_s"] = exponential_interval_s(
            floor,
            int(rec["consecutive_unchanged"]),
            max_s=source_tmax_s(sid),
            floor_s=floor,
        )
        try:
            observe_ewma(rec, relevant_new=0, failed=False)
            apply_learned_interval(
                rec,
                floor_s=floor,
                ceiling_s=source_tmax_s(sid),
                base_s=floor,
                source_id=sid,
            )
        except Exception:
            pass


def _listing_retention_enabled() -> bool:
    """On for the poll process only.

    Unit tests call ``consume_merge_queue`` against the imported module.
    Retention stays off until poll main (or an explicit env) turns it on,
    so a test merge cannot unlink the checkout's ``listings/poll``.
    """
    raw = (os.environ.get("JOBHUNTER_LISTING_RETENTION") or "").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    return raw in ("1", "true", "yes", "on")


def _kick_listing_retention(merge_q: queue.Queue | None = None) -> bool:
    """Start one prune batch. Checkpoint only when the merge queue is idle.

    False means the caller must keep ``_retention_due`` set (retention off,
    interval not elapsed, or a batch is already running).
    """
    global _retention_running, _retention_last_mono, _retention_due
    if not _listing_retention_enabled():
        return False
    now = time.monotonic()
    with _retention_lock:
        if _retention_running:
            return False
        if now - _retention_last_mono < _RETENTION_INTERVAL_S:
            return False
        _retention_running = True
        _retention_last_mono = now
        _retention_due = False

    def _run() -> None:
        global _retention_running, _retention_due
        capped = False
        try:
            from listing_retention import (
                passive_checkpoint_jobs_db,
                prune_old_poll_listings,
            )

            stats = prune_old_poll_listings(LISTINGS_POLL)
            # Qualified dumps land beside poll/, not inside it. The poll
            # walk never saw them, so multi-month files kept filling the disk.
            root_stats = prune_old_poll_listings(LISTINGS, descend=False)
            from poll_log import prune_excess_rotated_metrics

            metric_stats = prune_excess_rotated_metrics(LOGS)
            deleted = int(stats.get("deleted") or 0) + int(root_stats.get("deleted") or 0)
            freed = int(stats.get("bytes") or 0) + int(root_stats.get("bytes") or 0)
            metric_del = int(metric_stats.get("deleted") or 0)
            metric_bytes = int(metric_stats.get("bytes") or 0)
            if deleted or metric_del:
                mb = (freed + metric_bytes) / 1_000_000
                more = bool(stats.get("capped") or root_stats.get("capped"))
                parts = []
                if deleted:
                    parts.append(f"{deleted} listing files")
                if metric_del:
                    parts.append(f"{metric_del} poll_metrics shards")
                print(
                    f"continuous_poll: pruned {'; '.join(parts)} "
                    f"({mb:.0f}MB)"
                    f"{' more remain' if more else ''}",
                    flush=True,
                )
            capped = bool(stats.get("capped") or root_stats.get("capped"))
            idle = merge_q is None or merge_q.empty()
            if idle:
                ck = passive_checkpoint_jobs_db()
                if ck.get("ok") and (
                    int(ck.get("checkpointed") or 0) > 0
                    or int(ck.get("wal_before") or 0) > int(ck.get("wal_after") or 0)
                ):
                    print(
                        f"continuous_poll: wal passive checkpoint "
                        f"frames={ck.get('checkpointed')}/{ck.get('log')} "
                        f"wal={ck.get('wal_before')}->{ck.get('wal_after')}",
                        flush=True,
                    )
        except Exception as exc:
            print(f"continuous_poll: listing retention warn: {exc}", flush=True)
        finally:
            with _retention_lock:
                _retention_running = False
                if capped:
                    _retention_due = True

    threading.Thread(target=_run, name="listing-retention", daemon=True).start()
    return True


def consume_merge_queue(
    merge_q: queue.Queue,
    *,
    block_on_discover: bool = True,
    stop: threading.Event | None = None,
    state_path: Path | None = None,
) -> int:
    """Single jobs.db writer. Never drops a queued listing.

    Waits while Discover owns the pipeline. If ``block_on_discover`` is False
    (tests / one-shot drain that must not hang), re-queue the item and return
    so the caller still holds it. Shutdown re-queues the in-flight item.
    """
    global _retention_due
    merged = 0
    while True:
        if stop is not None and stop.is_set() and merge_q.empty():
            break
        try:
            first = merge_q.get(timeout=0.2)
        except queue.Empty:
            if _retention_due and merge_q.empty():
                _kick_listing_retention()
            if stop is None:
                break
            continue
        raw_batch = [first]
        while True:
            try:
                raw_batch.append(merge_q.get_nowait())
            except queue.Empty:
                break
        pending: list[dict[str, Any]] = []
        saw_sentinel = False
        for raw in raw_batch:
            if raw is _MERGE_SENTINEL or raw is None:
                saw_sentinel = True
                continue
            unpacked = _unpack_merge_item(raw)
            if unpacked and unpacked.get("listing"):
                pending.append(unpacked)
        try:
            from poll_units import in_peak_hours, merge_priority

            if in_peak_hours() and len(pending) > 1:
                pending.sort(
                    key=lambda it: merge_priority(it.get("source_id"), it.get("family"))
                )
        except Exception:
            pass
        if not pending:
            if saw_sentinel or stop is None:
                break
            continue
        for item in pending:
            listing = item.get("listing")
            if not listing:
                continue
            while True:
                if stop is not None and stop.is_set():
                    merge_q.put(item)
                    return merged
                status = discovery_blocks_poll()
                if not status:
                    break
                print(
                    f"continuous_poll: merge paused ({status}) — "
                    f"{'re-queue' if not block_on_discover else 'waiting'} {listing}",
                    flush=True,
                )
                if not block_on_discover:
                    merge_q.put(item)
                    return merged
                time.sleep(2.0)
            ok, detail, n_new = merge_listing(Path(str(listing)))
            print(
                f"continuous_poll: merge writer {item.get('source_id')} "
                f"{'ok' if ok else 'fail'} {detail} relevant_new={n_new}",
                flush=True,
            )
            if ok:
                merged += 1
                _retention_due = True
                # Do not wait for a fully idle queue. The batch runs beside
                # the next merge; the checkpoint inside it waits until idle.
                _kick_listing_retention(merge_q)
            try:
                record_merge_writer_yield(
                    item,
                    relevant_new=int(n_new or 0),
                    merge_ok=bool(ok),
                    state_path=state_path,
                )
            except Exception as exc:
                print(f"continuous_poll: merge yield metrics warn: {exc}", flush=True)
        if saw_sentinel:
            break
    return merged


def _stamp_is_newer_or_equal(candidate: str, incumbent: str) -> bool:
    if not incumbent:
        return True
    if not candidate:
        return False
    return candidate >= incumbent


def _apply_rec_if_newer(dst_map: dict[str, Any], key: str, rec: dict[str, Any]) -> None:
    cur = dst_map.get(key)
    if isinstance(cur, dict) and not _stamp_is_newer_or_equal(
        str(rec.get("last_checked_at") or ""),
        str(cur.get("last_checked_at") or ""),
    ):
        return
    dst_map[key] = rec


def _apply_scratch_state(dst: dict[str, Any], scratch: dict[str, Any]) -> None:
    units = dst.setdefault("units", {})
    for key, rec in (scratch.get("units") or {}).items():
        if isinstance(rec, dict):
            _apply_rec_if_newer(units, str(key), rec)
    for sid, rec in (scratch.get("sources") or {}).items():
        if isinstance(rec, dict):
            _apply_rec_if_newer(dst.setdefault("sources", {}), str(sid), rec)
    # Only write Adzuna/scout term cursors when this tick advanced them.
    # ATS/feeds family ticks snapshot the same fields and would otherwise
    # clobber rotation (live: Adzuna stuck on "applied scientist"; Indeed
    # scout_term_idx stuck at 2 → always MLE/research/applied scientist).
    if scratch.get("_adzuna_term_idx_dirty"):
        try:
            dst["adzuna_term_idx"] = int(scratch.get("adzuna_term_idx") or 0)
        except (TypeError, ValueError):
            dst["adzuna_term_idx"] = 0
    if scratch.get("_adzuna_in_term_idx_dirty"):
        try:
            dst["adzuna_in_term_idx"] = int(scratch.get("adzuna_in_term_idx") or 0)
        except (TypeError, ValueError):
            dst["adzuna_in_term_idx"] = 0
    # Same clobber as Adzuna: every family snapshots builtin_term_idx, and a
    # late ATS/feeds persist rewound the cursor onto one pair (live: stuck on
    # "ai engineer" / "research scientist", so data engineer never rotated in).
    if scratch.get("_builtin_term_idx_dirty"):
        try:
            dst["builtin_term_idx"] = int(scratch.get("builtin_term_idx") or 0)
        except (TypeError, ValueError):
            dst["builtin_term_idx"] = 0
    if scratch.get("_scout_term_idx_dirty"):
        cursors = scratch.get("scout_term_idx")
        if isinstance(cursors, dict):
            dst.setdefault("scout_term_idx", {}).update(cursors)
    if scratch.get("vip_304_interval_healed"):
        dst["vip_304_interval_healed"] = True
    # Parallel family mode never hits poll_once's apply_network_throttle —
    # persist throttle updates from family_tick or they stay frozen forever.
    nt = scratch.get("network_throttle")
    if isinstance(nt, dict):
        dst["network_throttle"] = nt
    ca = scratch.get("coverage_adaptation")
    if isinstance(ca, dict):
        dst["coverage_adaptation"] = ca


def _scratch_from_state(
    state: dict[str, Any],
    *,
    share_units: bool = False,
) -> dict[str, Any]:
    raw_units = state.get("units") or {}
    if not isinstance(raw_units, dict):
        raw_units = {}
    if share_units:
        units = raw_units
    else:
        units = {k: dict(v) for k, v in raw_units.items() if isinstance(v, dict)}
    return {
        "units": units,
        "sources": {k: dict(v) for k, v in (state.get("sources") or {}).items() if isinstance(v, dict)},
        "_ats_probe_meta": dict(state.get("_ats_probe_meta") or {}),
        "adzuna_term_idx": state.get("adzuna_term_idx") or 0,
        "adzuna_in_term_idx": state.get("adzuna_in_term_idx") or 0,
        "builtin_term_idx": int(state.get("builtin_term_idx") or 0),
        "scout_term_idx": dict(state.get("scout_term_idx") or {}),
        "network_throttle": state.get("network_throttle"),
        "coverage_adaptation": state.get("coverage_adaptation"),
        "started_at": state.get("started_at"),
        "vip_304_interval_healed": bool(state.get("vip_304_interval_healed")),
    }


def select_family_work(
    family: str,
    state: dict[str, Any],
    now: datetime,
    *,
    enabled: list[str] | None = None,
    unit_limit: int = 64,
    prefer_hot: bool = False,
    vip_only: bool = False,
) -> dict[str, Any]:
    """Pick due ATS boards or source ids for one family. No I/O."""
    enabled = enabled if enabled is not None else enabled_poll_sources()
    if family == "ats":
        tasks, deferred = _due_ats_units(
            state,
            now,
            unit_limit,
            enabled=enabled,
            prefer_hot=prefer_hot,
            vip_only=vip_only,
        )
        return {
            "family": family,
            "ats_tasks": tasks,
            "deferred": deferred,
            "sources": [],
            "probe_meta": dict(state.get("_ats_probe_meta") or {}),
        }
    allowed = family_ids_for(family)
    due = [
        sid for sid in due_sources(state, now=now, enabled=enabled)
        if sid in allowed
    ]
    if family == "scouts" and "linkedin" in due:
        indeed_rec = (state.get("sources") or {}).get("indeed") or {}
        indeed_last = parse_iso(
            indeed_rec.get("last_checked_at") if isinstance(indeed_rec, dict) else None
        )
        if "indeed" in due:
            due = [sid for sid in due if sid != "linkedin"]
        elif indeed_last is not None and (now - indeed_last).total_seconds() < 15 * 60:
            due = [sid for sid in due if sid != "linkedin"]
    if vip_only:
        due = [sid for sid in due if sid in VIP_ONLY_FEED_IDS]
    return {"family": family, "ats_tasks": [], "deferred": 0, "sources": due}


def run_family_work(
    family: str,
    work: dict[str, Any],
    state: dict[str, Any],
    *,
    dry_run: bool = False,
    skip_urls: Path | None = None,
    now: datetime | None = None,
    merge: bool = False,
    merge_q: queue.Queue | None = None,
    max_sources: int = 8,
) -> list[dict[str, Any]]:
    """Fetch one family's due work. Enqueue listings; do not write jobs.db."""
    now = now or _now_utc()
    results: list[dict[str, Any]] = []
    tasks = list(work.get("ats_tasks") or [])
    if family == "ats" and tasks:
        result = run_ats_batch(
            state,
            tasks,
            dry_run=dry_run,
            skip_urls=skip_urls,
            now=now,
            merge=merge,
            probe_meta=work.get("probe_meta"),
        )
        result["family"] = "ats"
        enqueue_merge_result(merge_q, result)
        results.append(result)
        return results
    from poll_units import next_scout_terms

    for i, sid in enumerate(list(work.get("sources") or [])[: max(1, int(max_sources))]):
        # Adzuna term is chosen inside run_one_source after the fetch gate claims.
        scout_terms = next_scout_terms(state, sid) if sid in SCOUT_SOURCE_IDS else None
        if scout_terms is not None:
            # Persist cursor only from scouts family (see _apply_scratch_state).
            state["_scout_term_idx_dirty"] = True
        hours_old = None
        if sid in SCOUT_SOURCE_IDS:
            hours_old = scout_catchup_hours_old(source_record(state, sid), now)
        result = run_one_source(
            sid,
            state,
            dry_run=dry_run,
            merge=merge,
            skip_urls=skip_urls,
            now=now,
            scout_terms=scout_terms,
            adzuna_term=None,
            hours_old=hours_old,
        )
        result["family"] = family
        enqueue_merge_result(merge_q, result)
        results.append(result)
        if i > 0:
            pass
    return results


def _emit_family_tick_metrics(
    family: str,
    *,
    tick_ms: int,
    results: list[dict[str, Any]] | None = None,
    error: str | None = None,
) -> None:
    """Per-family ``type=tick`` so 48h logs are measurable (family loops had none)."""
    try:
        from poll_log import emit_metrics
        rows = [r for r in (results or []) if isinstance(r, dict)]
        ok_n = sum(1 for r in rows if r.get("ok"))
        fail_n = sum(1 for r in rows if not r.get("ok"))
        if error:
            fail_n = max(fail_n, 1)
        relevant = sum(int(r.get("relevant_new") or 0) for r in rows)
        emit_metrics({
            "type": "tick",
            "family": family,
            "tick_ms": int(tick_ms),
            "relevant_new": relevant,
            "ok": ok_n,
            "fail": fail_n,
        })
    except Exception:
        pass


def family_tick(
    family: str,
    *,
    state_path: Path | None = None,
    merge_q: queue.Queue | None = None,
    dry_run: bool = False,
    force_enabled: bool = False,
    vip_only: bool = False,
) -> list[dict[str, Any]]:
    """One wake of a family worker: select under lock, fetch unlocked, stamp lock."""
    if not force_enabled and not continuous_poll_enabled() and not dry_run:
        return []
    now = _now_utc()
    skip = None
    if not dry_run:
        # ATS: normal jobs.db read. Feeds/Adzuna: sqlite mode=ro so early-stop
        # has a fresh skip set without write_serial. Scouts/builtin: reuse the
        # skip file; never open jobs.db (Windows msvcrt Errno 36 vs ATS merge).
        skip = prepare_skip_urls(
            force=False,
            allow_db=(family == "ats"),
            readonly=(family == "feeds"),
        )
    scratch: dict[str, Any] = {}
    scratch_work: dict[str, Any] = {
        "family": family, "ats_tasks": [], "deferred": 0, "sources": [],
    }

    def _load_snapshot(state: dict[str, Any]) -> dict[str, Any]:
        apply_due_memory(state)
        # load_state already detached this object, and this lock does not save
        # it. Reuse the unit map instead of copying all 4012 dicts again.
        return _scratch_from_state(state, share_units=True)

    try:
        scratch = _with_state_lock(state_path, save=False, fn=_load_snapshot)
    except OSError as exc:
        if _is_lock_contention(exc):
            print(
                f"continuous_poll: {family} tick skipped (state lock): {exc}",
                flush=True,
            )
            return []
        raise

    from poll_units import ramp_limit, units_per_tick
    from poll_adaptive import prefer_hot_tier

    ensure_source_clocks(scratch, now)
    if family == "ats":
        _ensure_units(scratch, now)
        heal_vip_304_parked_intervals(scratch)
        sync_coverage_platform_source_intervals(scratch, now)
    capture_due_memory(scratch)
    enabled = enabled_poll_sources()
    unit_limit = ramp_limit(scratch, now) if not dry_run else units_per_tick()
    work = select_family_work(
        family,
        scratch,
        now,
        enabled=enabled,
        unit_limit=unit_limit,
        prefer_hot=prefer_hot_tier(scratch),
        vip_only=vip_only,
    )
    scratch_work = dict(work)

    if family == "ats" and not work.get("ats_tasks"):
        return []
    if family != "ats" and not work.get("sources"):
        return []

    t0 = time.monotonic()
    results = run_family_work(
        family,
        scratch_work,
        scratch,
        dry_run=dry_run,
        skip_urls=skip,
        now=now,
        merge=False,
        merge_q=merge_q,
        max_sources=8 if family == "feeds" else 2,
    )
    capture_due_memory(scratch)

    # Parallel families skip poll_once — apply throttle here so UNITS_PER_TICK
    # can step back up. ATS batch / Built In wall-clock must not count as
    # tick_overrun (see poll_adaptive.family_throttle_inputs).
    if not dry_run and results:
        try:
            from poll_adaptive import (
                apply_network_throttle,
                family_throttle_inputs,
                summarize_tick_errors,
            )

            sample_ms, latencies = family_throttle_inputs(family, results)
            errs = summarize_tick_errors(results)
            wake_s = float(FAMILY_WAKE_S.get(family, 30.0))
            apply_network_throttle(
                scratch,
                tick_ms=sample_ms,
                tick_interval_s=wake_s,
                latency_samples=latencies,
                http_429=errs["http_429"],
                http_503=errs["http_503"],
                connect_errors=errs["connect"],
            )
        except Exception:
            pass
    if not dry_run and family == "ats":
        try:
            from poll_adaptive import apply_coverage_adaptation
            from poll_units import clear_stale_night_quiet_meta

            clear_stale_night_quiet_meta(scratch)
            apply_coverage_adaptation(scratch, now=now)
        except Exception:
            pass

    def _persist(state: dict[str, Any]) -> None:
        apply_due_memory(state)
        _apply_scratch_state(state, scratch)

    try:
        _with_state_lock(state_path, save=True, defer_save=True, fn=_persist)
    except OSError as exc:
        if _is_lock_contention(exc):
            print(
                f"continuous_poll: {family} last_checked kept in memory "
                f"(persist failed): {exc}",
                flush=True,
            )
        else:
            raise
    if not dry_run:
        _emit_family_tick_metrics(
            family,
            tick_ms=int((time.monotonic() - t0) * 1000),
            results=results,
        )
        try:
            from poll_log import maybe_write_daily_rollup

            maybe_write_daily_rollup(now)
        except Exception:
            pass
    return results


def family_loop(
    family: str,
    stop: threading.Event,
    *,
    state_path: Path | None = None,
    merge_q: queue.Queue | None = None,
    dry_run: bool = False,
    force_enabled: bool = False,
) -> None:
    wake = float(FAMILY_WAKE_S.get(family, 30.0))
    print(f"continuous_poll: family {family} wake={wake:.0f}s", flush=True)
    while not stop.is_set():
        t0 = time.monotonic()
        try:
            # Clear orphaned pause before deciding vip_only (family loops
            # never hit poll_once's heal path when parallel mode is on).
            try:
                heal_stale_discovery_pause()
            except Exception:
                pass
            vip_only = bool(discovery_blocks_poll())
            # Fetch families keep running during Discover. Merge writer already
            # yields on pause_active — pausing scouts/feeds here starved LinkedIn
            # /Indeed/RemoteOK after midday when Discover left pause set.
            # vip_only still narrows ATS to VIP boards only (merge contention).
            family_tick(
                family,
                state_path=state_path,
                merge_q=merge_q,
                dry_run=dry_run,
                force_enabled=force_enabled,
                vip_only=vip_only,
            )
        except Exception as exc:
            print(f"continuous_poll: {family} tick error: {exc}", flush=True)
            if not dry_run:
                _emit_family_tick_metrics(
                    family,
                    tick_ms=int((time.monotonic() - t0) * 1000),
                    results=[],
                    error=str(exc),
                )
        elapsed = time.monotonic() - t0
        stop.wait(max(5.0, wake - elapsed) if elapsed < wake else 5.0)


def merge_writer_loop(
    merge_q: queue.Queue,
    stop: threading.Event,
    *,
    state_path: Path | None = None,
) -> None:
    print("continuous_poll: merge writer started (single jobs.db owner)", flush=True)
    consume_merge_queue(merge_q, block_on_discover=True, stop=stop, state_path=state_path)


class PollWorkerBundle:
    """In-process family threads + one merge writer. One supervisor poll child."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.merge_q: queue.Queue = queue.Queue()
        self.threads: list[threading.Thread] = []
        self._state_path: Path | None = None

    def start(
        self,
        *,
        state_path: Path | None = None,
        dry_run: bool = False,
        force_enabled: bool = False,
        families: tuple[str, ...] | None = None,
    ) -> None:
        self._state_path = state_path
        writer = threading.Thread(
            target=merge_writer_loop,
            args=(self.merge_q, self.stop),
            kwargs={"state_path": state_path},
            name="poll-merge",
            daemon=True,
        )
        writer.start()
        self.threads.append(writer)
        for family in families or SOURCE_FAMILIES:
            th = threading.Thread(
                target=family_loop,
                args=(family, self.stop),
                kwargs={
                    "state_path": state_path,
                    "merge_q": self.merge_q,
                    "dry_run": dry_run,
                    "force_enabled": force_enabled,
                },
                name=f"poll-{family}",
                daemon=True,
            )
            th.start()
            self.threads.append(th)

    def shutdown(self, timeout: float = 8.0) -> None:
        self.stop.set()
        self.merge_q.put(_MERGE_SENTINEL)
        deadline = time.monotonic() + timeout
        for th in self.threads:
            remain = max(0.1, deadline - time.monotonic())
            th.join(timeout=remain)
        try:
            flush_state(self._state_path, force=True)
            flush_all_states(force=True)
        except Exception as exc:
            print(f"continuous_poll: shutdown state flush failed: {exc}", flush=True)


def poll_once(
    *,
    dry_run: bool = False,
    max_sources: int = 1,
    state_path: Path | None = None,
    force_enabled: bool = False,
) -> list[RunResult]:
    """Select due work and fetch families in parallel; one merge writer."""
    tick_start = time.monotonic()
    if not force_enabled and not continuous_poll_enabled() and not dry_run:
        print(
            "continuous_poll: disabled "
            "(set JOBHUNTER_CONTINUOUS_POLL=1 or pass --force)",
            flush=True,
        )
        return []

    discover_status = discovery_blocks_poll()
    if discover_status == "pause_active":
        if heal_stale_discovery_pause():
            discover_status = discovery_blocks_poll()
    vip_only = bool(discover_status)
    merge_now = not vip_only
    if discover_status:
        print(
            f"continuous_poll: Discover is {discover_status} — "
            "fetch VIP/Built In; merge writer paused",
            flush=True,
        )
        try:
            from poll_log import emit_metrics
            emit_metrics({
                "type": "yield",
                "discover_status": discover_status,
                "yield_mode": "merge_paused",
            })
        except Exception:
            pass

    results: list[RunResult] = []
    now = _now_utc()
    unit_limit = 0
    ats_tasks: list[tuple[str, str]] = []
    ats_deferred = 0
    throttle_row: dict[str, Any] | None = None
    merge_q: queue.Queue = queue.Queue()
    parallel = poll_parallel_enabled() and not dry_run
    skip = None if dry_run else prepare_skip_urls(force=False, allow_db=False)
    with state_lock(state_path) as state:
        from poll_units import ramp_limit, units_per_tick
        from poll_adaptive import (
            apply_network_throttle,
            prefer_hot_tier,
            summarize_tick_errors,
        )

        apply_due_memory(state)
        ensure_source_clocks(state, now)
        _ensure_units(state, now)
        enabled = enabled_poll_sources()
        unit_limit = ramp_limit(state, now) if not dry_run else units_per_tick()
        prefer_hot = prefer_hot_tier(state)
        family_work = {
            fam: select_family_work(
                fam,
                state,
                now,
                enabled=enabled,
                unit_limit=unit_limit,
                prefer_hot=prefer_hot,
                vip_only=vip_only,
            )
            for fam in SOURCE_FAMILIES
        }
        ats_tasks = list(family_work["ats"].get("ats_tasks") or [])
        ats_deferred = int(family_work["ats"].get("deferred") or 0)
        if not dry_run and ats_tasks:
            skip = prepare_skip_urls(force=False, allow_db=True)
        elif not dry_run and (family_work["feeds"].get("sources") or []):
            skip = prepare_skip_urls(
                force=False, allow_db=False, readonly=True,
            )

        def _run_fam(fam: str) -> list[dict[str, Any]]:
            work = family_work[fam]
            cap = 64 if fam == "ats" else max(1, int(max_sources))
            return run_family_work(
                fam,
                work,
                state,
                dry_run=dry_run,
                skip_urls=skip,
                now=now,
                merge=False,
                merge_q=merge_q if not dry_run else None,
                max_sources=cap,
            )

        if parallel:
            with ThreadPoolExecutor(max_workers=len(SOURCE_FAMILIES)) as pool:
                futs = [pool.submit(_run_fam, fam) for fam in SOURCE_FAMILIES]
                for fut in as_completed(futs):
                    results.extend(fut.result())
        else:
            for fam in SOURCE_FAMILIES:
                results.extend(_run_fam(fam))

        tick_ms = int((time.monotonic() - tick_start) * 1000)
        if not dry_run:
            errs = summarize_tick_errors(results)
            latencies = [
                float(r["latency_ms"])
                for r in results
                if isinstance(r, dict) and r.get("latency_ms") is not None
            ]
            throttle_row = apply_network_throttle(
                state,
                tick_ms=tick_ms,
                tick_interval_s=DEFAULT_TICK_S,
                latency_samples=latencies,
                http_429=errs["http_429"],
                http_503=errs["http_503"],
                connect_errors=errs["connect"],
            )
            try:
                from poll_adaptive import apply_coverage_adaptation
                from poll_units import clear_stale_night_quiet_meta

                clear_stale_night_quiet_meta(state)
                apply_coverage_adaptation(state, now=now)
            except Exception:
                pass

    if not dry_run:
        consume_merge_queue(merge_q, block_on_discover=True, state_path=state_path)
        try:
            from poll_log import maybe_write_daily_rollup

            maybe_write_daily_rollup(now)
        except Exception:
            pass

    tick_ms = int((time.monotonic() - tick_start) * 1000)
    relevant_new_total = sum(int(r.get("relevant_new") or 0) for r in results)
    try:
        from poll_log import emit_metrics
        row: dict[str, Any] = {
            "type": "tick",
            "tick_ms": tick_ms,
            "units_planned": unit_limit,
            "units_run": len(ats_tasks),
            "units_deferred_bucket": ats_deferred,
            "units_scheduled": len(results),
            "units_completed": sum(1 for r in results if r.get("ok")),
            "discover_yielded": False,
            "discover_merge_paused": bool(discover_status),
            "parallel": bool(parallel),
            "families": [r.get("family") for r in results if r.get("family")],
            "relevant_new_total": relevant_new_total,
            "relevant_new": relevant_new_total,
        }
        if throttle_row:
            row["units_per_tick"] = int(throttle_row.get("units_per_tick") or unit_limit)
            row["throttle_reason"] = throttle_row.get("reason")
            row["prefer_hot"] = bool(throttle_row.get("prefer_hot"))
        emit_metrics(row)
    except Exception:
        pass
    return results


def run_loop(
    *,
    tick_s: float = 10.0,
    max_sources_per_tick: int = 0,
    state_path: Path | None = None,
    once: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> None:
    singleton = None
    if not dry_run:
        from jobhunter.poll_singleton import acquire_poll_singleton, live_poll_holder

        singleton = acquire_poll_singleton()
        if singleton is None:
            other = live_poll_holder()
            pid_s = other if isinstance(other, int) and other > 0 else "?"
            print(
                f"continuous_poll: already running (pid={pid_s}) — exiting",
                flush=True,
            )
            return
    try:
        _run_loop_body(
            tick_s=tick_s,
            max_sources_per_tick=max_sources_per_tick,
            state_path=state_path,
            once=once,
            dry_run=dry_run,
            force=force,
        )
    finally:
        if singleton is not None:
            singleton.release()


def _run_loop_body(
    *,
    tick_s: float,
    max_sources_per_tick: int,
    state_path: Path | None,
    once: bool,
    dry_run: bool,
    force: bool,
) -> None:
    if not force and not continuous_poll_enabled() and not dry_run:
        raise SystemExit(
            "continuous_poll refused: set JOBHUNTER_CONTINUOUS_POLL=1 "
            "or pass --force (opt-in; keeps OmniDex quit behavior clear)"
        )
    os.environ.setdefault("PYTHONUTF8", "1")
    if not dry_run:
        # Real poll only. Tests that import consume_merge_queue must not prune.
        os.environ["JOBHUNTER_LISTING_RETENTION"] = "1"
    parallel = poll_parallel_enabled() and not once and not dry_run
    from poll_units import SCOUT_LEAN_HOURS_OLD, scout_results_per_term
    print(
        f"continuous_poll: start tick={tick_s}s "
        f"sources/tick={max_sources_per_tick} "
        f"scout={'on' if continuous_poll_scout_enabled() else 'off'} "
        f"india={'on' if load_discover_india() else 'off'} "
        f"parallel={int(parallel)} families={','.join(SOURCE_FAMILIES)} "
        f"builtin_pages={BUILTIN_POLL_MAX_PAGES} builtin_days_floor={BUILTIN_POLL_DAYS_FLOOR} "
        f"scout_results={scout_results_per_term()} scout_hours={SCOUT_LEAN_HOURS_OLD} "
        f"state={state_path or STATE_FILE}",
        flush=True,
    )
    if not dry_run:
        with state_lock(state_path) as state:
            healed = heal_poisoned_source_intervals(state)
            if healed:
                print(
                    "continuous_poll: healed source intervals "
                    + ",".join(healed),
                    flush=True,
                )
            synced = sync_coverage_platform_source_intervals(state)
            if synced:
                print(
                    "continuous_poll: synced coverage source intervals "
                    + ",".join(synced),
                    flush=True,
                )
    if once or dry_run or not parallel:
        while True:
            try:
                from jobhunter import roles as _jh_roles

                os.environ.setdefault("JOBHUNTER_ROLE", "poll")
                _jh_roles.write_heartbeat("poll")
            except Exception:
                pass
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
        return

    bundle = PollWorkerBundle()
    prev_sigterm = None
    if threading.current_thread() is threading.main_thread() and hasattr(signal, "SIGTERM"):
        def _on_sigterm(_signum: int, _frame: Any) -> None:
            bundle.stop.set()

        try:
            prev_sigterm = signal.signal(signal.SIGTERM, _on_sigterm)
        except Exception:
            prev_sigterm = None
    bundle.start(state_path=state_path, dry_run=False, force_enabled=force)
    # Seed heartbeat immediately so dashboard start/status see a live poll PID
    # without waiting a full tick (parallel mode waits tick_s before the loop body).
    try:
        from jobhunter import roles as _jh_roles

        os.environ.setdefault("JOBHUNTER_ROLE", "poll")
        _jh_roles.write_heartbeat("poll")
    except Exception:
        pass
    try:
        while not bundle.stop.wait(max(5.0, float(tick_s))):
            try:
                flush_state(state_path, force=False)
            except Exception as exc:
                print(f"continuous_poll: periodic state flush failed: {exc}", flush=True)
            try:
                from jobhunter import roles as _jh_roles

                os.environ.setdefault("JOBHUNTER_ROLE", "poll")
                _jh_roles.write_heartbeat("poll")
            except Exception:
                pass
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        bundle.shutdown()
        if prev_sigterm is not None and threading.current_thread() is threading.main_thread():
            try:
                signal.signal(signal.SIGTERM, prev_sigterm)
            except Exception:
                pass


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
        with state_lock(args.state) as state:
            healed = heal_poisoned_source_intervals(state)
            if healed:
                print(f"healed_source_intervals={','.join(healed)}")
            enabled = enabled_poll_sources()
            due = due_sources(state, enabled=enabled)
            print(f"enabled={len(enabled)} due={len(due)}")
            print(f"JOBHUNTER_CONTINUOUS_POLL={int(continuous_poll_enabled())}")
            print(f"scout={int(continuous_poll_scout_enabled())} india={int(load_discover_india())}")
            try:
                from poll_units import (
                    NIGHT_INTERVAL_MULTIPLIER,
                    NIGHT_QUIET_END_HOUR,
                    NIGHT_QUIET_START_HOUR,
                    in_night_quiet_hours,
                    night_interval_multiplier,
                    poll_tz,
                )
                from poll_units import night_quiet_enabled

                quiet = in_night_quiet_hours()
                nq_on = night_quiet_enabled()
                print(
                    f"night_quiet={int(quiet)} enabled={int(nq_on)} "
                    f"tz={poll_tz().key} "
                    f"window={NIGHT_QUIET_START_HOUR:02d}:00-{NIGHT_QUIET_END_HOUR:02d}:00 "
                    f"mult={night_interval_multiplier():.2f}"
                )
                if not nq_on:
                    print("  (JOBHUNTER_NIGHT_QUIET default OFF — daytime cadence overnight)")
                elif not quiet:
                    print(f"  (day rates active; night mult={NIGHT_INTERVAL_MULTIPLIER})")
            except Exception as exc:
                print(f"night_quiet=? ({exc})")
            for sid in enabled:
                rec = (state.get("sources") or {}).get(sid) or {}
                last = rec.get("last_checked_at") or "never"
                stored = _stored_interval_s(rec)
                default_s = int(DEFAULT_INTERVALS_S.get(sid, 0))
                interval_s = stored if stored is not None else default_s
                flag = "DUE" if sid in due else "ok"
                print(
                    f"  [{flag}] {sid:18} every {interval_s // 60:4}m  "
                    f"last={last}  bucket={SOURCE_BUCKET.get(sid)}  "
                    f"interval_s={interval_s} failed={int(rec.get('consecutive_failed') or 0)}"
                )
        # ATS units: source-level last= is stamped on batch; also summarize
        # never-checked unit rows so operators see drain progress.
        try:
            units = state.get("units") or {}
            if isinstance(units, dict) and units:
                never_n = sum(
                    1 for rec in units.values()
                    if isinstance(rec, dict) and not rec.get("last_checked_at")
                )
                checked_n = len(units) - never_n
                print(f"ats_units total={len(units)} checked={checked_n} never={never_n}")
        except Exception as exc:
            print(f"ats_units=? ({exc})")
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
