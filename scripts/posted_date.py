"""Shared posted-date extraction and job-field merge rules.

Exact ``datePosted`` (ld+json / schema.org) beats a relative
"Posted / Reposted N … ago" approximation. Approximate dates land in
``date_posted_fallback`` and render with ``~`` in the dashboard.

Sub-day relatives ("2 hours ago", "Posted 45 minutes ago", compact
"Posted 2h ago") become UTC ISO timestamps so the Open list Posted age
is better than pull-time / discovery-day guesses. Day-or-coarser
relatives stay YYYY-MM-DD.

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
# Card/header chrome: "Posted 2 Days Ago", "Reposted 3 Hours Ago",
# "Posted Yesterday", compact "Posted 2h ago" / "Posted 3d ago".
# Drifts as the page ages — never overwrites a real datePosted.
# Built In uses "Posted An Hour Ago" (word "an"/"a" = 1), not only digits.
_RELATIVE_POSTED_RE = re.compile(
    r"(?:Re)?[Pp]osted\s+"
    r"(?:"
    r"(\d+|an?)\+?\s*(minutes?|mins?|hours?|hrs?|days?|weeks?|months?)\s*ago"
    r"|(\d+)\s*([mhdw])\s*ago"
    r"|(today|yesterday)"
    r")",
    re.IGNORECASE,
)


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


def _utc_now(now: datetime | None = None) -> datetime:
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        return ref.replace(tzinfo=timezone.utc)
    return ref.astimezone(timezone.utc)


def _to_utc_iso(dt: datetime) -> str:
    """UTC ISO-8601 with ``Z`` (second precision)."""
    utc = dt.astimezone(timezone.utc).replace(microsecond=0)
    return utc.isoformat().replace("+00:00", "Z")


def _normalize_exact_date_posted(raw: str) -> str:
    """Keep full UTC ISO when time is present; else YYYY-MM-DD."""
    text = (raw or "").strip()
    if not text:
        return text
    if not _ISO_DATE_RE.match(text):
        return text
    if "T" not in text and len(text) <= 10:
        return text[:10]
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return _to_utc_iso(dt)
    except ValueError:
        return text[:10] if len(text) >= 10 else text


def _normalize_relative_unit(unit: str) -> str | None:
    u = (unit or "").strip().lower()
    if u in ("m", "min", "mins", "minute", "minutes"):
        return "minute"
    if u in ("h", "hr", "hrs", "hour", "hours"):
        return "hour"
    if u in ("d", "day", "days"):
        return "day"
    if u in ("w", "week", "weeks"):
        return "week"
    if u in ("month", "months"):
        return "month"
    return None


def relative_posted_approx(
    text: str,
    *,
    now: datetime | None = None,
) -> str | None:
    """Parse a Posted/Reposted relative string into UTC ISO or YYYY-MM-DD.

    Minutes/hours → UTC ISO timestamp. Day/week/month/today/yesterday →
    calendar date (YYYY-MM-DD). Returns None when unparseable.
    """
    mr = _RELATIVE_POSTED_RE.search(text or "")
    if not mr:
        return None
    ref = _utc_now(now)

    if mr.group(5):
        word = mr.group(5).lower()
        days = 0 if word == "today" else 1
        return (ref.date() - timedelta(days=days)).isoformat()

    if mr.group(1) and mr.group(2):
        raw_n = str(mr.group(1)).strip().lower()
        n = 1 if raw_n in ("a", "an") else int(raw_n)
        unit = _normalize_relative_unit(mr.group(2))
    elif mr.group(3) and mr.group(4):
        n = int(mr.group(3))
        unit = _normalize_relative_unit(mr.group(4))
    else:
        return None
    if unit is None:
        return None

    if unit == "minute":
        return _to_utc_iso(ref - timedelta(minutes=n))
    if unit == "hour":
        return _to_utc_iso(ref - timedelta(hours=n))
    days = {"day": 1, "week": 7, "month": 30}[unit] * n
    return (ref.date() - timedelta(days=days)).isoformat()


def extract_date_posted(
    html: str,
    *,
    now: datetime | None = None,
) -> tuple[str | None, str | None]:
    """(exact, approximate) posted stamps; either may be None.

    ``exact`` comes from embedded schema.org JobPosting ``datePosted``
    (full UTC ISO when a time is present, else YYYY-MM-DD).
    ``approximate`` is derived from a relative "Posted N … ago" string.
    Callers should prefer exact and only persist approx when exact is None.
    """
    exact = None
    md = _DATE_POSTED_RE.search(html or "")
    if md:
        exact = _normalize_exact_date_posted(md.group(1).strip())

    approx = relative_posted_approx(html or "", now=now)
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

    - Exact fills ``date_posted`` when missing. Clears fallback unless the
      existing fallback is a finer sub-day ISO and exact is date-only.
    - Approx fills ``date_posted_fallback`` when neither a stronger exact
      nor a stronger fallback is set. A date-only exact may keep a sub-day
      relative ISO as fallback (Built In). ``discovered_at`` fallbacks may
      be upgraded by a real site-relative date.
    - Optional ``date_posted_source`` is set when a field is written.
    - Existing JobSpy / page exact is never overwritten.

    Returns True when the job dict was mutated.
    """
    if not isinstance(job, dict):
        return False
    exact_s = str(exact).strip() if exact else ""
    approx_s = str(approx).strip() if approx else ""
    changed = False

    def _is_date_only(stamp: str) -> bool:
        return bool(_ISO_DATE_RE.match(stamp)) and "T" not in stamp

    def _is_subday_iso(stamp: str) -> bool:
        return "T" in stamp

    if exact_s:
        if not str(job.get("date_posted") or "").strip():
            job["date_posted"] = exact_s
            existing_fb = str(job.get("date_posted_fallback") or "").strip()
            # Date-only schema should not wipe a finer relative ISO (~Nh ago).
            if existing_fb and not (
                _is_date_only(exact_s) and _is_subday_iso(existing_fb)
            ):
                job["date_posted_fallback"] = None
            changed = True
        if changed and source:
            job["date_posted_source"] = source
        # Fall through: may still attach a sub-day relative as fallback.

    if approx_s:
        existing_exact = str(job.get("date_posted") or "").strip()
        # Sub-day relative may sit beside a date-only exact (Built In ld+json
        # is often YYYY-MM-DD while chrome says "Posted 3 Hours Ago").
        if existing_exact and not (
            _is_date_only(existing_exact) and _is_subday_iso(approx_s)
        ):
            return changed
        existing_fb = str(job.get("date_posted_fallback") or "").strip()
        if existing_fb:
            # Only discovery-day guesses are upgradeable; real site approx stays.
            if not _is_discovered_fallback(job):
                # Allow upgrading date-only / discovery-day fb to sub-day ISO.
                if not (
                    _is_subday_iso(approx_s)
                    and (not _is_subday_iso(existing_fb) or _is_discovered_fallback(job))
                ):
                    return changed
            if existing_fb == approx_s:
                # Same stamp — still stamp a better source when provided.
                if source and job.get("date_posted_source") != source:
                    job["date_posted_source"] = source
                    return True
                return changed
        job["date_posted_fallback"] = approx_s
        if source:
            job["date_posted_source"] = source
        return True

    return changed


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
