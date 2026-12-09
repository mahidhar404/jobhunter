#!/usr/bin/env python3
"""Honesty tests: nested SUCCESS cannot survive top-level FAIL states."""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fast_fill import _finalize, _merge_workday_into_report  # noqa: E402
from page_progress import sync_nested_workday_verdict  # noqa: E402
from scorecard_fast import assert_honest_advance  # noqa: E402


def test_sync_nested_success_survives_report_cycle() -> None:
    """A row that points back at the parent must not blow the stack."""
    workday: dict = {"verdict": "SUCCESS"}
    workday["back"] = workday
    report = {
        "verdict": "FAIL",
        "verdict_reason": "filled_rows_not_honest",
        "workday": workday,
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["verdict"] == "FAIL"
    assert report["workday"]["verdict_reason"] == "filled_rows_not_honest"


def test_sync_nested_success_demotes_workday_and_metrics() -> None:
    report = {
        "verdict": "FAIL",
        "verdict_reason": "leftovers_remain",
        "workday": {"verdict": "SUCCESS"},
        "metrics": {"verdict": "SUCCESS"},
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["verdict"] == "FAIL"
    assert report["metrics"]["verdict"] == "FAIL"
    assert report["workday"]["verdict_reason"] == "leftovers_remain"


def test_scorecard_rejects_nested_metrics_success_without_top_success() -> None:
    bad = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "FAIL",
        "metrics": {"verdict": "SUCCESS"},
        "workday": {"verdict": "FAIL", "metrics": {"verdict": "SUCCESS"}},
    }
    try:
        assert_honest_advance(bad, path=Path("x.json"))
        raise AssertionError("expected nested metrics SUCCESS check to fail")
    except AssertionError as e:
        assert "metrics SUCCESS" in str(e)


def test_scorecard_rejects_nested_workday_success_without_top_success() -> None:
    bad = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "FAIL",
        "workday": {"verdict": "SUCCESS"},
    }
    try:
        assert_honest_advance(bad, path=Path("x.json"))
        raise AssertionError("expected nested workday SUCCESS check to fail")
    except AssertionError as e:
        assert "nested workday SUCCESS" in str(e)

    row_bad = {
        "never_submit": True,
        "submit_clicked": False,
        "verdict": "FAIL",
        "rows": [{"verdict": "FAIL", "platform": "workday", "workday": {"verdict": "SUCCESS"}}],
    }
    try:
        assert_honest_advance(row_bad, path=Path("x.json"))
        raise AssertionError("expected row nested workday SUCCESS to fail")
    except AssertionError as e:
        assert "eval row nested workday SUCCESS" in str(e)


def test_merge_does_not_promote_parent_fail_when_workday_ready() -> None:
    report = {
        "verdict": "FAIL",
        "verdict_reason": "leftovers_remain",
        "leftovers": [{"label": "Gender", "type": "GENDER"}],
        "pages_seen": [],
        "filled": [],
    }
    _merge_workday_into_report(
        report,
        {
            "verdict": "SUCCESS",
            "ready_for_review": True,
            "leftovers": [],
            "metrics": {"verdict": "SUCCESS"},
        },
        {},
    )
    assert report["verdict"] == "FAIL"
    assert report["workday"]["verdict"] == "FAIL"
    assert report["workday"]["metrics"]["verdict"] == "FAIL"
    assert report["ready_for_review"] is False
    assert report["workday"]["ready_for_review"] is False


def test_sync_aligns_stale_nested_fail_when_top_is_ready() -> None:
    """N5: four PASS reports kept workday FAIL while the top was ready_for_review."""
    report = {
        "verdict": "SUCCESS",
        "ready_for_review": True,
        "never_submit": True,
        "submit_clicked": False,
        "workday": {
            "verdict": "FAIL",
            "ready_for_review": False,
            "verdict_reason": "multipage_incomplete_not_ready_for_review",
        },
    }
    sync_nested_workday_verdict(report)
    assert report["verdict"] == "SUCCESS"
    assert report["ready_for_review"] is True
    assert report["workday"]["verdict"] == "SUCCESS"
    assert report["workday"]["ready_for_review"] is True
    assert report["workday"]["verdict_reason"] == "aligned_to_top_ready_for_review"


def test_sync_does_not_paint_nested_success_over_validation() -> None:
    report = {
        "verdict": "SUCCESS",
        "ready_for_review": True,
        "never_submit": True,
        "submit_clicked": False,
        "workday": {
            "verdict": "FAIL",
            "ready_for_review": False,
            "validation_after_advance": "Errors found",
        },
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["verdict"] == "FAIL"
    assert report["workday"]["ready_for_review"] is False


def test_sync_clears_nested_ready_when_top_is_not_ready() -> None:
    report = {
        "verdict": "FAIL",
        "ready_for_review": False,
        "never_submit": True,
        "submit_clicked": False,
        "workday": {"verdict": "FAIL", "ready_for_review": True},
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["verdict"] == "FAIL"
    assert report["workday"]["ready_for_review"] is False


def test_sync_demotes_phase_and_row_nested_success() -> None:
    report = {
        "verdict": "FAIL",
        "verdict_reason": "leftovers_remain",
        "workday": {
            "verdict": "FAIL",
            "metrics": {"verdict": "SUCCESS"},
            "phase_e": {"verdict": "SUCCESS"},
        },
        "rows": [
            {"verdict": "SUCCESS", "platform": "workday"},
            {
                "verdict": "FAIL",
                "workday": {"verdict": "SUCCESS"},
            },
        ],
    }
    sync_nested_workday_verdict(report)
    assert report["workday"]["metrics"]["verdict"] == "FAIL"
    assert report["workday"]["phase_e"]["verdict"] == "FAIL"
    assert report["rows"][0]["verdict"] == "FAIL"
    assert report["rows"][1]["workday"]["verdict"] == "FAIL"
    assert report["workday"]["metrics"]["verdict_reason"] == "leftovers_remain"


def test_finalize_preserves_submit_clicked_evidence() -> None:
    report = {
        "verdict": "SUCCESS",
        "submit_clicked": True,
        "never_submit": True,
        "filled": [],
        "leftovers": [],
        "extracted_count": 0,
    }
    try:
        _finalize(report)
    except AssertionError as exc:
        assert "never_submit" in str(exc) or "submit_clicked" in str(exc)
    else:
        raise AssertionError("expected never_submit violation to fail closed")
    assert report["submit_clicked"] is True
    assert report["never_submit"] is False
    assert report["verdict"] == "FAIL"
    assert report["verdict_reason"] == "never_submit_violated"


def test_finalize_and_merge_clear_nested_success_when_leftovers_remain() -> None:
    merged = {"verdict": "FAIL", "leftovers": [], "pages_seen": [], "filled": []}
    _merge_workday_into_report(
        merged,
        {"verdict": "SUCCESS", "ready_for_review": False, "leftovers": []},
        {},
    )
    assert merged["verdict"] == "FAIL"
    assert merged["workday"]["verdict"] == "FAIL"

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


def test_cyclic_finalize_still_writes_report_json(tmp_path: Path) -> None:
    """ACE ace_retest_1793345653: RecursionError in _demote_success_tree dropped report.json."""
    from fast_fill import report_for_json

    workday: dict = {"verdict": "SUCCESS", "metrics": {"verdict": "SUCCESS"}}
    report = {
        "verdict": "FAIL",
        "verdict_reason": "filled_rows_not_honest",
        "never_submit": True,
        "submit_clicked": False,
        "filled": [],
        "leftovers": [{"label": "Field of Study", "type": "FIELD_OF_STUDY"}],
        "entry_prepass": {"final_clicks": 0},
        "extracted_count": 1,
        "workday": workday,
    }
    workday["back"] = workday
    report["rows"] = [{"verdict": "SUCCESS", "workday": workday}]
    out = _finalize(report)
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report_for_json(out)), encoding="utf-8")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert path.is_file() and path.stat().st_size > 0
    assert saved["verdict"] == "FAIL"
    assert saved["workday"]["verdict"] == "FAIL"
    assert saved["workday"]["metrics"]["verdict"] == "FAIL"
    assert "<circular>" in json.dumps(saved["workday"])
