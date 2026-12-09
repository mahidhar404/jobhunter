#!/usr/bin/env python3
"""More FoS / How-Heard / honesty units. Pure text and mocks — no Chrome."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

pytestmark = pytest.mark.fast_unit

_REJECT_ENGINEERING = (
    "Nuclear Engineering",
    "Biomedical Engineering",
    "Marine Engineering",
    "Electrical Engineering",
    "Petroleum Engineering",
    "Industrial Engineering",
    "Automotive Engineering",
    "Aeronautical Engineering",
    "Environmental Engineering",
    "Ocean Engineering",
    "Bioengineering",
)

_KEEP_HYBRID = (
    "Computer Engineering",
    "Software Engineering",
    "Data Engineering",
    "Financial Engineering",
    "Electrical and Computer Engineering",
    "Communications Engineering",
    "Computational Finance",
)


def _ready_base() -> dict:
    return {
        "verdict": "SUCCESS",
        "advanced_incomplete": False,
        "validation_after_advance": None,
        "required_empty_before_advance": [],
        "required_empty_after_fill": [],
        "leftovers": [],
        "gaps_after_save": [],
        "vision_judge_live": {
            "complete": True,
            "verdict": "COMPLETE",
            "empty_fields": [],
            "never_submit": True,
            "submit_clicked": False,
        },
        "footer_primary_kind": "FINAL",
        "footer_primary_label": "Submit Application",
        "filled": [],
        "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
    }


def test_intent_family_and_same_map_major_policy() -> None:
    from verified_select import (
        align_fos_values_to_cs_policy,
        fos_cs_data_policy_intent,
        fos_intent_is_cs_data,
    )

    for intent in ("Artificial Intelligence", "Statistics", "Software Engineering", "AI", "ML"):
        assert fos_intent_is_cs_data(intent), intent
    for intent in ("Nursing", "Financial Engineering", "Computational Finance", "Mathematics", ""):
        assert not fos_intent_is_cs_data(intent), intent

    values = {
        "FIELD_OF_STUDY": "Nuclear Engineering",
        "DISCIPLINE": "Law",
        "MAJOR": "Computer Science",
    }
    loop = {"fill_values": values}
    loop["_step_report"] = loop
    assert fos_cs_data_policy_intent(loop) == "Computer Science"
    assert align_fos_values_to_cs_policy(values, loop) == "Computer Science"
    assert values["FIELD_OF_STUDY"] == "Computer Science"
    assert values["DISCIPLINE"] == "Computer Science"
    assert values["MAJOR"] == "Computer Science"


def test_align_keeps_cs_family_hybrids_and_rewrites_only_failures() -> None:
    from verified_select import align_fos_values_to_cs_policy, fos_chip_fails_intent

    values = {
        "FIELD_OF_STUDY": "Data Science",
        "DISCIPLINE": "Electrical and Computer Engineering",
        "MAJOR": "Data Engineering",
        "SCHOOL": "State University",
    }
    report = {"fill_values": {"FIELD_OF_STUDY": "Computer Science"}}
    assert align_fos_values_to_cs_policy(values, report) == "Computer Science"
    assert values["FIELD_OF_STUDY"] == "Data Science"
    assert values["DISCIPLINE"] == "Electrical and Computer Engineering"
    assert values["MAJOR"] == "Data Engineering"
    assert values["SCHOOL"] == "State University"
    for label in _KEEP_HYBRID:
        assert not fos_chip_fails_intent("Computer Science", f"{label} ×"), label
    for label in ("Nursing", "Psychology", "Law", "Electrical Engineering"):
        assert fos_chip_fails_intent("Data Science", label), label


def test_option_score_and_chip_sticks_for_remaining_engineering() -> None:
    import exp_workday_selectors as wd

    for label in _REJECT_ENGINEERING:
        assert wd._fos_option_score(label, "Computer Science") == -1, label
        assert not wd._fos_chip_sticks(
            f"{label} ×",
            label,
            invented=True,
            intent="Machine Learning",
        ), label
    for label in ("Computer Engineering", "Electrical and Computer Engineering", "Science-Computer"):
        assert wd._fos_option_score(label, "Computer Science") >= 1000, label
        assert wd._fos_chip_sticks(
            f"{label} ×",
            label,
            invented=False,
            intent="Computer Science",
        ), label
    assert wd._fos_option_score("Data Engineering", "Computer Science") != -1
    assert wd._fos_option_score("Communications Engineering", "Data Science") != -1


def test_taxonomy_science_data_and_suggested_machine_learning() -> None:
    from verified_select import field_of_study_taxonomy_match

    assert field_of_study_taxonomy_match("Data Science", "Science-Data")
    assert field_of_study_taxonomy_match("Machine Learning", "Machine Learning (Suggested)")
    assert not field_of_study_taxonomy_match("Computer Science", "Nuclear Engineering")
    assert not field_of_study_taxonomy_match("Data Science", "")
    assert not field_of_study_taxonomy_match("", "Computer Science")


def test_education_row_nuclear_blocks_ready() -> None:
    from field_done import filled_rows_honest, first_dishonest_row
    from page_progress import can_claim_ready, finalize_ready_flag

    report = _ready_base()
    report["ready_for_review"] = True
    report["filled"] = [
        {
            "type": "education/fieldOfStudy",
            "automation_id": "education/fieldOfStudy",
            "value": "Nuclear Engineering",
            "readback": "Nuclear Engineering ×",
            "verified": True,
            "ok": True,
        }
    ]
    detail = first_dishonest_row(report)
    assert detail is not None
    assert detail["reason"] in {"fos_chip_no_intent", "fos_chip_wrong_value"}
    assert not filled_rows_honest(report)
    assert can_claim_ready(report) is False
    finalize_ready_flag(report)
    assert report["ready_for_review"] is False
    assert report.get("ready_claim_refused") is True

    clean = _ready_base()
    clean["filled"] = [
        {
            "type": "education/fieldOfStudy",
            "value": "Computer Science",
            "readback": "Electrical and Computer Engineering ×",
            "verified": True,
            "ok": True,
        }
    ]
    assert filled_rows_honest(clean)
    assert can_claim_ready(clean) is True


def test_how_heard_wrong_chip_blocks_ready_and_person_trap_clears() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear
    from fast_fill import how_heard_chip_matches_intent
    from field_done import filled_rows_honest, first_dishonest_row
    from page_progress import can_claim_ready

    assert not how_heard_chip_matches_intent("1 item selected, Indeed", "LinkedIn")
    assert not how_heard_chip_matches_intent("1 item selected, LinkedIn", "Indeed")
    assert how_heard_chip_matches_intent("1 item selected, LinkedIn ×", "LinkedIn")
    assert not how_heard_chip_matches_intent("0 items selected, LinkedIn", "LinkedIn")
    assert not how_heard_chip_matches_intent(
        "1 item selected, Connection in the company", "LinkedIn"
    )
    assert _how_heard_wrong_chip_should_clear(
        "1 item selected, Connection in the company", "LinkedIn"
    )
    assert _how_heard_wrong_chip_should_clear("1 item selected, Indeed", "LinkedIn")
    assert not _how_heard_wrong_chip_should_clear("0 items selected", "LinkedIn")
    assert not _how_heard_wrong_chip_should_clear("1 item selected, LinkedIn", "LinkedIn")
    assert not _how_heard_wrong_chip_should_clear("Job Board", "LinkedIn")

    report = _ready_base()
    report["filled"] = [
        {
            "type": "HOW_HEARD",
            "value": "LinkedIn",
            "readback": "1 item selected, Indeed",
            "verified": True,
            "ok": True,
        }
    ]
    detail = first_dishonest_row(report)
    assert detail is not None
    assert detail["reason"] == "how_heard_chip_wrong"
    assert not filled_rows_honest(report)
    assert can_claim_ready(report) is False

    trap = _ready_base()
    trap["filled"] = [
        {
            "type": "HOW_HEARD",
            "value": "LinkedIn",
            "readback": "1 item selected, Connection in the company",
            "verified": True,
            "ok": True,
        }
    ]
    trap_detail = first_dishonest_row(trap)
    assert trap_detail is not None
    assert trap_detail["reason"] == "how_heard_person_link_trap"
    assert can_claim_ready(trap) is False


def test_override_does_not_hide_wrong_how_heard_chip() -> None:
    from field_done import filled_rows_honest, first_dishonest_row
    from page_progress import can_claim_ready

    report = _ready_base()
    report["how_heard_chip_override"] = True
    report["filled"] = [
        {
            "type": "HOW_HEARD",
            "value": "LinkedIn",
            "readback": "1 item selected, Indeed",
            "verified": True,
            "ok": True,
        }
    ]
    detail = first_dishonest_row(report)
    assert detail is not None
    assert detail["reason"] == "how_heard_chip_wrong"
    assert not filled_rows_honest(report)
    assert can_claim_ready(report) is False


def test_scorecard_rejects_success_with_dishonest_fos_or_how_heard() -> None:
    from scorecard_fast import assert_honest_advance

    bad_fos = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "SUCCESS",
        "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
        "filled": [
            {
                "type": "education/fieldOfStudy",
                "value": "Marine Engineering",
                "readback": "Marine Engineering ×",
                "verified": True,
                "ok": True,
            }
        ],
    }
    try:
        assert_honest_advance(bad_fos, path=Path("x.json"))
        raise AssertionError("expected dishonest FoS SUCCESS to fail the scorecard")
    except AssertionError as exc:
        assert "dishonest fill" in str(exc)

    bad_hh = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "SUCCESS",
        "workday": {
            "verdict": "SUCCESS",
            "filled": [
                {
                    "type": "HOW_HEARD",
                    "value": "LinkedIn",
                    "readback": "1 item selected, Indeed",
                    "verified": True,
                    "ok": True,
                }
            ],
        },
    }
    try:
        assert_honest_advance(bad_hh, path=Path("x.json"))
        raise AssertionError("expected nested workday dishonest HH to fail")
    except AssertionError as exc:
        assert "dishonest fill" in str(exc)
        assert "how_heard_chip_wrong" in str(exc)

    ok = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "FAIL",
        "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
        "filled": [
            {
                "type": "education/fieldOfStudy",
                "value": "Marine Engineering",
                "readback": "Marine Engineering ×",
                "verified": True,
                "ok": True,
            }
        ],
    }
    assert_honest_advance(ok, path=Path("x.json"))


def test_taxonomy_demotes_success_for_fos_and_how_heard() -> None:
    from fail_taxonomy import apply_midwizard_to_decision, classify_attempt

    nuclear = {
        "never_submit": True,
        "platform": "workday",
        "verdict": "SUCCESS",
        "fill_values": {"FIELD_OF_STUDY": "Computer Science"},
        "filled": [
            {
                "type": "education/fieldOfStudy",
                "value": "Nuclear Engineering",
                "readback": "Nuclear Engineering ×",
                "verified": True,
                "ok": True,
            }
        ],
    }
    out = classify_attempt(nuclear, {"success": True, "verdict": "SUCCESS", "reasons": []})
    assert out["code"] == "FAIL_WRONG_VALUE"
    assert out["fixable"] is True
    assert any("fos_chip" in r for r in out["reasons"])
    demoted = apply_midwizard_to_decision(
        nuclear, {"success": True, "verdict": "SUCCESS", "reasons": []}
    )
    assert demoted["success"] is False
    assert demoted["verdict"] == "FAIL_WRONG_VALUE"

    missed = {
        "never_submit": True,
        "platform": "workday",
        "missed": [{"type": "FIELD_OF_STUDY", "reason": "fos_chip_no_intent", "verified": False}],
    }
    missed_out = classify_attempt(missed, {"success": True, "verdict": "SUCCESS", "reasons": []})
    assert missed_out["code"] == "FAIL_WRONG_VALUE"
    assert any("fos_chip_no_intent" in r for r in missed_out["reasons"])

    indeed = {
        "never_submit": True,
        "filled": [
            {
                "type": "HOW_HEARD",
                "value": "LinkedIn",
                "readback": "1 item selected, Indeed",
                "verified": True,
                "ok": True,
            }
        ],
    }
    hh = classify_attempt(indeed, {"success": True, "verdict": "SUCCESS", "reasons": []})
    assert hh["code"] == "FAIL_WRONG_VALUE"
    assert any("how_heard_chip_wrong" in r for r in hh["reasons"])


def test_how_heard_override_string_and_scope_and_skip() -> None:
    from field_done import filled_rows_honest, how_heard_skip_offpage_demote
    from verified_select import (
        fos_skip_allows_advance,
        how_heard_report_chip_allows_advance,
        how_heard_scope_reject_aid,
    )

    poison = {
        "type": "HOW_HEARD",
        "value": "LinkedIn",
        "readback": "LinkedIn",
        "verified": True,
        "ok": True,
    }
    assert filled_rows_honest({"how_heard_chip_override": " yes ", "filled": [poison]})
    assert not filled_rows_honest({"how_heard_chip_override": "false", "filled": [poison]})
    phone = {
        "type": "PHONE",
        "value": "4055550100",
        "readback": "405-555-0199",
        "verified": True,
        "ok": True,
    }
    assert how_heard_skip_offpage_demote(
        {"how_heard_chip_override": "1"}, phone, live_snip=""
    ) is False
    assert how_heard_skip_offpage_demote(
        {"how_heard_chip_override": "true"}, poison, live_snip="   "
    )

    assert how_heard_scope_reject_aid("formField-countryRegion") is False
    assert how_heard_scope_reject_aid("addressSection_country") is True
    assert how_heard_scope_reject_aid("formField-country") is True
    assert how_heard_scope_reject_aid("") is False

    assert how_heard_report_chip_allows_advance(
        {"filled": [{"type": "HOW_HEARD", "ok": True, "readback": "LinkedIn"}]}
    ) is False
    assert how_heard_report_chip_allows_advance(
        {
            "filled": [
                {
                    "type": "HOW_HEARD",
                    "committed": True,
                    "readback": "1 item selected, Joveo",
                }
            ]
        }
    ) is True
    assert how_heard_report_chip_allows_advance(
        {
            "filled": [
                {
                    "type": "HOW_HEARD",
                    "verified": True,
                    "readback": "1 item selected, United States of America (+1)",
                }
            ]
        }
    ) is False

    assert fos_skip_allows_advance(
        {
            "missed": [
                {
                    "automation_id": "formField-fieldOfStudy",
                    "reason": "no_matching_option",
                }
            ]
        }
    ) is True
    assert fos_skip_allows_advance(
        {"missed": [{"type": "PHONE", "reason": "no_matching_option"}]}
    ) is False


def _run_budget(monkeypatch, chips: list[str]):
    import exp_workday_selectors as wd

    cleared: list[bool] = []

    async def hang(*_a, **_k):
        await asyncio.sleep(30)

    async def collect(_page):
        return list(chips)

    async def clear(_page, _cands):
        cleared.append(True)
        return True

    class _P:
        def set_default_timeout(self, _ms):
            return None

        async def press(self, _k):
            return None

    monkeypatch.setattr(wd, "_fill_education_field_of_study_impl", hang)
    monkeypatch.setattr(wd, "_collect_fos_chip_readbacks", collect)
    monkeypatch.setattr(wd, "_clear_fos_mismatched_chip", clear)
    monkeypatch.setattr(wd, "FOS_BUDGET_S", 0.05)
    phase: dict = {}
    report: dict = {}
    asyncio.run(wd._fill_education_field_of_study(_P(), {}, phase, report=report))
    return phase, report, cleared


def test_budget_never_commits_remaining_named_engineering(monkeypatch) -> None:
    chips = [f"{label} ×" for label in _REJECT_ENGINEERING]
    phase, report, cleared = _run_budget(monkeypatch, chips)
    assert not phase.get("filled"), phase
    assert phase["missed"][0]["reason"] == "fos_chip_no_intent"
    assert not phase["missed"][0]["verified"]
    assert cleared
    assert report["missed"][0]["reason"] == "fos_chip_no_intent"


def test_budget_commits_computer_engineering_not_soft_data(monkeypatch) -> None:
    phase, report, cleared = _run_budget(monkeypatch, ["Computer Engineering ×"])
    assert phase["filled"][0]["reason"] == "fos_chip_committed_after_budget"
    assert report["filled"][0]["verified"] is True
    assert not cleared

    phase2, report2, cleared2 = _run_budget(
        monkeypatch, ["Electrical and Computer Engineering ×"]
    )
    assert phase2["filled"][0]["reason"] == "fos_chip_committed_after_budget"
    assert report2["filled"][0]["verified"] is True
    assert not cleared2

    phase3, _report3, cleared3 = _run_budget(monkeypatch, ["Data Engineering ×"])
    assert not phase3.get("filled"), phase3
    assert phase3["missed"][0]["reason"] == "fos_budget_timeout"
    assert not cleared3

    phase4, _report4, cleared4 = _run_budget(monkeypatch, ["Communications Engineering ×"])
    assert not phase4.get("filled"), phase4
    assert phase4["missed"][0]["reason"] == "fos_budget_timeout"
    assert not cleared4
