"""Async JD token search — never used by GET /api/jobs list hot path."""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any


def _merge_ranked_ids(ranked: list[str], existing: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for jid in ranked + existing:
        if jid and jid not in seen:
            seen.add(jid)
            out.append(jid)
    return out


def search_jobs_jd_tokens(
    tokens: list[str],
    *,
    jobs: list[dict] | None = None,
    load_jobs: Callable[[], dict] | None = None,
    load_raw_description: Callable[[dict], tuple[str, str]] | None = None,
    timeout_s: float = 2.5,
    limit: int = 8000,
) -> dict[str, list[str]]:
    """Grep jd_full (preview fallback) for tokens — one pass, timed.

    When bm25s is available, merges BM25-ranked job ids (from title/company/
    preview index) ahead of substring grep hits per token.

    Returns ``{token: [job_id, ...]}``. Used by GET /api/jobs/search only —
    never call from the slim /api/jobs list path.
    """
    cleaned: list[str] = []
    for raw in tokens or []:
        for part in re.split(r"[\s,]+", str(raw or "").lower()):
            part = part.strip()
            if part and part not in cleaned:
                cleaned.append(part)
            if len(cleaned) >= 16:
                break
        if len(cleaned) >= 16:
            break
    hits: dict[str, list[str]] = {t: [] for t in cleaned}
    if not cleaned:
        return hits
    if jobs is None:
        if load_jobs is None:
            raise ValueError("jobs or load_jobs required")
        jobs = load_jobs().get("jobs", [])
    if load_raw_description is None:
        raise ValueError("load_raw_description required")

    start = time.monotonic()
    try:
        timeout = float(timeout_s)
    except (TypeError, ValueError):
        timeout = 2.5

    bm25_ranked: list[str] = []
    try:
        from jd_index import rebuild_index, search as bm25_search

        rebuild_index(jobs)
        if time.monotonic() - start <= timeout:
            bm25_ranked = bm25_search(
                " ".join(cleaned), top_k=min(200, max(10, len(jobs)))
            )
    except Exception:
        bm25_ranked = []

    scanned = 0
    try:
        max_scan = max(1, int(limit))
    except (TypeError, ValueError):
        max_scan = 8000
    grep_hits: dict[str, list[str]] = {t: [] for t in cleaned}
    for job in jobs:
        if scanned >= max_scan:
            break
        if time.monotonic() - start > timeout:
            break
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        raw, _source = load_raw_description(job)
        scanned += 1
        if not raw:
            continue
        text = raw.lower()
        for tok in cleaned:
            if tok in text:
                grep_hits[tok].append(jid)

    for tok in cleaned:
        grep_set = set(grep_hits[tok])
        token_ranked = [jid for jid in bm25_ranked if jid in grep_set]
        hits[tok] = _merge_ranked_ids(token_ranked, grep_hits[tok])
    return hits


# Typing hint for callers that wire server loaders.
AnyJob = dict[str, Any]
