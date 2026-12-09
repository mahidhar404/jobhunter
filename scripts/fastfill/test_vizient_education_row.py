#!/usr/bin/env python3
"""Vizient education row: FoS formfield + empty degree must not stick.

Fixture from vizient_yearto_1793346178 (dummy Computer Science / Master's).
Work-experience end dates 12/2001 and 12/2014 do not cover education.
No browser. Never submit.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

VIZIENT_FOS = {
    "automation_id": "edu_prompt:Field of Study",
    "label": "Field of Study",
    "reason": "formfield_not_found",
    "type": "FIELD_OF_STUDY",
    "status": "missed",
    "verified": False,
    "value": "Computer Science",
    "mode": "typable_edu_prompt",
}

VIZIENT_DEGREE = {
    "automation_id": "education/formField-degree",
    "label": "education/formField-degree",
    "reason": "degree_final_live_empty",
    "type": "DEGREE",
    "status": "missed",
    "verified": False,
    "ok": False,
    "value": "Master's Degree",
    "readback": "",
    "mode": "degree_final_verify",
}

VIZIENT_SCHOOL = {
    "automation_id": "schoolName",
    "label": "School",
    "reason": "not_in_dom",
    "type": "SCHOOL",
    "value": "University of Alabama, Tuscaloosa",
    "verified": False,
}

# Wrong years that the live run marked verified on work experience.
WE_WRONG_END_DATES = [
    {
        "automation_id": "workExperience-1/endDate",
        "verified": True,
        "ok": True,
        "readback": "12/2001",
        "value": "12/2001",
        "mode": "date_spin_direct",
        "reason": "extra_we_date_dummy",
    },
    {
        "automation_id": "workExperience-1/endDate",
        "verified": True,
        "ok": True,
        "readback": "12/2014",
        "value": "12/2014",
        "mode": "date_spin_direct",
        "reason": "extra_we_date_dummy",
    },
    {
        "automation_id": "workExperience-1/startDate",
        "verified": True,
        "ok": True,
        "readback": "1/2014",
        "value": "1/2014",
        "mode": "date_spin_direct",
        "reason": "extra_we_date_dummy",
    },
]


def _we_report() -> dict:
    return {"filled": list(WE_WRONG_END_DATES), "leftovers": [VIZIENT_FOS, VIZIENT_DEGREE]}


def test_vizient_fos_aid_matches_when_wrap_text_is_empty_or_select_one() -> None:
    """formField-fieldOfStudy with no label text is the prompt, not a miss."""
    from exp_workday_selectors import edu_prompt_formfield_rank
    from field_map import DEGREE, FIELD_OF_STUDY

    assert edu_prompt_formfield_rank(
        "formField-fieldOfStudy", "", "Field of Study", FIELD_OF_STUDY
    ) >= 2
    assert edu_prompt_formfield_rank(
        "formField-fieldOfStudy", "Select One", "Field of Study", FIELD_OF_STUDY
    ) >= 2
    assert edu_prompt_formfield_rank(
        "formField-fieldOfStudy", "Field of Study* Select One", "Field of Study", FIELD_OF_STUDY
    ) == 3
    # Never steal school or degree widgets for a FoS needle.
    assert edu_prompt_formfield_rank(
        "formField-degree", "Degree* Select One", "Field of Study", FIELD_OF_STUDY
    ) == 0
    assert edu_prompt_formfield_rank(
        "formField-school", "School", "Field of Study", FIELD_OF_STUDY
    ) == 0
    # Degree needle does not land on the FoS wrap.
    assert edu_prompt_formfield_rank(
        "formField-fieldOfStudy", "Select One", "Degree", DEGREE
    ) == 0
    assert edu_prompt_formfield_rank(
        "formField-degree", "Select One", "Degree", DEGREE
    ) >= 2


def test_vizient_empty_degree_readback_does_not_stick() -> None:
    from exp_workday_selectors import education_degree_readback_sticks
    from field_done import field_is_done_from_readback, first_dishonest_row
    from field_map import DEGREE
    from fill_verify import degree_live_readback_ok

    intent = "Master's Degree"
    assert degree_live_readback_ok("", intent) is False
    assert education_degree_readback_sticks("", intent) is False
    assert education_degree_readback_sticks("Select One", intent) is False
    assert education_degree_readback_sticks("YYYY", intent) is False
    assert education_degree_readback_sticks("Degree*\nSelect One", intent) is False
    assert education_degree_readback_sticks("Master's Degree", intent) is True
    assert education_degree_readback_sticks("M.S.", intent) is True

    meta = {"type": DEGREE, "automation_id": "education/formField-degree"}
    assert field_is_done_from_readback("", meta, intent).ok is False
    claimed = {
        "automation_id": "education/formField-degree",
        "type": DEGREE,
        "verified": True,
        "ok": True,
        "readback": "",
        "value": intent,
        "reason": "degree_already_master_no_reselect",
        "skipped_already_correct": True,
    }
    offender = first_dishonest_row({"filled": [claimed]})
    assert offender is not None
    assert offender["reason"] == "empty_readback"


def test_vizient_education_leftovers_survive_wrong_experience_years() -> None:
    """12/2001 and 12/2014 must not invent-away FoS or the empty degree."""
    from field_done import filter_required_empty_from_report
    from leftover_miss_scan import is_invented_leftover

    report = _we_report()
    assert is_invented_leftover(VIZIENT_FOS, report) is False
    assert is_invented_leftover(VIZIENT_DEGREE, report) is False
    assert is_invented_leftover(VIZIENT_SCHOOL, report) is False
    kept = filter_required_empty_from_report(
        report,
        [
            {
                "id": "edu_prompt:Field of Study",
                "label": "Field of Study",
                "reason": "formfield_not_found",
            },
            {
                "id": "education/formField-degree",
                "label": "Degree*",
                "reason": "degree_final_live_empty",
            },
            {
                "id": "schoolName",
                "label": "School",
                "reason": "not_in_dom",
            },
        ],
    )
    ids = {row.get("id") for row in kept}
    assert ids == {
        "edu_prompt:Field of Study",
        "education/formField-degree",
        "schoolName",
    }


def test_vizient_fos_empty_readback_is_not_a_chip_match() -> None:
    from field_done import field_is_done_from_readback
    from field_map import FIELD_OF_STUDY
    from verified_select import field_of_study_committed

    meta = {
        "type": FIELD_OF_STUDY,
        "automation_id": "edu_prompt:Field of Study",
        "dom_chip": True,
    }
    assert field_of_study_committed("", ["Computer Science"], dom_chip=True) is False
    verdict = field_is_done_from_readback("", meta, "Computer Science")
    assert verdict.ok is False
    assert verdict.reason == "empty_readback"
    label_only = field_is_done_from_readback("Field of Study*", meta, "Computer Science")
    assert label_only.ok is False
    assert label_only.reason != "fos_chip_match"
