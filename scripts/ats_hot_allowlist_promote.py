#!/usr/bin/env python3
"""Append-only HOT allowlist promotion when discovery yields relevant hits.

Never snapshots or rewrites the full registry into logs/ats_hot_allowlist.json.
Only appends missing (platform, slug) pairs found in listing URLs.
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
ALLOWLIST_FILE = LOGS / "ats_hot_allowlist.json"
LOCK_FILE = ALLOWLIST_FILE.with_suffix(".json.lock")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_ats as sa  # noqa: E402

_PROCESS_LOCK = threading.Lock()
_LOGGED_SLUGS: set[tuple[str, str]] = set()

_DEFAULT_NOTE = (
    "HOT allowlist (append-only). Baseline may be snapshotted by "
    "import_public_ats_slugs; hits promote additional slugs here."
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_slug(slug: str) -> str:
    return (slug or "").strip().lower().strip("/")


def promote_on_hit_enabled() -> bool:
    """True unless JOBHUNTER_ATS_PROMOTE_ON_HIT is explicitly off."""
    raw = (os.environ.get("JOBHUNTER_ATS_PROMOTE_ON_HIT") or "").strip().lower()
    if not raw:
        return True
    return raw not in ("0", "false", "no", "off")


def _load_allowlist_unlocked() -> dict:
    if not ALLOWLIST_FILE.exists():
        return {}
    try:
        data = json.loads(ALLOWLIST_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _slug_lists(data: dict) -> dict[str, list[str]]:
    slugs = data.get("slugs")
    if not isinstance(slugs, dict):
        slugs = {}
        data["slugs"] = slugs
    for ats in sa.SLUG_PATTERNS:
        rows = slugs.get(ats)
        if not isinstance(rows, list):
            slugs[ats] = []
    return slugs


def _write_allowlist_atomic(data: dict) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    tmp = ALLOWLIST_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, ALLOWLIST_FILE)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _extract_pairs_from_url(url: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if not url:
        return out
    for ats, pattern in sa.SLUG_PATTERNS.items():
        match = pattern.search(url)
        if match:
            slug = _normalize_slug(match.group(1))
            if slug:
                out.append((ats, slug))
    return out


def promote_slugs(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Promote many (ats, slug); return those newly added. Prefer single lock if possible."""
    if not pairs:
        return []

    added: list[tuple[str, str]] = []
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.touch(exist_ok=True)
    with _PROCESS_LOCK:
        with open(LOCK_FILE, "r+") as lockfile:
            fcntl.flock(lockfile, fcntl.LOCK_EX)
            try:
                data = _load_allowlist_unlocked()
                slugs = _slug_lists(data)
                existing_by_plat: dict[str, set[str]] = {
                    ats: {_normalize_slug(s) for s in slugs.get(ats, []) if s}
                    for ats in sa.SLUG_PATTERNS
                }
                for ats, slug in pairs:
                    platform = (ats or "").strip().lower()
                    normalized = _normalize_slug(slug)
                    if (
                        not platform
                        or not normalized
                        or platform not in sa.SLUG_PATTERNS
                    ):
                        continue
                    if normalized in existing_by_plat.get(platform, set()):
                        continue

                    if not data:
                        data = {
                            "created_at": _now_iso(),
                            "note": _DEFAULT_NOTE,
                        }
                        slugs = _slug_lists(data)
                    elif "created_at" not in data:
                        data["created_at"] = _now_iso()
                    data.setdefault("note", _DEFAULT_NOTE)

                    slugs.setdefault(platform, []).append(normalized)
                    existing_by_plat.setdefault(platform, set()).add(normalized)
                    added.append((platform, normalized))

                if added:
                    data["updated_at"] = _now_iso()
                    _write_allowlist_atomic(data)
                return added
            finally:
                fcntl.flock(lockfile, fcntl.LOCK_UN)


def promote_slug(ats: str, slug: str) -> bool:
    """Append ``slug`` under ``ats`` in the HOT allowlist if missing.

    Returns True when a new slug was added. Uses flock + atomic replace.
    Never rebuilds the allowlist from the full registry.
    """
    platform = (ats or "").strip().lower()
    normalized = _normalize_slug(slug)
    if not platform or not normalized or platform not in sa.SLUG_PATTERNS:
        return False

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.touch(exist_ok=True)
    with _PROCESS_LOCK:
        with open(LOCK_FILE, "r+") as lockfile:
            fcntl.flock(lockfile, fcntl.LOCK_EX)
            try:
                data = _load_allowlist_unlocked()
                slugs = _slug_lists(data)
                existing = {
                    _normalize_slug(s) for s in slugs.get(platform, []) if s
                }
                if normalized in existing:
                    return False

                if not data:
                    data = {
                        "created_at": _now_iso(),
                        "note": _DEFAULT_NOTE,
                    }
                    slugs = _slug_lists(data)
                elif "created_at" not in data:
                    data["created_at"] = _now_iso()
                data.setdefault("note", _DEFAULT_NOTE)

                slugs.setdefault(platform, []).append(normalized)
                data["updated_at"] = _now_iso()
                _write_allowlist_atomic(data)
                return True
            finally:
                fcntl.flock(lockfile, fcntl.LOCK_UN)


def promote_from_listing(item: dict) -> list[tuple[str, str]]:
    """Extract ATS slugs from listing URLs and promote each missing pair."""
    if not isinstance(item, dict):
        return []
    seen: set[tuple[str, str]] = set()
    added: list[tuple[str, str]] = []
    for field in ("apply_url", "job_url", "job_url_direct"):
        url = item.get(field) or ""
        for ats, slug in _extract_pairs_from_url(url):
            key = (ats, slug)
            if key in seen:
                continue
            seen.add(key)
            if promote_slug(ats, slug):
                added.append(key)
    return added


def log_promotions(pairs: list[tuple[str, str]]) -> None:
    """Log each promoted slug at most once per process."""
    for ats, slug in pairs:
        key = (ats, slug)
        if key in _LOGGED_SLUGS:
            continue
        _LOGGED_SLUGS.add(key)
        print(
            f"[ats-hot-promote] added {ats}/{slug} → {ALLOWLIST_FILE}",
            flush=True,
        )


def promote_listing_on_hit(item: dict) -> list[tuple[str, str]]:
    """Env-guarded promote + once-per-process logging."""
    if not promote_on_hit_enabled():
        return []
    added = promote_from_listing(item)
    if added:
        log_promotions(added)
    return added
