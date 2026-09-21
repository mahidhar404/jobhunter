#!/usr/bin/env python3
"""Streaming discovery: per-source flush, per-job routing, pipeline_counts."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import discovery_streaming as ds  # noqa: E402
import server as srv  # noqa: E402


def test_streaming_enabled_default_on() -> None:
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_DISCOVERY_STREAMING", None)
        assert ds.streaming_enabled() is True
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_STREAMING": "0"}):
        assert ds.streaming_enabled() is False


def test_parse_added_job_ids_from_log() -> None:
    text = "added: 2\nadded_id: acme-ml-abc\nadded_id: beta-de-xyz\n"
    assert ds.parse_added_job_ids_from_log(text) == ["acme-ml-abc", "beta-de-xyz"]


def test_job_completion_steps_ats_skips_backfill() -> None:
    job = {
        "id": "gh-role-1",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/123",
        "job_description": "x" * 500,
        "jd_incomplete": False,
    }
    steps = ds.job_completion_steps(
        job, "greenhouse", backfill_enabled=True, resolve_enabled=False,
    )
    assert "backfill_jd" not in steps
    assert "resolve" not in steps
    assert steps == ["tag", "prune", "open"]


def test_job_completion_steps_skips_resolve_by_default() -> None:
    job = {
        "id": "li-role-1",
        "apply_url": "https://www.linkedin.com/jobs/view/123",
        "job_description": "stub",
        "jd_incomplete": True,
    }
    steps = ds.job_completion_steps(
        job, "linkedin", backfill_enabled=False, resolve_enabled=False,
    )
    assert "resolve" not in steps
    assert "backfill_jd" not in steps
    assert steps == ["tag", "prune", "open"]


def test_job_completion_steps_resolve_when_enabled() -> None:
    job = {
        "id": "li-role-1",
        "apply_url": "https://www.linkedin.com/jobs/view/123",
        "job_description": "stub",
        "jd_incomplete": True,
    }
    steps = ds.job_completion_steps(
        job, "linkedin", backfill_enabled=False, resolve_enabled=True,
    )
    assert "resolve" in steps
    assert "backfill_jd" not in steps
    assert "tag" in steps


def test_job_completion_steps_backfill_when_incomplete() -> None:
    job = {
        "id": "li-role-2",
        "apply_url": "https://www.linkedin.com/jobs/view/456",
        "job_description": "stub",
        "jd_incomplete": True,
    }
    steps = ds.job_completion_steps(
        job, "linkedin", backfill_enabled=True, resolve_enabled=False,
    )
    assert "backfill_jd" in steps
    assert "resolve" not in steps
    assert steps == ["backfill_jd", "tag", "prune", "open"]


def test_completion_pool_counts_and_routes() -> None:
    pool = ds.DiscoveryCompletionPool(workers=1, abort_check=lambda: False)
    pool.start()
    try:
        pool.record_listings("indeed", 3, merged=True)
        pool._route("job-a", "indeed", "resolve", action="enter")  # noqa: SLF001
        pool._bump("resolve", "in", "indeed", 1)  # noqa: SLF001
        pool._bump("resolve", "completed", "indeed", 1)  # noqa: SLF001
        pool._bump("open", "completed", "indeed", 1)  # noqa: SLF001
        snap = pool.snapshot()
        assert snap["pipeline_counts"]["scout"]["in"] >= 3
        assert snap["pipeline_counts"]["merge"]["in"] >= 3
        assert snap["pipeline_counts"]["resolve"]["completed"] >= 1
        assert any(r.get("module") == "resolve" for r in snap["recent_routes"])
    finally:
        pool.stop_and_drain(timeout_s=2.0)


def test_enqueue_does_not_deadlock_on_pool_lock() -> None:
    """enqueue must not call _bump while holding pool._lock (regression)."""
    pool = ds.DiscoveryCompletionPool(workers=1, abort_check=lambda: False)
    pool.start()
    done = threading.Event()

    def _worker() -> None:
        try:
            pool.enqueue("job-deadlock-test", "indeed")
        finally:
            done.set()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    assert done.wait(timeout=2.0), "enqueue deadlocked on pool._lock"
    snap = pool.snapshot()
    # The worker may consume the item before this snapshot; the regression
    # invariant is that enqueue returns and the counters remain valid.
    assert isinstance(snap.get("completion_pending"), int)
    assert snap["completion_pending"] >= 0
    pool.stop_and_drain(timeout_s=2.0)


def test_status_exposes_pipeline_counts_when_pool_active() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        srv.DISCOVERY_CHECKPOINT_FILE = ck
        listings = Path(td) / "listings"
        listings.mkdir()
        with srv._discovery_lock:
            srv._discovery_state.update({
                "running": True,
                "phase": "scraping",
                "progress": srv._discovery_progress_defaults(),
                "sources": [],
            })
        pool = ds.start_completion_pool(
            workers=1,
            abort_check=lambda: False,
            on_counts_changed=srv._sync_streaming_pipeline_to_progress,
        )
        pool.record_listings("greenhouse", 2, merged=True)
        pool._bump("resolve", "completed", "greenhouse", 1)  # noqa: SLF001
        srv._sync_streaming_pipeline_to_progress()
        status = srv.discovery_status()
        prog = status.get("progress") or {}
        counts = prog.get("pipeline_counts") or {}
        assert counts.get("ats", {}).get("in", 0) >= 2
        assert counts.get("resolve", {}).get("completed", 0) >= 1
        prog_keys = prog.get("pipeline_counts") or {}
        assert "ats" in prog_keys
        ds.stop_completion_pool(timeout_s=2.0)


def test_flush_source_streaming_enqueues_from_log(tmp_path: Path) -> None:
    listing = tmp_path / "2026-08-28-indeed.json"
    listing.write_text('[{"company":"A","title":"ML","url":"https://example.com/j/1"}]')
    qualified = tmp_path / "2026-08-28-qualified-indeed.json"
    skip = tmp_path / "skip.json"
    skip.write_text("[]")
    log = tmp_path / "write.log"
    log.write_text("added: 1\nadded_id: test-job-1\n")

    enqueued: list[tuple[str, str]] = []

    class _FakePool:
        def record_listings(self, *args, **kwargs) -> None:
            pass

        def enqueue(self, jid: str, sid: str) -> None:
            enqueued.append((jid, sid))

        def snapshot(self) -> dict:
            return {"pipeline_counts": {}, "recent_routes": []}

    merged: set[str] = set()
    with mock.patch.object(ds, "get_active_pool", return_value=_FakePool()):
        with mock.patch.object(srv, "_dedup_listing_to_qualified", return_value=qualified):
            with mock.patch.object(
                srv, "_write_discovered_qualified_files", return_value=(True, log),
            ):
                with mock.patch.object(srv, "_listing_file_nonempty", return_value=True):
                    ok = srv._flush_source_streaming(
                        "indeed", listing, today="2026-08-28", skip_file=skip, merged_paths=merged,
                    )
    assert ok
    assert str(listing) in merged
    assert enqueued == [("test-job-1", "indeed")]



def test_linkedin_enrich_last_after_prune_when_pending() -> None:
    """Pending LinkedIn: skip early backfill/resolve; enrich after prune."""
    job = {
        "id": "li-new-1",
        "status": "discovered",
        "source_names": ["linkedin"],
        "apply_url": "https://www.linkedin.com/jobs/view/999",
        "job_description": "stub",
        "jd_incomplete": True,
        "linkedin_auto_enrich_pending": True,
    }
    steps = ds.job_completion_steps(
        job, "linkedin", backfill_enabled=True, resolve_enabled=True,
    )
    assert "backfill_jd" not in steps
    assert "resolve" not in steps
    assert steps.index("prune") < steps.index("linkedin_enrich")
    assert steps.index("linkedin_enrich") < steps.index("open")
    assert steps == ["tag", "prune", "linkedin_enrich", "open"]


def test_linkedin_enrich_skipped_without_pending_stamp() -> None:
    """Existing Open LinkedIn (no pending) must not auto-enrich."""
    job = {
        "id": "li-old-1",
        "status": "discovered",
        "source_names": ["linkedin"],
        "apply_url": "https://www.linkedin.com/jobs/view/111",
        "job_description": "stub",
        "jd_incomplete": True,
    }
    steps = ds.job_completion_steps(
        job, "linkedin", backfill_enabled=True, resolve_enabled=False,
    )
    assert "linkedin_enrich" not in steps
    assert "backfill_jd" in steps  # generic path still allowed for old rows


def test_adzuna_enrich_last_after_prune_when_pending() -> None:
    """Pending Adzuna: skip early backfill/resolve; enrich after prune."""
    job = {
        "id": "az-new-1",
        "status": "discovered",
        "source_names": ["adzuna_us"],
        "apply_url": "https://www.adzuna.com/details/999",
        "job_description": "stub",
        "jd_incomplete": True,
        "adzuna_auto_enrich_pending": True,
    }
    steps = ds.job_completion_steps(
        job, "adzuna_us", backfill_enabled=True, resolve_enabled=True,
    )
    assert "backfill_jd" not in steps
    assert "resolve" not in steps
    assert steps.index("prune") < steps.index("adzuna_enrich")
    assert steps.index("adzuna_enrich") < steps.index("open")
    assert steps == ["tag", "prune", "adzuna_enrich", "open"]


def test_adzuna_enrich_skipped_without_pending_stamp() -> None:
    """Existing Open Adzuna (no pending) must not auto-enrich."""
    job = {
        "id": "az-old-1",
        "status": "discovered",
        "source_names": ["adzuna_us"],
        "apply_url": "https://www.adzuna.com/details/111",
        "job_description": "stub",
        "jd_incomplete": True,
    }
    steps = ds.job_completion_steps(
        job, "adzuna_us", backfill_enabled=True, resolve_enabled=False,
    )
    assert "adzuna_enrich" not in steps
    assert "backfill_jd" in steps


if __name__ == "__main__":
    test_streaming_enabled_default_on()
    test_parse_added_job_ids_from_log()
    test_job_completion_steps_ats_skips_backfill()
    test_job_completion_steps_skips_resolve_by_default()
    test_job_completion_steps_resolve_when_enabled()
    test_job_completion_steps_backfill_when_incomplete()
    test_linkedin_enrich_last_after_prune_when_pending()
    test_linkedin_enrich_skipped_without_pending_stamp()
    test_adzuna_enrich_last_after_prune_when_pending()
    test_adzuna_enrich_skipped_without_pending_stamp()
    test_completion_pool_counts_and_routes()
    test_enqueue_does_not_deadlock_on_pool_lock()
    test_status_exposes_pipeline_counts_when_pool_active()
    test_flush_source_streaming_enqueues_from_log(Path(tempfile.mkdtemp()))
    print("ok: discovery streaming tests passed")
