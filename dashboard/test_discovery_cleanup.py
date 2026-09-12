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
    srv._cleanup_pending = False


def test_cleanup_queues_while_resolve_running() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_resolve_links()
        handler = srv.Handler.__new__(srv.Handler)
        sent: list[tuple[dict, int]] = []

        def capture(body, code=200):
            sent.append((body, code))

        handler._send_json = capture  # type: ignore[method-assign]
        handler._handle_discover_cleanup()
        assert sent
        body, code = sent[-1]
        assert code == 200
        assert body.get("ok") is True
        assert body.get("queued") is True
        assert srv._cleanup_pending


def test_drain_starts_cleanup_after_discovery_finishes() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_discovery(set())
        srv._queue_cleanup_pending()
        started: list[bool] = []

        def fake_begin_cleanup():
            started.append(True)
            return False

        with mock.patch.object(srv, "_begin_cleanup", side_effect=fake_begin_cleanup):
            srv._finish_discovery(True)
        assert started


def test_drain_starts_cleanup_after_cleanup_finishes() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_cleanup()
        srv._queue_cleanup_pending()
        started: list[bool] = []

        def fake_begin_cleanup():
            started.append(True)
            return False

        with mock.patch.object(srv, "_begin_cleanup", side_effect=fake_begin_cleanup):
            srv._finish_cleanup(True, already_clean=True)
        assert started


def test_preempt_cleanup_for_discovery_requeues() -> None:
    """Discover aborts cleanup-only and marks cleanup_pending for later drain."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_cleanup()
        with mock.patch.object(srv, "_kill_all_discovery_procs"):
            with mock.patch.object(srv.time, "sleep", lambda _s: None):
                # Simulate cleanup worker clearing running after abort signal.
                def finish_soon(*_a, **_k):
                    with srv._discovery_lock:
                        if srv._discovery_state.get("abort_requested"):
                            srv._discovery_state["running"] = False
                            srv._discovery_state["cleanup_only"] = False

                with mock.patch.object(srv, "_kill_all_discovery_procs", side_effect=finish_soon):
                    ok = srv._preempt_cleanup_for_discovery()
        assert ok
        assert srv._cleanup_pending
        with srv._discovery_lock:
            assert not srv._discovery_state.get("running")


def test_discover_preempts_cleanup_via_handler() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        settings = Path(td) / "discovery_settings.json"
        _reset(ck, listings)
        srv.DISCOVERY_SETTINGS_FILE = settings
        assert srv._begin_cleanup()
        handler = srv.Handler.__new__(srv.Handler)
        sent: list[tuple[dict, int]] = []

        def capture(body, code=200):
            sent.append((body, code))

        handler._send_json = capture  # type: ignore[method-assign]
        started: list[bool] = []

        def fake_begin(enabled, fresh=False):
            started.append(True)
            return True

        with mock.patch.object(srv, "_kill_all_discovery_procs"):
            with mock.patch.object(srv.time, "sleep", lambda _s: None):
                def finish_soon(*_a, **_k):
                    with srv._discovery_lock:
                        srv._discovery_state["running"] = False
                        srv._discovery_state["cleanup_only"] = False

                with mock.patch.object(srv, "_kill_all_discovery_procs", side_effect=finish_soon):
                    with mock.patch.object(srv, "is_session_running", return_value=False):
                        with mock.patch.object(
                            srv._poll_orchestrator,
                            "independent_discover_allowed",
                            return_value=True,
                        ):
                            with mock.patch.object(srv, "_begin_discovery", side_effect=fake_begin):
                                with mock.patch.object(srv.threading, "Thread") as th:
                                    th.return_value.start = lambda: None
                                    handler._handle_discover({"sources": ["linkedin"]})
        assert sent
        body, code = sent[-1]
        assert code == 200
        assert body.get("started") is True
        assert started
        assert srv._cleanup_pending


def test_dashboard_env_defaults() -> None:
    with tempfile.TemporaryDirectory() as td:
        settings = Path(td) / "discovery_settings.json"
        with mock.patch.object(srv, "DISCOVERY_SETTINGS_FILE", settings):
            with mock.patch.dict(os.environ, {}, clear=True):
                srv._apply_dashboard_env_defaults()
                assert os.environ["JOBHUNTER_ATS_FETCH_MODE"] == "hot"
                assert os.environ["WRITE_DISCOVERED_STAMP_FIRST"] == "1"
            with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_FETCH_MODE": "full"}, clear=True):
                srv._apply_dashboard_env_defaults()
                assert os.environ["JOBHUNTER_ATS_FETCH_MODE"] == "full"
                assert os.environ["WRITE_DISCOVERED_STAMP_FIRST"] == "1"


def test_auto_maintenance_enabled_by_default() -> None:
    """Open self-clean requires maintenance on unless explicitly opted out."""
    with mock.patch.dict(os.environ, {}, clear=True):
        os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE", None)
        os.environ.pop("JOBHUNTER_CONTINUOUS_POLL", None)
        with mock.patch("jobhunter.roles.snapshot", return_value={"poll": {"alive": False}}):
            assert srv._discovery_auto_maintenance_enabled()
            assert srv._discovery_maintenance_interval_s() == 1800


def test_auto_maintenance_opt_out_via_env() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "0"}):
        assert not srv._discovery_auto_maintenance_enabled()
        assert srv._discovery_maintenance_interval_s() == 0


def test_auto_maintenance_enabled_via_env() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "1"}):
        with mock.patch("jobhunter.roles.snapshot", return_value={"poll": {"alive": False}}):
            assert srv._discovery_auto_maintenance_enabled()
            assert srv._discovery_maintenance_interval_s() == 1800


def test_auto_maintenance_stretches_when_poll_alive() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "1"}):
        with mock.patch(
            "jobhunter.roles.snapshot",
            return_value={"poll": {"alive": True, "updated_at": "2026-09-11T00:00:00Z"}},
        ):
            got = srv._discovery_maintenance_interval_s()
            assert got >= 2 * 3600
            assert got <= 4 * 3600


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

        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_RESUME": "0"}, clear=False):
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
            assert srv._discovery_state["phase_label"] == "Cleaning up…"
            assert "Completing discovery" not in (srv._discovery_state["phase_label"] or "")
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
    # Discover must not wait on cleanup; cleanup queues / yields.
    assert "Can't run cleanup while discovery is running" not in src
    assert "Can't start discovery while cleanup or resolve is running" not in src
    assert "cleanup_pending" in src
    assert "saveAtsFetchMode" in src
    assert "discover_sources" in src
    # Merge coverage must not show "Incomplete — click Discover" with Discover hidden.
    assert "Merge coverage hides Discover/Fresh" in src
    assert "incompleteCta" in src
    # Status bar honesty: cleanup must not inherit Completing discovery label.
    assert "Cleaning up…" in src
    assert "completing discovery" in src.lower()
    # Nd / stale filters use calendar-day age (postedAgeDays), matching export.
    assert "postedAgeDays" in src
    stale_fn = src.split("function isStaleListing(job)", 1)[1].split("function ", 1)[0]
    assert "postedAgeDays" in stale_fn
    date_fn = src.split("function jobMatchesDateFilter(j)", 1)[1].split("function ", 1)[0]
    assert "postedAgeDays" in date_fn
    # HOT badge must respect ats_hot_mode === false → full (not dead ternary).
    assert 'ats_hot_mode === false ? "full"' in src


if __name__ == "__main__":
    test_auto_maintenance_enabled_by_default()
    test_auto_maintenance_opt_out_via_env()
    test_auto_maintenance_enabled_via_env()
    test_auto_maintenance_stretches_when_poll_alive()
    test_startup_recovery_skipped_when_auto_disabled()
    test_begin_cleanup_sets_cleanup_only()
    test_cleanup_blocks_when_discovery_running()
    test_cleanup_needs_work_orphans()
    test_cleanup_already_clean_finishes_without_pipeline()
    test_cleanup_runs_pipeline_when_work_exists()
    test_cleanup_queues_while_resolve_running()
    test_drain_starts_cleanup_after_discovery_finishes()
    test_drain_starts_cleanup_after_cleanup_finishes()
    test_preempt_cleanup_for_discovery_requeues()
    test_discover_preempts_cleanup_via_handler()
    test_dashboard_env_defaults()
    test_ui_exposes_cleanup_button()
    print("ok: discovery cleanup tests passed")
