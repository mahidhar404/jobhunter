#!/usr/bin/env python3
"""Tests: discovery status API — completion-only sources, phases, started_at, checkpoint sync."""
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
from discovery_complete import default_completion, mark_phase_done  # noqa: E402


def _reset(tmp_checkpoint: Path, tmp_listings: Path) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
    srv.LISTINGS_DIR = tmp_listings
    tmp_listings.mkdir(parents=True, exist_ok=True)
    if tmp_checkpoint.exists():
        tmp_checkpoint.unlink()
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
            "completion_subphase": None,
            "last_interruption": None,
            "progress": {},
        })
    srv._reset_checkpoint_meta()


def _write_scrape_done_checkpoint(
    path: Path,
    *,
    sources: dict | None = None,
    merged_paths: list[str] | None = None,
    started_at: str | None = "2026-08-24T12:00:00",
    run_id: str = "run-2026-08-24T12:00:00",
) -> dict:
    today = srv._today_local_iso()
    linkedin_listing = str(srv._source_listing_path(today, "linkedin"))
    indeed_listing = str(srv._source_listing_path(today, "indeed"))
    default_sources = {
        "linkedin": {
            "status": "completed",
            "count": 5,
            "detail": "5 listings",
            "enabled": True,
            "listing_path": linkedin_listing,
            "merged": True,
        },
        "indeed": {
            "status": "pending",
            "count": 0,
            "detail": "",
            "enabled": True,
            "listing_path": indeed_listing,
            "merged": False,
        },
    }
    payload = {
        "version": 2,
        "run_id": run_id,
        "date": today,
        "started_at": started_at,
        "updated_at": "2026-08-24T12:30:00",
        "status": "incomplete",
        "enabled_sources": ["linkedin", "indeed"],
        "sources": sources if sources is not None else default_sources,
        "merged_paths": merged_paths or [linkedin_listing],
        "merges_ok": 1,
        "jobs_added": 3,
        "completion": mark_phase_done(default_completion(), "merge"),
        "last_interruption": {
            "at": "2026-08-24T12:25:00",
            "kind": "write_timeout",
            "detail": "Write step timed out",
            "phase": "write",
            "exit_code": -1,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))
    return payload


def test_completion_only_sources_not_pending() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        payload = _write_scrape_done_checkpoint(ck)
        today = payload["date"]
        indeed_listing = srv._source_listing_path(today, "indeed")
        indeed_listing.write_text('[{"job_url": "https://example.com/j/1", "title": "Eng"}]\n')

        rows = srv._sources_from_checkpoint(
            payload,
            {"linkedin", "indeed"},
            scrape_done=True,
            date=today,
            merged_paths=set(payload["merged_paths"]),
        )
        by_id = {r["id"]: r for r in rows}
        assert by_id["linkedin"]["status"] == "merged"
        assert by_id["indeed"]["status"] == "completed"

        assert srv._begin_completion_only(resumed=True)
        status = srv.discovery_status()
        live = {s["id"]: s for s in status["sources"]}
        assert live["linkedin"]["status"] == "merged"
        assert live["indeed"]["status"] == "completed"
        assert status["started_at"] == "2026-08-24T12:00:00"
        assert status["last_interruption"]["kind"] == "write_timeout"


def test_started_at_falls_back_to_run_id() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        payload = _write_scrape_done_checkpoint(ck, started_at=None, run_id="2026-08-24T09:00:00")
        srv._reset_checkpoint_meta(run_id=payload["run_id"], date=payload["date"])
        with srv._discovery_lock:
            srv._discovery_state["run_id"] = payload["run_id"]
        status = srv.discovery_status()
        assert status["started_at"] == "2026-08-24T09:00:00"


def test_write_phase_label_not_tagging() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck, Path(td) / "listings")
        assert srv._begin_discovery()
        srv._set_discovery_phase("write")
        status = srv.discovery_status()
        assert status["phase"] == "write"
        assert status["phase_label"] == "Writing jobs…"
        assert "Tagging" not in (status["phase_label"] or "")
        srv._finish_discovery(True)


def test_checkpoint_sync_persists_completion_and_interruption() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        payload = _write_scrape_done_checkpoint(ck)
        srv._prepare_checkpoint_meta_from_disk(payload, today=payload["date"])
        srv._record_last_interruption(
            kind="shutdown",
            detail="SIGTERM during write",
            phase="write",
            exit_code=-15,
        )
        srv._mark_completion_phase_done("dedup_jobs")
        srv._flush_discovery_checkpoint("completing")
        saved = json.loads(ck.read_text())
        assert saved["completion"]["dedup_jobs"] is True
        assert saved["last_interruption"]["kind"] == "shutdown"
        assert saved["started_at"] == "2026-08-24T12:00:00"


def test_write_discovered_uses_write_phase() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        _reset(ck, listings)
        assert srv._begin_discovery()
        qf = Path(td) / "qualified.json"
        qf.write_text('[{"job_url": "https://example.com/j/1"}]\n')
        skip = Path(td) / "skip.json"
        skip.write_text("[]\n")
        with mock.patch.object(srv, "_run_subprocess_step", return_value=(0, Path(td) / "w.log")):
            srv._write_discovered_qualified_files([qf], skip, write_tag="test")
        status = srv.discovery_status()
        assert status["phase"] == "write"
        srv._finish_discovery(True)


if __name__ == "__main__":
    test_completion_only_sources_not_pending()
    test_started_at_falls_back_to_run_id()
    test_write_phase_label_not_tagging()
    test_checkpoint_sync_persists_completion_and_interruption()
    test_write_discovered_uses_write_phase()
    print("ok: discovery status tests passed")
