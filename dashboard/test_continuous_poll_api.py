#!/usr/bin/env python3
"""Tests: dashboard continuous poll supervised start/stop/status API."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from contextlib import ExitStack, contextmanager
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402


def _isolated_poll_paths():
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    pid_file = base / "continuous_poll_supervised.pid"
    lock_file = base / "continuous_poll_supervised.lock"
    log_file = base / "continuous_poll_supervised.out"
    pause_file = base / "continuous_poll_discovery_pause.json"
    orch_file = base / "continuous_poll_orchestrator.json"
    script = base / "run_continuous_poll_supervised.sh"
    script.write_text(
        f"#!/bin/bash\necho $$ > \"{pid_file}\"\nsleep 60\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    patches = [
        mock.patch.dict(os.environ, {"JOBHUNTER_LOGS_DIR": str(base)}),
        mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_LOCK_FILE", lock_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_LOG", log_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_SUPERVISED_SH", script),
        mock.patch.object(srv, "CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE", pause_file),
        mock.patch.object(srv, "CONTINUOUS_POLL_ORCHESTRATOR_FILE", orch_file),
        mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None),
        mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(None, False)),
        mock.patch.object(srv, "_systemd_jobhunter_poll_pid", return_value=None),
        mock.patch.object(srv, "_systemd_jobhunter_poll_enabled", return_value=False),
        mock.patch(
            "jobhunter.poll_singleton.live_poll_holder", return_value=None
        ),
        mock.patch.object(srv, "_schedule_stale_catchup_heal_if_needed"),
        mock.patch.object(srv, "_heal_stale_catchup_if_needed", return_value=None),
        mock.patch.object(srv, "_schedule_poll_wedge_heal_if_needed"),
        mock.patch.object(srv, "_heal_wedged_poll_if_needed", return_value=None),
    ]
    # Dashboard-owned start execs /bin/bash (Unix helper). Windows prod uses
    # supervisor — do not change that. Always stand in on nt: Git Bash may
    # expose /bin/bash, but echo $$ is an MSYS pid, not a Win32 pid, so
    # stop/teardown cannot reap the child (and must not taskkill a random PID).
    if os.name == "nt":
        real_popen = srv.subprocess.Popen

        def _win_supervised_popen(args, *a, **kw):
            if args and str(args[0]) == "/bin/bash":
                raw = (os.environ.get("JOBHUNTER_SUPERVISOR") or "").strip().lower()
                if raw in ("1", "true", "yes", "on"):
                    raise AssertionError(
                        f"bash start must not run under supervisor: {args}"
                    )
                child = [
                    sys.executable,
                    "-c",
                    (
                        "import os, pathlib, time;"
                        f"pathlib.Path(r'''{pid_file}''').write_text(str(os.getpid()));"
                        "time.sleep(60)"
                    ),
                ]
                return real_popen(
                    child,
                    cwd=kw.get("cwd"),
                    stdout=kw.get("stdout"),
                    stderr=kw.get("stderr"),
                    env=kw.get("env"),
                    start_new_session=bool(kw.get("start_new_session")),
                )
            return real_popen(args, *a, **kw)

        patches.append(
            mock.patch.object(srv.subprocess, "Popen", side_effect=_win_supervised_popen)
        )
    return td, pid_file, script, patches, pause_file


def _reset_isolated_poll_module_state() -> None:
    """Drop Discover/catchup leftovers so later cases do not inherit them."""
    try:
        with srv._discovery_lock:
            srv._discovery_state["running"] = False
    except Exception:
        pass
    if hasattr(srv, "_catchup_active"):
        srv._catchup_active = False


def _enter_poll_patches(stack: ExitStack, patches: list, *extra):
    """Enter isolated poll path patches (+ optional extras) on an ExitStack."""
    _reset_isolated_poll_module_state()
    for p in patches:
        stack.enter_context(p)
    for p in extra:
        stack.enter_context(p)
    return stack


@contextmanager
def _isolated_poll_context():
    """Own temporary poll paths and stop any child before teardown."""
    td, pid_file, script, patches, pause_file = _isolated_poll_paths()
    with td, ExitStack() as stack:
        _enter_poll_patches(stack, patches)
        try:
            yield td, pid_file, script, patches, pause_file
        finally:
            child = None
            try:
                raw = pid_file.read_text(encoding="utf-8").strip()
                child = int(raw) if raw else None
            except (OSError, ValueError):
                child = None
            srv._stop_continuous_poll_supervised()
            if child and srv._pid_is_alive(child) and child != os.getpid():
                from jobhunter.platform.spawn import terminate_pid

                terminate_pid(child, graceful_s=2.0)


def _clear_activity_cache() -> None:
    """Product caches /activity ~2.5s; tests must not share a prior payload."""
    cache = getattr(srv, "_activity_response_cache", None)
    if isinstance(cache, dict):
        cache["payload"] = None
        cache["limit"] = None
        cache["mono"] = 0.0


def _assert_poll_status(status: dict, *, running: bool, pid=None) -> None:
    assert status["running"] is running
    assert status["pid"] == pid
    assert "paused_for_discovery" in status
    assert "restore_after_discovery" in status
    assert "discovery_running" in status


def test_continuous_poll_status_stopped_when_no_pid() -> None:
    td, _pid, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        status = srv.continuous_poll_status()
        _assert_poll_status(status, running=False, pid=None)
        assert status["paused_for_discovery"] is False


def test_continuous_poll_status_running_when_pid_alive() -> None:
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
        status = srv.continuous_poll_status()
        _assert_poll_status(status, running=True, pid=os.getpid())


def test_continuous_poll_status_cleans_stale_pid() -> None:
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        pid_file.write_text("999999999", encoding="utf-8")
        status = srv.continuous_poll_status()
        _assert_poll_status(status, running=False, pid=None)
        assert not pid_file.exists()


def test_continuous_poll_status_schedules_heal_not_inline() -> None:
    td, _pid, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        with mock.patch.object(srv, "_schedule_stale_catchup_heal_if_needed") as sched:
            with mock.patch.object(srv, "_heal_stale_catchup_if_needed") as heal:
                srv.continuous_poll_status()
                sched.assert_called_once()
                heal.assert_not_called()


def test_isolated_poll_context_stops_child_on_failure() -> None:
    """Temporary poll children are stopped even when a test assertion fails."""
    child_pid = None
    try:
        with _isolated_poll_context() as (_td, pid_file, _script, _patches, _pause):
            body, code = srv._start_continuous_poll_supervised()
            assert code == 200, body
            assert body.get("already_running") is not True
            child_pid = int(pid_file.read_text(encoding="utf-8").strip() or "0") or body["pid"]
            raise RuntimeError("intentional test failure")
    except RuntimeError as exc:
        assert str(exc) == "intentional test failure"
    assert child_pid is not None
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and srv._pid_is_alive(child_pid):
        time.sleep(0.05)
    assert not srv._pid_is_alive(child_pid)


def test_start_under_lock_does_not_schedule_heal() -> None:
    """Nested status while holding poll lock must not schedule heal (deadlock wedge)."""
    with _isolated_poll_context():
        heal_calls: list[bool] = []

        def track_schedule(*, force: bool = False) -> None:
            heal_calls.append(force)

        with mock.patch.object(srv, "_schedule_stale_catchup_heal_if_needed", side_effect=track_schedule):
            body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert heal_calls == []


def test_start_spawns_supervised_script() -> None:
    with _isolated_poll_context() as (_td, pid_file, _script, _patches, _pause):
        body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert body["running"] is True
        pid = body["pid"]
        assert pid is not None
        assert pid_file.read_text().strip() == str(pid)


def test_start_already_running_is_idempotent_200() -> None:
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
        body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert body.get("ok") is True
        assert body.get("already_running") is True
        assert body.get("error") != "already running"
        assert body.get("user_poll_enabled") is True
        assert body.get("running") is True


def test_start_and_stop_supervised_loop() -> None:
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    alive = {"v": True}

    def fake_is_alive(pid: int) -> bool:
        if not alive["v"]:
            return False
        try:
            raw = pid_file.read_text(encoding="utf-8").strip()
            return raw == str(pid)
        except OSError:
            return False

    def fake_terminate(pid: int, *, force: bool = False) -> bool:
        alive["v"] = False
        pid_file.unlink(missing_ok=True)
        return True

    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches, mock.patch.object(srv, "_pid_is_alive", side_effect=fake_is_alive), mock.patch("jobhunter.platform.spawn.terminate_process_group", side_effect=fake_terminate))
        pid_file.write_text("424242", encoding="utf-8")
        body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert body.get("already_running") is True
        pid_file.write_text("424242", encoding="utf-8")
        alive["v"] = True
        stop_body, stop_code = srv._stop_continuous_poll_supervised()
        assert stop_code == 200
        assert stop_body["running"] is False
        assert stop_body.get("user_poll_enabled") is False
        assert not pid_file.exists()


def test_stop_when_not_running_is_ok() -> None:
    td, _pid, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        body, code = srv._stop_continuous_poll_supervised()
        assert code == 200
        assert body["running"] is False
        assert body.get("user_poll_enabled") is False


def test_start_from_stopped_enables_pref_and_runs() -> None:
    """Toggle On from sticky Off: enable pref, spawn, running=true."""
    with _isolated_poll_context() as (_td, pid_file, _script, _patches, _pause):
        from jobhunter.poll_pref import read_poll_enabled, write_poll_enabled

        write_poll_enabled(False)
        assert read_poll_enabled() is False
        status0 = srv.continuous_poll_status(schedule_heal=False)
        assert status0["running"] is False
        assert status0["user_poll_enabled"] is False

        body, code = srv._start_continuous_poll_supervised()
        assert code == 200, body
        assert body.get("ok") is True
        assert body.get("user_poll_enabled") is True
        assert body.get("running") is True
        assert body.get("error") != "already running"
        assert read_poll_enabled() is True
        assert pid_file.is_file()


def test_off_from_running_disables_pref() -> None:
    with _isolated_poll_context() as (_td, pid_file, _script, _patches, _pause):
        from jobhunter.poll_pref import read_poll_enabled

        start_body, start_code = srv._start_continuous_poll_supervised()
        assert start_code == 200, start_body
        assert read_poll_enabled() is True
        stop_body, stop_code = srv._stop_continuous_poll_supervised()
        assert stop_code == 200
        assert stop_body.get("user_poll_enabled") is False
        assert stop_body.get("running") is False
        assert read_poll_enabled() is False
        assert not pid_file.exists()


def test_sticky_off_survives_status_heal_no_respawn() -> None:
    """Recover/heal must not treat sticky Off as running or force-start."""
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        from jobhunter.poll_pref import read_poll_enabled, write_poll_enabled

        write_poll_enabled(False)
        pid_file.write_text("999999999", encoding="utf-8")  # stale
        status = srv.continuous_poll_status(schedule_heal=False)
        assert status["running"] is False
        assert status["user_poll_enabled"] is False
        assert read_poll_enabled() is False
        assert not pid_file.exists()  # stale cleared
        # Heal helpers must no-op while Off.
        wedge = srv._heal_wedged_poll_if_needed(force=True)
        assert wedge is None
        assert read_poll_enabled() is False


def test_discover_pauses_poll_and_blocks_start() -> None:
    """Discover forces continuous poll OFF; start is refused while Discover runs."""
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    alive = {"v": True}

    def fake_is_alive(pid: int) -> bool:
        if not alive["v"]:
            return False
        try:
            return pid_file.read_text(encoding="utf-8").strip() == str(pid)
        except OSError:
            return False

    def fake_terminate(pid: int, *, force: bool = False) -> bool:
        alive["v"] = False
        pid_file.unlink(missing_ok=True)
        return True

    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches, mock.patch.object(srv, "_pid_is_alive", side_effect=fake_is_alive), mock.patch("jobhunter.platform.spawn.terminate_process_group", side_effect=fake_terminate))
        pid_file.write_text("424242", encoding="utf-8")
        assert srv.continuous_poll_status()["running"] is True

        pause = srv._pause_continuous_poll_for_discovery()
        assert pause["active"] is True
        assert pause["restore"] is True
        assert pause_file.is_file()
        assert srv.continuous_poll_status()["running"] is False
        assert srv.continuous_poll_status()["paused_for_discovery"] is True
        assert srv.continuous_poll_status()["restore_after_discovery"] is True

        pause2 = srv._pause_continuous_poll_for_discovery()
        assert pause2["restore"] is True

        with mock.patch.object(srv, "_discovery_running_blocks_poll", return_value=True):
            body, code = srv._start_continuous_poll_supervised()
            assert code == 409
            assert "discovery is running" in body["error"]
            assert body["paused_for_discovery"] is True


def test_discover_restore_turns_poll_back_on_when_was_on() -> None:
    with _isolated_poll_context() as (_td, _pid_file, _script, _patches, pause_file):
        srv._write_continuous_poll_discovery_pause(active=True, restore=True)
        assert pause_file.is_file()
        result = srv._restore_continuous_poll_after_discovery()
        assert result["restored"] is True
        assert result.get("running") is True
        assert not pause_file.exists()
        assert srv.continuous_poll_status()["running"] is True
        assert srv.continuous_poll_status()["paused_for_discovery"] is False


def test_discover_restore_leaves_poll_off_when_was_off() -> None:
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        srv._write_continuous_poll_discovery_pause(active=True, restore=False)
        result = srv._restore_continuous_poll_after_discovery()
        assert result["restored"] is False
        assert result["reason"] == "was off"
        assert not pause_file.exists()
        assert srv.continuous_poll_status()["running"] is False
        assert not pid_file.exists()


def test_finish_discovery_restores_continuous_poll() -> None:
    """_finish_discovery restores poll when pause file says restore=True."""
    with _isolated_poll_context() as (_td, _pid_file, _script, _patches, pause_file):
        with ExitStack() as _ps:
            _ps.enter_context(mock.patch.object(srv, "_discovery_run_fully_complete", return_value=True))
            _ps.enter_context(mock.patch.object(srv, "_persist_discovery_last_run"))
            _ps.enter_context(mock.patch.object(srv, "_record_successful_discover"))
            _ps.enter_context(mock.patch.object(srv, "_clear_discovery_checkpoint"))
            _ps.enter_context(mock.patch.object(srv, "_reset_checkpoint_meta"))
            _ps.enter_context(mock.patch.object(srv, "_flush_discovery_checkpoint"))
            srv._write_continuous_poll_discovery_pause(active=True, restore=True)
            with srv._discovery_lock:
                srv._discovery_state["running"] = True
                srv._discovery_state["phase"] = "scraping"
            srv._finish_discovery(True)
        assert srv._discovery_state["running"] is False
        assert not pause_file.exists()
        assert srv.continuous_poll_status()["running"] is True


def test_continuous_poll_status_recovers_orphan_pid() -> None:
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    pid_file = base / "continuous_poll_supervised.pid"
    pause_file = base / "continuous_poll_discovery_pause.json"
    with td, \
            mock.patch.dict(os.environ, {"JOBHUNTER_LOGS_DIR": str(base)}), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file), \
            mock.patch.object(srv, "CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE", pause_file), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=os.getpid()), \
            mock.patch.object(srv, "_pid_is_alive", return_value=True), \
            mock.patch.object(srv, "_schedule_stale_catchup_heal_if_needed"), \
            mock.patch.object(srv, "_schedule_poll_wedge_heal_if_needed"):
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True)
        status = srv.continuous_poll_status(schedule_heal=False)
        _assert_poll_status(status, running=True, pid=os.getpid())
        assert pid_file.read_text(encoding="utf-8").strip() == str(os.getpid())


def test_continuous_poll_activity_from_metrics_and_state() -> None:
    _clear_activity_cache()
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    state = base / "continuous_poll_state.json"
    pid_file = base / "continuous_poll_supervised.pid"
    lines = [
        {
            "type": "tick",
            "tick_ms": 1200,
            "units_scheduled": 3,
            "units_completed": 3,
            "discover_yielded": False,
            "ts": "2026-09-01T10:00:00+00:00",
        },
        {
            "type": "board",
            "platform": "greenhouse",
            "unit_id": "greenhouse:okta",
            "outcome": "changed",
            "relevant_new": 2,
            "new_urls": 5,
            "ts": "2026-09-01T10:00:01+00:00",
        },
        {
            "type": "request",
            "host": "boards.greenhouse.io",
            "status": 200,
            "source_id": "greenhouse",
            "was_304": False,
            "error_type": None,
            "ts": "2026-09-01T10:00:02+00:00",
        },
        {
            "type": "yield",
            "discover_status": "scraping",
            "ts": "2026-09-01T10:00:03+00:00",
        },
    ]
    metrics.write_text(
        "".join(json.dumps(r) + "\n" for r in lines),
        encoding="utf-8",
    )
    state.write_text(
        json.dumps({
            "updated_at": "2026-09-01T10:00:05+00:00",
            "units": {
                "lever:acme": {
                    "last_checked_at": "2026-09-01T10:00:04+00:00",
                    "outcome": "unchanged",
                    "tier": "HOT",
                    "runs": 2,
                }
            },
            "sources": {
                "adzuna_us": {
                    "last_checked_at": "2026-09-01T09:59:00+00:00",
                    "outcome": "changed",
                    "last_exit_code": 0,
                    "runs": 1,
                }
            },
        }),
        encoding="utf-8",
    )
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    with td, \
            mock.patch.dict(os.environ, {"JOBHUNTER_LOGS_DIR": str(base)}), \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", state), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", pid_file), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None), \
            mock.patch.object(srv, "_schedule_stale_catchup_heal_if_needed"), \
            mock.patch.object(srv, "_schedule_poll_wedge_heal_if_needed"):
        from jobhunter.poll_pref import write_poll_enabled

        write_poll_enabled(True)
        act = srv.continuous_poll_activity(limit=50)
        assert act["running"] is True
        assert act["pid"] == os.getpid()
        assert act["last_unit"] == "greenhouse:okta"
        assert act["last_outcome"] == "changed"
        assert act["relevant_new"] == 2
        assert act["new_urls"] == 5
        assert "greenhouse" in act["active_sources"]
        texts = [ln["text"] for ln in act["lines"]]
        assert any("tick" in t for t in texts)
        assert any("greenhouse/okta" in t and "changed" in t for t in texts)
        assert any("yield" in t.lower() for t in texts)
        assert any(u["unit_id"] == "lever:acme" for u in act["recent_units"])
        assert act["request_count_total"] >= 1
        assert "request_count_10m" in act
        assert isinstance(act["request_count_by_source"], dict)
        assert "day_totals" in act
        assert isinstance(act["day_totals"], dict)


def test_continuous_poll_activity_empty_files() -> None:
    _clear_activity_cache()
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", base / "missing.jsonl"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None):
        act = srv.continuous_poll_activity(limit=20)
        assert act["running"] is False
        assert act["pid"] is None
        assert act["lines"] == []
        assert act["events"] == []
        assert act["request_count_total"] == 0
        assert act["request_count_10m"] == 0
        assert act["request_count_by_source"] == {}
        assert act["request_count_by_source_10m"] == {}
        assert "day_totals" in act
        assert act["day_totals"]["boards_total"] == 0


def test_continuous_poll_activity_does_not_hydrate_jobs() -> None:
    """/activity must not load_all / read_jobs on the HTTP thread."""
    _clear_activity_cache()
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    metrics.write_text(
        json.dumps({"type": "tick", "ts": "2026-09-13T10:00:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None), \
            mock.patch.object(
                srv, "read_jobs", side_effect=AssertionError("activity hydrated jobs")
            ), \
            mock.patch.object(
                srv, "read_jobs_cached", side_effect=AssertionError("activity hydrated jobs")
            ):
        act = srv.continuous_poll_activity(limit=20)
        assert "lines" in act


def test_poll_day_totals_midnight_et_and_daily_log() -> None:
    """Day totals use America/New_York midnight and persist poll_daily_YYYY-MM-DD.json."""
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    # 2026-09-04 00:30 ET = 04:30 UTC; prior evening is yesterday ET.
    now = datetime(2026, 9, 4, 14, 0, 0, tzinfo=timezone.utc)
    today_board = "2026-09-04T04:30:00+00:00"
    today_later = "2026-09-04T13:00:00+00:00"
    yesterday = "2026-09-04T03:59:00+00:00"  # still 2026-09-03 ET
    lines = [
        {
            "type": "board",
            "platform": "greenhouse",
            "unit_id": "greenhouse:old",
            "outcome": "changed",
            "relevant_new": 9,
            "ts": yesterday,
        },
        {
            "type": "board",
            "platform": "greenhouse",
            "unit_id": "greenhouse:acme",
            "outcome": "changed",
            "relevant_new": 2,
            "ts": today_board,
        },
        {
            "type": "board",
            "platform": "greenhouse",
            "unit_id": "greenhouse:quiet",
            "outcome": "unchanged",
            "relevant_new": 0,
            "ts": today_later,
        },
        {
            "type": "board",
            "platform": "ashby",
            "unit_id": "ashby:x",
            "outcome": "failed",
            "relevant_new": 0,
            "ts": today_later,
        },
        {
            "type": "board",
            "platform": "himalayas",
            "source_id": "himalayas",
            "outcome": "changed",
            "relevant_new": 1,
            "ts": today_later,
        },
        {
            "type": "tick",
            "units_scheduled": 2,
            "units_completed": 2,
            "ts": today_later,
        },
    ]
    metrics.write_text(
        "".join(json.dumps(r) + "\n" for r in lines),
        encoding="utf-8",
    )
    # Reset write throttle so the first persist always lands.
    srv._last_poll_daily_write_fp = None
    srv._last_poll_daily_write_mono = 0.0
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None), \
            mock.patch.object(srv, "_last_poll_daily_write_fp", None), \
            mock.patch.object(srv, "_last_poll_daily_write_mono", 0.0):
        rows = [json.loads(x) for x in metrics.read_text(encoding="utf-8").splitlines() if x.strip()]
        totals = srv._aggregate_poll_day_totals(rows, now=now, open_pulled_today=5)
        assert totals["date"] == "2026-09-04"
        assert totals["tz"] == "America/New_York"
        assert totals["boards_total"] == 4  # yesterday excluded
        assert totals["boards_changed"] == 2
        assert totals["boards_unchanged"] == 1
        assert totals["boards_failed"] == 1
        assert totals["relevant_new"] == 3  # 2+1; not yesterday's 9
        assert totals["jobs_new"] == 5  # max(relevant_new, open_pulled_today)
        assert totals["sources"]["greenhouse"]["changed"] == 1
        assert totals["sources"]["greenhouse"]["unchanged"] == 1
        assert totals["sources"]["greenhouse"]["relevant_new"] == 2
        assert totals["sources"]["ashby"]["failed"] == 1
        assert totals["lane_boards"]["ats"] == 3
        assert totals["lane_boards"]["feeds"] == 1
        assert totals["nodes"]["merge"]["in"] == 4
        assert totals["nodes"]["merge"]["fwd"] == 5
        assert totals["nodes"]["scout"]["in"] == 0
        assert totals["nodes"]["tag"]["in"] == 0  # not invented

        path = srv._persist_poll_day_totals(totals, force=True, logs_dir=base)
        assert path is not None
        assert path.name == "poll_daily_2026-09-04.json"
        logged = json.loads(path.read_text(encoding="utf-8"))
        assert logged["date"] == "2026-09-04"
        assert logged["tz"] == "America/New_York"
        assert "sources" in logged and "nodes" in logged
        assert logged["sources"]["greenhouse"]["changed"] == 1
        assert logged["nodes"]["merge"]["in"] == 4
        # Prior-day file must not be deleted when writing today.
        prior = base / "poll_daily_2026-09-03.json"
        prior.write_text('{"date":"2026-09-03"}\n', encoding="utf-8")
        srv._persist_poll_day_totals(totals, force=True, logs_dir=base)
        assert prior.is_file()

        act = srv.continuous_poll_activity(limit=20)
        assert "day_totals" in act
        # Activity uses wall-clock "now", so may not match frozen now — still a dict.
        assert isinstance(act["day_totals"], dict)
        assert "date" in act["day_totals"] or "day" in act["day_totals"]


def test_continuous_poll_activity_request_counts() -> None:
    """Activity API exposes total + 10m request counters from type=request lines."""
    _clear_activity_cache()
    td = tempfile.TemporaryDirectory()
    base = Path(td.name)
    metrics = base / "poll_metrics.jsonl"
    now = datetime.now(timezone.utc)
    old = (now - timedelta(minutes=30)).isoformat()
    recent = (now - timedelta(minutes=2)).isoformat()
    lines = [
        {
            "type": "request",
            "host": "boards.greenhouse.io",
            "status": 200,
            "source_id": "greenhouse",
            "ts": old,
        },
        {
            "type": "request",
            "host": "api.lever.co",
            "status": 200,
            "source_id": "lever",
            "ts": recent,
        },
        {
            "type": "request",
            "host": "api.lever.co",
            "status": 304,
            "source_id": "lever",
            "was_304": True,
            "ts": recent,
        },
        {
            "type": "tick",
            "units_scheduled": 1,
            "units_completed": 1,
            "ts": recent,
        },
    ]
    metrics.write_text(
        "".join(json.dumps(r) + "\n" for r in lines),
        encoding="utf-8",
    )
    with td, \
            mock.patch.object(srv, "POLL_METRICS_FILE", metrics), \
            mock.patch.object(srv, "CONTINUOUS_POLL_STATE_FILE", base / "missing_state.json"), \
            mock.patch.object(srv, "CONTINUOUS_POLL_PID_FILE", base / "missing.pid"), \
            mock.patch.object(srv, "_find_orphan_continuous_poll_pid", return_value=None):
        act = srv.continuous_poll_activity(limit=20)
        assert act["request_count_total"] == 3
        assert act["request_count_10m"] == 2
        assert act["request_count_by_source"]["greenhouse"] == 1
        assert act["request_count_by_source"]["lever"] == 2
        assert act["request_count_by_source_10m"]["lever"] == 2
        assert "greenhouse" not in act["request_count_by_source_10m"]


def test_ui_wires_continuous_poll_toggle() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    pipeline = (ROOT / "dashboard" / "static" / "discovery-pipeline.js").read_text(
        encoding="utf-8"
    )
    assert "/api/continuous-poll" in js
    assert "/api/continuous-poll/activity" in js
    assert "/api/continuous-poll/sources" in js
    assert "toggleContinuousPoll" in js
    assert "togglePollSource" in js
    assert "loadContinuousPollActivity" in js
    assert "if (!_pollEverSucceeded) return;" in js
    assert "_jobsPollAbort && _pollEverSucceeded" in js
    assert "loadContinuousPollSources" in js
    assert "continuous-poll-live-strip" in js
    assert "continuous-poll-req-counts" in js
    assert "request_count_total" in js
    assert "request_count_10m" in js
    assert "req " in js and "/10m" in js
    assert "user_poll_enabled" in js
    assert "already_running" in js
    assert "ios-switch" in html
    assert "continuous-poll-toggle" in js
    assert "dp-continuous-switch" in js
    assert "poll-src-switch" in js
    assert "Continuous poll sources" in js
    assert "positionDiscoveryFlyout" in js
    assert "toggleDiscoverySettings" in js
    assert "position: fixed" in html
    assert "overflow-x:auto" in html
    assert "ingestContinuousPoll" in pipeline
    assert "CONTINUOUS" in js  # still in popover/cron copy
    assert 'textContent = catchup' in js or '"POLL"' in js
    assert "CATCHING UP" in js
    assert "PAUSED" in js
    assert "computeCoverageHealth" in js
    assert "Poll state stale" in js
    assert "setCoverageHealth" in pipeline
    assert "setPollHealthPanel" in pipeline
    assert "buildPollHealthPanelText" in js
    assert "Incomplete discovery run stranded" in js
    assert "Merge coverage intentionally leaves incomplete" in js or "lean polling" in js
    assert 'data-dp="status-dot"' in pipeline
    assert 'data-dp="poll-health"' in pipeline
    assert "dp-poll-health" in pipeline
    assert "positionPollHealthPanel" in pipeline
    assert "dp-poll-tip-open" in pipeline
    assert "position: fixed" in pipeline and "clips position:absolute" in pipeline
    assert "LAST FLOW" not in pipeline
    assert "Continuous poll — source chips pulse" not in pipeline
    assert 'data-dp="mode-demo"' not in pipeline
    assert "paused_for_discovery" in js
    assert "restore_after_discovery" in js
    assert "independent_discover_allowed" in js
    assert "updateDiscoveryChip" in js
    assert 'labelEl.textContent = catchup ? "Catch-up" : "Coverage"' in js
    assert "poll-log-host" in pipeline
    assert "dp-src-polling" in pipeline
    assert "continuous-poll-live-strip" in html
    assert "dp-poll-req-counts" in html
    server_src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
    poll_http = (ROOT / "dashboard" / "http_poll.py").read_text(encoding="utf-8")
    poll_sup = (ROOT / "dashboard" / "poll_supervisor.py").read_text(encoding="utf-8")
    combined = server_src + poll_http + poll_sup
    assert "uptime_s" in combined
    assert "_continuous_poll_health_snapshot" in combined
    assert "ats_due_count" in combined
    assert '["api", "continuous-poll", "sources"]' in poll_http
    assert "_http_poll_post" in server_src
    assert "def do_PATCH" in server_src
    assert "_pause_continuous_poll_for_discovery" in combined
    assert "_restore_continuous_poll_after_discovery" in combined
    assert "CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE" in combined
    assert "_start_coverage_with_catchup" in combined
    assert "_heal_stale_catchup_if_needed" in combined
    assert "_schedule_stale_catchup_heal_if_needed" in combined
    assert "schedule_heal=False" in combined
    assert "poll_orchestrator" in combined
    assert "discovery_blocks_poll" in (ROOT / "scripts" / "continuous_poll.py").read_text(encoding="utf-8")
    assert "relevant_new" in (ROOT / "scripts" / "continuous_poll.py").read_text(encoding="utf-8")
    assert "ats_units total=" in (ROOT / "scripts" / "continuous_poll.py").read_text(encoding="utf-8")


def test_poll_sources_api_roundtrip() -> None:
    td = tempfile.TemporaryDirectory()
    path = Path(td.name) / "continuous_poll_sources.json"
    import continuous_poll as cp
    with td, mock.patch.object(cp, "POLL_SOURCES_FILE", path):
        got = srv.continuous_poll_sources_payload()
        assert got["ok"] is True
        assert got["enabled"]["greenhouse"] is True
        assert got["enabled"]["indeed"] is True
        assert got["enabled"]["linkedin"] is True
        assert any(r["id"] == "greenhouse" for r in got["sources"])
        saved = srv.save_continuous_poll_sources({"id": "greenhouse", "enabled": False})
        assert saved["ok"] is True
        assert saved["enabled"]["greenhouse"] is False
        assert saved["enabled"]["lever"] is True
        reloaded = srv.continuous_poll_sources_payload()
        assert reloaded["enabled"]["greenhouse"] is False
        bulk = srv.save_continuous_poll_sources({
            "enabled": {"lever": False, "ashby": True},
        })
        assert bulk["enabled"]["lever"] is False
        assert bulk["enabled"]["ashby"] is True
        assert bulk["enabled"]["greenhouse"] is False


def test_poll_sources_api_rejects_unknown() -> None:
    td = tempfile.TemporaryDirectory()
    path = Path(td.name) / "continuous_poll_sources.json"
    import continuous_poll as cp
    with td, mock.patch.object(cp, "POLL_SOURCES_FILE", path):
        try:
            srv.save_continuous_poll_sources({"id": "not-a-source", "enabled": False})
        except ValueError as e:
            assert "unknown" in str(e).lower()
        else:
            raise AssertionError("unknown source should be rejected")


def test_discover_pause_idempotent_keeps_restore_true() -> None:
    """Second pause while Discover owns the pipe must not flip restore→False."""
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    alive = {"v": True}

    def fake_is_alive(pid: int) -> bool:
        if not alive["v"]:
            return False
        try:
            return pid_file.read_text(encoding="utf-8").strip() == str(pid)
        except OSError:
            return False

    def fake_terminate(pid: int, *, force: bool = False) -> bool:
        alive["v"] = False
        pid_file.unlink(missing_ok=True)
        return True

    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches, mock.patch.object(srv, "_pid_is_alive", side_effect=fake_is_alive), mock.patch("jobhunter.platform.spawn.terminate_process_group", side_effect=fake_terminate))
        pid_file.write_text("777001", encoding="utf-8")
        first = srv._pause_continuous_poll_for_discovery()
        assert first["restore"] is True
        second = srv._pause_continuous_poll_for_discovery()
        assert second["restore"] is True
        assert pause_file.is_file()
        assert srv.continuous_poll_status()["paused_for_discovery"] is True


def test_restore_when_not_paused_is_noop() -> None:
    td, _pid, _script, patches, pause_file = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches)
        assert not pause_file.exists()
        result = srv._restore_continuous_poll_after_discovery()
        assert result.get("restored") is False
        assert result.get("reason") == "not paused"


def test_restore_defers_when_discovery_still_running() -> None:
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    with td, ExitStack() as _ps:
        _enter_poll_patches(_ps, patches, mock.patch.object(srv, "_discovery_running_blocks_poll", return_value=True))
        srv._write_continuous_poll_discovery_pause(active=True, restore=True)
        result = srv._restore_continuous_poll_after_discovery()
        assert result.get("restored") is False
        assert result.get("reason") == "discovery still running"
        assert pause_file.is_file()
        pause = json.loads(pause_file.read_text(encoding="utf-8"))
        assert pause.get("active") is True
        assert pause.get("restore") is True
        assert srv.continuous_poll_status()["running"] is False
        assert not pid_file.exists()


def test_supervisor_owns_poll_does_not_bash_start_or_sigterm() -> None:
    """Native supervisor parent: dashboard never bash-starts; user Off kills child."""
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_pid_is_alive", return_value=True),
                mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(424242, True)),
            )
            pid_file.write_text("424242", encoding="utf-8")
            real_popen = srv.subprocess.Popen

            def guarded_popen(args, *a, **kw):
                if args and str(args[0]) == "/bin/bash":
                    raise AssertionError(f"bash start must not run under supervisor: {args}")
                return real_popen(args, *a, **kw)

            with mock.patch.object(srv.subprocess, "Popen", side_effect=guarded_popen):
                with mock.patch("jobhunter.platform.spawn.terminate_pid") as term:
                    with mock.patch.object(srv.os, "kill") as kill:
                        body, code = srv._start_continuous_poll_supervised()
                        assert code == 200, body
                        assert body.get("ok") is True
                        assert body.get("already_running") is True
                        assert body.get("error") != "already running"
                        assert body.get("via") == "supervisor"
                        assert body.get("user_poll_enabled") is True
                        assert body.get("running") is True

                        stop_body, stop_code = srv._stop_continuous_poll_supervised()
                        assert stop_code == 200
                        assert stop_body.get("user_poll_enabled") is False
                        assert stop_body.get("yield_only") is not True
                        term.assert_called()
                        kill.assert_not_called()

                        # Discover pause must not flip sticky Off / SIGTERM.
                        from jobhunter.poll_pref import write_poll_enabled

                        write_poll_enabled(True)
                        term.reset_mock()
                        pause = srv._pause_continuous_poll_for_discovery()
                        assert pause["active"] is True
                        assert pause["restore"] is True
                        term.assert_not_called()
                        status = srv.continuous_poll_status(schedule_heal=False)
                        assert status["paused_for_discovery"] is True
                        assert pause_file.is_file()
                        assert status.get("user_poll_enabled") is True
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


def test_supervisor_start_when_stopped_waits_for_heartbeat() -> None:
    """Toggle On under supervisor with no live PID: enable pref, no bash, no 409."""
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(None, False)),
                mock.patch.object(srv, "_pid_is_alive", return_value=False),
            )
            from jobhunter.poll_pref import read_poll_enabled, write_poll_enabled

            write_poll_enabled(False)
            alive_calls = {"n": 0}

            def really_alive() -> bool:
                alive_calls["n"] += 1
                # Simulate supervisor spawning after a couple of polls.
                if alive_calls["n"] >= 3:
                    pid_file.write_text("515151", encoding="utf-8")
                    return True
                return False

            real_popen = srv.subprocess.Popen

            def guarded_popen(args, *a, **kw):
                if args and str(args[0]) == "/bin/bash":
                    raise AssertionError(f"bash start must not run under supervisor: {args}")
                return real_popen(args, *a, **kw)

            with mock.patch.object(srv, "_poll_really_alive", side_effect=really_alive):
                with mock.patch.object(srv.subprocess, "Popen", side_effect=guarded_popen):
                    with mock.patch.object(srv.time, "sleep", return_value=None):
                        with mock.patch.object(
                            srv, "_supervisor_poll_heartbeat",
                            side_effect=lambda: (
                                (515151, True) if alive_calls["n"] >= 3 else (None, False)
                            ),
                        ):
                            with mock.patch.object(
                                srv, "_pid_is_alive",
                                side_effect=lambda p: int(p) == 515151 and alive_calls["n"] >= 3,
                            ):
                                body, code = srv._start_continuous_poll_supervised()
            assert code == 200, body
            assert body.get("ok") is True
            assert body.get("error") != "already running"
            assert body.get("via") == "supervisor"
            assert body.get("user_poll_enabled") is True
            assert read_poll_enabled() is True
            assert body.get("already_running") is not True
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


def test_supervisor_start_when_dead_never_claims_already_running() -> None:
    """Owner=supervisor + dead process must not 409 'already running'."""
    td, _pid, _script, patches, _pause = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(None, False)),
                mock.patch.object(srv, "_pid_is_alive", return_value=False),
                mock.patch.object(srv, "_poll_really_alive", return_value=False),
            )
            from jobhunter.poll_pref import write_poll_enabled

            write_poll_enabled(False)
            with mock.patch.object(srv.time, "sleep", return_value=None):
                # Collapse the wait loop by making monotonic jump past deadline.
                mono = {"t": 0.0}

                def fake_mono() -> float:
                    mono["t"] += 10.0
                    return mono["t"]

                with mock.patch.object(srv.time, "monotonic", side_effect=fake_mono):
                    body, code = srv._start_continuous_poll_supervised()
            assert code == 200, body
            assert body.get("ok") is True
            assert body.get("pending_supervisor") is True
            assert body.get("user_poll_enabled") is True
            assert body.get("error") != "already running"
            assert "already running" not in str(body.get("error") or "")
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


def test_user_poll_off_status_not_running_while_process_alive() -> None:
    """Sticky Off: status.running stays false even if poll PID still alive."""
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(16912, True)),
                mock.patch.object(srv, "_pid_is_alive", side_effect=lambda p: int(p) == 16912),
            )
            from jobhunter.poll_pref import write_poll_enabled

            write_poll_enabled(False)
            status = srv.continuous_poll_status(schedule_heal=False)
            assert status["running"] is False
            assert status["user_poll_enabled"] is False
            assert status["process_alive"] is True
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


def test_supervisor_owns_poll_restore_does_not_bash_start() -> None:
    td, pid_file, _script, patches, pause_file = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_pid_is_alive", return_value=True),
            )
            pid_file.write_text("424242", encoding="utf-8")
            srv._write_continuous_poll_discovery_pause(active=True, restore=True)
            real_popen = srv.subprocess.Popen

            def guarded_popen(args, *a, **kw):
                if args and str(args[0]) == "/bin/bash":
                    raise AssertionError(f"bash start must not run under supervisor: {args}")
                return real_popen(args, *a, **kw)

            with mock.patch.object(srv.subprocess, "Popen", side_effect=guarded_popen):
                result = srv._restore_continuous_poll_after_discovery()
            assert result.get("ok") is True
            assert result.get("restored") is True
            assert result.get("already_running") is True or result.get("via") == "supervisor"
            assert not pause_file.exists()
            assert srv.continuous_poll_status(schedule_heal=False)["running"] is True
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


def test_continuous_poll_status_uses_supervisor_heartbeat_when_pid_file_missing() -> None:
    """Native Windows: bash pid-file is absent; heartbeat pid must show running."""
    td, pid_file, _script, patches, _pause = _isolated_poll_paths()
    prev = os.environ.get("JOBHUNTER_SUPERVISOR")
    os.environ["JOBHUNTER_SUPERVISOR"] = "1"
    try:
        with td, ExitStack() as _ps:
            _enter_poll_patches(
                _ps,
                patches,
                mock.patch.object(srv, "_supervisor_poll_heartbeat", return_value=(16912, True)),
                mock.patch.object(srv, "_pid_is_alive", side_effect=lambda p: int(p) == 16912),
            )
            status = srv.continuous_poll_status(schedule_heal=False)
            _assert_poll_status(status, running=True, pid=16912)
            assert pid_file.read_text(encoding="utf-8").strip() == "16912"
    finally:
        if prev is None:
            os.environ.pop("JOBHUNTER_SUPERVISOR", None)
        else:
            os.environ["JOBHUNTER_SUPERVISOR"] = prev


if __name__ == "__main__":
    test_continuous_poll_status_stopped_when_no_pid()
    test_continuous_poll_status_running_when_pid_alive()
    test_continuous_poll_status_cleans_stale_pid()
    test_isolated_poll_context_stops_child_on_failure()
    test_continuous_poll_status_recovers_orphan_pid()
    test_start_spawns_supervised_script()
    test_start_already_running_is_idempotent_200()
    test_start_and_stop_supervised_loop()
    test_stop_when_not_running_is_ok()
    test_start_from_stopped_enables_pref_and_runs()
    test_off_from_running_disables_pref()
    test_sticky_off_survives_status_heal_no_respawn()
    test_discover_pauses_poll_and_blocks_start()
    test_discover_restore_turns_poll_back_on_when_was_on()
    test_discover_restore_leaves_poll_off_when_was_off()
    test_finish_discovery_restores_continuous_poll()
    test_discover_pause_idempotent_keeps_restore_true()
    test_supervisor_owns_poll_does_not_bash_start_or_sigterm()
    test_supervisor_start_when_stopped_waits_for_heartbeat()
    test_supervisor_start_when_dead_never_claims_already_running()
    test_user_poll_off_status_not_running_while_process_alive()
    test_supervisor_owns_poll_restore_does_not_bash_start()
    test_continuous_poll_status_uses_supervisor_heartbeat_when_pid_file_missing()
    test_restore_when_not_paused_is_noop()
    test_restore_defers_when_discovery_still_running()
    test_continuous_poll_activity_from_metrics_and_state()
    test_continuous_poll_activity_empty_files()
    test_continuous_poll_activity_does_not_hydrate_jobs()
    test_poll_day_totals_midnight_et_and_daily_log()
    test_continuous_poll_activity_request_counts()
    test_ui_wires_continuous_poll_toggle()
    test_poll_sources_api_roundtrip()
    test_poll_sources_api_rejects_unknown()
    print("ok")
