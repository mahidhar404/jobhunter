#!/usr/bin/env python3
"""Honesty: Degree* select + experience/education date leftovers (no browser).

Generac / KLA / NVIDIA class:
  - filling workExperience-1 dates must not invent-away education dates
  - garbled years (2202 / partial 22) are not committed
  - Degree* must pick Master's family, never Associate in Business / A.A.

Dummy-only. Never submit. Never CAPTCHA.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


WE1_START_FILLED = {
    "automation_id": "workExperience-1/startDate",
    "type": "EXPERIENCE_DATE",
    "mode": "date_spin",
    "value": "01/2022",
    "readback": "01/2022",
    "verified": True,
    "ok": True,
    "reason": "filled",
}


def test_education_date_leftover_not_invented_when_we1_filled() -> None:
    """Generac: WE-1 startDate commit must not demote education/startDate."""
    from leftover_miss_scan import is_invented_leftover
    from workday_date_readback import date_leftover_already_committed

    edu = {
        "label": "education/startDate",
        "automation_id": "education/startDate",
        "reason": "offscreen_skip",
        "type": "EDUCATION_DATE",
    }
    we2 = {
        "label": "workExperience-2/startDate",
        "automation_id": "workExperience-2/startDate",
        "reason": "offscreen_skip",
        "type": "EXPERIENCE_DATE",
    }
    report = {"filled": [WE1_START_FILLED], "leftovers": [edu, we2]}
    assert date_leftover_already_committed(edu, report) is False
    assert date_leftover_already_committed(we2, report) is False
    assert is_invented_leftover(edu, report) is False
    assert is_invented_leftover(we2, report) is False
    same = {
        "label": "workExperience-1/startDate",
        "automation_id": "workExperience-1/startDate",
        "reason": "offscreen_skip",
        "type": "EXPERIENCE_DATE",
    }
    assert date_leftover_already_committed(same, report) is True
    assert is_invented_leftover(same, report) is True


def test_education_from_empty_not_covered_by_we1() -> None:
    """KLA/NVIDIA: education From* still blocks ADVANCE after WE-1 dates."""
    from field_done import filter_required_empty_from_report

    report = {
        "filled": [
            WE1_START_FILLED,
            {
                "automation_id": "workExperience-1/endDate",
                "type": "EXPERIENCE_DATE",
                "mode": "date_spin",
                "value": "06/2023",
                "readback": "06/2023",
                "verified": True,
                "ok": True,
            },
        ]
    }
    empties = [
        {
            "id": "formField-startDate",
            "label": "From*",
            "reason": "empty_required_date_field",
        },
        {
            "id": "education/startDate",
            "label": "From*",
            "reason": "empty_required_date_field",
        },
        {
            "id": "education/endDate",
            "label": "To*",
            "reason": "empty_required_date_field",
        },
    ]
    kept = filter_required_empty_from_report(report, empties)
    ids = {str(k.get("id") or "") for k in kept}
    assert "education/startDate" in ids, kept
    assert "education/endDate" in ids, kept
    assert "formField-startDate" not in ids, kept


def test_garbled_year_not_committed() -> None:
    """Elanco/Generac: 2202 / 22 / 202 are not honest YYYY commits."""
    from workday_date_readback import (
        committed_spin_parts,
        date_spin_matches,
        normalize_spin_readback,
    )

    garbled = {
        "month_input": "01",
        "year_input": "2202",
        "month_display": "MM",
        "year_display": "YYYY",
    }
    assert committed_spin_parts(garbled) == ("", "")
    assert normalize_spin_readback(garbled) == ""
    assert not date_spin_matches("2202", "2022", kind="year")
    assert not date_spin_matches("22", "2022", kind="year")
    assert not date_spin_matches("202", "2022", kind="year")
    assert not date_spin_matches("2022", "22", kind="year")
    assert date_spin_matches("2022", "2022", kind="year")
    assert date_spin_matches("2017", "2017", kind="year")


def test_kla_catalog_picks_masters_not_associate_in_business() -> None:
    """KLA Degree*: Associate in Business must lose to Masters Degree."""
    from gh_select import _score_option, aliases_for
    from verified_select import commit_min_score_for, pick_best_scored_option

    catalog = [
        "Associate in Business - Business Administration (Associates)",
        "Associate in Science",
        "Bachelor of Science - Computer Science",
        "Bachelor of Arts",
        "Masters Degree",
        "Master of Science - Electrical Engineering",
        "Doctorate - Philosophy",
    ]
    intended = "Master's Degree"
    pick = pick_best_scored_option(
        catalog,
        aliases_for("DEGREE", intended),
        _score_option,
        intent=intended,
        min_score=commit_min_score_for("DEGREE"),
    )
    assert pick is not None, pick
    text = pick[1]
    assert re.search(r"master", text, re.I), text
    assert not re.search(r"associate|bachelor|doctor", text, re.I), text
    assert _score_option(
        "Associate in Business - Business Administration (Associates)",
        intended,
    ) == 0


def test_nvidia_degree_wrap_honesty() -> None:
    """NVIDIA/Generac Degree* wrap: empty/Select/hash/A.A. never Master's-done."""
    from field_done import field_is_done_from_readback
    from field_map import DEGREE
    from verified_select import degree_commit_ok, degree_display_matches_intent

    meta = {"type": DEGREE, "automation_id": "formField-degree"}
    intent = "Master's Degree"
    loose = ["Master's Degree", "Masters", "Master", "M.S."]

    assert not field_is_done_from_readback("Degree*", meta, intent).ok
    assert not field_is_done_from_readback("Degree*\nSelect One", meta, intent).ok
    assert not field_is_done_from_readback(
        "8501f3d174481001e77134636df80000", meta, intent
    ).ok
    aa = "Degree*\nA.A."
    assert not degree_display_matches_intent(aa, intent)
    assert not degree_commit_ok(aa, intent, aliases=loose)
    assert not field_is_done_from_readback(aa, meta, intent).ok
    kla = "Degree*\nAssociate in Business - Business Administration (Associates)"
    assert not degree_commit_ok(kla, intent, aliases=loose)
    assert not field_is_done_from_readback(kla, meta, intent).ok

    assert degree_commit_ok("Degree*\nMasters Degree", intent, aliases=loose)
    assert field_is_done_from_readback("Degree*\nMasters Degree", meta, intent).ok
    assert field_is_done_from_readback("Degree*\nMaster's Degree", meta, intent).ok
    assert field_is_done_from_readback("1 item selected, Master's Degree", meta, intent).ok


def main() -> int:
    test_education_date_leftover_not_invented_when_we1_filled()
    test_education_from_empty_not_covered_by_we1()
    test_garbled_year_not_committed()
    test_kla_catalog_picks_masters_not_associate_in_business()
    test_nvidia_degree_wrap_honesty()
    print("test_degree_dates_honesty: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
