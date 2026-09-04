#!/usr/bin/env python3
"""Tests: periodic discovery completion maintenance."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402
from discovery_complete import (  # noqa: E402
    default_completion,
    maintenance_needs_work,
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
        })
    srv._reset_checkpoint_meta()
    srv._discovery_current_procs.clear()


def _write_incomplete_checkpoint(path: Path) -> None:
    today = srv._today_local_iso()
    listing = str(srv._source_listing_path(today, "linkedin"))
    payload = {
        "version": 2,
        "run_id": "maint-run",
        "date": today,
        "started_at": "2026-08-24T12:00:00",
        "updated_at": "2026-08-24T12:30:00",
        "status": "incomplete",
        "enabled_sources": ["linkedin"],
        "sources": {
            "linkedin": {
                "status": "completed",
                "count": 2,
                "detail": "2 listings",
                "enabled": True,
                "listing_path": listing,
                "merged": True,
            },
        },
        "merged_paths": [listing],
        "merges_ok": 1,
        "jobs_added": 1,
        "completion": default_completion(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))


def test_maintenance_needs_work_incomplete_phases() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td) / "listings"
        listings.mkdir()
        today = srv._today_local_iso()
        comp = default_completion()
        comp["merge"] = True
        checkpoint = {
            "date": today,
            "sources": {"linkedin": {"status": "completed"}},
            "completion": comp,
        }
        assert maintenance_needs_work(
            checkpoint=checkpoint,
            listings_dir=listings,
            today=today,
            merged_paths=[],
            enabled_ids=["linkedin"],
        )


def test_maintenance_skips_when_scrape_remaining() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td) / "listings"
        listings.mkdir()
        today = srv._today_local_iso()
        checkpoint = {
            "date": today,
            "status": "incomplete",
            "sources": {
                "linkedin": {"status": "completed"},
                "indeed": {"status": "stopped"},
            },
            "completion": default_completion(),
        }
        assert not maintenance_needs_work(
            checkpoint=checkpoint,
            listings_dir=listings,
            today=today,
            merged_paths=[],
            enabled_ids=["linkedin", "indeed"],
        )


def test_maintenance_skips_when_discovery_active() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        _write_incomplete_checkpoint(ck)

        with srv._discovery_lock:
            srv._discovery_state["running"] = True

        pipeline_calls: list[str] = []

        def fake_recovery(**kwargs):
            pipeline_calls.append(kwargs.get("trigger", ""))
            return True

        with mock.patch.object(srv, "_run_completion_recovery", side_effect=fake_recovery):
            ran = srv._run_discovery_maintenance_once()
        assert not ran
        assert not pipeline_calls


def test_maintenance_runs_completion_when_needed() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        comp = default_completion()
        comp["merge"] = True
        today = srv._today_local_iso()
        listing = str(srv._source_listing_path(today, "linkedin"))
        payload = {
            "version": 2,
            "run_id": "maint-run",
            "date": today,
            "status": "incomplete",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {
                    "status": "completed",
                    "count": 2,
                    "detail": "2",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                },
            },
            "merged_paths": [listing],
            "merges_ok": 1,
            "completion": comp,
        }
        ck.write_text(json.dumps(payload, indent=2))

        triggers: list[str] = []

        def fake_recovery(**kwargs):
            triggers.append(kwargs.get("trigger", ""))
            for phase in ("dedup_jobs", "backfill_jd", "resolve", "tag", "prune"):
                srv._mark_completion_phase_done(phase)
            srv._finish_completion_recovery_run(ok=True, trigger="maintenance")
            return True

        with mock.patch.object(srv, "_run_completion_recovery", side_effect=fake_recovery):
            ran = srv._run_discovery_maintenance_once()
        assert ran
        assert triggers == ["maintenance"]
        assert srv._discovery_maintenance_last_run is not None


def test_maintenance_idempotent_when_phases_done() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        comp = default_completion()
        for phase in ("merge", "dedup_jobs", "backfill_jd", "resolve", "tag", "prune"):
            comp = mark_phase_done(comp, phase)
        listing = str(srv._source_listing_path(today, "linkedin"))
        payload = {
            "version": 2,
            "run_id": "done-run",
            "date": today,
            "status": "incomplete",
            "enabled_sources": ["linkedin"],
            "sources": {
                "linkedin": {
                    "status": "completed",
                    "count": 1,
                    "detail": "1",
                    "enabled": True,
                    "listing_path": listing,
                    "merged": True,
                },
            },
            "merged_paths": [listing],
            "merges_ok": 1,
            "completion": comp,
        }
        ck.write_text(json.dumps(payload, indent=2))

        # First pass may close an idle completed checkpoint (status still
        # "incomplete" on disk); must not start the completion pipeline.
        with mock.patch.object(
            srv, "_run_discovery_completion_pipeline",
            side_effect=AssertionError("completion pipeline should not run"),
        ):
            ran = srv._run_discovery_maintenance_once()
        ran2 = srv._run_discovery_maintenance_once()
        assert not ran2  # idempotent after close/no-op


if __name__ == "__main__":
    test_maintenance_needs_work_incomplete_phases()
    test_maintenance_skips_when_scrape_remaining()
    test_maintenance_skips_when_discovery_active()
    test_maintenance_runs_completion_when_needed()
    test_maintenance_idempotent_when_phases_done()
    print("ok: discovery maintenance tests passed")
