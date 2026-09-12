#!/usr/bin/env python3
"""Shared incremental-scrape helpers: mid-scrape skip + safe early-stop.

Early-stop is only safe for feeds proven newest-first (date-sorted or
cursor-of-latest). Relevance-ranked search must never early-stop on
all-known pages — newer postings can rank deep.
"""
from __future__ import annotations

import hashlib
from typing import Iterable

from known_job_urls import listing_is_known

# Match Adzuna: one mixed/stale page should not abort; two consecutive
# all-known (or empty) pages under date order is enough.
DEFAULT_CONSECUTIVE_NO_NEW_STOP = 2


def listings_fingerprint(ids: Iterable[str | int | None]) -> str:
    """Stable short hash of a board's listing id set (order-independent)."""
    norm = sorted({str(x).strip().lower() for x in ids if x is not None and str(x).strip()})
    digest = hashlib.sha256("\n".join(norm).encode("utf-8")).hexdigest()
    return digest[:32]


def partition_fresh(
    rows: list[dict],
    known: set[str] | None,
) -> tuple[list[dict], int]:
    """Split rows into (fresh, skipped_known_count)."""
    if not known:
        return list(rows or []), 0
    fresh: list[dict] = []
    skipped = 0
    for row in rows or []:
        if listing_is_known(row, known):
            skipped += 1
            continue
        fresh.append(row)
    return fresh, skipped


def update_no_new_streak(streak: int, *, page_had_fresh: bool) -> int:
    """Reset streak when a page adds unknowns; else increment."""
    if page_had_fresh:
        return 0
    return streak + 1


def should_early_stop_no_new(
    streak: int,
    *,
    threshold: int = DEFAULT_CONSECUTIVE_NO_NEW_STOP,
) -> bool:
    """True after ``threshold`` consecutive pages with no fresh URLs."""
    return threshold > 0 and streak >= threshold
