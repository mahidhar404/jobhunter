"""Pulled / posted display strings for job list stamps.

Mirrors ``dashboard/static/job_sort.js`` compact age helpers so GET /api/jobs
can attach ``pulled_at_display`` / ``posted_at_display`` without the client
re-deriving absolute formatting. Relative ages are still recomputed on paint
in the browser when ISO stamps are present (cache-friendly absolute + live age).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_date_only_stamp(raw: Any) -> bool:
    return bool(_DATE_ONLY_RE.match(str(raw or "").strip()))


def _parse_instant(raw: Any) -> datetime | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if is_date_only_stamp(s):
        try:
            # Local midnight — matches job_sort.js parsePostedInstant.
            return datetime.strptime(s, "%Y-%m-%d")
        except ValueError:
            return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def format_absolute_timestamp(raw: Any, *, now: datetime | None = None) -> str:
    """``09/01/26 1:30 PM`` or date-only ``08/30/26`` (local wall clock)."""
    del now  # reserved for tests / future TZ pinning
    s = str(raw or "").strip()
    if not s:
        return ""
    dt = _parse_instant(s)
    if dt is None:
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    date_s = dt.strftime("%m/%d/%y")
    if is_date_only_stamp(s):
        return date_s
    # 12-hour clock, no leading zero on hour (matches job_sort.js).
    hour12 = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{date_s} {hour12}:{dt.minute:02d} {ampm}"


def _english_unit(n: int, singular: str) -> str:
    v = max(0, int(n))
    return f"1 {singular}" if v == 1 else f"{v} {singular}s"


def english_relative_age(
    from_dt: datetime,
    *,
    date_only: bool = False,
    now: datetime | None = None,
) -> str:
    """Deprecated legacy English age — UI uses ``compact_relative_age`` instead."""
    ref = now or datetime.now()
    if from_dt.tzinfo is not None and ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if ref.tzinfo is not None and from_dt.tzinfo is None:
        from_dt = from_dt.replace(tzinfo=timezone.utc)

    if date_only:
        days = max(0, (ref.date() - from_dt.date()).days)
        weeks, rem_d = divmod(days, 7)
        if weeks > 0:
            if rem_d:
                return f"{_english_unit(weeks, 'week')} {_english_unit(rem_d, 'day')}"
            return _english_unit(weeks, "week")
        return _english_unit(days, "day")

    secs = max(0, int((ref - from_dt).total_seconds()))
    weeks, rem = divmod(secs, 604800)
    days, rem = divmod(rem, 86400)
    hours, rem = divmod(rem, 3600)
    mins, s = divmod(rem, 60)
    parts: list[str] = []
    if weeks:
        parts.append(_english_unit(weeks, "week"))
    if days:
        parts.append(_english_unit(days, "day"))
    if hours:
        parts.append(_english_unit(hours, "hour"))
    if mins:
        parts.append(_english_unit(mins, "minute"))
    if s or not parts:
        parts.append(_english_unit(s, "second"))
    return " ".join(parts)


def is_zero_english_age(rel: str) -> bool:
    return (not rel) or bool(re.match(r"^0 (second|day)s?$", rel))


def compact_relative_age(
    from_dt: datetime,
    *,
    date_only: bool = False,
    now: datetime | None = None,
) -> str:
    """Spaced crumbs ``41m`` / ``5h 12m`` / ``1d 10m`` / ``1w 2d 3h`` (no seconds)."""
    ref = now or datetime.now()
    if from_dt.tzinfo is not None and ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if ref.tzinfo is not None and from_dt.tzinfo is None:
        from_dt = from_dt.replace(tzinfo=timezone.utc)

    if date_only:
        days = max(0, (ref.date() - from_dt.date()).days)
        weeks, rem_d = divmod(days, 7)
        if weeks > 0:
            return f"{weeks}w {rem_d}d" if rem_d else f"{weeks}w"
        return f"{days}d"

    mins = max(0, int((ref - from_dt).total_seconds() // 60))
    if mins == 0:
        return "<1m"
    weeks, rem = divmod(mins, 7 * 24 * 60)
    days, rem = divmod(rem, 24 * 60)
    hours, rem_m = divmod(rem, 60)
    parts: list[str] = []
    if weeks:
        parts.append(f"{weeks}w")
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if rem_m or not parts:
        parts.append(f"{rem_m}m")
    return " ".join(parts)


def is_zero_compact_age(rel: str) -> bool:
    return (not rel) or bool(re.match(r"^0[md]$", rel))


def _posted_display(job: dict) -> tuple[datetime | None, str | None, bool]:
    exact = job.get("date_posted")
    if exact is not None and str(exact).strip():
        iso = str(exact).strip()
        dt = _parse_instant(iso)
        if dt is not None:
            return dt, iso, False
    fb = job.get("date_posted_fallback")
    if fb is not None and str(fb).strip():
        iso = str(fb).strip()
        dt = _parse_instant(iso)
        if dt is not None:
            return dt, iso, True
    return None, None, False


def _is_posted_approx(job: dict, approx: bool) -> bool:
    if approx:
        return True
    if job.get("date_posted") not in (None, ""):
        return False
    if job.get("date_posted_fallback") not in (None, ""):
        return True
    return str(job.get("date_posted_source") or "") == "discovered_at"


def job_pulled_display_line(job: dict, *, now: datetime | None = None) -> str:
    raw = job.get("created_at") or job.get("discovered_at") or job.get("first_seen") or ""
    iso = str(raw).strip()
    if not iso:
        return ""
    dt = _parse_instant(iso)
    if dt is None:
        return ""
    abs_s = format_absolute_timestamp(iso, now=now)
    if not abs_s:
        return ""
    rel = compact_relative_age(dt, date_only=False, now=now)
    if is_zero_compact_age(rel):
        return f"Pulled {abs_s}"
    return f"Pulled {abs_s} · {rel}"


def job_posted_display_line(job: dict, *, now: datetime | None = None) -> str:
    dt, iso, approx = _posted_display(job)
    if dt is None or not iso:
        return ""
    date_only = is_date_only_stamp(iso)
    abs_s = format_absolute_timestamp(iso, now=now)
    if not abs_s:
        return ""
    rel = compact_relative_age(dt, date_only=date_only, now=now)
    tilde = "~" if _is_posted_approx(job, approx) else ""
    if is_zero_compact_age(rel):
        return f"Posted {tilde}{abs_s}"
    return f"Posted {tilde}{abs_s} · {rel}"


def attach_list_date_displays(out: dict, job: dict | None = None, *, now: datetime | None = None) -> None:
    """Mutate slim list dict with pulled_at_display / posted_at_display."""
    src = job if job is not None else out
    pulled = job_pulled_display_line(src, now=now)
    posted = job_posted_display_line(src, now=now)
    if pulled:
        out["pulled_at_display"] = pulled
    if posted:
        out["posted_at_display"] = posted
