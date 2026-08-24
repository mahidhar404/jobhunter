#!/usr/bin/env python3
"""Tests: manual discovery Cleanup endpoint + auto-maintenance defaults."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402
from discovery_complete import (  # noqa: E402
    cleanup_needs_work,
    default_completion,
    mark_phase_done,
)


def _reset(tmp_checkpoint: Path, tmp_listings: Path) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
    srv.LISTINGS_DIR = tmp_listings
    tmp_listings.mkdir(parents=True, exist_ok=True)
    if tmp_checkpoint.exists():
        tmp_checkpoint.unlink()
    srv._discovery_recovery_started = False
    srv._discovery_maintenance_last_run = None
    with srv._discovery_lock:
        srv._discovery_state.update({
            "running": False,
            "phase": None,
            "phase_label": None,
            "started_at": None,
            "finished_at": None,
            "last_finished_at": None,
            "ok": None,
            "error": None,
            "last_outcome": None,
            "last_summary": None,
            "last_jobs_added": None,
            "sources": [],
            "enabled_sources": list(srv.DISCOVERY_SOURCE_IDS),
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": None,
            "resolve_only": False,
            "cleanup_only": False,
        })
    srv._reset_checkpoint_meta()
    srv._discovery_current_procs.clear()


def test_auto_maintenance_disabled_by_default() -> None:
    with mock.patch.dict(os.environ, {}, clear=True):
        os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE", None)
        assert not srv._discovery_auto_maintenance_enabled()
        assert srv._discovery_maintenance_interval_s() == 0


def test_auto_maintenance_enabled_via_env() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "1"}):
        assert srv._discovery_auto_maintenance_enabled()
        assert srv._discovery_maintenance_interval_s() == 1800


def test_startup_recovery_skipped_when_auto_disabled() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        comp = default_completion()
        comp["merge"] = True
        payload = {
            "version": 2,
            "run_id": "completion-run",
            "date": today,
            "status": "incomplete",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {"status": "completed", "count": 1, "detail": "1", "enabled": True},
            },
            "merged_paths": [],
            "merges_ok": 1,
            "completion": comp,
        }
        ck.write_text(json.dumps(payload, indent=2))
        pipeline_calls: list[dict] = []

        def fake_pipeline(**kwargs):
            pipeline_calls.append(kwargs)
            return True

        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE", None)
            with mock.patch.object(srv.time, "sleep", lambda _s: None):
                with mock.patch.object(
                    srv, "_run_discovery_completion_pipeline", side_effect=fake_pipeline,
                ):
                    srv._discovery_recovery_started = False
                    srv._startup_discovery_recovery()
        assert not pipeline_calls


def test_begin_cleanup_sets_cleanup_only() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_cleanup()
        with srv._discovery_lock:
            assert srv._discovery_state["cleanup_only"] is True
            assert srv._discovery_state["running"] is True
        srv._finish_cleanup(True, already_clean=True)


def test_cleanup_blocks_when_discovery_running() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_discovery(set())
        assert not srv._begin_cleanup()
        srv._finish_discovery(True)


def test_cleanup_needs_work_orphans() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td) / "listings"
        listings.mkdir()
        today = srv._today_local_iso()
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text('[{"job_url": "https://example.com/job/1"}]\n')
        assert cleanup_needs_work(
            checkpoint=None,
            listings_dir=listings,
            today=today,
            merged_paths=[],
            enabled_ids=["linkedin"],
            jobs=[],
        )


def test_cleanup_already_clean_finishes_without_pipeline() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        listings.mkdir(parents=True, exist_ok=True)
        today = srv._today_local_iso()
        comp = default_completion()
        for phase in ("merge", "dedup_jobs", "backfill_jd", "resolve", "tag", "prune"):
            comp = mark_phase_done(comp, phase)
        payload = {
            "version": 2,
            "run_id": "done-run",
            "date": today,
            "status": "incomplete",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {"status": "completed", "count": 0, "detail": "0", "enabled": True},
            },
            "merged_paths": [],
            "merges_ok": 1,
            "completion": comp,
        }
        ck.write_text(json.dumps(payload, indent=2))
        assert srv._begin_cleanup()
        pipeline_calls: list[dict] = []

        def fake_pipeline(**kwargs):
            pipeline_calls.append(kwargs)
            return True

        with mock.patch.object(srv, "read_jobs", return_value={"jobs": []}):
            with mock.patch.object(srv, "_run_discovery_completion_pipeline", side_effect=fake_pipeline):
                srv._run_cleanup_manual()
        assert not pipeline_calls
        with srv._discovery_lock:
            assert srv._discovery_state["last_summary"] == "Already clean"
            assert not srv._discovery_state["running"]


def test_cleanup_runs_pipeline_when_work_exists() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text('[{"job_url": "https://example.com/job/2"}]\n')
        assert srv._begin_cleanup()
        pipeline_calls: list[dict] = []

        def fake_pipeline(**kwargs):
            pipeline_calls.append(kwargs)
            return True

        with mock.patch.object(srv, "read_jobs", return_value={"jobs": []}):
            with mock.patch.object(srv, "_run_discovery_completion_pipeline", side_effect=fake_pipeline):
                srv._run_cleanup_manual()
        assert pipeline_calls
        with srv._discovery_lock:
            assert not srv._discovery_state["running"]


def test_ui_exposes_cleanup_button() -> None:
    app_js = ROOT / "dashboard" / "static" / "app.js"
    src = app_js.read_text(encoding="utf-8")
    assert "runCleanup" in src
    assert "/api/discover/cleanup" in src
    assert "Cleanup" in src


if __name__ == "__main__":
    test_auto_maintenance_disabled_by_default()
    test_auto_maintenance_enabled_via_env()
    test_startup_recovery_skipped_when_auto_disabled()
    test_begin_cleanup_sets_cleanup_only()
    test_cleanup_blocks_when_discovery_running()
    test_cleanup_needs_work_orphans()
    test_cleanup_already_clean_finishes_without_pipeline()
    test_cleanup_runs_pipeline_when_work_exists()
    test_ui_exposes_cleanup_button()
    print("ok: discovery cleanup tests passed")
