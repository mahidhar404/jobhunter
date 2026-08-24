"""Shared posted-date extraction and job-field merge rules.

Exact ``datePosted`` (ld+json / schema.org) beats a relative
"Posted / Reposted N … ago" approximation. Approximate dates land in
``date_posted_fallback`` and render with ``~`` in the dashboard.

When the source page has no posting date at all, callers may fill
``date_posted_fallback`` from discovery time (``discovered_at`` /
``created_at``) via ``apply_discovered_posted_fallback`` so the list age
column is never blank. That remains weaker than a real listing date and
can still be upgraded when an exact/relative source date appears later.

Used by Built In scrape, LinkedIn HTTP resolve/backfill, discovery ingest,
and any other HTML source that embeds the same patterns.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_DATE_POSTED_RE = re.compile(r'"datePosted"\s*:\s*"([^"]+)"')
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
# Card/header chrome carries only a relative string ("Posted 2 Days Ago",
# "Posted Yesterday", "Reposted 3 Hours Ago"). Day-granular at best, and it
# drifts as the page ages, so it never overwrites a real "datePosted".
_RELATIVE_POSTED_RE = re.compile(
    r"(?:Re)?[Pp]osted\s+(?:(\d+)\+?\s*(minute|hour|day|week|month)s?\s*ago"
    r"|(today|yesterday))",
    re.IGNORECASE,
)
_RELATIVE_UNIT_DAYS = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30}


def day_from_timestamp(value) -> str | None:
    """YYYY-MM-DD from an ISO datetime string, date string, or ms/s epoch."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            ts = float(value)
            if ts > 1e12:  # ms epoch
                ts /= 1000.0
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if _ISO_DATE_RE.match(text):
        return text[:10]
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return None


def extract_date_posted(html: str) -> tuple[str | None, str | None]:
    """(exact, approximate) posted dates as YYYY-MM-DD; either may be None.

    ``exact`` comes from embedded schema.org JobPosting ``datePosted``.
    ``approximate`` is derived from a relative "Posted N Days Ago" string and
    is only meaningful when ``exact`` is None.
    """
    exact = None
    md = _DATE_POSTED_RE.search(html or "")
    if md:
        raw = md.group(1).strip()
        exact = raw[:10] if _ISO_DATE_RE.match(raw) else raw

    approx = None
    mr = _RELATIVE_POSTED_RE.search(html or "")
    if mr:
        if mr.group(3):
            days = 0 if mr.group(3).lower() == "today" else 1
        else:
            days = int(mr.group(1)) * _RELATIVE_UNIT_DAYS[mr.group(2).lower()]
        approx = (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()
    return exact, approx


def _is_discovered_fallback(job: dict) -> bool:
    """True when the only posted signal is discovery-day guess (upgradeable)."""
    return str(job.get("date_posted_source") or "").strip() == "discovered_at"


def apply_posted_dates(
    job: dict,
    exact: str | None,
    approx: str | None,
    *,
    source: str | None = None,
) -> bool:
    """Merge extracted dates onto ``job``. Exact beats approx; never weaken.

    - Exact fills ``date_posted`` when missing and clears fallback.
    - Approx fills ``date_posted_fallback`` when neither exact nor a
      *stronger* fallback is set. A ``discovered_at`` fallback may be
      replaced by a real site-relative date (still approx, better source).
    - Optional ``date_posted_source`` is set when a field is written.

    Returns True when the job dict was mutated.
    """
    if not isinstance(job, dict):
        return False
    exact_s = str(exact).strip() if exact else ""
    approx_s = str(approx).strip() if approx else ""
    changed = False

    if exact_s:
        if not str(job.get("date_posted") or "").strip():
            job["date_posted"] = exact_s
            # Exact wins — drop a weaker relative fallback if present.
            if job.get("date_posted_fallback"):
                job["date_posted_fallback"] = None
            changed = True
        if changed and source:
            job["date_posted_source"] = source
        return changed

    if approx_s:
        if str(job.get("date_posted") or "").strip():
            return False
        existing_fb = str(job.get("date_posted_fallback") or "").strip()
        if existing_fb:
            # Only discovery-day guesses are upgradeable; real site approx stays.
            if not _is_discovered_fallback(job):
                return False
            if existing_fb == approx_s:
                # Same calendar day — still stamp a better source when provided.
                if source and job.get("date_posted_source") != source:
                    job["date_posted_source"] = source
                    return True
                return False
        job["date_posted_fallback"] = approx_s
        if source:
            job["date_posted_source"] = source
        return True

    return False


def apply_discovered_posted_fallback(
    job: dict,
    *,
    discovered: str | None = None,
) -> bool:
    """If posting date is missing, use discovery day as approximate posted date.

    Prefer ``discovered`` arg, then ``discovered_at``, then ``created_at``.
    Writes ``date_posted_fallback`` (not exact ``date_posted``) so a later
    real source date can still upgrade via ``apply_posted_dates``.
    """
    if not isinstance(job, dict):
        return False
    if str(job.get("date_posted") or "").strip():
        return False
    if str(job.get("date_posted_fallback") or "").strip():
        return False
    raw = discovered
    if raw is None:
        raw = job.get("discovered_at") or job.get("created_at")
    day = day_from_timestamp(raw)
    if not day:
        return False
    job["date_posted_fallback"] = day
    job["date_posted_source"] = "discovered_at"
    return True
