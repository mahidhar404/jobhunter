#!/usr/bin/env python3
"""Honesty snugness: EXIT0≠PASS, vision/leftover align, review_finalized, nested SUCCESS.

No browser. Dummy fixtures only.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _vision_ok() -> dict:
    return {
        "complete": True,
        "verdict": "COMPLETE",
        "empty_fields": [],
        "never_submit": True,
        "submit_clicked": False,
        "source": "dom",
        "confidence": "high",
    }


def test_exit0_is_not_pass() -> None:
    from eval_suite import gate_exit_code
    from regression_gates import live_pass_from_gate

    quality_fail = {
        "safety_fail_n": 0,
        "quality_fail_n": 1,
        "safety": {"never_submit_all": True},
    }
    rows = [{"pass": False, "slo_fails": ["verified_coverage=0.5<0.9"], "never_submit": True}]
    assert gate_exit_code(rows, quality_fail) == 0
    # Diagnostic exit 0 is not a fill PASS.
    assert live_pass_from_gate(None, exit_code=0) is False
    assert live_pass_from_gate({"pass": True}, exit_code=0) is False
    assert live_pass_from_gate({"gym_pass": True, "pass": True}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": False}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": True}, exit_code=99) is True
    assert live_pass_from_gate(
        {"confidence_lane": "live_workday_artifact", "pass": True},
        exit_code=0,
    ) is True
    assert live_pass_from_gate(
        {"confidence_lane": "live_workday_artifact", "pass": False},
        exit_code=0,
    ) is False


def test_vision_complete_demoted_when_leftovers_remain() -> None:
    from page_progress import (
        align_vision_complete_with_leftovers,
        apply_progress_verdict_gates,
        can_claim_ready,
        reconcile_vision_with_done,
    )

    report = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "email", "reason": "live_required_empty"}],
        "vision_judge_live": _vision_ok(),
    }
    align_vision_complete_with_leftovers(report)
    vj = report["vision_judge_live"]
    assert vj["complete"] is False
    assert vj["verdict"] == "FAIL_BLANK"
    assert vj.get("misaligned_leftovers") == 1
    assert report.get("vision_incomplete") is True
    assert can_claim_ready(report) is False

    minted = {
        "verdict": "FAIL",
        "leftovers": [{"label": "Phone", "type": "PHONE"}],
        "filled": [
            {
                "type": "NAME_FIRST",
                "label": "First Name",
                "verified": True,
                "ok": True,
                "value": "Test",
                "readback": "Test",
            }
        ],
        "vision_judge_live": {
            "complete": False,
            "verdict": "FAIL_BLANK",
            "empty_fields": [{"label": "First Name", "kind": "blank", "required": True}],
            "never_submit": True,
        },
    }
    reconcile_vision_with_done(minted)
    # Even if first/last empties are dropped as done, leftovers block COMPLETE.
    assert minted["vision_judge_live"]["complete"] is False
    assert minted["vision_judge_live"]["verdict"] != "COMPLETE"

    gated = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "Gender", "type": "GENDER"}],
        "workday": {"verdict": "SUCCESS"},
        "vision_judge_live": _vision_ok(),
    }
    apply_progress_verdict_gates(gated)
    assert gated["verdict"] == "FAIL"
    assert gated["workday"]["verdict"] == "FAIL"
    assert gated["vision_judge_live"]["complete"] is False


def test_finalize_verdict_refuses_complete_with_leftover_count() -> None:
    from vision_judge import finalize_verdict

    out = finalize_verdict(
        {
            "source": "dom",
            "confidence": "high",
            "empty_fields": [],
            "leftover_count": 2,
            "leftovers": [{"label": "email"}, {"label": "phone"}],
        }
    )
    assert out["complete"] is False
    assert out["verdict"] != "COMPLETE"


def test_review_finalized_guards() -> None:
    from fast_fill import apply_review_finalized_claim

    clean = {
        "verdict": "FAIL",
        "leftovers": [],
        "required_empty_after_fill": [],
        "required_empty_before_advance": [],
        "review_finalized": {"stale_flags": []},
        "vision_judge_live": _vision_ok(),
    }
    apply_review_finalized_claim(clean)
    assert clean["verdict"] == "SUCCESS"
    assert clean["review_finalized"]["claimed_ready"] is True
    assert clean["ready_for_review"] is True

    # Prior SUCCESS + leftovers → refuse, do not keep SUCCESS.
    dirty = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "email", "reason": "live_required_empty"}],
        "review_finalized": {},
        "vision_judge_live": _vision_ok(),
    }
    apply_review_finalized_claim(dirty)
    assert dirty["verdict"] == "FAIL"
    assert dirty["review_finalized"]["claimed_ready"] is False
    assert dirty["review_finalized"]["remaining_leftovers"]
    assert dirty["ready_for_review"] is False

    # Prior SUCCESS without vision → refuse.
    no_vision = {
        "verdict": "SUCCESS",
        "leftovers": [],
        "review_finalized": {},
    }
    apply_review_finalized_claim(no_vision)
    assert no_vision["verdict"] == "FAIL"
    assert no_vision["review_finalized"]["claimed_ready"] is False

    # Finalize path: never mint SUCCESS from FAIL.
    no_mint = {
        "verdict": "FAIL",
        "verdict_reason": "progress_budget_stop",
        "leftovers": [],
        "review_finalized": {},
        "vision_judge_live": _vision_ok(),
    }
    apply_review_finalized_claim(no_mint, allow_promote=False)
    assert no_mint["verdict"] == "FAIL"
    assert no_mint.get("verdict_reason") == "progress_budget_stop"
    assert no_mint["review_finalized"]["claimed_ready"] is False


def test_nested_workday_success_never_booked_alone() -> None:
    from fast_fill import _finalize, _merge_workday_into_report
    from page_progress import apply_progress_verdict_gates, sync_nested_workday_verdict
    from scorecard_fast import assert_honest_advance

    report = {
        "verdict": "FAIL",
        "verdict_reason": "leftovers_remain",
        "workday": {"verdict": "SUCCESS"},
        "metrics": {"verdict": "SUCCESS"},
        "leftovers": [{"label": "Gender", "type": "GENDER"}],
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["verdict"] == "FAIL"
    assert report["metrics"]["verdict"] == "FAIL"

    merged = {"verdict": "FAIL", "leftovers": [], "pages_seen": [], "filled": []}
    _merge_workday_into_report(
        merged,
        {"verdict": "SUCCESS", "ready_for_review": False, "leftovers": []},
        {},
    )
    assert merged["verdict"] != "SUCCESS"
    assert merged["workday"]["verdict"] != "SUCCESS"

    gated = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "Gender", "type": "GENDER"}],
        "workday": {"verdict": "SUCCESS"},
        "entry_prepass": {"final_clicks": 0},
        "filled": [],
    }
    apply_progress_verdict_gates(gated)
    assert gated["verdict"] == "FAIL"
    assert gated["workday"]["verdict"] == "FAIL"

    out = _finalize(
        {
            "verdict": "SUCCESS",
            "leftovers": [{"label": "Gender", "type": "GENDER"}],
            "workday": {"verdict": "SUCCESS"},
            "filled": [],
            "entry_prepass": {"final_clicks": 0},
            "extracted_count": 1,
        }
    )
    assert out["verdict"] == "FAIL"
    assert out["workday"]["verdict"] == "FAIL"

    try:
        assert_honest_advance(
            {
                "never_submit": True,
                "submit_clicked": False,
                "verdict": "FAIL",
                "workday": {"verdict": "SUCCESS"},
            }
        )
        raise AssertionError("expected nested SUCCESS alone to fail scorecard")
    except AssertionError as e:
        assert "nested workday SUCCESS" in str(e)


def test_agent2_complete_with_leftovers() -> None:
    from regression_gates import check_agent2_vision

    fails = check_agent2_vision(
        {
            "complete": True,
            "empty_fields": [],
            "source": "dom",
            "verdict": "COMPLETE",
            "never_submit": True,
        },
        shot_exists=False,
        leftovers=[{"label": "email", "reason": "live_required_empty"}],
    )
    assert "agent2_complete_with_leftovers" in fails
    ok = check_agent2_vision(
        {
            "complete": True,
            "empty_fields": [],
            "source": "dom",
            "verdict": "COMPLETE",
            "never_submit": True,
        },
        shot_exists=False,
        leftovers=[{"label": "Cover letter", "essay": True}],
    )
    assert "agent2_complete_with_leftovers" not in ok


def main() -> int:
    test_exit0_is_not_pass()
    test_vision_complete_demoted_when_leftovers_remain()
    test_finalize_verdict_refuses_complete_with_leftover_count()
    test_review_finalized_guards()
    test_nested_workday_success_never_booked_alone()
    test_agent2_complete_with_leftovers()
    print("test_honesty_snugness: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
