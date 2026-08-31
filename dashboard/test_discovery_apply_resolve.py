#!/usr/bin/env python3
"""Discovery triggers post-merge LinkedIn HTTP apply-URL resolve (mocked)."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def _reset_discovery(tmp_checkpoint: Path | None = None) -> None:
    if tmp_checkpoint is not None:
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
            "resolve_done": None,
            "resolve_total": None,
        })
        srv._discovery_current_procs.clear()
        srv._discovery_protect_proc = False
    srv._reset_checkpoint_meta()


def test_discovery_phase_labels_include_resolving() -> None:
    assert "resolving" in srv.DISCOVERY_PHASE_LABELS
    assert "Resolving apply links" in srv.DISCOVERY_PHASE_LABELS["resolving"]


def test_discovery_phase_labels_include_tagging() -> None:
    assert "tagging" in srv.DISCOVERY_PHASE_LABELS
    assert "Tagging" in srv.DISCOVERY_PHASE_LABELS["tagging"]


def test_apply_resolve_backlog_loop_is_disabled() -> None:
    """Backlog loop is idle — no resolve or reresolve calls."""
    resolve_calls: list[dict] = []
    reresolve_calls: list[dict] = []

    def fake_resolve(**kwargs):
        resolve_calls.append(kwargs)
        return {"considered": 0, "upgraded": []}

    def fake_reresolve(**kwargs):
        reresolve_calls.append(kwargs)
        return {"considered": 0, "restored": 0}

    with mock.patch.object(srv, "_wait_jobs_list_boot"), \
         mock.patch.object(srv, "APPLY_RESOLVE_BACKLOG_INTERVAL_S", 0), \
         mock.patch(
             "resolve_apply_urls.resolve_discovery_apply_urls",
             side_effect=fake_resolve,
         ), \
         mock.patch(
             "resolve_apply_urls.reresolve_unresolved_deleted",
             side_effect=fake_reresolve,
         ), \
         mock.patch.object(srv.time, "sleep", side_effect=[None, StopIteration]):
        try:
            srv._apply_resolve_backlog_loop()
        except StopIteration:
            pass
    assert resolve_calls == []
    assert reresolve_calls == []


def test_set_discovery_resolve_progress_updates_label() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_resolve_progress(3, 10)
        status = srv.discovery_status()
        assert status["phase"] == "resolving"
        assert status["phase_label"] == "Resolving apply links… 3/10"
        assert status["resolve_done"] == 3
        assert status["resolve_total"] == 10
        prog = status.get("progress") or {}
        assert prog.get("resolve_done") == 3
        assert prog.get("resolve_total") == 10
        srv._finish_discovery(True)


def test_set_discovery_resolve_progress_own_phase_false_keeps_combined_label() -> None:
    """Parallel backfill+resolve must not steal the status bar to Resolving-only."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_phase(
            "backfill_jd",
            label="Backfilling JDs + resolving apply links…",
        )
        srv._set_discovery_resolve_progress(2, 5, own_phase=False)
        status = srv.discovery_status()
        assert status["phase"] == "backfill_jd"
        assert "Backfilling" in (status["phase_label"] or "")
        assert "Resolving apply links…" not in (status["phase_label"] or "")
        # Counts live in progress (yellow-bar meta), not jammed into the title.
        assert status["resolve_done"] == 2
        assert status["resolve_total"] == 5
        prog = status.get("progress") or {}
        assert prog.get("resolve_done") == 2
        assert prog.get("resolve_total") == 5
        srv._finish_discovery(True)


def test_parse_discovery_log_line_write_and_dedup_progress() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_phase("tagging")
        srv._parse_discovery_log_line("preparing: 53 listings", "write")
        srv._parse_discovery_log_line("progress: 12/53 added=4 pruned=3 skipped=8", "write")
        srv._parse_discovery_log_line("added: 4", "write")
        srv._parse_discovery_log_line("tombstoned (citizenship_or_greencard): 3", "write")
        srv._parse_discovery_log_line("skipped (already in jobs.json): 8", "write")
        status = srv.discovery_status()
        prog = status.get("progress") or {}
        assert prog.get("step_done") == 12
        assert prog.get("step_total") == 53
        assert prog.get("added") == 4
        assert prog.get("pruned") == 6  # 3 from rich progress + 3 tombstone
        assert prog.get("skipped") == 16  # 8 from rich progress + 8 skipped line
        assert prog.get("by_reason", {}).get("citizenship_or_greencard") == 3
        assert "left" in (prog.get("detail") or "")

        srv._set_discovery_phase("dedup")
        srv._parse_discovery_log_line("input: 120 listings across 2 file(s)", "dedup")
        srv._parse_discovery_log_line("  merged as duplicates: 7", "dedup")
        srv._parse_discovery_log_line("qualified: 53 -> /tmp/out.json (total 1.2s)", "dedup")
        status = srv.discovery_status()
        prog = status.get("progress") or {}
        assert prog.get("input_listings") == 120
        assert prog.get("merged") == 7
        assert prog.get("qualified") == 53
        srv._finish_discovery(True)


def test_parse_discovery_log_line_backfill_jd_progress() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_phase("backfill_jd")
        srv._parse_discovery_log_line(
            "[06:29:45] progress: 37/50 filled=12 failed=6 skipped=481 "
            "remaining=446 detail=lever example-job",
            "backfill_jd",
        )
        status = srv.discovery_status()
        prog = status.get("progress") or {}
        assert prog.get("step_done") == 37
        assert prog.get("step_total") == 50
        assert prog.get("filled") == 12
        assert prog.get("failed") == 6
        assert prog.get("skipped") == 481
        assert prog.get("remaining") == 446
        assert "filled" in prog and "failed" in prog and "remaining" in prog
        srv._finish_discovery(True)


def test_enrich_discovery_progress_from_live_backfill_log() -> None:
    """Status poll must surface counters from the newest backfill log when
    in-memory step counters are still empty (missed live tail)."""
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        logs = Path(td) / "logs"
        logs.mkdir(parents=True)
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_phase("backfill_jd")
        # Simulate empty counters after a phase reset.
        with srv._discovery_lock:
            srv._discovery_state["progress"] = srv._discovery_progress_defaults()
            srv._discovery_state["progress"]["step_done"] = None
            srv._discovery_state["progress"]["step_total"] = None

        log_path = logs / "backfill_missing_jds_completion_3.log"
        log_path.write_text(
            "[06:28:25] progress: 0/50 filled=0 failed=0 skipped=0 remaining=500 detail=starting\n"
            "[06:29:45] progress: 42/50 filled=42 failed=12 skipped=10 "
            "remaining=446 detail=done\n"
            "[06:29:45] filled=42 failed=12 skipped=10 remaining=446 "
            "skips={'linkedin': 1}\n"
        )
        old_root = srv.ROOT
        try:
            srv.ROOT = Path(td)
            status = srv.discovery_status()
        finally:
            srv.ROOT = old_root
        prog = status.get("progress") or {}
        assert prog.get("step_done") == 42
        assert prog.get("step_total") == 50
        assert prog.get("filled") == 42
        assert prog.get("failed") == 12
        assert prog.get("remaining") == 446
        srv._finish_discovery(True)


def test_seed_tagging_progress_from_qualified_file() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        qf = Path(td) / "qualified.json"
        qf.write_text(json.dumps([{"id": "a"}, {"id": "b"}, {"id": "c"}]))
        _reset_discovery(ck)
        assert srv._begin_discovery()
        srv._set_discovery_phase("tagging")
        srv._seed_tagging_progress(qf)
        prog = srv.discovery_status().get("progress") or {}
        assert prog.get("step_total") == 3
        assert prog.get("step_done") == 0
        assert "3 listings" in (prog.get("detail") or "")
        srv._finish_discovery(True)


def test_run_discovery_apply_resolve_scopes_to_started_at() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery()
        with srv._discovery_lock:
            started = srv._discovery_state["started_at"]

        captured: dict = {}

        def fake_resolve(**kwargs):
            captured.update(kwargs)
            if kwargs.get("progress_cb"):
                kwargs["progress_cb"](1, 2)
                kwargs["progress_cb"](2, 2)
            return {
                "considered": 2,
                "linkedin": 2,
                "other": 0,
                "high": 1,
                "upgraded": [{"id": "x", "url": "https://boards.greenhouse.io/a/jobs/1"}],
                "aborted": False,
            }

        import resolve_apply_urls as rau

        with mock.patch.object(rau, "resolve_discovery_apply_urls", side_effect=fake_resolve):
            summary = srv._run_discovery_apply_resolve()

        assert summary is not None
        assert captured.get("write") is True
        assert captured.get("concurrency") == 20
        assert captured.get("reliable_only") is True
        assert captured.get("since_iso") == started
        assert callable(captured.get("progress_cb"))
        assert callable(captured.get("abort_cb"))
        st = srv.discovery_status()
        assert st["phase"] == "resolving"
        assert "2/2" in (st.get("phase_label") or "")
        srv._finish_discovery(True)


def test_run_scout_calls_completion_pipeline_after_scrape() -> None:
    """run_scout_scrape_then_dedup invokes completion pipeline when not aborted.

    Resolve is not auto-run (manual Resolve / JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1).
    """
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        listings = Path(td) / "listings"
        listings.mkdir()
        srv.LISTINGS_DIR = listings
        _reset_discovery(ck)
        calls: list[str] = []

        def fake_pipeline(**kwargs):
            calls.append("completion")
            return True

        with mock.patch.object(srv, "_discovery_enabled_set", return_value=set()), \
             mock.patch.object(srv, "resolve_discovery_recency", return_value={
                 "days": 7,
                 "source_days": {s: 7 for s in srv.DISCOVERY_SOURCE_IDS},
                 "source_hours": {s: 168 for s in srv.SCOUT_SOURCE_IDS},
                 "last_successful_discover_at": None,
                 "jobs_gap_days": None,
             }), \
             mock.patch.object(srv, "enabled_discovery_regions", return_value=["us"]), \
             mock.patch.object(srv, "_run_discovery_completion_pipeline", side_effect=fake_pipeline), \
             mock.patch.object(srv, "_run_discovery_apply_resolve") as resolve, \
             mock.patch.object(srv, "_finish_discovery") as finish, \
             mock.patch.object(srv, "_listing_file_nonempty", return_value=False), \
             mock.patch.object(srv, "_flush_discovery_checkpoint"), \
             mock.patch("known_job_urls.load_known_url_keys", return_value=set()), \
             mock.patch("known_job_urls.write_skip_urls_file"):
            assert srv._begin_discovery(set())
            skip = ROOT / "logs" / "tracked-companies-skip.json"
            skip.parent.mkdir(parents=True, exist_ok=True)
            skip.write_text("[]")

            def _step(cmd, log_name, *_a, **_k):
                if "tracker" in str(log_name) or "list-companies" in " ".join(str(c) for c in cmd):
                    return 0, Path("/dev/null")
                return 0, Path("/dev/null")

            with mock.patch.object(srv, "_run_subprocess_step", side_effect=_step):
                srv.run_scout_scrape_then_dedup()

        assert calls == ["completion"]
        resolve.assert_not_called()
        finish.assert_called()
        assert finish.call_args[0][0] is True


def test_begin_resolve_links_sets_resolve_only() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_resolve_links()
        st = srv.discovery_status()
        assert st["running"] is True
        assert st["resolve_only"] is True
        assert st["phase"] == "resolving"
        srv._finish_resolve_links(True, summary={"considered": 0, "upgraded": []})


def test_resolve_links_standalone_uses_full_backlog() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        captured: dict = {}

        def fake_resolve(**kwargs):
            captured.update(kwargs)
            if kwargs.get("progress_cb"):
                kwargs["progress_cb"](1, 3)
            return {"considered": 3, "upgraded": [{"id": "a", "url": "https://x"}], "errors": []}

        import resolve_apply_urls as rau

        assert srv._begin_resolve_links()
        with mock.patch.object(rau, "resolve_discovery_apply_urls", side_effect=fake_resolve):
            srv._run_resolve_links_standalone()
        assert captured.get("since_iso") is None
        assert captured.get("reliable_only") is True
        assert captured.get("write") is True
        st = srv.discovery_status()
        assert st["running"] is False
        assert st["resolve_only"] is False
        assert "3" in (st.get("last_summary") or "")


def test_resolve_links_blocks_when_discovery_running() -> None:
    with tempfile.TemporaryDirectory() as td:
        ck = Path(td) / "discovery_checkpoint.json"
        _reset_discovery(ck)
        assert srv._begin_discovery(set())
        assert not srv._begin_resolve_links()
        srv._finish_discovery(True)


def test_ui_exposes_resolve_links_button():
    app_js = ROOT / "dashboard" / "static" / "app.js"
    src = app_js.read_text(encoding="utf-8")
    assert "runResolveLinks" in src
    assert "/api/discover/resolve-links" in src
    assert "Resolve links" in src


if __name__ == "__main__":
    test_discovery_phase_labels_include_resolving()
    test_discovery_phase_labels_include_tagging()
    test_set_discovery_resolve_progress_updates_label()
    test_set_discovery_resolve_progress_own_phase_false_keeps_combined_label()
    test_parse_discovery_log_line_write_and_dedup_progress()
    test_parse_discovery_log_line_backfill_jd_progress()
    test_enrich_discovery_progress_from_live_backfill_log()
    test_seed_tagging_progress_from_qualified_file()
    test_run_discovery_apply_resolve_scopes_to_started_at()
    test_run_scout_calls_completion_pipeline_after_scrape()
    test_apply_resolve_backlog_loop_is_disabled()
    test_begin_resolve_links_sets_resolve_only()
    test_resolve_links_standalone_uses_full_backlog()
    test_resolve_links_blocks_when_discovery_running()
    test_ui_exposes_resolve_links_button()
    print("OK test_discovery_apply_resolve")
