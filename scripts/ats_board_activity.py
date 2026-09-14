#!/usr/bin/env python3
"""Persist per-board ATS fetch activity for COLD prioritization.

Tracks last fetch time, relevant hit counts, and consecutive zero-hit streaks
in ``logs/ats_board_activity.json`` (flock-protected writes).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from jobhunter.platform.lock import locked_file  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
ACTIVITY_FILE = LOGS / "ats_board_activity.json"
LOCK_FILE = ACTIVITY_FILE.with_suffix(".json.lock")

_PROCESS_LOCK = threading.Lock()
_CACHE: dict | None = None
_CACHE_MTIME: float | None = None
_CACHE_PATH: str | None = None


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


def _load_unlocked() -> dict:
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
        _CACHE is not None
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
    LOGS.mkdir(parents=True, exist_ok=True)
    tmp = ACTIVITY_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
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


def get_activity(platform: str, slug: str) -> dict:
    """Return activity record for (platform, slug), or defaults when missing."""
    plat, slug_n = _board_key(platform, slug)
    if not plat or not slug_n:
        return _empty_record()
    rec = _load_unlocked().get(plat, {}).get(slug_n)
    if not isinstance(rec, dict):
        return _empty_record()
    out = _empty_record()
    out.update(rec)
    return out


def record_fetch(platform: str, slug: str, relevant_count: int) -> dict:
    """Record one board fetch outcome; returns updated activity record."""
    plat, slug_n = _board_key(platform, slug)
    if not plat or not slug_n:
        return _empty_record()

    now = _now_iso()
    count = max(0, int(relevant_count or 0))

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _PROCESS_LOCK:
        with locked_file(LOCK_FILE, exclusive=True):
            data = _load_unlocked()
            plat_bucket = data.setdefault(plat, {})
            prev = plat_bucket.get(slug_n)
            if not isinstance(prev, dict):
                prev = _empty_record()

            streak = int(prev.get("consecutive_zero_hits") or 0)
            if count == 0:
                streak += 1
                ghost_at = now
            else:
                streak = 0
                ghost_at = prev.get("last_ghost_at")

            rec = {
                "last_fetch_at": now,
                "last_relevant_count": count,
                "last_ghost_at": ghost_at,
                "consecutive_zero_hits": streak,
                "listings_fingerprint": prev.get("listings_fingerprint"),
                "listings_fingerprint_at": prev.get("listings_fingerprint_at"),
            }
            plat_bucket[slug_n] = rec
            _write_atomic(data)
            return dict(rec)

    return _empty_record()


def record_listings_fingerprint(platform: str, slug: str, fingerprint: str) -> dict:
    """Persist board listing-id fingerprint after a successful list fetch."""
    plat, slug_n = _board_key(platform, slug)
    fp = (fingerprint or "").strip().lower()
    if not plat or not slug_n or not fp:
        return _empty_record()

    now = _now_iso()
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _PROCESS_LOCK:
        with locked_file(LOCK_FILE, exclusive=True):
            data = _load_unlocked()
            plat_bucket = data.setdefault(plat, {})
            prev = plat_bucket.get(slug_n)
            if not isinstance(prev, dict):
                prev = _empty_record()
            rec = dict(prev)
            rec["listings_fingerprint"] = fp
            rec["listings_fingerprint_at"] = now
            plat_bucket[slug_n] = rec
            _write_atomic(data)
            return dict(rec)
    return _empty_record()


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
