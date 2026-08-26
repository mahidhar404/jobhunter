#!/usr/bin/env python3
"""JD backfill decoupling: default skip during Discover/Cleanup + background loop."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402
from discovery_complete import (  # noqa: E402
    cleanup_needs_work,
    default_completion,
    discovery_backfill_jd_enabled,
    mark_phase_done,
)


def _reset(ck: Path) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = ck
    srv._discovery_checkpoint_meta.clear()
    with srv._discovery_lock:
        srv._discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "progress": srv._discovery_progress_defaults(),
            "run_id": None,
        })
    srv._reset_checkpoint_meta()


def test_backfill_jd_disabled_by_default() -> None:
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
        assert discovery_backfill_jd_enabled() is False
        assert srv._discovery_backfill_jd_enabled() is False
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_BACKFILL_JD": "1"}):
        assert discovery_backfill_jd_enabled() is True


def test_completion_skips_backfill_runs_resolve_tag_prune() -> None:
    """Default: no backfill_jd phase; resolve → tag → prune still run."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        today = srv._today_local_iso()
        comp = default_completion()
        for phase in ("merge", "dedup_jobs"):
            comp = mark_phase_done(comp, phase)
        srv._reset_checkpoint_meta(
            date=today, merged_paths=set(), merges_ok=1, completion=comp,
        )

        backfill_calls: list[dict] = []

        def fake_backfill(**kwargs):
            backfill_calls.append(kwargs)
            return True

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
            os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(
                    srv, "_run_discovery_apply_resolve", return_value={"considered": 0},
                ) as resolve:
                    with mock.patch.object(srv, "_run_completion_tag_sweep") as tag:
                        with mock.patch.object(srv, "_run_completion_prune") as prune:
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok
        assert not backfill_calls
        resolve.assert_called_once()
        tag.assert_called_once()
        prune.assert_called_once()
        final = srv._checkpoint_completion()
        assert final["backfill_jd"] and final["resolve"] and final["tag"] and final["prune"]


def test_completion_runs_backfill_when_opt_in() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        today = srv._today_local_iso()
        comp = default_completion()
        for phase in ("merge", "dedup_jobs"):
            comp = mark_phase_done(comp, phase)
        srv._reset_checkpoint_meta(
            date=today, merged_paths=set(), merges_ok=1, completion=comp,
        )

        backfill_calls: list[dict] = []

        def fake_backfill(**kwargs):
            backfill_calls.append(kwargs)
            return True

        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_BACKFILL_JD": "1"}):
            os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(
                    srv, "_run_discovery_apply_resolve", return_value={"considered": 0},
                ):
                    with mock.patch.object(srv, "_run_completion_tag_sweep"):
                        with mock.patch.object(srv, "_run_completion_prune"):
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok
        assert backfill_calls


def test_cleanup_needs_work_ignores_missing_jd_when_backfill_off() -> None:
    job_needs_jd = {
        "id": "j1",
        "status": "open",
        "description": "short",
        "apply_url": "https://boards.greenhouse.io/co/j/1",
    }
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
        with mock.patch("backfill_missing_jds.needs_jd", return_value=True):
            assert not cleanup_needs_work(
                checkpoint=None,
                listings_dir=Path("/tmp/empty"),
                today="2026-08-26",
                merged_paths=[],
                enabled_ids=["linkedin"],
                jobs=[job_needs_jd],
            )
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_BACKFILL_JD": "1"}):
        with mock.patch("backfill_missing_jds.needs_jd", return_value=True):
            assert cleanup_needs_work(
                checkpoint=None,
                listings_dir=Path("/tmp/empty"),
                today="2026-08-26",
                merged_paths=[],
                enabled_ids=["linkedin"],
                jobs=[job_needs_jd],
            )


def test_background_backfill_loop_noop_when_disabled() -> None:
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
        with mock.patch.object(srv, "_wait_jobs_list_boot") as wait_boot:
            srv._backfill_missing_jds_loop()
            wait_boot.assert_not_called()


def test_background_backfill_loop_starts_when_opt_in() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_BACKFILL_JD": "1"}):
        with mock.patch.object(srv, "_wait_jobs_list_boot") as wait_boot:
            script = srv.ROOT / "scripts" / "backfill_missing_jds.py"
            if not script.is_file():
                return  # skip when script absent in minimal checkout
            with mock.patch.object(Path, "exists", return_value=True):
                with mock.patch("time.sleep", side_effect=InterruptedError("stop")):
                    try:
                        srv._backfill_missing_jds_loop()
                    except InterruptedError:
                        pass
            wait_boot.assert_called_once()


if __name__ == "__main__":
    test_backfill_jd_disabled_by_default()
    test_completion_skips_backfill_runs_resolve_tag_prune()
    test_completion_runs_backfill_when_opt_in()
    test_cleanup_needs_work_ignores_missing_jd_when_backfill_off()
    test_background_backfill_loop_noop_when_disabled()
    test_background_backfill_loop_starts_when_opt_in()
    print("ok: discovery backfill jd skip tests passed")
