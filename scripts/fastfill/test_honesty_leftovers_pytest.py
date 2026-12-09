#!/usr/bin/env python3
"""Honesty tests: leftovers and COMPLETE/SUCCESS alignment."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from page_progress import align_vision_complete_with_leftovers, apply_progress_verdict_gates  # noqa: E402


def _vision_complete() -> dict:
    return {
        "complete": True,
        "verdict": "COMPLETE",
        "empty_fields": [],
        "source": "dom",
        "confidence": "high",
        "never_submit": True,
        "submit_clicked": False,
    }


def test_hard_leftovers_demote_vision_complete() -> None:
    report = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "Phone", "type": "PHONE", "reason": "live_required_empty"}],
        "vision_judge_live": _vision_complete(),
    }
    align_vision_complete_with_leftovers(report)
    vj = report["vision_judge_live"]
    assert vj["complete"] is False
    assert vj["verdict"] == "FAIL_BLANK"
    assert vj.get("misaligned_leftovers") == 1


def test_essay_leftovers_do_not_demote_vision_complete() -> None:
    report = {
        "verdict": "SUCCESS",
        "leftovers": [
            {"label": "Why this role?", "type": "COVER_LETTER", "essay": True, "reason": "no_value"}
        ],
        "vision_judge_live": _vision_complete(),
    }
    align_vision_complete_with_leftovers(report)
    vj = report["vision_judge_live"]
    assert vj["complete"] is True
    assert vj["verdict"] == "COMPLETE"
    assert "misaligned_leftovers" not in vj


def test_progress_gate_demotes_success_when_hard_leftovers_remain() -> None:
    report = {
        "verdict": "SUCCESS",
        "leftovers": [{"label": "Gender", "type": "GENDER", "reason": "live_required_empty"}],
        "workday": {"verdict": "SUCCESS"},
        "vision_judge_live": _vision_complete(),
    }
    apply_progress_verdict_gates(report)
    assert report["verdict"] == "FAIL"
    assert report.get("verdict_reason") == "leftovers_remain"
    assert report["workday"]["verdict"] == "FAIL"
