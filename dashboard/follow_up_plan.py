"""Business-day follow-up checkpoints after an application. LLM-free.

Counts US federal holidays (observed) and weekends. Does not send mail, write
the job store, or read profile data. Distinct from ``stats_aggregate``
``follow_ups_due``, which lists applied jobs older than 7 calendar days.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

_LABELS = {
    3: "First check-in",
    7: "One-week nudge",
    14: "Two-week close-the-loop",
}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    shift = (weekday - first.weekday()) % 7
    return first + timedelta(days=shift + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        cursor = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        cursor = date(year, month + 1, 1) - timedelta(days=1)
    return cursor - timedelta(days=(cursor.weekday() - weekday) % 7)


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def us_federal_holidays(year: int) -> frozenset[date]:
    """Observed US federal holidays for ``year`` (OPM-style weekend shift)."""
    if year < 1990 or year > 2100:
        raise ValueError("year out of range")
    fixed = (
        date(year, 1, 1),
        date(year, 6, 19),
        date(year, 7, 4),
        date(year, 11, 11),
        date(year, 12, 25),
    )
    floating = (
        _nth_weekday(year, 1, 0, 3),  # MLK
        _nth_weekday(year, 2, 0, 3),  # Presidents Day
        _last_weekday(year, 5, 0),  # Memorial Day
        _nth_weekday(year, 9, 0, 1),  # Labor Day
        _nth_weekday(year, 10, 0, 2),  # Columbus Day
        _nth_weekday(year, 11, 3, 4),  # Thanksgiving
    )
    return frozenset(_observed(day) for day in fixed) | frozenset(floating)


def _named_observed_holidays(year: int) -> list[tuple[date, str]]:
    """Observed dates with OPM-style labels (for calendar export / API)."""
    if year < 1990 or year > 2100:
        raise ValueError("year out of range")
    rows: list[tuple[date, str]] = [
        (_observed(date(year, 1, 1)), "New Year's Day"),
        (_nth_weekday(year, 1, 0, 3), "Martin Luther King Jr. Day"),
        (_nth_weekday(year, 2, 0, 3), "Washington's Birthday"),
        (_last_weekday(year, 5, 0), "Memorial Day"),
        (_observed(date(year, 6, 19)), "Juneteenth"),
        (_observed(date(year, 7, 4)), "Independence Day"),
        (_nth_weekday(year, 9, 0, 1), "Labor Day"),
        (_nth_weekday(year, 10, 0, 2), "Columbus Day"),
        (_observed(date(year, 11, 11)), "Veterans Day"),
        (_nth_weekday(year, 11, 3, 4), "Thanksgiving Day"),
        (_observed(date(year, 12, 25)), "Christmas Day"),
    ]
    return sorted(rows, key=lambda item: item[0])


def build_holidays_payload(year: int) -> dict[str, Any]:
    """Read-only US federal holiday list for Applied-calendar UI."""
    rows = [
        {"date": day.isoformat(), "name": name, "weekday": day.strftime("%A")}
        for day, name in _named_observed_holidays(year)
    ]
    return {
        "ok": True,
        "llm_free": True,
        "year": year,
        "count": len(rows),
        "holidays": rows,
        "note": (
            "Observed US federal holidays (weekend shift). "
            "Same calendar as business-day follow-up checkpoints."
        ),
    }


def _as_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError(f"{field} is required")
        try:
            return date.fromisoformat(text[:10])
        except ValueError as exc:
            raise ValueError(f"{field} is not a date") from exc
    raise TypeError(f"{field} must be a date or ISO string")


def _holidays_between(start: date, end: date) -> set[date]:
    years = range(min(start, end).year, max(start, end).year + 1)
    found: set[date] = set()
    for year in years:
        found |= set(us_federal_holidays(year))
    return found


def is_business_day(day: date, holidays: set[date] | frozenset[date] | None = None) -> bool:
    closed = holidays if holidays is not None else us_federal_holidays(day.year)
    return day.weekday() < 5 and day not in closed


def add_business_days(start: date, n: int, *, holidays: set[date] | None = None) -> date:
    """Date ``n`` business days after ``start`` (``start`` itself is not counted)."""
    if n < 0:
        raise ValueError("n must be >= 0")
    if n == 0:
        return start
    closed = holidays if holidays is not None else _holidays_between(start, start + timedelta(days=n * 3 + 14))
    # Holiday set may be short if caller passed a custom set; otherwise expand
    # lazily when the walk runs past the precomputed window.
    day = start
    left = n
    guard = 0
    while left:
        day += timedelta(days=1)
        guard += 1
        if guard > 4000:
            raise ValueError("business-day walk exceeded limit")
        if holidays is None and day.year not in {d.year for d in closed}:
            closed |= set(us_federal_holidays(day.year))
        if day.weekday() < 5 and day not in closed:
            left -= 1
    return day


def business_days_since(start: date, end: date, *, holidays: set[date] | None = None) -> int:
    """Business days after ``start`` up to and including ``end`` when ``end`` is one."""
    if end <= start:
        return 0
    closed = holidays if holidays is not None else _holidays_between(start, end)
    count = 0
    day = start
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5 and day not in closed:
            count += 1
    return count


def plan_follow_ups(
    applied_on: Any,
    *,
    now: Any | None = None,
    checkpoints: tuple[int, ...] | list[int] = (3, 7, 14),
) -> dict[str, Any]:
    """Checkpoint dates after ``applied_on`` relative to ``now`` (default today)."""
    applied = _as_date(applied_on, field="applied_on")
    as_of = _as_date(now, field="now") if now is not None else date.today()
    days = [int(n) for n in checkpoints]
    if not days or any(n <= 0 for n in days):
        raise ValueError("checkpoints must be positive business-day offsets")
    if days != sorted(days):
        raise ValueError("checkpoints must be ascending")

    horizon = applied + timedelta(days=max(days) * 3 + 21)
    holidays = _holidays_between(applied, max(as_of, horizon))
    rows: list[dict[str, Any]] = []
    for n in days:
        on = add_business_days(applied, n, holidays=holidays)
        if on > as_of:
            status = "upcoming"
        elif on == as_of:
            status = "due"
        else:
            status = "overdue"
        rows.append(
            {
                "business_days": n,
                "on": on.isoformat(),
                "status": status,
                "label": _LABELS.get(n, f"Day {n} check-in"),
            }
        )

    nxt = next((row for row in rows if row["status"] != "overdue"), None)
    if nxt is None:
        nxt = {"status": "all_overdue", "checkpoint": rows[-1]}
    return {
        "ok": True,
        "llm_free": True,
        "applied_on": applied.isoformat(),
        "as_of": as_of.isoformat(),
        "applied_in_future": applied > as_of,
        "business_days_since": business_days_since(applied, as_of, holidays=holidays),
        "checkpoints": rows,
        "next_action": nxt,
        "note": (
            "Weekdays minus observed US federal holidays. "
            "Does not send email or change the application."
        ),
    }
