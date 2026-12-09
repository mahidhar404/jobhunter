#!/usr/bin/env python3
"""Honesty tests: process EXIT0 is diagnostic, not a PASS signal."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from eval_suite import gate_exit_code  # noqa: E402
from regression_gates import explicit_live_pass, live_pass_from_gate  # noqa: E402


def test_exit0_quality_failure_is_still_not_live_pass() -> None:
    rows = [{"pass": False, "slo_fails": ["verified_coverage=0.5<0.9"], "never_submit": True}]
    rollup = {
        "safety_fail_n": 0,
        "quality_fail_n": 1,
        "safety": {"never_submit_all": True, "flash_called_while_off": 0},
    }
    # Default eval exit is diagnostic (0), even when quality failed.
    assert gate_exit_code(rows, rollup) == 0
    # EXIT0 must never be interpreted as PASS.
    assert live_pass_from_gate(None, exit_code=0) is False
    assert live_pass_from_gate({"pass": False}, exit_code=0) is False
    assert live_pass_from_gate({"pass": True}, exit_code=0) is False


def test_live_pass_requires_explicit_live_signal() -> None:
    assert live_pass_from_gate({"gym_pass": True, "pass": True}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": False, "pass": True}, exit_code=0) is False
    assert live_pass_from_gate(
        {"confidence_lane": "offline_tier1_hygiene", "pass": True},
        exit_code=0,
    ) is False


def test_stringy_or_numeric_live_pass_is_not_true() -> None:
    assert live_pass_from_gate({"live_pass": "false"}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": "true"}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": 1}, exit_code=0) is False
    assert live_pass_from_gate({"live_pass": 0, "pass": True}, exit_code=0) is False


def test_explicit_live_pass_ignores_row_pass_and_empty() -> None:
    assert explicit_live_pass([]) is False
    assert explicit_live_pass(None) is False
    assert explicit_live_pass([{"pass": True, "live_pass": False}]) is False
    assert explicit_live_pass([{"pass": True}]) is False
    assert explicit_live_pass([{"live_pass": True}, {"live_pass": False, "pass": True}]) is False
    assert explicit_live_pass([{"live_pass": True}, {"live_pass": True}]) is True


def test_scan_gate_does_not_treat_pass_as_live_pass(tmp_path: Path) -> None:
    from progress_monitor import scan_reliability_gate

    path = tmp_path / "reliability_gate.json"
    path.write_text(
        '{"pass": true, "live_pass": false, "gym_pass": true}\n',
        encoding="utf-8",
    )
    scanned = scan_reliability_gate(path)
    assert scanned["pass"] is True
    assert scanned["live_pass"] is False

    path.write_text('{"pass": true, "live_pass": "false"}\n', encoding="utf-8")
    assert scan_reliability_gate(path)["live_pass"] is False


def test_live_pass_accepts_only_live_lane_or_live_flag() -> None:
    assert live_pass_from_gate({"live_pass": True}, exit_code=2) is True
    assert live_pass_from_gate(
        {"confidence_lane": "live_workday_artifact", "pass": True},
        exit_code=0,
    ) is True
    assert live_pass_from_gate(
        {"confidence_lane": "live_workday_artifact", "pass": False},
        exit_code=0,
    ) is False
