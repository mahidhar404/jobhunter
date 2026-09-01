#!/usr/bin/env python3
"""Tests: discovery PRE_ATS→ATS order + parallel completion path."""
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

import server as srv  # noqa: E402
from discovery_complete import default_completion, mark_phase_done  # noqa: E402


def _reset(tmp_checkpoint: Path) -> None:
    srv.DISCOVERY_CHECKPOINT_FILE = tmp_checkpoint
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
            "sources": [],
            "can_abort": False,
            "abort_requested": False,
            "resumed": False,
            "resume_available": False,
            "run_id": None,
        })
    srv._reset_checkpoint_meta()


def test_env_flags() -> None:
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
        os.environ.pop("JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE", None)
        os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
        os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_RESOLVE", None)
        assert srv._discovery_serial_completion_enabled() is False
        assert srv._discovery_parallel_ats_with_pre_enabled() is True
        assert srv._discovery_backfill_jd_enabled() is True
        assert srv._discovery_auto_resolve_enabled() is False
    with mock.patch.dict(os.environ, {
        "JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "0",
    }, clear=False):
        assert srv._discovery_parallel_ats_with_pre_enabled() is False
    with mock.patch.dict(os.environ, {
        "JOBHUNTER_DISCOVERY_SERIAL_COMPLETION": "1",
        "JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "true",
        "JOBHUNTER_DISCOVERY_BACKFILL_JD": "0",
        "JOBHUNTER_DISCOVERY_AUTO_RESOLVE": "yes",
    }):
        assert srv._discovery_serial_completion_enabled() is True
        assert srv._discovery_parallel_ats_with_pre_enabled() is True
        assert srv._discovery_backfill_jd_enabled() is False
        assert srv._discovery_auto_resolve_enabled() is True


def test_pre_ats_completes_before_ats_by_default() -> None:
    """Default scrape phases: PRE_ATS batch finishes before ATS starts."""
    order: list[str] = []
    lock = threading.Lock()
    pre_done = threading.Event()

    def fake_batch(batch, *, phase_label=None):
        label = phase_label or "pre_ats"
        with lock:
            order.append(f"start:{label}")
        if label == "pre_ats":
            time.sleep(0.08)
            pre_done.set()
            with lock:
                order.append("end:pre_ats")
        else:
            assert pre_done.is_set(), "ATS started before PRE_ATS finished"
            with lock:
                order.append("end:ats")

    rebuild_calls: list[int] = []

    def fake_rebuild():
        rebuild_calls.append(1)
        assert "end:pre_ats" in order

    pre = [("indeed", Path("/tmp/x"), [], 1, "a.log", "scout")]
    ats = [("greenhouse", Path("/tmp/y"), [], 1, "b.log", "ats")]
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "0"}, clear=False):
        with mock.patch.object(srv, "_discovery_abort_requested", return_value=False):
            srv._run_discovery_scrape_phases(
                pre,
                ats,
                run_source_batch=fake_batch,
                rebuild_skip_urls=fake_rebuild,
                today="2026-08-25",
                skip_urls_file=None,
            )
    assert order == ["start:pre_ats", "end:pre_ats", "start:ats", "end:ats"]
    assert rebuild_calls == [1]


def test_parallel_ats_with_pre_overlaps_then_seed_catchup() -> None:
    """Opt-in overlap starts ATS while PRE may still be running; catch-up runs."""
    order: list[str] = []
    lock = threading.Lock()
    both_started = threading.Barrier(2, timeout=5)

    def fake_batch(batch, *, phase_label=None):
        label = phase_label or "pre_ats"
        with lock:
            order.append(f"start:{label}")
        both_started.wait()
        time.sleep(0.02)
        with lock:
            order.append(f"end:{label}")

    catchup_calls: list[tuple] = []

    def fake_catchup(today, *, ats_source_ids, skip_urls_file=None):
        catchup_calls.append((today, tuple(ats_source_ids)))
        return 0, []

    pre = [("indeed", Path("/tmp/x"), [], 1, "a.log", "scout")]
    ats = [("greenhouse", Path("/tmp/y"), [], 1, "b.log", "ats")]
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "1"}):
        with mock.patch.object(srv, "_discovery_abort_requested", return_value=False):
            with mock.patch.object(srv, "_ats_seed_catchup_from_pre", side_effect=fake_catchup):
                returned = srv._run_discovery_scrape_phases(
                    pre,
                    ats,
                    run_source_batch=fake_batch,
                    rebuild_skip_urls=lambda: order.append("rebuild"),
                    today="2026-08-25",
                    skip_urls_file=None,
                )
    assert returned == []
    assert order.count("start:pre_ats") == 1
    assert order.count("start:ats") == 1
    # Overlap: both starts before either end (barrier gated).
    assert order.index("start:pre_ats") < order.index("end:ats")
    assert order.index("start:ats") < order.index("end:pre_ats")
    assert catchup_calls == [("2026-08-25", ("greenhouse",))]


def test_completion_skips_resolve_by_default() -> None:
    """Default completion runs backfill then tag → prune; no auto-resolve."""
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

        events: list[str] = []

        def fake_backfill(**_kwargs):
            events.append("backfill")
            return True

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_DISCOVERY_BACKFILL_JD", None)
            os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_RESOLVE", None)
            os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(srv, "_run_discovery_apply_resolve") as resolve:
                    with mock.patch.object(srv, "_run_completion_tag_sweep") as tag:
                        with mock.patch.object(srv, "_run_completion_prune") as prune:
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok
        assert events == ["backfill"]
        resolve.assert_not_called()
        tag.assert_called_once()
        prune.assert_called_once()
        final = srv._checkpoint_completion()
        assert final["backfill_jd"] and final["resolve"] and final["tag"] and final["prune"]


def test_completion_parallel_runs_backfill_and_resolve_when_opted_in() -> None:
    """JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1 overlaps backfill_jd with resolve."""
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

        events: list[str] = []
        barrier = threading.Barrier(2, timeout=5)

        def fake_backfill(**_kwargs):
            events.append("backfill_enter")
            barrier.wait()
            events.append("backfill_exit")
            return True

        def fake_resolve(**_kwargs):
            events.append("resolve_enter")
            barrier.wait()
            events.append("resolve_exit")
            return {"considered": 0}

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_DISCOVERY_BACKFILL_JD": "1",
                "JOBHUNTER_DISCOVERY_AUTO_RESOLVE": "1",
            },
            clear=False,
        ):
            os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(srv, "_run_discovery_apply_resolve", side_effect=fake_resolve):
                    with mock.patch.object(srv, "_run_completion_tag_sweep") as tag:
                        with mock.patch.object(srv, "_run_completion_prune") as prune:
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok
        assert events.index("backfill_enter") < events.index("resolve_exit")
        assert events.index("resolve_enter") < events.index("backfill_exit")
        tag.assert_called_once()
        prune.assert_called_once()
        final = srv._checkpoint_completion()
        assert final["backfill_jd"] and final["resolve"] and final["tag"] and final["prune"]


def test_completion_parallel_resolve_error_is_best_effort() -> None:
    """Resolve error after scrape+merge must not leave Discover incomplete."""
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

        def fake_backfill(**_kwargs):
            return True

        def fake_resolve(**_kwargs):
            return {"error": "boom", "considered": 0, "upgraded": [], "errors": ["boom"]}

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_DISCOVERY_BACKFILL_JD": "1",
                "JOBHUNTER_DISCOVERY_AUTO_RESOLVE": "1",
            },
            clear=False,
        ):
            os.environ.pop("JOBHUNTER_DISCOVERY_SERIAL_COMPLETION", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(srv, "_run_discovery_apply_resolve", side_effect=fake_resolve):
                    with mock.patch.object(srv, "_run_completion_tag_sweep") as tag:
                        with mock.patch.object(srv, "_run_completion_prune") as prune:
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok is True
        final = srv._checkpoint_completion()
        assert final["resolve"] is True
        assert final["backfill_jd"] is True
        tag.assert_called_once()
        prune.assert_called_once()


def test_completion_serial_flag_orders_phases() -> None:
    """With AUTO_RESOLVE + SERIAL, backfill runs before resolve."""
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

        events: list[str] = []

        def fake_backfill(**_kwargs):
            events.append("backfill")
            return True

        def fake_resolve(**_kwargs):
            events.append("resolve")
            return {"considered": 0}

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_DISCOVERY_SERIAL_COMPLETION": "1",
                "JOBHUNTER_DISCOVERY_BACKFILL_JD": "1",
                "JOBHUNTER_DISCOVERY_AUTO_RESOLVE": "1",
            },
        ):
            with mock.patch.object(srv, "_run_completion_backfill_jd", side_effect=fake_backfill):
                with mock.patch.object(srv, "_run_discovery_apply_resolve", side_effect=fake_resolve):
                    with mock.patch.object(srv, "_run_completion_tag_sweep"):
                        with mock.patch.object(srv, "_run_completion_prune"):
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok
        assert events == ["backfill", "resolve"]


def test_partial_backfill_still_marks_done_and_continues() -> None:
    """JD backfill timeout/soft-fail must not leave Discover incomplete."""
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

        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_DISCOVERY_SERIAL_COMPLETION": "1",
                "JOBHUNTER_DISCOVERY_BACKFILL_JD": "1",
            },
            clear=False,
        ):
            os.environ.pop("JOBHUNTER_DISCOVERY_AUTO_RESOLVE", None)
            with mock.patch.object(srv, "_run_completion_backfill_jd", return_value=False):
                with mock.patch.object(srv, "_run_discovery_apply_resolve") as resolve:
                    with mock.patch.object(srv, "_run_completion_tag_sweep") as tag:
                        with mock.patch.object(srv, "_run_completion_prune") as prune:
                            ok = srv._run_discovery_completion_pipeline(
                                from_phase="backfill_jd",
                                today=today,
                                merges_ok=1,
                            )
        assert ok is True
        resolve.assert_not_called()
        tag.assert_called_once()
        prune.assert_called_once()
        final = srv._checkpoint_completion()
        assert final["backfill_jd"] is True
        assert final["resolve"] and final["tag"] and final["prune"]



def test_begin_discovery_marks_all_collecting_when_parallel() -> None:
    """Discover start: every enabled source is collecting under parallel default."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        enabled = {"indeed", "linkedin", "greenhouse", "builtin"}
        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "1"}):
            assert srv._begin_discovery(enabled)
        st = srv.discovery_status()
        by_id = {s["id"]: s for s in st["sources"]}
        for sid in enabled:
            assert by_id[sid]["status"] == "collecting", sid
            assert by_id[sid].get("detail") == "Starting…"
        prog = st.get("progress") or {}
        assert prog.get("sources_active") == len(enabled)
        assert prog.get("sources_total") == len(enabled)
        srv._finish_discovery(False, "test")


def test_begin_discovery_keeps_pending_when_serial_opt_out() -> None:
    """PARALLEL_ATS_WITH_PRE=0 leaves sources pending until each scrape batch."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        enabled = {"indeed", "greenhouse"}
        with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "0"}):
            assert srv._begin_discovery(enabled)
        st = srv.discovery_status()
        by_id = {s["id"]: s for s in st["sources"]}
        assert by_id["indeed"]["status"] == "pending"
        assert by_id["greenhouse"]["status"] == "pending"
        srv._finish_discovery(False, "test")


def test_parallel_scrape_phases_mark_all_sources_collecting() -> None:
    """Overlap path marks PRE_ATS + ATS collecting before workers run."""
    marked: list[tuple] = []

    def capture_update(ids, **kwargs):
        marked.append((tuple(ids), kwargs.get("status"), kwargs.get("detail")))

    pre = [("indeed", Path("/tmp/x"), [], 1, "a.log", "scout")]
    ats = [("greenhouse", Path("/tmp/y"), [], 1, "b.log", "ats")]
    batches: list[str] = []

    def fake_batch(batch, *, phase_label=None):
        batches.append(phase_label or "pre_ats")

    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "1"}):
        with mock.patch.object(srv, "_discovery_abort_requested", return_value=False):
            with mock.patch.object(srv, "_update_discovery_sources", side_effect=capture_update):
                with mock.patch.object(
                    srv, "_ats_seed_catchup_from_pre", return_value=(0, []),
                ):
                    paths = srv._run_discovery_scrape_phases(
                        pre,
                        ats,
                        run_source_batch=fake_batch,
                        rebuild_skip_urls=lambda: None,
                        today="2026-08-25",
                        skip_urls_file=None,
                    )
    assert paths == []
    assert marked, "expected collecting mark for all scrape sources"
    ids, status, detail = marked[0]
    assert status == "collecting"
    assert detail == "Starting…"
    assert set(ids) == {"indeed", "greenhouse"}
    assert set(batches) == {"pre_ats", "ats"}



def test_parallel_catchup_returns_updated_listing_paths() -> None:
    """Catch-up returns listing paths so caller can rematch after ATS merge."""
    listing = Path("/tmp/gh-catchup.json")

    def fake_catchup(today, *, ats_source_ids, skip_urls_file=None):
        assert today == "2026-08-25"
        assert list(ats_source_ids) == ["greenhouse"]
        return 2, [listing]

    pre = [("indeed", Path("/tmp/x"), [], 1, "a.log", "scout")]
    ats = [("greenhouse", listing, [], 1, "b.log", "ats")]
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "1"}):
        with mock.patch.object(srv, "_discovery_abort_requested", return_value=False):
            with mock.patch.object(srv, "_ats_seed_catchup_from_pre", side_effect=fake_catchup):
                paths = srv._run_discovery_scrape_phases(
                    pre,
                    ats,
                    run_source_batch=lambda *a, **k: None,
                    rebuild_skip_urls=lambda: None,
                    today="2026-08-25",
                    skip_urls_file=None,
                )
    assert paths == [listing]


def test_serial_opt_out_returns_no_catchup_paths() -> None:
    """Serial PRE→ATS path does not run parallel catch-up (returns [])."""
    calls: list[str] = []

    def fake_batch(batch, *, phase_label=None):
        calls.append(phase_label or "pre_ats")

    pre = [("indeed", Path("/tmp/x"), [], 1, "a.log", "scout")]
    ats = [("greenhouse", Path("/tmp/y"), [], 1, "b.log", "ats")]
    with mock.patch.dict(os.environ, {"JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE": "0"}):
        with mock.patch.object(srv, "_discovery_abort_requested", return_value=False):
            with mock.patch.object(srv, "_ats_seed_catchup_from_pre") as catchup:
                paths = srv._run_discovery_scrape_phases(
                    pre,
                    ats,
                    run_source_batch=fake_batch,
                    rebuild_skip_urls=lambda: None,
                    today="2026-08-25",
                    skip_urls_file=None,
                )
    assert paths == []
    assert calls == ["pre_ats", "ats"]
    catchup.assert_not_called()


def test_dedup_jobs_timeout_exceeds_legacy_120() -> None:
    assert srv.DEDUP_JOBS_TIMEOUT_S >= 600
    assert srv.DEDUP_LISTINGS_TIMEOUT_S >= 180


def test_write_discovered_default_workers() -> None:
    import write_discovered_jobs as wdj  # noqa: WPS433

    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("WRITE_DISCOVERED_WORKERS", None)
        assert wdj.DEFAULT_WRITE_WORKERS == 12
        assert wdj.write_workers_from_env() == 12



def test_scrape_phase_for_active_sources_stays_scraping_when_mixed() -> None:
    """Mixed PRE_ATS + ATS collecting → scraping (not scout-only)."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        with srv._discovery_lock:
            srv._discovery_state["running"] = True
            srv._discovery_state["sources"] = [
                {"id": "linkedin", "enabled": True, "status": "collecting", "count": 1},
                {"id": "greenhouse", "enabled": True, "status": "collecting", "count": 0},
                {"id": "indeed", "enabled": True, "status": "completed", "count": 0},
            ]
            assert srv._scrape_phase_for_active_sources_unlocked() == "scraping"
            srv._discovery_state["sources"] = [
                {"id": "greenhouse", "enabled": True, "status": "collecting", "count": 0},
                {"id": "linkedin", "enabled": True, "status": "completed", "count": 3},
            ]
            assert srv._scrape_phase_for_active_sources_unlocked() == "ats"
            srv._discovery_state["sources"] = [
                {"id": "linkedin", "enabled": True, "status": "collecting", "count": 2},
            ]
            assert srv._scrape_phase_for_active_sources_unlocked() == "scout"
        srv._finish_discovery(False, "test")


def test_write_merge_refresh_does_not_force_scout_phase() -> None:
    """After a PRE merge write, phase stays scraping while ATS still collects."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset(ck)
        with srv._discovery_lock:
            srv._discovery_state.update({
                "running": True,
                "phase": "write",
                "sources": [
                    {"id": "indeed", "enabled": True, "status": "completed", "count": 0},
                    {"id": "greenhouse", "enabled": True, "status": "collecting", "count": 0,
                     "detail": "Starting…"},
                    {"id": "builtin", "enabled": True, "status": "collecting", "count": 10},
                ],
            })
        srv._refresh_discovery_scrape_phase()
        st = srv.discovery_status()
        assert st["phase"] == "scraping", st["phase"]
        srv._finish_discovery(False, "test")


if __name__ == "__main__":
    test_env_flags()
    test_pre_ats_completes_before_ats_by_default()
    test_parallel_ats_with_pre_overlaps_then_seed_catchup()
    test_begin_discovery_marks_all_collecting_when_parallel()
    test_scrape_phase_for_active_sources_stays_scraping_when_mixed()
    test_write_merge_refresh_does_not_force_scout_phase()
    test_begin_discovery_keeps_pending_when_serial_opt_out()
    test_parallel_scrape_phases_mark_all_sources_collecting()
    test_parallel_catchup_returns_updated_listing_paths()
    test_serial_opt_out_returns_no_catchup_paths()
    test_completion_skips_resolve_by_default()
    test_completion_parallel_runs_backfill_and_resolve_when_opted_in()
    test_completion_parallel_resolve_error_is_best_effort()
    test_completion_serial_flag_orders_phases()
    test_partial_backfill_still_marks_done_and_continues()
    test_dedup_jobs_timeout_exceeds_legacy_120()
    test_write_discovered_default_workers()
    print("ok: discovery parallel speedups tests passed")
