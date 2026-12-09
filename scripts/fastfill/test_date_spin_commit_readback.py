#!/usr/bin/env python3
"""Date-spin commit readback: both MM and YYYY required (dummy-only, no browser)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def test_experience_date_spin_committed_only_when_both_parts_readback() -> None:
    from workday_date_readback import (
        committed_spin_parts,
        date_leftover_already_committed,
        is_date_spin_theater_label,
        normalize_spin_readback,
    )

    def spin_value_committed(rb: dict) -> bool:
        mm, yy = committed_spin_parts(rb)
        return bool(mm and yy)

    committed_rb = {
        "month_input": "08",
        "year_input": "2017",
        "month_display": "MM",
        "year_display": "YYYY",
    }
    assert spin_value_committed(committed_rb)
    assert committed_spin_parts(committed_rb) == ("08", "2017")
    assert normalize_spin_readback(committed_rb) == "08/2017"

    empty_rb = {
        "month_input": "",
        "year_input": "",
        "month_display": "",
        "year_display": "",
    }
    assert not spin_value_committed(empty_rb)
    assert committed_spin_parts(empty_rb) == ("", "")
    assert normalize_spin_readback(empty_rb) == ""

    theater_rb = {
        "month_input": "MM",
        "year_input": "YYYY",
        "month_display": "Month",
        "year_display": "Year",
    }
    assert is_date_spin_theater_label("Month — From*")
    assert is_date_spin_theater_label("Year â€” To (Actual or Expected)")
    assert not spin_value_committed(theater_rb)
    assert normalize_spin_readback(theater_rb) == ""

    click_only_rb = {
        "month_input": "",
        "year_input": "",
        "month_display": "MM",
        "year_display": "YYYY",
    }
    assert not spin_value_committed(click_only_rb)
    assert normalize_spin_readback(click_only_rb) == ""

    partial_rb = {"month_input": "08", "year_input": "", "month_display": "08", "year_display": "YYYY"}
    assert not spin_value_committed(partial_rb)
    assert committed_spin_parts(partial_rb) == ("", "")

    row = {"automation_id": "workExperience-1/startDate"}
    assert not date_leftover_already_committed(row, {"filled": []})
    assert not date_leftover_already_committed(row, None)


def test_qnity_year_to_actual_expected_uses_education_scope() -> None:
    from workday_date_readback import date_field_scope, date_leftover_already_committed

    row = {
        "label": "Year â€” To (Actual or Expected)",
        "selector": 'input[data-automation-id="dateSectionYear-input"]:visible',
        "reason": "offscreen_skip",
    }
    assert date_field_scope(row) == "edu"

    report_we_only = {
        "filled": [
            {
                "automation_id": "workExperience-1/endDate",
                "verified": True,
                "ok": True,
            }
        ]
    }
    assert date_leftover_already_committed(row, report_we_only) is False

    report_with_edu = {
        "filled": [
            {
                "automation_id": "education/endDate",
                "verified": True,
                "ok": True,
            }
        ]
    }
    assert date_leftover_already_committed(row, report_with_edu) is True


def test_vizient_to_year_yyyy_does_not_stick_over_wrong_years() -> None:
    """vizient_yearto_1793346178: endDate intent 06/2023 read month 06 year YYYY.

    Earlier verified spins 12/2001 and 12/2014 must not count as that To year.
    """
    from workday_date_readback import (
        committed_spin_parts,
        date_leftover_already_committed,
        date_spin_matches,
        normalize_spin_readback,
    )

    yyyy = {
        "month_input": "6",
        "month_display": "06",
        "year_input": "",
        "year_display": "YYYY",
        "mode": "to",
        "nth": 0,
    }
    assert committed_spin_parts(yyyy) == ("", "")
    assert normalize_spin_readback(yyyy) == ""
    assert not date_spin_matches("YYYY", "2023", kind="year")

    leftover = {
        "automation_id": "workExperience-1/endDate",
        "month": "06",
        "year": "2023",
        "value": "06/2023",
        "to_only": True,
    }
    report = {
        "filled": [
            {
                "automation_id": "workExperience-1/endDate",
                "verified": True,
                "ok": True,
                "readback": "12/2001",
                "value": "12/2001",
            },
            {
                "automation_id": "workExperience-1/endDate",
                "verified": True,
                "ok": True,
                "readback": "12/2014",
                "value": "12/2014",
            },
            {
                "automation_id": "workExperience-1/endDate",
                "verified": True,
                "ok": True,
                "readback": yyyy,
                "value": "06/2023",
            },
        ]
    }
    assert date_leftover_already_committed(leftover, report) is False
