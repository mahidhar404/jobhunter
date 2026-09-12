#!/usr/bin/env python3
"""Tests: dashboard startup auto-resume and completion pipeline."""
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
    completion_all_done,
    default_completion,
    mark_phase_done,
    normalize_completion,
    scan_orphan_listings,
)


def _reset(tmp_checkpoint: Path, tmp_listings: Path) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
    srv.LISTINGS_DIR = tmp_listings
    tmp_listings.mkdir(parents=True, exist_ok=True)
    if tmp_checkpoint.exists():
        tmp_checkpoint.unlink()
    global _discovery_recovery_started
    srv._discovery_recovery_started = False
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


def _write_completion_checkpoint(
    path: Path,
    *,
    completion: dict[str, bool] | None = None,
    merged_paths: list[str] | None = None,
) -> dict:
    today = srv._today_local_iso()
    listing = str(srv._source_listing_path(today, "linkedin"))
    sources = {
        "linkedin": {
            "status": "completed",
            "count": 3,
            "detail": "3 listings",
            "enabled": True,
            "listing_path": listing,
            "merged": True,
        },
    }
    payload = {
        "version": 2,
        "run_id": "completion-run",
        "date": today,
        "started_at": "2026-08-24T12:00:00",
        "updated_at": "2026-08-24T12:30:00",
        "status": "incomplete",
        "enabled_sources": ["linkedin"],
        "sources": sources,
        "merged_paths": merged_paths or [listing],
        "merges_ok": 1,
        "jobs_added": 2,
        "completion": completion or default_completion(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))
    return payload


def test_completion_helpers() -> None:
    comp = default_completion()
    assert not completion_all_done(comp)
    comp = mark_phase_done(comp, "merge")
    assert comp["merge"] is True
    assert normalize_completion({"dedup_jobs": True})["dedup_jobs"] is True


def test_scan_orphan_listings_finds_unmerged() -> None:
    with tempfile.TemporaryDirectory() as td:
        listings = Path(td) / "listings"
        listings.mkdir()
        today = srv._today_local_iso()
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text('[{"job_url": "https://example.com/job/1"}]\n')
        found = scan_orphan_listings(listings, date=today, merged_paths=[])
        assert any(p == orphan for _, p in found)


def test_startup_triggers_completion_only() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        comp = default_completion()
        comp["merge"] = True
        _write_completion_checkpoint(ck, completion=comp)

        pipeline_calls: list[dict] = []

        def fake_pipeline(**kwargs):
            pipeline_calls.append(kwargs)
            for phase in ("dedup_jobs", "backfill_jd", "resolve", "tag", "prune"):
                srv._mark_completion_phase_done(phase)
            return True

        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "1"}):
            with mock.patch.object(srv.time, "sleep", lambda _s: None):
                with mock.patch.object(srv, "_run_discovery_completion_pipeline", side_effect=fake_pipeline):
                    with mock.patch.object(srv, "run_scout_scrape_then_dedup") as mock_scrape:
                        srv._discovery_recovery_started = False
                        srv._startup_discovery_recovery()
                        mock_scrape.assert_not_called()
        assert pipeline_calls, "expected completion pipeline on startup"


def test_startup_auto_resumes_scrape() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        payload = {
            "version": 2,
            "run_id": "scrape-run",
            "date": today,
            "started_at": "2026-08-24T12:00:00",
            "updated_at": "2026-08-24T12:30:00",
            "status": "incomplete",
            "enabled_sources": ["linkedin", "indeed"],
            "sources": {
                "linkedin": {
                    "status": "completed",
                    "count": 1,
                    "detail": "done",
                    "enabled": True,
                    "listing_path": str(srv._source_listing_path(today, "linkedin")),
                    "merged": True,
                },
                "indeed": {
                    "status": "stopped",
                    "count": 0,
                    "detail": "Interrupted",
                    "enabled": True,
                    "listing_path": str(srv._source_listing_path(today, "indeed")),
                    "merged": False,
                },
            },
            "merged_paths": [str(srv._source_listing_path(today, "linkedin"))],
            "merges_ok": 1,
            "completion": default_completion(),
        }
        ck.write_text(json.dumps(payload, indent=2))

        started: list[bool] = []

        def fake_begin(enabled, fresh=False):
            started.append(True)
            return True

        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE": "1"}):
            with mock.patch.object(srv.time, "sleep", lambda _s: None):
                with mock.patch.object(srv, "_begin_discovery", side_effect=fake_begin):
                    with mock.patch.object(srv, "run_scout_scrape_then_dedup") as mock_scrape:
                        srv._startup_discovery_recovery()
        assert started
        mock_scrape.assert_called_once()


def test_orphan_listing_merged_on_completion() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        today = srv._today_local_iso()
        orphan = listings / f"{today}-linkedin.json"
        orphan.write_text('[{"job_url": "https://example.com/job/99", "title": "Eng"}]\n')
        skip = Path(td) / "skip.json"
        skip.write_text("[]\n")
        srv._reset_checkpoint_meta(date=today, merged_paths=set(), merges_ok=0)

        merge_calls: list[list] = []

        def fake_batch(items, day, skip_file, *, phase_tag):
            merge_calls.append(items)
            return [p for _, p in items]

        assert srv._begin_completion_only(resumed=False)
        with mock.patch.object(srv, "_batch_merge_listings", side_effect=fake_batch):
            with mock.patch.object(srv, "_run_subprocess_step", return_value=(0, Path(td) / "x.log")):
                with mock.patch.object(srv, "_run_discovery_apply_resolve", return_value=None):
                    with mock.patch.object(srv, "_run_completion_backfill_jd", return_value=True):
                        with mock.patch.object(srv, "_run_completion_tag_sweep"):
                            with mock.patch.object(srv, "_run_completion_prune"):
                                ok = srv._run_discovery_completion_pipeline(
                                    skip_file=skip, today=today, merges_ok=1,
                                )
        assert merge_calls, "expected orphan merge attempt"
        assert ok


def test_idempotent_completion_phases() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        comp = default_completion()
        for phase in ("merge", "dedup_jobs", "backfill_jd", "resolve", "tag", "prune"):
            comp = mark_phase_done(comp, phase)
        _write_completion_checkpoint(ck, completion=comp)
        srv._reset_checkpoint_meta(completion=comp)
        assert srv._discovery_run_fully_complete() is True


if __name__ == "__main__":
    test_completion_helpers()
    test_scan_orphan_listings_finds_unmerged()
    test_startup_triggers_completion_only()
    test_startup_auto_resumes_scrape()
    test_orphan_listing_merged_on_completion()
    test_idempotent_completion_phases()
    print("ok: discovery startup recovery tests passed")
