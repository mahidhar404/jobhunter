"""Business-day urgency for a parsed close date. Holidays are not shifted."""

from __future__ import annotations

import ast
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import close_urgency as cu  # noqa: E402


def test_open_across_weekend_and_due_today():
    # Friday → Monday is one business day, three calendar days.
    open_ = cu.close_urgency("2026-11-02", now="2026-10-30")
    assert open_["status"] == "open"
    assert open_["business_days_left"] == 1
    assert open_["calendar_days_left"] == 3
    assert open_["business_days_past"] == 0
    assert open_["llm_free"] is True

    due = cu.close_urgency(date(2026, 10, 30), now=date(2026, 10, 30))
    assert due["status"] == "due_today"
    assert due["business_days_left"] == 0
    assert due["calendar_days_left"] == 0


def test_closed_matches_follow_up_business_day_count():
    # Same window as follow_up_plan: 2026-10-16 → 2026-10-30 is 10 business days.
    closed = cu.close_urgency("2026-10-16", now="2026-10-30")
    assert closed["status"] == "closed"
    assert closed["business_days_past"] == 10
    assert closed["business_days_left"] == 0
    assert closed["calendar_days_left"] < 0


def test_holiday_and_weekend_are_labeled_not_moved():
    holiday = cu.close_urgency("2026-11-26", now="2026-11-25")
    assert holiday["status"] == "open"
    assert holiday["close_on"] == "2026-11-26"
    assert holiday["closes_on_holiday"] is True
    assert holiday["business_days_left"] == 0
    assert holiday["calendar_days_left"] == 1

    weekend = cu.close_urgency("2026-11-01", now="2026-10-30")
    assert date(2026, 11, 1).weekday() == 6
    assert weekend["closes_on_weekend"] is True
    assert weekend["close_on"] == "2026-11-01"
    assert weekend["business_days_left"] == 0


def test_unspecified_and_posting_text():
    blank = cu.close_urgency(None, now="2026-10-30")
    assert blank["status"] == "unspecified"
    assert blank["business_days_left"] is None
    assert blank["close_on"] is None

    word = cu.close_urgency("unspecified", now="2026-10-30")
    assert word["status"] == "unspecified" and word["ok"]

    bad = cu.close_urgency("not-a-date", now="2026-10-30")
    assert bad["ok"] is False and bad["status"] == "unspecified"

    from_text = cu.urgency_from_posting(
        "Apply by November 2, 2026.",
        now="2026-10-30",
    )
    assert from_text["status"] == "open"
    assert from_text["close_on"] == "2026-11-02"
    assert from_text["parse"]["source"] == "apply_by"

    no_date = cu.urgency_from_posting("Great benefits. Apply soon.", now="2026-10-30")
    assert no_date["status"] == "unspecified"
    assert no_date["close_on"] is None
    assert no_date["parse"]["date"] is None


def test_module_uses_follow_up_calendar_only():
    src = (HERE / "close_urgency.py").read_text(encoding="utf-8").lower()
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "datetime", "typing", "follow_up_plan", "apply_by"}
    for banned in ("profile.json", "smtplib", "jobs.db", "requests"):
        assert banned not in src
