#!/usr/bin/env python3
"""Pure FoS regressions: no Playwright/browser required."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.fast_unit


def test_fos_typed_filter_computer_is_not_a_chip():
    """Typed filter text is not a committed FoS chip."""
    from verified_select import field_of_study_committed

    assert not field_of_study_committed(
        "computer", ["Computer Science"], dom_chip=True
    )
    assert not field_of_study_committed(
        "computer science", ["Computer Science"], dom_chip=True
    )
    assert field_of_study_committed(
        "Science-Computer", ["Computer Science"], dom_chip=True
    )
    assert field_of_study_committed(
        "Field of Study* Computer Science x", ["Computer Science"], dom_chip=True
    )


def test_fos_arts_other_not_committed_for_cs_intent():
    from verified_select import field_of_study_committed, field_of_study_taxonomy_match

    assert not field_of_study_taxonomy_match("Computer Science", "Arts-Other")
    assert not field_of_study_committed(
        "Field of Study* Arts-Other",
        ["Computer Science"],
        dom_chip=True,
    )
    assert not field_of_study_committed(
        "Arts-Other",
        ["Computer Science", "Other"],
        dom_chip=True,
    )


def test_action_judge_wrong_autofill_fos():
    from action_judge import judge_field_action

    row = judge_field_action(
        field="education/fieldOfStudy",
        before="Arts-Other",
        after="Arts-Other",
        intent="Computer Science",
        action="fill",
    )
    assert row["verdict"] == "wrong_autofill"
    assert row["reason"] == "autofill_mismatch_intent"
    assert row["thrash"] is False


def test_supervisor_wrong_autofill_not_ok():
    from action_supervisor import ActionSupervisor

    async def _run() -> None:
        with tempfile.TemporaryDirectory() as td:
            report: dict = {"_attempt_cycle_dir": td}
            sup = ActionSupervisor(td)
            audit = await sup.audit_after_action(
                report,
                field="education/fieldOfStudy",
                field_type="FIELD_OF_STUDY",
                intent="Computer Science",
                before="Arts-Other",
                after="Arts-Other",
                action="fill",
            )
            assert audit["supervisor_verdict"] == "WRONG"
            assert audit["judge_verdict"] == "wrong_autofill"

    asyncio.run(_run())


def test_fos_taxonomy_science_computer_matches_cs():
    from verified_select import field_of_study_committed, field_of_study_taxonomy_match

    assert field_of_study_taxonomy_match("Computer Science", "Science-Computer")
    assert field_of_study_committed(
        "Field of Study* Science-Computer x",
        ["Computer Science"],
        dom_chip=True,
    )
    assert field_of_study_committed(
        "1 item selected, Science-Computer",
        ["Computer Science"],
    )


def test_workday_wrap_text_has_chip_bare_label():
    from verified_select import workday_wrap_text_has_chip

    assert workday_wrap_text_has_chip("Field of Study* Science-Computer")
    assert not workday_wrap_text_has_chip("Field of Study* Select One")


def test_degree_display_matches_master_intent():
    from gh_select import _score_option
    from verified_select import (
        degree_commit_ok,
        degree_display_matches_intent,
        looks_like_workday_internal_id,
    )

    assert looks_like_workday_internal_id("3fa85f64-5717-4562-b3fc-2c963f66afa6")
    assert not looks_like_workday_internal_id("Master's Degree")
    assert degree_display_matches_intent("Master's Degree", "Master's Degree")
    assert degree_display_matches_intent("Master of Science (M.S.)", "Master's Degree")
    assert degree_display_matches_intent("M.S.", "Master's Degree")
    assert degree_display_matches_intent("Degree*\nMaster", "Master's Degree")
    assert not degree_display_matches_intent(
        "3fa85f64-5717-4562-b3fc-2c963f66afa6", "Master's Degree"
    )
    assert not degree_display_matches_intent("Accounting", "Master's Degree")
    assert not degree_display_matches_intent(
        "Masters of Technology", "Master's Degree"
    )
    assert not degree_display_matches_intent("Bachelor's Degree", "Master's Degree")

    loose = ["Master's Degree", "Masters", "Master", "M.S."]
    assert degree_commit_ok("Master's Degree", "Master's Degree", aliases=loose)
    assert degree_commit_ok("Master of Science", "Master's Degree", aliases=loose)
    assert not degree_commit_ok("", "Master's Degree", aliases=loose)
    assert not degree_commit_ok(
        "Master's Degree",
        "Master's Degree",
        algorithm="first_visible_option",
        aliases=loose,
    )
    assert not degree_commit_ok("Accounting", "Master's Degree", aliases=loose)
    assert not degree_commit_ok(
        "Masters of Technology", "Master's Degree", aliases=loose
    )
    associate = "Degree*\nAssociate in Business - Business Administration (Associates)"
    assert not degree_display_matches_intent(associate, "Master's Degree")
    assert not degree_commit_ok(associate, "Master's Degree", aliases=loose)
    assert not degree_commit_ok(
        "8501f3d174481001e77134636df80000", "Master's Degree", aliases=loose
    )
    assert not degree_commit_ok("Bachelor's Degree", "Master's Degree", aliases=loose)
    assert degree_commit_ok(
        "Degree*\nMasters Degree", "Master's Degree", aliases=loose
    )

    assert _score_option("Masters of Technology", "Master's Degree") == 0
    assert _score_option("Accounting", "Master's Degree") == 0
    assert _score_option("Master's Degree", "Master") >= 70


def test_degree_master_label_field_done():
    from field_done import field_is_done_from_readback
    from field_map import DEGREE

    v = field_is_done_from_readback(
        "Degree*\nMaster",
        {"type": DEGREE},
        "Master's Degree",
    )
    assert v.ok, v.reason


def test_fos_skip_allows_advance_helper():
    from verified_select import fos_skip_allows_advance

    assert fos_skip_allows_advance(None) is False
    assert fos_skip_allows_advance({}) is False
    assert fos_skip_allows_advance({"fos_skip": True}) is True
    assert fos_skip_allows_advance(
        {
            "filled": [
                {
                    "type": "FIELD_OF_STUDY",
                    "automation_id": "education/educationSection_fieldOfStudy",
                    "reason": "no_matching_option",
                    "fos_skip": True,
                    "optional_miss": True,
                }
            ]
        }
    ) is True
    assert fos_skip_allows_advance(
        {"filled": [{"type": "FIELD_OF_STUDY", "verified": True, "reason": "fos_chip_match"}]}
    ) is False


def test_experience_fos_gate_is_before_contract_advance():
    import inspect

    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_c_experience)
    assert src.find("_fail_experience_if_fos_uncommitted") < src.find(
        "_contract_advance_page"
    )
    assert wd._advance_block_reason(
        [{"id": "formField-fieldOfStudy", "reason": "empty_required", "label": "Field of Study*"}]
    ) == "fos_uncommitted"


def test_value_matches_fos_taxonomy():
    from verified_select import value_matches_readback

    assert value_matches_readback("Computer Science", "Science-Computer")
    assert not value_matches_readback("Computer Science", "Arts-Other")


def test_gate_degree_hash_wrong_suppressed_when_master_ok():
    """Hash-written degree values must not be treated as unresolved if UI is OK."""
    from reliability_gate import _field_resolved_ok_in_report, _wrong_values_from_steps

    report = {
        "filled": [
            {
                "type": "select_one:Degree",
                "value": "Master's Degree",
                "readback": "Master",
                "ok": True,
                "verified": True,
                "automation_id": "select_one:Degree",
            },
            {
                "type": "education/degree",
                "value": "Master's Degree",
                "readback": "Master's Degree",
                "ok": True,
                "verified": True,
                "automation_id": "education/degree",
            },
        ],
        "leftovers": [{"label": "formField-degree", "reason": "already_correct_skip"}],
    }
    assert _field_resolved_ok_in_report("DEGREE", report)

    log_text = (
        'action_audit | DEGREE (formField-degree) "" -> "8ad570cd421e10e1a4821a0d8ffc2e82" '
        "via=workday_automation_id reason=WRONG:empty_to_filled\n"
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
        f.write(log_text)
        log_path = Path(f.name)
    try:
        wrong = _wrong_values_from_steps(None, log_path, report)
        assert wrong == [], wrong
    finally:
        log_path.unlink(missing_ok=True)
