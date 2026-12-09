#!/usr/bin/env python3
"""Persist per-board ATS fetch activity for COLD prioritization.

Tracks last fetch time, relevant hit counts, and consecutive zero-hit streaks
in ``logs/ats_board_activity.json`` (flock-protected writes).
"""
from __future__ import annotations

import atexit
import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from jobhunter.platform.lock import locked_file  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
ACTIVITY_FILE = LOGS / "ats_board_activity.json"
LOCK_FILE = ACTIVITY_FILE.with_suffix(".json.lock")

DEFAULT_BATCH_FLUSH_INTERVAL_S = 30.0

_PROCESS_LOCK = threading.Lock()
_CACHE: dict | None = None
_CACHE_MTIME: float | None = None
_CACHE_PATH: str | None = None
_BATCH_DEPTH = 0
_BATCH_FLUSH_INTERVAL_S = DEFAULT_BATCH_FLUSH_INTERVAL_S
_LAST_FLUSH_MONOTONIC = 0.0
# Pending ops keyed by str(ACTIVITY_FILE) -> {(plat, slug): [(kind, now_iso, val), ...]}
_PENDING: dict[str, dict[tuple[str, str], list[tuple[str, str, int | str]]]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_platform(platform: str) -> str:
    return (platform or "").strip().lower()


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def _empty_record() -> dict:
    return {
        "last_fetch_at": None,
        "last_relevant_count": 0,
        "last_ghost_at": None,
        "consecutive_zero_hits": 0,
        "listings_fingerprint": None,
        "listings_fingerprint_at": None,
    }


def _load_unlocked(*, force_reload: bool = False) -> dict:
    """Load activity JSON. Process cache avoids 1600 disk reads per ATS tick."""
    global _CACHE, _CACHE_MTIME, _CACHE_PATH
    path = ACTIVITY_FILE
    path_s = str(path)
    if not path.exists():
        _CACHE = {}
        _CACHE_MTIME = None
        _CACHE_PATH = path_s
        return _CACHE
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return _CACHE if _CACHE is not None and _CACHE_PATH == path_s else {}
    if (
        not force_reload
        and _CACHE is not None
        and _CACHE_PATH == path_s
        and _CACHE_MTIME == mtime
    ):
        return _CACHE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    _CACHE = data
    _CACHE_MTIME = mtime
    _CACHE_PATH = path_s
    return data


def _write_atomic(data: dict) -> None:
    ACTIVITY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ACTIVITY_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(tmp, ACTIVITY_FILE)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    _remember_cache(data)


def _remember_cache(data: dict) -> None:
    global _CACHE, _CACHE_MTIME, _CACHE_PATH
    _CACHE = data
    try:
        _CACHE_MTIME = ACTIVITY_FILE.stat().st_mtime
    except OSError:
        _CACHE_MTIME = None
    _CACHE_PATH = str(ACTIVITY_FILE)


def _board_key(platform: str, slug: str) -> tuple[str, str]:
    return _normalize_platform(platform), _normalize_slug(slug)


def _apply_op(prev: dict, op: tuple[str, str, int | str]) -> dict:
    kind, now, val = op
    if kind == "fetch":
        count = int(val)
        streak = int(prev.get("consecutive_zero_hits") or 0)
        if count == 0:
            streak += 1
            ghost_at = now
        else:
            streak = 0
            ghost_at = prev.get("last_ghost_at")
        return {
            "last_fetch_at": now,
            "last_relevant_count": count,
            "last_ghost_at": ghost_at,
            "consecutive_zero_hits": streak,
            "listings_fingerprint": prev.get("listings_fingerprint"),
            "listings_fingerprint_at": prev.get("listings_fingerprint_at"),
        }
    if kind == "fingerprint":
        rec = dict(prev)
        rec["listings_fingerprint"] = str(val)
        rec["listings_fingerprint_at"] = now
        return rec
    return dict(prev)


def _current_record_locked(plat: str, slug_n: str) -> dict:
    base = _load_unlocked().get(plat, {}).get(slug_n)
    rec = _empty_record()
    if isinstance(base, dict):
        rec.update(base)
    pending_ops = _PENDING.get(str(ACTIVITY_FILE), {}).get((plat, slug_n))
    if pending_ops:
        for op in pending_ops:
            rec = _apply_op(rec, op)
    return rec


def _flush_locked() -> int:
    """Merge pending ops for ACTIVITY_FILE onto disk under exclusive flock."""
    path_s = str(ACTIVITY_FILE)
    pending_boards = _PENDING.get(path_s)
    if not pending_boards:
        return 0

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with locked_file(LOCK_FILE, exclusive=True):
        data = _load_unlocked(force_reload=True)
        op_count = 0
        for (plat, slug_n), ops in pending_boards.items():
            plat_bucket = data.setdefault(plat, {})
            prev = plat_bucket.get(slug_n)
            rec = _empty_record()
            if isinstance(prev, dict):
                rec.update(prev)
            for op in ops:
                rec = _apply_op(rec, op)
                op_count += 1
            plat_bucket[slug_n] = rec
        _write_atomic(data)
    _PENDING.pop(path_s, None)
    return op_count


def flush_activity() -> int:
    """Flush any buffered board activity updates to disk atomically."""
    global _LAST_FLUSH_MONOTONIC
    with _PROCESS_LOCK:
        flushed = _flush_locked()
        if flushed:
            _LAST_FLUSH_MONOTONIC = time.monotonic()
        return flushed


def _atexit_flush() -> None:
    try:
        flush_activity()
    except OSError:
        pass


atexit.register(_atexit_flush)


@contextmanager
def batch_activity(
    flush_interval_s: float = DEFAULT_BATCH_FLUSH_INTERVAL_S,
) -> Iterator[None]:
    """Coalesce per-board activity updates into one atomic write on exit.

    While active, ``record_fetch`` and ``record_listings_fingerprint`` buffer
    per-board deltas in memory and flush atomically under ``flock`` either when
    ``flush_interval_s`` elapses (if > 0) or when the outermost batch exits.
    """
    global _BATCH_DEPTH, _BATCH_FLUSH_INTERVAL_S, _LAST_FLUSH_MONOTONIC
    with _PROCESS_LOCK:
        if _BATCH_DEPTH == 0:
            _BATCH_FLUSH_INTERVAL_S = max(0.0, float(flush_interval_s))
            _LAST_FLUSH_MONOTONIC = time.monotonic()
        _BATCH_DEPTH += 1
    try:
        yield
    finally:
        with _PROCESS_LOCK:
            _BATCH_DEPTH = max(0, _BATCH_DEPTH - 1)
            if _BATCH_DEPTH == 0:
                _flush_locked()
                _LAST_FLUSH_MONOTONIC = time.monotonic()


def _record_op(plat: str, slug_n: str, op: tuple[str, str, int | str]) -> dict:
    global _LAST_FLUSH_MONOTONIC
    with _PROCESS_LOCK:
        if _BATCH_DEPTH > 0:
            path_s = str(ACTIVITY_FILE)
            rec = _apply_op(_current_record_locked(plat, slug_n), op)
            _PENDING.setdefault(path_s, {}).setdefault((plat, slug_n), []).append(op)
            if (
                _BATCH_FLUSH_INTERVAL_S > 0
                and (time.monotonic() - _LAST_FLUSH_MONOTONIC) >= _BATCH_FLUSH_INTERVAL_S
            ):
                _flush_locked()
                _LAST_FLUSH_MONOTONIC = time.monotonic()
            return dict(rec)

        LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        with locked_file(LOCK_FILE, exclusive=True):
            data = _load_unlocked(force_reload=True)
            plat_bucket = data.setdefault(plat, {})
            prev = plat_bucket.get(slug_n)
            rec = _empty_record()
            if isinstance(prev, dict):
                rec.update(prev)
            rec = _apply_op(rec, op)
            plat_bucket[slug_n] = rec
            _write_atomic(data)
            return dict(rec)


def get_activity(platform: str, slug: str) -> dict:
    """Return activity record for (platform, slug), or defaults when missing."""
    plat, slug_n = _board_key(platform, slug)
    if not plat or not slug_n:
        return _empty_record()
    with _PROCESS_LOCK:
        return _current_record_locked(plat, slug_n)


def record_fetch(platform: str, slug: str, relevant_count: int) -> dict:
    """Record one board fetch outcome; returns updated activity record."""
    plat, slug_n = _board_key(platform, slug)
    if not plat or not slug_n:
        return _empty_record()

    now = _now_iso()
    count = max(0, int(relevant_count or 0))
    return _record_op(plat, slug_n, ("fetch", now, count))


def record_listings_fingerprint(platform: str, slug: str, fingerprint: str) -> dict:
    """Persist board listing-id fingerprint after a successful list fetch."""
    plat, slug_n = _board_key(platform, slug)
    fp = (fingerprint or "").strip().lower()
    if not plat or not slug_n or not fp:
        return _empty_record()

    now = _now_iso()
    return _record_op(plat, slug_n, ("fingerprint", now, fp))


def board_listings_unchanged(platform: str, slug: str, fingerprint: str) -> bool:
    """True when ``fingerprint`` matches the last recorded board listing set."""
    fp = (fingerprint or "").strip().lower()
    if not fp:
        return False
    rec = get_activity(platform, slug)
    prev = str(rec.get("listings_fingerprint") or "").strip().lower()
    return bool(prev and prev == fp)


def should_skip_cold(
    platform: str,
    slug: str,
    *,
    max_zero_hits: int = 3,
) -> bool:
    """True when board has ``max_zero_hits`` or more consecutive zero-hit fetches."""
    if max_zero_hits <= 0:
        return False
    rec = get_activity(platform, slug)
    return int(rec.get("consecutive_zero_hits") or 0) >= max_zero_hits
