"""Business-day follow-ups skip weekends and observed US federal holidays."""

from __future__ import annotations

import ast
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import follow_up_plan as fp  # noqa: E402


def test_holidays_payload_named_list():
    out = fp.build_holidays_payload(2026)
    assert out["ok"] and out["llm_free"] and out["count"] == 11
    dates = {row["date"] for row in out["holidays"]}
    assert dates == {d.isoformat() for d in fp.us_federal_holidays(2026)}
    thanks = next(r for r in out["holidays"] if r["date"] == "2026-11-26")
    assert thanks["name"] == "Thanksgiving Day"
    try:
        fp.build_holidays_payload(1800)
    except ValueError:
        pass
    else:
        raise AssertionError("expected year out of range")


def test_2026_holiday_anchors():
    holidays = fp.us_federal_holidays(2026)
    assert date(2026, 1, 19) in holidays  # MLK, 3rd Monday
    assert date(2026, 11, 26) in holidays  # Thanksgiving
    assert date(2026, 7, 3) in holidays  # July 4 is Saturday → observed Friday
    assert date(2026, 7, 4) not in holidays
    assert date(2026, 12, 25) in holidays


def test_weekend_and_christmas_and_new_year():
    # Friday → Monday.
    assert fp.add_business_days(date(2026, 10, 30), 1) == date(2026, 11, 2)
    # Thursday Dec 24; Friday is Christmas.
    assert fp.add_business_days(date(2026, 12, 24), 1) == date(2026, 12, 28)
    # Thursday Dec 31; Friday Jan 1 2027 is New Year's Day.
    assert fp.add_business_days(date(2026, 12, 31), 1) == date(2027, 1, 4)
    # Thursday Jul 2; Friday Jul 3 is the observed Independence Day.
    assert fp.add_business_days(date(2026, 7, 2), 1) == date(2026, 7, 6)


def test_plan_statuses_and_business_day_count():
    # Applied Friday 2026-10-16. As of Friday 2026-10-30.
    # Business days after the 16th through the 30th: 19,20,21,22,23,26,27,28,29,30 = 10.
    plan = fp.plan_follow_ups("2026-10-16", now="2026-10-30")
    assert plan["business_days_since"] == 10
    by_n = {row["business_days"]: row for row in plan["checkpoints"]}
    assert by_n[3]["on"] == "2026-10-21"
    assert by_n[3]["status"] == "overdue"
    assert by_n[3]["label"] == "First check-in"
    assert by_n[7]["on"] == "2026-10-27"
    assert by_n[7]["status"] == "overdue"
    assert by_n[14]["status"] == "upcoming"
    assert plan["next_action"]["business_days"] == 14
    assert plan["llm_free"] is True
    assert plan["applied_in_future"] is False


def test_due_today_and_future_applied_date():
    plan = fp.plan_follow_ups(date(2026, 10, 27), now=date(2026, 10, 30), checkpoints=(3,))
    assert plan["checkpoints"][0]["status"] == "due"
    assert plan["next_action"]["status"] == "due"
    future = fp.plan_follow_ups("2026-11-02", now="2026-10-30", checkpoints=(3,))
    assert future["applied_in_future"] is True
    assert future["business_days_since"] == 0
    assert future["checkpoints"][0]["status"] == "upcoming"


def test_all_overdue_and_rejects_bad_checkpoints():
    plan = fp.plan_follow_ups("2026-10-01", now="2026-10-30", checkpoints=(1, 2))
    assert plan["next_action"]["status"] == "all_overdue"
    for bad in ((), (0, 3), (7, 3), (-1,)):
        try:
            fp.plan_follow_ups("2026-10-01", now="2026-10-30", checkpoints=bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad}")
    try:
        fp.plan_follow_ups("not-a-date", now="2026-10-30")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_module_does_not_send_or_read_profile():
    src = (HERE / "follow_up_plan.py").read_text(encoding="utf-8").lower()
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "datetime", "typing"}
    for banned in ("profile.json", "smtplib", "jobs.db", "requests"):
        assert banned not in src
