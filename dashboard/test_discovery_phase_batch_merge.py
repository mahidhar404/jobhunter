#!/usr/bin/env python3
"""Unit tests: discovery phase-batch merge (parallel dedup, one write)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def test_discovery_incremental_merge_flag_defaults_off() -> None:
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE": ""}):
        assert srv._discovery_incremental_merge_enabled() is False
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE": "1"}):
        assert srv._discovery_incremental_merge_enabled() is True
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE": "yes"}):
        assert srv._discovery_incremental_merge_enabled() is True


def test_batch_merge_parallel_dedup_single_write() -> None:
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        listing_a = td_path / "a.json"
        listing_b = td_path / "b.json"
        listing_a.write_text(json.dumps([{"title": "A", "company": "Acme"}]))
        listing_b.write_text(json.dumps([{"title": "B", "company": "Beta"}]))
        qa = td_path / "qa.json"
        qb = td_path / "qb.json"
        qa.write_text(json.dumps([{"title": "A", "company": "Acme"}]))
        qb.write_text(json.dumps([{"title": "B", "company": "Beta"}]))
        skip = td_path / "skip.json"
        skip.write_text("[]")

        dedup_calls: list[str] = []
        write_calls: list[list[Path]] = []

        def fake_dedup(listing_path, today, source_tag):
            dedup_calls.append(source_tag)
            return qa if source_tag == "indeed" else qb

        def fake_write(qualified_files, skip_file, *, write_tag, timeout_s=None):
            write_calls.append(list(qualified_files))
            return True, None

        with mock.patch.object(srv, "_dedup_listing_to_qualified", side_effect=fake_dedup):
            with mock.patch.object(
                srv, "_write_discovered_qualified_files", side_effect=fake_write,
            ):
                with mock.patch.object(srv, "_listing_file_nonempty", return_value=(True, None)):
                    with mock.patch.object(
                        srv, "_source_qualified_tag",
                        side_effect=lambda sid: sid,
                    ):
                        merged = srv._batch_merge_listings(
                            [("indeed", listing_a), ("linkedin", listing_b)],
                            "2099-01-01",
                            skip,
                            phase_tag="pre_ats",
                        )

        assert set(dedup_calls) == {"indeed", "linkedin"}
        assert len(write_calls) == 1
        assert set(write_calls[0]) == {qa, qb}
        assert set(merged) == {listing_a, listing_b}


def test_batch_merge_skips_write_mark_when_write_fails() -> None:
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        listing = td_path / "a.json"
        listing.write_text(json.dumps([{"title": "A", "company": "Acme"}]))
        q = td_path / "q.json"
        q.write_text(json.dumps([{"title": "A", "company": "Acme"}]))
        skip = td_path / "skip.json"
        skip.write_text("[]")

        with mock.patch.object(srv, "_dedup_listing_to_qualified", return_value=q):
            with mock.patch.object(
                srv, "_write_discovered_qualified_files", return_value=(False, None),
            ):
                with mock.patch.object(srv, "_listing_file_nonempty", return_value=(True, None)):
                    with mock.patch.object(srv, "_source_qualified_tag", return_value="indeed"):
                        merged = srv._batch_merge_listings(
                            [("indeed", listing)],
                            "2099-01-01",
                            skip,
                            phase_tag="ats",
                        )
        assert merged == []


def test_batch_merge_partial_success_on_chunk_retry() -> None:
    """One failed qualified file must not strand siblings in the same phase."""
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        listing_a = td_path / "a.json"
        listing_b = td_path / "b.json"
        listing_a.write_text(json.dumps([{"title": "A", "company": "Acme"}]))
        listing_b.write_text(json.dumps([{"title": "B", "company": "Beta"}]))
        qa = td_path / "qa.json"
        qb = td_path / "qb.json"
        qa.write_text(json.dumps([{"title": "A"}]))
        qb.write_text(json.dumps([{"title": "B"}]))
        skip = td_path / "skip.json"
        skip.write_text("[]")

        def fake_dedup(listing_path, today, source_tag):
            return qa if source_tag == "indeed" else qb

        def fake_write(qualified_files, skip_file, *, write_tag, timeout_s=None):
            # Fail only when writing both together; succeed per-file.
            if len(qualified_files) > 1:
                return False, None
            return True, None

        with mock.patch.dict(os.environ, {"JOBHUNTER_MERGE_WRITE_CHUNK": "8"}):
            with mock.patch.object(srv, "_dedup_listing_to_qualified", side_effect=fake_dedup):
                with mock.patch.object(
                    srv, "_write_discovered_qualified_files", side_effect=fake_write,
                ):
                    with mock.patch.object(srv, "_listing_file_nonempty", return_value=(True, None)):
                        with mock.patch.object(
                            srv, "_source_qualified_tag",
                            side_effect=lambda sid: sid,
                        ):
                            merged = srv._batch_merge_listings(
                                [("indeed", listing_a), ("linkedin", listing_b)],
                                "2099-01-01",
                                skip,
                                phase_tag="ats",
                            )
        assert set(merged) == {listing_a, listing_b}


def test_unmerged_nonempty_blocks_fully_complete() -> None:
    """Nonempty listing not in merged_paths → not fully complete (keep checkpoint)."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listing = Path(td) / "indeed.json"
        listing.write_text(json.dumps([{"title": "X", "company": "Y"}]))
        prev_ck = srv.DISCOVERY_CHECKPOINT_FILE
        srv.DISCOVERY_CHECKPOINT_FILE = ck
        try:
            with srv._discovery_lock:
                srv._discovery_state.update({
                    "running": False,
                    "phase": None,
                    "sources": [{
                        "id": "indeed",
                        "enabled": True,
                        "status": "completed",
                        "count": 1,
                        "detail": "1 listings",
                    }],
                    "enabled_sources": ["indeed"],
                    "abort_requested": False,
                })
            srv._reset_checkpoint_meta()
            # Keep the fixture within the resumable checkpoint age window;
            # the source-listing path is patched below, so no fixed date is
            # needed to isolate this merge-failure case.
            srv._discovery_checkpoint_meta["date"] = srv._today_local_iso()
            srv._discovery_checkpoint_meta["merged_paths"] = set()
            with mock.patch.object(
                srv, "_source_listing_path", return_value=listing,
            ):
                unmerged = srv._discovery_unmerged_nonempty_paths(
                    date="2099-01-01",
                    merged_paths=set(),
                    enabled_ids={"indeed"},
                )
                assert unmerged == [str(listing)]
                assert srv._discovery_run_fully_complete() is False
                # Finish True must still keep checkpoint when unmerged.
                with srv._discovery_lock:
                    srv._discovery_state["running"] = True
                srv._flush_discovery_checkpoint("running")
                srv._finish_discovery(True)
            assert ck.exists(), "unmerged listings must keep incomplete checkpoint"
            st = srv.discovery_status()
            assert st["resume_available"] is True
            assert st["last_outcome"] == "partial"
        finally:
            srv.DISCOVERY_CHECKPOINT_FILE = prev_ck
            with srv._discovery_lock:
                srv._discovery_state["running"] = False


if __name__ == "__main__":
    test_discovery_incremental_merge_flag_defaults_off()
    test_batch_merge_parallel_dedup_single_write()
    test_batch_merge_skips_write_mark_when_write_fails()
    test_batch_merge_partial_success_on_chunk_retry()
    test_unmerged_nonempty_blocks_fully_complete()
    print("ok: discovery phase-batch merge tests passed")
