"""Business days until a posting close date. LLM-free.

Uses the same observed US federal holidays as ``follow_up_plan``. A missing
date stays ``unspecified``. A holiday or weekend close is labeled, not moved.
Does not send mail or write the job store.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import follow_up_plan as fp

_MAX_SPAN_DAYS = 366 * 3


def _as_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError(f"{field} is required")
        return date.fromisoformat(text[:10])
    raise TypeError(f"{field} must be a date or ISO string")


def _blank(as_of: date, *, reason: str | None = None) -> dict[str, Any]:
    return {
        "ok": True,
        "llm_free": True,
        "status": "unspecified",
        "close_on": None,
        "as_of": as_of.isoformat(),
        "business_days_left": None,
        "business_days_past": None,
        "calendar_days_left": None,
        "closes_on_weekend": None,
        "closes_on_holiday": None,
        "reason": reason,
    }


def close_urgency(close_on: Any, *, now: Any | None = None) -> dict[str, Any]:
    """Business days after ``now`` through ``close_on`` (inclusive when it is one)."""
    as_of = _as_date(now, field="now") if now is not None else date.today()
    if close_on is None:
        return _blank(as_of)
    if isinstance(close_on, str) and close_on.strip().lower() in ("", "unspecified"):
        return _blank(as_of)
    try:
        close = _as_date(close_on, field="close_on")
    except (ValueError, TypeError) as exc:
        out = _blank(as_of, reason="invalid_date")
        out["ok"] = False
        out["error"] = str(exc)
        return out

    span = abs((close - as_of).days)
    if span > _MAX_SPAN_DAYS or close.year < 1990 or close.year > 2100 or as_of.year < 1990 or as_of.year > 2100:
        out = _blank(as_of, reason="out_of_range")
        out["ok"] = False
        out["close_on"] = close.isoformat()
        return out

    weekend = close.weekday() >= 5
    holiday = close in fp.us_federal_holidays(close.year)
    calendar_left = (close - as_of).days
    if close > as_of:
        status = "open"
        left = fp.business_days_since(as_of, close)
        past = 0
    elif close == as_of:
        status = "due_today"
        left = 0
        past = 0
    else:
        status = "closed"
        left = 0
        past = fp.business_days_since(close, as_of)
    return {
        "ok": True,
        "llm_free": True,
        "status": status,
        "close_on": close.isoformat(),
        "as_of": as_of.isoformat(),
        "business_days_left": left,
        "business_days_past": past,
        "calendar_days_left": calendar_left,
        "closes_on_weekend": weekend,
        "closes_on_holiday": holiday,
        "reason": None,
    }


def urgency_from_posting(text: Any, *, now: Any | None = None) -> dict[str, Any]:
    """Parse a close phrase, then score it. Unspecified parse does not invent a date."""
    import apply_by as ab

    parsed = ab.parse_apply_by(text)
    if parsed.get("status") != "dated":
        as_of = _as_date(now, field="now") if now is not None else date.today()
        out = _blank(as_of, reason=parsed.get("reason") or "unspecified")
        out["parse"] = parsed
        return out
    out = close_urgency(parsed["date"], now=now)
    out["parse"] = parsed
    return out
