"""Compact pulled / posted display strings for job list stamps.

Mirrors ``dashboard/static/job_sort.js`` compact age helpers so GET /api/jobs
can attach ``pulled_at_display`` / ``posted_at_display`` without the client
re-deriving absolute formatting. Relative ages are still recomputed on paint
in the browser when ISO stamps are present (cache-friendly absolute + live ago).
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
    """``2026-09-01 06:15`` or date-only ``2026-08-30`` (local wall clock)."""
    del now  # reserved for tests / future TZ pinning
    s = str(raw or "").strip()
    if not s:
        return ""
    if is_date_only_stamp(s):
        return s
    dt = _parse_instant(s)
    if dt is None:
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.strftime("%Y-%m-%d %H:%M")


def compact_relative_age(
    from_dt: datetime,
    *,
    date_only: bool = False,
    now: datetime | None = None,
) -> str:
    """``45m`` / ``5h12m`` / ``2d3h5m``; date-only → calendar ``2d`` only.

    Returns ``""`` for zero/noise crumbs (``0d``, ``0m``) so display lines
    can omit a useless relative suffix.
    """
    ref = now or datetime.now()
    if from_dt.tzinfo is not None and ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if ref.tzinfo is not None and from_dt.tzinfo is None:
        from_dt = from_dt.replace(tzinfo=timezone.utc)

    if date_only:
        start = from_dt.date()
        end = ref.date()
        days = max(0, (end - start).days)
        return f"{days}d" if days > 0 else ""

    delta = ref - from_dt
    mins = max(0, int(delta.total_seconds() // 60))
    if mins < 60:
        return f"{mins}m" if mins > 0 else ""
    hours = mins // 60
    rem_m = mins % 60
    if hours < 24:
        return f"{hours}h{rem_m}m" if rem_m else f"{hours}h"
    days = hours // 24
    rem_h = hours % 24
    out = f"{days}d"
    if rem_h:
        out += f"{rem_h}h"
    if rem_m:
        out += f"{rem_m}m"
    return out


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
    return f"Pulled {abs_s} · {rel} ago" if rel else f"Pulled {abs_s}"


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
    return f"Posted {tilde}{abs_s} · {rel}" if rel else f"Posted {tilde}{abs_s}"


def attach_list_date_displays(out: dict, job: dict | None = None, *, now: datetime | None = None) -> None:
    """Mutate slim list dict with pulled_at_display / posted_at_display."""
    src = job if job is not None else out
    pulled = job_pulled_display_line(src, now=now)
    posted = job_posted_display_line(src, now=now)
    if pulled:
        out["pulled_at_display"] = pulled
    if posted:
        out["posted_at_display"] = posted
