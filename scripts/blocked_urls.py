#!/usr/bin/env python3
"""Durable blocklist of apply/job URLs the user deleted from the dashboard.

Soft-delete keeps jobs in jobs.json with status=deleted; Empty Deleted
removes full rows but leaves URL/id tombstones here so discovery never
re-adds the same listing (write_discovered_jobs / dedup_listings skip
these keys).

Format (blocked_urls.json):
  {
    "urls": ["https://normalized...", ...],
    "ids": ["job-id", ...],
    "tombstones": [{"id", "company", "title", "url"}, ...],
    "updated_at": "..."
  }
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from jobhunter.platform.lock import (  # noqa: E402
    LOCK_EX,
    LOCK_UN,
    _ensure_lock_byte,
    flock,
    try_flock,
)

from apply_urls import normalize_url
from posting_identity import ats_org_key, company_org_key, posting_identity_for_url
from text_normalize import normalize_title
from urllib.parse import urlparse, urlunparse
BLOCKED_URLS_FILE = ROOT / "blocked_urls.json"
LOCK_FILE = BLOCKED_URLS_FILE.with_suffix(".json.lock")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# When True, ``urls`` holds final skip keys (from merge); load must not re-expand.
URLS_KEYS_EXPANDED = "urls_keys_expanded"
# When True, ``identity_keys`` holds final (org, title) pairs from tombstones.
IDENTITY_KEYS_EXPANDED = "identity_keys_expanded"


def _empty() -> dict:
    return {
        "urls": [],
        "ids": [],
        "tombstones": [],
        "updated_at": None,
        URLS_KEYS_EXPANDED: True,
        IDENTITY_KEYS_EXPANDED: True,
        "identity_keys": [],
    }


def _indeed_host(host: str) -> bool:
    h = (host or "").lower()
    if h.startswith("www."):
        h = h[4:]
    return h == "indeed.com" or h.endswith(".indeed.com")


# Query params that identify a single posting (keep in path-only keys).
# Stripping these to a bare ``/jobs`` / ``/viewjob`` path tombstones every
# listing on that board after one delete (Flexon ``job=``, Indeed ``jk=``).
_IDENTITY_QUERY_KEYS = frozenset({
    "jk",
    "job",
    "jobid",
    "job_id",
    "gh_jid",
    "requisitionid",
    "requisition_id",
    "postingid",
    "posting_id",
})

# Tracking / analytics noise — safe to drop when building path-only keys.
_TRACKING_QUERY_KEYS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term",
    "gh_src", "source", "ref", "referrer", "spread", "vs", "ss", "si",
    "mc_cid", "mc_eid", "fbclid", "gclid",
})

# Path tails where job identity usually lives in the querystring (not the path).
# A bare key ending in one of these (no query) is poison after a single delete.
_QUERY_BOARD_PATH_TAILS = frozenset({
    "jobs", "job", "viewjob", "search", "apply", "openings", "positions",
})


def _path_only_key(url: str) -> str:
    """Scheme+host+path (+ identity query) — catches the same posting when
    tracking query params (gh_src, etc.) differ between scrapes.

    Indeed job identity lives in ``jk=`` (path is always ``/viewjob``). Flexon
    (and similar boards) use ``?job=<id>`` on a shared ``/jobs`` path. Emitting
    a bare path key would tombstone *every* listing after a single delete —
    keep identity query params, and never emit a bare query-board path when
    identity is missing.
    """
    from urllib.parse import parse_qs, urlencode

    key = normalize_url(url) or (url or "").strip()
    if not key:
        return ""
    try:
        p = urlparse(key)
    except ValueError:
        return key.split("?", 1)[0].rstrip("/")
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = (p.path or "").rstrip("/")
    scheme = (p.scheme or "https").lower()
    qs = parse_qs(p.query or "", keep_blank_values=False)

    # Drop tracking noise; keep the rest for identity decisions.
    kept: dict[str, list[str]] = {}
    for raw_k, vals in qs.items():
        if raw_k.lower() in _TRACKING_QUERY_KEYS:
            continue
        kept[raw_k] = vals

    identity: dict[str, str] = {}
    for raw_k, vals in kept.items():
        if raw_k.lower() in _IDENTITY_QUERY_KEYS and vals and vals[0]:
            # Prefer canonical lower-case names for stable keys.
            canon = raw_k.lower()
            if canon == "jobid":
                canon = "job"
            identity[canon] = vals[0]

    if _indeed_host(host):
        jk = identity.get("jk")
        if not jk:
            # Bare /viewjob with no jk is not a stable identity — skip.
            return ""
        query = urlencode({"jk": jk})
        return urlunparse((scheme, host, path, "", query, ""))

    if identity:
        # Stable order for identity keys.
        query = urlencode({k: identity[k] for k in sorted(identity)})
        return urlunparse((scheme, host, path, "", query, ""))

    if kept:
        # Unknown non-tracking query — keep it rather than emit a bare path
        # that could poison a whole board.
        flat = {k: vals[0] for k, vals in kept.items() if vals}
        query = urlencode({k: flat[k] for k in sorted(flat)})
        return urlunparse((scheme, host, path, "", query, ""))

    # No useful query left. Only skip when the *entire* path is a board-list
    # segment (``/jobs``) — never skip real posting paths that merely end in
    # ``/apply`` (Amazon, Workable, Breezy, …).
    segments = [s for s in path.split("/") if s]
    if (
        len(segments) == 1
        and segments[0].lower() in _QUERY_BOARD_PATH_TAILS
    ):
        return ""
    return urlunparse((scheme, host, path, "", "", ""))


@lru_cache(maxsize=131072)
def _block_keys_for_url_tuple(url: str) -> tuple[str, ...]:
    """Cached key expansion; URL-only input is safe to memoize in-process."""
    keys: list[str] = []
    n = normalize_url(url) or (url or "").strip()
    if n:
        keys.append(n)
    po = _path_only_key(url)
    if po and po not in keys:
        keys.append(po)
    posting, _org = posting_identity_for_url(url)
    if posting:
        posting_key_token = f"posting:{posting}"
        if posting_key_token not in keys:
            keys.append(posting_key_token)
    return tuple(keys)


def clear_block_keys_for_url_cache() -> None:
    _block_keys_for_url_tuple.cache_clear()


def block_keys_for_url(url: str) -> list[str]:
    """Normalized keys that should all match this apply/job URL.

    Includes a host-agnostic ``posting:<key>`` token for supported ATS URLs so
    Greenhouse ``boards`` vs ``job-boards`` (same numeric id) share one tombstone.
    """
    return list(_block_keys_for_url_tuple(url or ""))


def _normalize_blocked_doc(raw: dict) -> dict:
    urls = raw.get("urls") or []
    ids = raw.get("ids") or []
    tombs = raw.get("tombstones") or []
    slim = []
    for t in tombs:
        if isinstance(t, dict) and (t.get("id") or t.get("url")):
            slim.append({
                "id": t.get("id"),
                "company": t.get("company"),
                "title": t.get("title"),
                "url": t.get("url"),
            })
    return {
        "urls": [u for u in urls if isinstance(u, str) and u],
        "ids": [i for i in ids if isinstance(i, str) and i],
        "tombstones": slim,
        "updated_at": raw.get("updated_at"),
        URLS_KEYS_EXPANDED: bool(raw.get(URLS_KEYS_EXPANDED)),
        IDENTITY_KEYS_EXPANDED: bool(raw.get(IDENTITY_KEYS_EXPANDED)),
        "identity_keys": _normalize_identity_keys_list(raw.get("identity_keys")),
    }


def _clone_blocked_doc(data: dict) -> dict:
    """Shallow copy so lock holders can mutate without poisoning the doc cache."""
    return {
        "urls": list(data.get("urls") or []),
        "ids": list(data.get("ids") or []),
        "tombstones": [dict(t) for t in (data.get("tombstones") or [])],
        "updated_at": data.get("updated_at"),
        URLS_KEYS_EXPANDED: bool(data.get(URLS_KEYS_EXPANDED)),
        IDENTITY_KEYS_EXPANDED: bool(data.get(IDENTITY_KEYS_EXPANDED)),
        "identity_keys": list(data.get("identity_keys") or []),
    }


# (blocked_urls.json mtime, normalized document). Cleared with URL-set cache.
_BLOCKED_DOC_CACHE: tuple[float, dict] | None = None


def _read_unlocked_from_disk() -> dict:
    if not BLOCKED_URLS_FILE.exists():
        return _empty()
    try:
        raw = json.loads(BLOCKED_URLS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return _empty()
    if not isinstance(raw, dict):
        return _empty()
    return _normalize_blocked_doc(raw)


def _read_unlocked() -> dict:
    global _BLOCKED_DOC_CACHE
    mtime = _blocked_urls_mtime()
    if _BLOCKED_DOC_CACHE is not None and _BLOCKED_DOC_CACHE[0] == mtime:
        return _clone_blocked_doc(_BLOCKED_DOC_CACHE[1])
    data = _read_unlocked_from_disk()
    _BLOCKED_DOC_CACHE = (mtime, data)
    return _clone_blocked_doc(data)


def _write_blocked_atomic(data: dict) -> None:
    """Write via temp file + os.replace so readers never see a truncated
    blocked_urls.json (a plain write_text truncates in place; a crash
    mid-write would leave an unparseable file behind)."""
    tmp = BLOCKED_URLS_FILE.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        os.replace(tmp, BLOCKED_URLS_FILE)
        clear_blocked_url_set_cache()
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _is_poison_indeed_viewjob_key(key: str) -> bool:
    """True for legacy bare ``…/viewjob`` keys that matched every Indeed job."""
    if not key or "?" in key:
        return False
    try:
        p = urlparse(key)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    path = (p.path or "").rstrip("/")
    segments = [s for s in path.split("/") if s]
    return _indeed_host(host) and len(segments) == 1 and segments[0].lower() == "viewjob"


def _is_poison_bare_query_board_key(key: str) -> bool:
    """True for bare board-list paths that tombstone a whole query-id board.

    Only flags paths whose *entire* path is one board-list segment
    (``/jobs``, ``/viewjob``, ``/search``). URLs like
    ``…/jobs/12345/apply`` or Breezy ``…/p/<id>/apply`` are real posting
    identities and must not be purged.
    """
    if not key or "?" in key or str(key).startswith("posting:"):
        return False
    if _is_poison_indeed_viewjob_key(key):
        return True
    try:
        p = urlparse(key)
    except ValueError:
        return False
    path = (p.path or "").rstrip("/")
    segments = [s for s in path.split("/") if s]
    if len(segments) != 1:
        return False
    return segments[0].lower() in _QUERY_BOARD_PATH_TAILS


# (blocked_urls.json mtime, expanded keys). Stale reads match load_blocked_url_set doc.
_BLOCKED_URL_SET_CACHE: tuple[float, frozenset[str]] | None = None
# One expanded set for the active qualify_listing_files pass (no re-read mid-loop).
_QUALIFY_PASS_BLOCKED: frozenset[str] | None = None


def _blocked_urls_mtime() -> float:
    try:
        return BLOCKED_URLS_FILE.stat().st_mtime if BLOCKED_URLS_FILE.exists() else 0.0
    except OSError:
        return 0.0


def clear_blocked_url_set_cache() -> None:
    global _BLOCKED_URL_SET_CACHE, _QUALIFY_PASS_BLOCKED, _BLOCKED_DOC_CACHE
    _BLOCKED_URL_SET_CACHE = None
    _QUALIFY_PASS_BLOCKED = None
    _BLOCKED_DOC_CACHE = None
    clear_block_keys_for_url_cache()


def _expand_blocked_url_keys_fast(data: dict) -> frozenset[str]:
    """Trust persisted ``urls`` as final keys (poison filter only)."""
    out: set[str] = set()
    for u in data.get("urls") or []:
        if u and not _is_poison_bare_query_board_key(u):
            out.add(u)
    return frozenset(out)


def _expand_blocked_url_keys_legacy(data: dict) -> frozenset[str]:
    out: set[str] = set()
    for u in data.get("urls") or []:
        for key in block_keys_for_url(u):
            if key and not _is_poison_bare_query_board_key(key):
                out.add(key)
    return frozenset(out)


def _expand_blocked_url_keys(data: dict) -> frozenset[str]:
    if data.get(URLS_KEYS_EXPANDED):
        return _expand_blocked_url_keys_fast(data)
    return _expand_blocked_url_keys_legacy(data)


def _fresh_blocked_url_set() -> frozenset[str]:
    return _expand_blocked_url_keys(_read_unlocked())


def load_blocked_url_set() -> set[str]:
    """Normalized URL keys currently blocked (read-only, no lock needed for
    discovery skip checks — stale reads only risk a brief re-add race that
    the next delete would re-block)."""
    global _BLOCKED_URL_SET_CACHE
    if _QUALIFY_PASS_BLOCKED is not None:
        return set(_QUALIFY_PASS_BLOCKED)
    mtime = _blocked_urls_mtime()
    if _BLOCKED_URL_SET_CACHE is not None and _BLOCKED_URL_SET_CACHE[0] == mtime:
        return set(_BLOCKED_URL_SET_CACHE[1])
    built = _fresh_blocked_url_set()
    _BLOCKED_URL_SET_CACHE = (mtime, built)
    return set(built)


def pin_qualify_blocked_url_set() -> set[str]:
    """Load blocked keys once at qualify start; reuse until ``unpin_qualify_blocked_url_set``."""
    global _QUALIFY_PASS_BLOCKED, _BLOCKED_URL_SET_CACHE
    mtime = _blocked_urls_mtime()
    if _BLOCKED_URL_SET_CACHE is not None and _BLOCKED_URL_SET_CACHE[0] == mtime:
        _QUALIFY_PASS_BLOCKED = _BLOCKED_URL_SET_CACHE[1]
    else:
        built = _fresh_blocked_url_set()
        _BLOCKED_URL_SET_CACHE = (mtime, built)
        _QUALIFY_PASS_BLOCKED = built
    return set(_QUALIFY_PASS_BLOCKED)


def unpin_qualify_blocked_url_set() -> None:
    global _QUALIFY_PASS_BLOCKED
    _QUALIFY_PASS_BLOCKED = None


def purge_poison_indeed_viewjob_keys() -> int:
    """Remove bare Indeed ``/viewjob`` poison keys from blocked_urls.json.

    Returns the number of URL entries removed. Safe no-op if none present.
    """
    return purge_poison_bare_query_board_keys()


def purge_poison_bare_query_board_keys() -> int:
    """Remove bare query-board path poison keys (Indeed /viewjob, Flexon /jobs, …).

    Returns the number of URL entries removed. Safe no-op if none present.
    """
    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        _ensure_lock_byte(lockfile)
        flock(lockfile, LOCK_EX)
        try:
            data = _read_unlocked()
            before = list(data.get("urls") or [])
            kept = [u for u in before if not _is_poison_bare_query_board_key(u)]
            removed = len(before) - len(kept)
            if removed:
                data["urls"] = kept
                data["updated_at"] = _now_iso()
                data[URLS_KEYS_EXPANDED] = True
                _write_blocked_atomic(data)
            return removed
        finally:
            flock(lockfile, LOCK_UN)


def load_blocked_id_set() -> set[str]:
    """Durable user-deleted job ids; discovery/recovery must not reuse them."""
    mtime = _blocked_urls_mtime()
    if _BLOCKED_DOC_CACHE is not None and _BLOCKED_DOC_CACHE[0] == mtime:
        return set(_BLOCKED_DOC_CACHE[1]["ids"])
    return set(_read_unlocked()["ids"])


def load_blocked_tombstones() -> list[dict]:
    """Slim {id, company, title, url} identity records for rematch."""
    tombs = _read_unlocked().get("tombstones") or []
    return [t for t in tombs if isinstance(t, dict)]


def listing_identity_key(rec: dict | None) -> tuple[str, str] | None:
    """company-org + exact title — same key ingest uses for silent rematch."""
    if not isinstance(rec, dict):
        return None
    org = ats_org_key(rec) or company_org_key(rec)
    title = normalize_title(rec.get("title"))
    if org and title:
        return (str(org), str(title))
    return None


def identity_keys_from_tombstones(tombs: list | None) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for tomb in tombs or []:
        key = listing_identity_key(tomb if isinstance(tomb, dict) else None)
        if key:
            keys.add(key)
    return keys


def _normalize_identity_keys_list(raw) -> list[list[str]]:
    if not isinstance(raw, list):
        return []
    out: list[list[str]] = []
    for row in raw:
        if isinstance(row, (list, tuple)) and len(row) >= 2:
            org, title = row[0], row[1]
            if org and title:
                out.append([str(org), str(title)])
    return out


def _identity_keys_set_from_stored(data: dict) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for row in data.get("identity_keys") or []:
        if isinstance(row, (list, tuple)) and len(row) >= 2:
            org, title = row[0], row[1]
            if org and title:
                out.add((str(org), str(title)))
    return out


def _refresh_stored_identity_keys(data: dict, *, force: bool = False) -> None:
    """Persist expanded tombstone identity keys on the blocked doc."""
    if (
        not force
        and data.get(IDENTITY_KEYS_EXPANDED)
        and data.get("identity_keys") is not None
    ):
        return
    tombs = [t for t in (data.get("tombstones") or []) if isinstance(t, dict)]
    keys = identity_keys_from_tombstones(tombs)
    data["identity_keys"] = [list(pair) for pair in sorted(keys)]
    data[IDENTITY_KEYS_EXPANDED] = True


def load_blocked_identity_keys() -> set[tuple[str, str]]:
    """(org, title) identity keys for ingest rematch — skips re-derive when stamped."""
    data = _read_unlocked()
    if data.get(IDENTITY_KEYS_EXPANDED):
        stored = _identity_keys_set_from_stored(data)
        if stored or not (data.get("tombstones") or []):
            return stored
    return identity_keys_from_tombstones(data.get("tombstones"))


def stamp_blocked_identity_keys_if_missing() -> bool:
    """One-shot stamp for deploy when tombstones exist but identity_keys were never stored."""
    if not BLOCKED_URLS_FILE.exists():
        return False
    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        _ensure_lock_byte(lockfile)
        flock(lockfile, LOCK_EX)
        try:
            data = _read_unlocked()
            if data.get(IDENTITY_KEYS_EXPANDED) and data.get("identity_keys") is not None:
                return False
            _refresh_stored_identity_keys(data, force=True)
            _write_blocked_atomic(data)
            return True
        finally:
            flock(lockfile, LOCK_UN)


def urls_from_job(job: dict | None) -> list[str]:
    """Collect every apply/job URL on a jobs.json entry."""
    if not isinstance(job, dict):
        return []
    found: list[str] = []
    for f in ("apply_url", "job_url", "source_url"):
        u = job.get(f)
        if u:
            found.append(str(u))
    for u in job.get("alternate_urls") or []:
        if u:
            found.append(str(u))
    return found


def _block_payload_for_job(
    job: dict | None, *, keep_tombstone: bool = True
) -> tuple[list[str], list[str], dict | None]:
    """Normalize one job into (url_keys, ids_to_block, optional tombstone)."""
    if not isinstance(job, dict):
        return [], [], None
    raw_urls = urls_from_job(job)
    job_id = job.get("id")
    job_id_s = str(job_id).strip() if job_id else ""
    ids: list[str] = []
    if job_id_s:
        ids.append(job_id_s)
    for eid in job.get("also_block_ids") or []:
        s = str(eid).strip()
        if s and s not in ids:
            ids.append(s)
    normed: list[str] = []
    for u in raw_urls:
        normed.extend(block_keys_for_url(u))
    seen: set[str] = set()
    uniq: list[str] = []
    for k in normed:
        if k and k not in seen:
            seen.add(k)
            uniq.append(k)
    normed = uniq
    if not normed and not ids:
        return [], [], None

    primary_url = str(
        job.get("apply_url") or job.get("job_url") or job.get("source_url") or ""
    )
    tomb = None
    if keep_tombstone:
        tomb = {
            "id": job_id_s or (ids[0] if ids else None),
            "company": job.get("company"),
            "title": job.get("title"),
            "url": primary_url or (normed[0] if normed else None),
        }
    return normed, ids, tomb


def _merge_block_payloads(
    data: dict,
    payloads: list[tuple[list[str], list[str] | str | None, dict | None]],
) -> list[str]:
    """Mutate blocklist `data` with many payloads; return all URL keys added."""
    url_set: set[str] = set()
    stored_expanded = bool(data.get(URLS_KEYS_EXPANDED))
    for u in data["urls"]:
        if stored_expanded:
            if u and not _is_poison_bare_query_board_key(u):
                url_set.add(u)
        else:
            url_set.update(block_keys_for_url(u))
    id_set = set(data["ids"])
    all_keys: list[str] = []
    new_tombs: list[dict] = []
    replace_ids: set[str] = set()
    replace_urls: set[str] = set()
    for normed, job_ids, tomb in payloads:
        for key in normed:
            url_set.add(key)
            all_keys.append(key)
        if isinstance(job_ids, str):
            job_ids = [job_ids] if job_ids else []
        for job_id in job_ids or []:
            s = str(job_id).strip()
            if s:
                id_set.add(s)
        if tomb:
            tid = tomb.get("id")
            turl = tomb.get("url")
            if tid:
                replace_ids.add(str(tid))
            if turl:
                replace_urls.add(str(turl))
            new_tombs.append(tomb)

    if new_tombs:
        base = [
            t for t in (data.get("tombstones") or [])
            if isinstance(t, dict)
            and not (
                (t.get("id") and str(t.get("id")) in replace_ids)
                or (t.get("url") and str(t.get("url")) in replace_urls)
            )
        ]
        uniq_tombs: list[dict] = []
        seen_ids: set[str] = set()
        seen_urls: set[str] = set()
        for tomb in new_tombs:
            tid = str(tomb.get("id") or "")
            turl = str(tomb.get("url") or "")
            if tid and tid in seen_ids:
                continue
            if (not tid) and turl and turl in seen_urls:
                continue
            if tid:
                seen_ids.add(tid)
            if turl:
                seen_urls.add(turl)
            uniq_tombs.append(tomb)
        data["tombstones"] = base + uniq_tombs
    elif "tombstones" not in data:
        data["tombstones"] = []

    data["urls"] = sorted(url_set)
    data["ids"] = sorted(id_set)
    data["updated_at"] = _now_iso()
    data[URLS_KEYS_EXPANDED] = True
    if new_tombs or not data.get(IDENTITY_KEYS_EXPANDED):
        _refresh_stored_identity_keys(data, force=True)
    return all_keys


def block_deleted_job(job: dict | None, *, keep_tombstone: bool = True) -> list[str]:
    """Persist URLs (+ job id) so discovery never re-adds this listing.

    When keep_tombstone is True, also stores a slim {id, company, title, url}
    record for Empty Deleted / audit. Returns the normalized URL keys written.
    """
    return block_deleted_jobs_batch([job] if job is not None else [], keep_tombstone=keep_tombstone)


def block_deleted_jobs_batch(
    jobs: list | None, *, keep_tombstone: bool = True
) -> list[str]:
    """Persist URL/id tombstones for many jobs in a single lock + write.

    Soft-delete already blocks on each delete; Empty Deleted must still ensure
    tombstones exist before purging rows — but calling block_deleted_job once
    per job rewrites blocked_urls.json thousands of times (~minutes) and
    freezes the dashboard. One batch write keeps Empty Deleted snappy.
    """
    payloads: list[tuple[list[str], list[str], dict | None]] = []
    for job in jobs or []:
        payload = _block_payload_for_job(job, keep_tombstone=keep_tombstone)
        if payload[0] or payload[1]:
            payloads.append(payload)
    if not payloads:
        return []

    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        _ensure_lock_byte(lockfile)
        flock(lockfile, LOCK_EX)
        try:
            data = _read_unlocked()
            all_keys = _merge_block_payloads(data, payloads)
            _write_blocked_atomic(data)
            # Dedupe return while preserving order.
            seen: set[str] = set()
            out: list[str] = []
            for k in all_keys:
                if k not in seen:
                    seen.add(k)
                    out.append(k)
            return out
        finally:
            flock(lockfile, LOCK_UN)


def is_url_blocked(url: str, blocked: set[str] | None = None) -> bool:
    s = blocked if blocked is not None else load_blocked_url_set()
    return any(k in s for k in block_keys_for_url(url))


def _acquire_blocked_lock(lockfile, *, attempts: int = 90, delay: float = 1.0) -> None:
    """Exclusive lock with retry. Windows LK_LOCK's 10s wait raises EDEADLK."""
    _ensure_lock_byte(lockfile)
    for _ in range(max(1, attempts)):
        if try_flock(lockfile, exclusive=True):
            return
        time.sleep(delay)
    raise OSError("blocked_urls.json.lock busy after retry")


def _keys_and_id_for_unblock(job: dict | None) -> tuple[set[str], str | None]:
    raw_urls = urls_from_job(job)
    job_id = (job or {}).get("id") if isinstance(job, dict) else None
    remove_keys: set[str] = set()
    for u in raw_urls:
        remove_keys.update(k for k in block_keys_for_url(u) if k)
    if isinstance(job, dict):
        for f in ("apply_url", "job_url", "source_url"):
            u = job.get(f)
            if u:
                remove_keys.update(k for k in block_keys_for_url(str(u)) if k)
    return remove_keys, str(job_id) if job_id else None


def unblock_jobs_batch(jobs: list | None) -> dict:
    """Drop URL/id/tombstone identities for many restored listings in one lock."""
    payloads: list[tuple[set[str], str | None, tuple | None]] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        keys, job_id = _keys_and_id_for_unblock(job)
        if not keys and not job_id:
            continue
        payloads.append((keys, job_id, listing_identity_key(job)))
    if not payloads:
        return {"urls": [], "ids": [], "tombstones_removed": 0}

    remove_keys: set[str] = set()
    remove_ids: set[str] = set()
    idents: set[tuple] = set()
    for keys, job_id, ident in payloads:
        remove_keys |= keys
        if job_id:
            remove_ids.add(job_id)
        if ident:
            idents.add(ident)

    LOCK_FILE.touch(exist_ok=True)
    with open(LOCK_FILE, "r+") as lockfile:
        _acquire_blocked_lock(lockfile)
        try:
            data = _read_unlocked()
            url_set: set[str] = set()
            for u in data["urls"]:
                url_set.update(block_keys_for_url(u))
            removed_urls = sorted(url_set & remove_keys)
            url_set -= remove_keys
            id_set = set(data["ids"])
            removed_ids = sorted(id_set & remove_ids)
            id_set -= remove_ids
            tombs = list(data.get("tombstones") or [])
            keep_tombs = []
            tombs_removed = 0
            for t in tombs:
                if not isinstance(t, dict):
                    continue
                tid = t.get("id")
                turl = t.get("url") or ""
                tkeys = set(block_keys_for_url(turl)) if turl else set()
                drop = bool(
                    (tid and str(tid) in remove_ids)
                    or (tkeys & remove_keys)
                    or (listing_identity_key(t) in idents)
                )
                if drop:
                    tombs_removed += 1
                else:
                    keep_tombs.append(t)
            data["urls"] = sorted(url_set)
            data["ids"] = sorted(id_set)
            data["tombstones"] = keep_tombs
            data["updated_at"] = _now_iso()
            if tombs_removed or not data.get(IDENTITY_KEYS_EXPANDED):
                _refresh_stored_identity_keys(data, force=True)
            _write_blocked_atomic(data)
            return {
                "urls": removed_urls,
                "ids": removed_ids,
                "tombstones_removed": tombs_removed,
            }
        finally:
            flock(lockfile, LOCK_UN)


def unblock_job(job: dict | None) -> dict:
    """Remove a listing from the durable blocklist (soft-delete restore).

    Clears matching URL keys, job id, and tombstones (including same
    company+title identity so rediscovery cannot remint the restored role).
    Safe no-op if nothing matched. Returns
    {"urls": [...], "ids": [...], "tombstones_removed": N}.
    """
    if not isinstance(job, dict):
        return {"urls": [], "ids": [], "tombstones_removed": 0}
    return unblock_jobs_batch([job])
