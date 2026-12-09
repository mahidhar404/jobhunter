#!/usr/bin/env python3
"""Pure FoS CS/Data intent + chip-label rules (no Playwright, no Chrome)."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.fast_unit


def test_fos_intent_is_cs_data_family() -> None:
    from verified_select import fos_intent_is_cs_data

    for intent in (
        "Computer Science",
        "Science-Computer",
        "Data Science",
        "Machine Learning",
        "Analytics",
    ):
        assert fos_intent_is_cs_data(intent), intent
    for intent in ("Biology", "Accounting", "Marketing", "Mechanical Engineering", "", None):
        assert not fos_intent_is_cs_data(intent), intent


def test_wrong_family_only_for_cs_data_targets() -> None:
    from verified_select import fos_wrong_family_for_intent as wf

    assert wf("Computer Science", "Accounting")
    assert not wf("Biology", "Accounting")
    assert not wf("Marketing", "Advertising")


def test_hybrid_cs_data_leaves_not_wrong_family_or_chip_fail() -> None:
    from verified_select import (
        fos_chip_fails_intent as fails,
        fos_wrong_family_for_intent as wf,
    )

    for label in (
        "Computational Finance",
        "Computational Finance ×",
        "Information Systems",
        "Quantitative Finance (Suggested)",
    ):
        assert not wf("Computer Science", label), label
        assert not fails("Computer Science", label), label


def test_chip_fails_intent_non_hybrid_mismatch() -> None:
    from verified_select import fos_chip_fails_intent as fails

    assert fails("Computer Science", "Arts-Other ×")
    assert fails("Data Science", "Biology ×")
    assert not fails("Computer Science", "Science-Computer ×")
    assert not fails("Computer Science", "Computer Science (Suggested)")


def test_wrong_family_rejects_named_non_cs_engineering() -> None:
    """ACE ace_retest_1793334885: Aerospace × same class as Advertising."""
    from verified_select import (
        fos_chip_fails_intent as fails,
        fos_wrong_family_for_intent as wf,
    )

    reject = (
        "Aerospace Engineering",
        "Mechanical Engineering",
        "Civil Engineering",
        "Chemical Engineering",
        "Electrical Engineering",
    )
    allow = (
        "Computer Engineering",
        "Software Engineering",
        "Data Engineering",
        "Electrical and Computer Engineering",
    )
    for intent in ("Computer Science", "Data Science", "Machine Learning"):
        for label in reject:
            assert wf(intent, label), (intent, label)
            assert wf(intent, f"{label} ×"), (intent, label)
            assert fails(intent, f"{label} ×"), (intent, label)
        for label in allow:
            assert not wf(intent, label), (intent, label)
            assert not fails(intent, f"{label} ×"), (intent, label)


def test_strip_fos_suggested_verified_select() -> None:
    from verified_select import strip_fos_suggested

    assert strip_fos_suggested("Data Lineage (Suggested)") == "Data Lineage"
    assert strip_fos_suggested("Computer Science Suggested") == "Computer Science"
    assert strip_fos_suggested("Suggested Computer Science") == "Suggested Computer Science"


def test_fos_committed_chip_label_suggested_and_duplicates() -> None:
    from verified_select import fos_committed_chip_label

    assert fos_committed_chip_label("Advertising (Suggested) ×").lower().startswith(
        "advertising"
    )
    assert fos_committed_chip_label(
        "1 item selected, Science-Computer Science-Computer"
    ) == "Science-Computer"
    assert fos_committed_chip_label(
        "Field of Study* Science-Computer (Suggested) ×"
    ).lower().startswith("science-computer")


def test_intent_match_rejects_other_alias_and_polluted_soup() -> None:
    from verified_select import _fos_intent_matches_candidate, fos_committed_chip_label

    assert not _fos_intent_matches_candidate("Other", "Arts-Other")
    polluted = (
        "Field of Study* Arts-Other × Arts-Other Science-Computer Computer Science"
    )
    assert fos_committed_chip_label(polluted).lower().startswith("arts-other")
    assert not _fos_intent_matches_candidate("Computer Science", polluted)


def test_policy_intent_prefers_parent_cs_over_echoed_chip() -> None:
    from verified_select import (
        align_fos_values_to_cs_policy,
        fos_cs_data_policy_intent,
        fos_readback_rejected_by_cs_policy,
    )

    values = {
        "FIELD_OF_STUDY": "Aerospace Engineering",
        "DISCIPLINE": "Mechanical Engineering",
        "MAJOR": "Civil Engineering",
    }
    parent = {"fill_values": {"FIELD_OF_STUDY": "Computer Science"}}
    report = {"fill_values": values, "_step_report": parent}
    assert fos_cs_data_policy_intent(report, values) == "Computer Science"
    assert fos_readback_rejected_by_cs_policy(report, "Chemical Engineering ×")
    assert not fos_readback_rejected_by_cs_policy(
        report, "Electrical and Computer Engineering ×"
    )
    assert align_fos_values_to_cs_policy(values, report) == "Computer Science"
    assert values["FIELD_OF_STUDY"] == "Computer Science"
    assert values["DISCIPLINE"] == "Computer Science"
    assert values["MAJOR"] == "Computer Science"


def test_education_aid_aerospace_row_is_dishonest_against_cs_policy() -> None:
    """Promoted type education/fieldOfStudy must not text-match its own chip."""
    from field_done import first_dishonest_row

    report = {
        "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
        "filled": [
            {
                "type": "education/fieldOfStudy",
                "automation_id": "education/fieldOfStudy",
                "value": "Aerospace Engineering",
                "readback": "Aerospace Engineering ×",
                "verified": True,
                "ok": True,
            }
        ],
    }
    detail = first_dishonest_row(report)
    assert detail is not None
    assert detail["reason"] in {"fos_chip_no_intent", "fos_chip_wrong_value"}
    assert "aerospace" in str(detail["readback"]).lower()


def test_field_of_study_committed_rejects_advertising_for_cs() -> None:
    from verified_select import field_of_study_committed

    assert not field_of_study_committed(
        "Field of Study* Advertising ×",
        ["Computer Science"],
        dom_chip=True,
    )
    assert field_of_study_committed(
        "Field of Study* Science-Computer ×",
        ["Computer Science"],
        dom_chip=True,
    )
