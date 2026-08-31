"""Stuck-abort recovery: force-finish + prune respects abort_requested."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server as srv  # noqa: E402


def _reset_discovery_state(**overrides) -> None:
    with srv._discovery_lock:
        srv._discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "phase_entered_at": None,
            "completion_subphase": None,
            "abort_requested": False,
            "can_abort": False,
            "ok": None,
            "error": None,
            "sources": [],
            "resumed": False,
            "resume_available": False,
        })
        srv._discovery_state.update(overrides)


def test_force_abort_clears_stuck_aborting() -> None:
    entered = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    _reset_discovery_state(
        running=True,
        phase="aborting",
        phase_label="Aborting discovery…",
        phase_entered_at=entered,
        abort_requested=True,
        can_abort=False,
        completion_subphase="prune",
    )
    body, code = srv.request_discovery_abort(force=True)
    assert code == 200, body
    assert body.get("forced") is True
    assert body.get("aborting") is False
    status = body.get("discovery") or {}
    assert status.get("running") is False
    assert status.get("abort_requested") is False
    assert status.get("phase") is None


def test_status_force_finishes_abort_past_stuck_threshold() -> None:
    entered = (
        datetime.now(timezone.utc)
        - timedelta(seconds=srv.DISCOVERY_STUCK_ABORT_S + 5)
    ).isoformat()
    _reset_discovery_state(
        running=True,
        phase="aborting",
        phase_label="Aborting discovery…",
        phase_entered_at=entered,
        abort_requested=True,
        can_abort=False,
        completion_subphase="prune",
    )
    # discovery_status → _maybe_abort_hung_discovery force-finishes stuck abort.
    status = srv.discovery_status()
    assert status.get("running") is False
    assert status.get("abort_requested") is False
    assert status.get("phase") is None


def test_second_abort_before_threshold_stays_aborting() -> None:
    entered = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    _reset_discovery_state(
        running=True,
        phase="aborting",
        phase_label="Aborting discovery…",
        phase_entered_at=entered,
        abort_requested=True,
        can_abort=False,
    )
    body, code = srv.request_discovery_abort()
    assert code == 200
    assert body.get("aborting") is True
    assert body.get("forced") is not True
    with srv._discovery_lock:
        assert srv._discovery_state.get("running") is True
        assert srv._discovery_state.get("abort_requested") is True


if __name__ == "__main__":
    test_force_abort_clears_stuck_aborting()
    test_status_force_finishes_abort_past_stuck_threshold()
    test_second_abort_before_threshold_stays_aborting()
    print("ok: discovery stuck-abort recovery")
