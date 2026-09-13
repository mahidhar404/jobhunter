#!/usr/bin/env python3
"""Smoke tests for dashboard UI lifecycle (heartbeat / multi-tab / timeout / restart)."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server as srv  # noqa: E402

_REAL_KILL_JH_BROWSERS = srv._kill_jh_associated_browsers


def _noop_jh_browsers(
    *, stop_openclaw_browser: bool = True, preserve_fill_cft: bool = False
) -> dict:
    """Avoid stopping live PartyRock/CDP Chrome during unit tests."""
    return {
        "chrome_for_testing": [],
        "partyrock_chrome_profile": [],
        "openclaw_browser": None,
        "stop_openclaw_browser": stop_openclaw_browser,
        "fill_cft_preserved": preserve_fill_cft,
    }


def _reset() -> None:
    with srv._ui_lock:
        srv._ui_clients.clear()
        srv._ui_lifecycle_armed = False
    with srv._shutdown_lock:
        srv._shutdown_requested = False
        srv._shutdown_reason = ""
    srv._restart_requested = False
    srv._preserve_fill_cft_on_exit = False
    srv._running_procs.clear()
    os.environ.pop("JOB_HUNTER_UI_LIFECYCLE", None)
    srv._kill_jh_associated_browsers = _noop_jh_browsers  # type: ignore[assignment]
    srv._reset_fill_hold_caches()
    try:
        if srv.RESTART_FLAG_PATH.exists():
            srv.RESTART_FLAG_PATH.unlink()
    except OSError:
        pass


def test_heartbeat_arms_and_endpoint_shape() -> None:
    _reset()
    body, code = srv.record_ui_heartbeat("tab-a")
    assert code == 200
    assert body["ok"] is True
    assert body["armed"] is True
    assert body["client_count"] == 1
    assert body["heartbeat_timeout_s"] == srv.UI_HEARTBEAT_TIMEOUT_S
    st = srv.ui_lifecycle_status()
    assert st["armed"] is True
    assert st["client_count"] == 1


def test_closing_one_tab_keeps_stack_if_another_heartbeats() -> None:
    _reset()
    srv.record_ui_heartbeat("tab-a")
    srv.record_ui_heartbeat("tab-b")
    body, code = srv.request_ui_shutdown("tab-a")
    assert code == 200
    assert body["shutdown"] is False
    assert body["client_count"] == 1
    assert srv._shutdown_requested is False
    body2, code2 = srv.request_ui_shutdown("tab-b")
    assert code2 == 200
    assert body2["shutdown"] is True
    assert srv._shutdown_requested is True
    assert "shutdown" in (srv._shutdown_reason or "")


def test_heartbeat_timeout_does_not_shutdown() -> None:
    """Stale heartbeats prune clients but must not auto-quit the stack."""
    _reset()
    srv.record_ui_heartbeat("tab-stale")
    # Age the client past the timeout window.
    with srv._ui_lock:
        srv._ui_clients["tab-stale"] = time.time() - (srv.UI_HEARTBEAT_TIMEOUT_S + 5)
    assert srv.check_ui_heartbeat_timeout_for_tests() is False
    assert srv._shutdown_requested is False
    assert (srv._shutdown_reason or "") == ""
    st = srv.ui_lifecycle_status()
    assert st["client_count"] == 0
    assert st["shutdown_requested"] is False


def test_unarmed_server_does_not_timeout() -> None:
    _reset()
    assert srv.check_ui_heartbeat_timeout_for_tests() is False
    assert srv._shutdown_requested is False


def test_lifecycle_disable_env() -> None:
    _reset()
    os.environ["JOB_HUNTER_UI_LIFECYCLE"] = "0"
    body, code = srv.record_ui_heartbeat("tab-x")
    assert code == 200
    assert body["enabled"] is False
    assert body["armed"] is False
    body2, code2 = srv.request_ui_shutdown("tab-x")
    assert code2 == 200
    assert body2["shutdown"] is False
    assert srv._shutdown_requested is False
    # Header Quit sends force=true — must still leave the phone/Tailscale server up.
    body3, code3 = srv.request_ui_shutdown("tab-x", force=True)
    assert code3 == 200
    assert body3["shutdown"] is False
    assert srv._shutdown_requested is False


def test_restart_deferred_while_discovery_running() -> None:
    """Refresh must not abort an active discovery pass."""
    _reset()
    with srv._discovery_lock:
        srv._discovery_state["running"] = True
    try:
        body, code = srv.request_ui_restart("tab-a")
        assert code == 409
        assert body.get("deferred") is True
        assert body.get("restart") is False
        assert body.get("shutdown") is False
        assert srv._shutdown_requested is False
        assert srv._restart_requested is False
    finally:
        with srv._discovery_lock:
            srv._discovery_state["running"] = False


def test_restart_sets_flag_and_shutdown() -> None:
    """POST /api/restart path: cleanup flags + restart marker for launcher."""
    _reset()
    srv.LAUNCHER_PID_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Pretend launch_dashboard.sh is waiting so we do not spawn a real relaunch.
    srv.LAUNCHER_PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    try:
        srv.record_ui_heartbeat("tab-a")
        srv.record_ui_heartbeat("tab-b")
        body, code = srv.request_ui_restart("tab-a")
        assert code == 200
        assert body["ok"] is True
        assert body["restart"] is True
        assert body["shutdown"] is True
        assert body["launcher_will_respawn"] is True
        assert srv._shutdown_requested is True
        assert srv._restart_requested is True
        assert "restart" in (srv._shutdown_reason or "")
        assert srv.RESTART_FLAG_PATH.is_file()
        # Full refresh clears other tabs too.
        assert len(srv._ui_clients) == 0
    finally:
        try:
            if srv.RESTART_FLAG_PATH.exists():
                srv.RESTART_FLAG_PATH.unlink()
        except OSError:
            pass


def test_shutdown_kills_tracked_procs() -> None:
    """Shutdown must SIGTERM/SIGKILL process groups registered in _running_procs."""
    _reset()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        start_new_session=True,
    )
    srv._running_procs["test-orphan"] = proc
    try:
        assert proc.poll() is None
        assert srv.shutdown_dashboard_stack("test kill children") is True
        deadline = time.time() + 10
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        assert proc.poll() is not None, "tracked child should be dead after shutdown"
        assert "test-orphan" not in srv._running_procs
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                proc.kill()
            try:
                proc.wait(timeout=3)
            except Exception:
                pass


def test_kill_pids_term_then_kill_reaps_orphan() -> None:
    """Browser teardown helper must be able to SIGTERM a standalone process."""
    _reset()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        start_new_session=True,
    )
    try:
        assert proc.poll() is None
        killed = srv._kill_pids_term_then_kill([proc.pid], wait_s=3.0)
        assert proc.pid in killed
        deadline = time.time() + 5
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                proc.kill()


def test_graceful_stop_fill_session_reaps_tracked_proc() -> None:
    """Cancel/mark-applied path must SIGTERM tracked fill/agent without hanging."""
    _reset()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        start_new_session=True,
    )
    srv._running_procs["sess-graceful"] = proc
    try:
        assert proc.poll() is None
        srv._graceful_stop_fill_session("sess-graceful", job_id="no-such-job")
        deadline = time.time() + 12
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        assert proc.poll() is not None, "tracked child should exit after graceful stop"
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                proc.kill()
            try:
                proc.wait(timeout=3)
            except Exception:
                pass
        srv._running_procs.pop("sess-graceful", None)


def test_jh_browser_paths_are_dedicated() -> None:
    """Safety: teardown targets dedicated JH/OpenClaw dirs, not daily Chrome."""
    assert "dashboard_chrome_profile" in str(srv.DASHBOARD_CHROME_PROFILE)
    assert "dashboard_ui_profile" in str(srv.DASHBOARD_UI_PROFILE)
    assert "partyrock_chrome_profile" in str(srv.PARTYROCK_CHROME_PROFILE)
    assert str(srv.OPENCLAW_BROWSER_USER_DATA).endswith(
        "browser/openclaw/user-data"
    ) or "/.openclaw/browser/openclaw/user-data" in str(srv.OPENCLAW_BROWSER_USER_DATA)
    assert srv.OPENCLAW_BROWSER_CDP_PORT == 18800
    # Must not point at the default macOS Chrome profile.
    home_chrome = str(Path.home() / "Library/Application Support/Google/Chrome")
    assert home_chrome not in str(srv.DASHBOARD_CHROME_PROFILE)
    assert home_chrome not in str(srv.DASHBOARD_UI_PROFILE)
    assert home_chrome not in str(srv.PARTYROCK_CHROME_PROFILE)
    assert home_chrome not in str(srv.OPENCLAW_BROWSER_USER_DATA)


def test_dashboard_ui_not_hosted_by_daily_chrome() -> None:
    """CHR2-007: dashboard UI must not hijack the daily Chrome profile.

    Launching Google Chrome.app with a custom --user-data-dir makes it the
    running com.google.Chrome instance, so Dock/Spotlight would open the empty
    dashboard profile instead of the user's daily one. CfT/Chromium with a
    dedicated profile is preferred; when missing, open a normal Chrome tab
    via ``open -a`` (no custom user-data-dir) so daily browsing stays intact.
    """
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    body = launcher.split("open_dashboard_ui()", 1)[1].split("\nrelease_launcher_lock", 1)[0]
    chrome_app = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    assert chrome_app not in body, (
        "CHR2-007: must not exec Google Chrome.app with --user-data-dir"
    )
    assert '--user-data-dir="$UI_PROFILE"' in body or "--user-data-dir=\"$UI_PROFILE\"" in body
    assert 'open -a "Google Chrome"' in body, (
        "CHR2-007: CfT-missing fallback should open a normal Chrome tab"
    )
    assert "falling back to Google Chrome tab" in body


def test_chrome_for_testing_teardown_skips_dashboard_ui() -> None:
    """Form-fill teardown must not close the dashboard UI window."""
    ui_line = (
        f"12345 /path/Google Chrome for Testing --user-data-dir={srv.DASHBOARD_UI_PROFILE} "
        "--app=http://127.0.0.1:8787/"
    )
    fill_line = "67890 /path/MacOS/Google Chrome for Testing --remote-debugging-pipe"
    srv._reset_fill_hold_caches()
    with mock.patch.object(
        srv.subprocess, "check_output", return_value=f"{ui_line}\n{fill_line}\n"
    ):
        pids = srv._chrome_for_testing_main_pids()
    assert pids == [67890]


def test_chrome_for_testing_teardown_skips_openclaw_partyrock() -> None:
    """CHR3-003: PartyRock OpenClaw CfT must not count as fill Chrome."""
    openclaw_line = (
        f"11111 /path/MacOS/Google Chrome for Testing "
        f"--user-data-dir={srv.OPENCLAW_BROWSER_USER_DATA} "
        f"--remote-debugging-port={srv.OPENCLAW_BROWSER_CDP_PORT}"
    )
    fill_line = "22222 /path/MacOS/Google Chrome for Testing --remote-debugging-pipe"
    srv._reset_fill_hold_caches()
    with mock.patch.object(
        srv.subprocess, "check_output", return_value=f"{openclaw_line}\n{fill_line}\n"
    ):
        pids = srv._chrome_for_testing_main_pids()
    assert pids == [22222]
    # CHR3-004: PartyRock alone must not look like a fill hold.
    srv._reset_fill_hold_caches()
    missing = Path("/nonexistent/.captcha_waiting.json")
    with mock.patch.object(srv, "_chrome_for_testing_main_pids", return_value=[]):
        with mock.patch.object(
            srv.subprocess,
            "check_output",
            side_effect=subprocess.CalledProcessError(1, "pgrep"),
        ):
            with mock.patch(
                "captcha_pause.captcha_waiting_marker_paths",
                return_value=(missing, missing.with_suffix(".md")),
            ):
                assert srv._fill_hold_browser_active() is False


def test_restart_skips_openclaw_browser_stop() -> None:
    """Refresh must not bounce the PartyRock CDP browser."""
    _reset()
    calls: list[dict] = []

    def _fake_kill(
        *, stop_openclaw_browser: bool = True, preserve_fill_cft: bool = False
    ) -> dict:
        calls.append(
            {
                "stop_openclaw": stop_openclaw_browser,
                "preserve_fill_cft": preserve_fill_cft,
            }
        )
        return {
            "chrome_for_testing": [],
            "partyrock_chrome_profile": [],
            "openclaw_browser": None,
            "fill_cft_preserved": preserve_fill_cft,
        }

    srv._kill_jh_associated_browsers = _fake_kill  # type: ignore[assignment]
    real_hold = srv._fill_hold_browser_active
    srv._fill_hold_browser_active = lambda: False  # type: ignore[assignment]
    try:
        srv._restart_requested = True
        assert srv.shutdown_dashboard_stack("ui restart") is True
        assert calls == [{"stop_openclaw": False, "preserve_fill_cft": False}]
        assert srv._preserve_fill_cft_on_exit is False
    finally:
        srv._kill_jh_associated_browsers = _noop_jh_browsers  # type: ignore[assignment]
        srv._fill_hold_browser_active = real_hold  # type: ignore[assignment]


def test_restart_preserves_fill_cft_and_procs_on_hold() -> None:
    """CHR3-001/002/009: Refresh + hold preserves fill CfT flag and skips proc kill."""
    _reset()
    kill_calls: list[dict] = []
    child_calls: list[bool] = []

    def _fake_kill(
        *, stop_openclaw_browser: bool = True, preserve_fill_cft: bool = False
    ) -> dict:
        kill_calls.append(
            {
                "stop_openclaw": stop_openclaw_browser,
                "preserve_fill_cft": preserve_fill_cft,
            }
        )
        return {
            "chrome_for_testing": [],
            "partyrock_chrome_profile": [],
            "openclaw_browser": None,
            "fill_cft_preserved": preserve_fill_cft,
        }

    real_kill_children = srv._kill_all_tracked_child_procs

    def _tracking_kill_children(*, preserve_fill_procs: bool = False) -> None:
        child_calls.append(preserve_fill_procs)
        # Do not actually kill — just record.
        if preserve_fill_procs:
            srv._running_procs.clear()
            return
        real_kill_children(preserve_fill_procs=False)

    sentinel = mock.Mock()
    sentinel.poll.return_value = None
    srv._running_procs["agent:hold-job"] = sentinel
    srv._kill_jh_associated_browsers = _fake_kill  # type: ignore[assignment]
    srv._kill_all_tracked_child_procs = _tracking_kill_children  # type: ignore[assignment]
    real_hold = srv._fill_hold_browser_active
    srv._fill_hold_browser_active = lambda: True  # type: ignore[assignment]
    try:
        srv._restart_requested = True
        assert srv.shutdown_dashboard_stack("ui restart") is True
        assert kill_calls == [{"stop_openclaw": False, "preserve_fill_cft": True}]
        assert child_calls == [True]
        assert srv._preserve_fill_cft_on_exit is True
        # Detached, not SIGTERM'd via real tree kill.
        assert "agent:hold-job" not in srv._running_procs
    finally:
        srv._kill_jh_associated_browsers = _noop_jh_browsers  # type: ignore[assignment]
        srv._kill_all_tracked_child_procs = real_kill_children  # type: ignore[assignment]
        srv._fill_hold_browser_active = real_hold  # type: ignore[assignment]


def test_signal_term_keeps_partyrock_browser() -> None:
    """Supervisor hard-kill of web must not stop ChromePartyRock (keep-warm)."""
    _reset()
    calls: list[dict] = []

    def _fake_kill(
        *, stop_openclaw_browser: bool = True, preserve_fill_cft: bool = False
    ) -> dict:
        calls.append(
            {
                "stop_openclaw": stop_openclaw_browser,
                "preserve_fill_cft": preserve_fill_cft,
            }
        )
        return {
            "chrome_for_testing": [],
            "partyrock_chrome_profile": [],
            "openclaw_browser": None,
            "fill_cft_preserved": preserve_fill_cft,
        }

    srv._kill_jh_associated_browsers = _fake_kill  # type: ignore[assignment]
    try:
        assert srv._should_stop_partyrock_on_exit("signal SIGTERM") is False
        assert srv._should_stop_partyrock_on_exit("signal SIGINT") is False
        assert srv.shutdown_dashboard_stack("signal SIGTERM") is True
        assert calls == [{"stop_openclaw": False, "preserve_fill_cft": False}]
    finally:
        srv._kill_jh_associated_browsers = _noop_jh_browsers  # type: ignore[assignment]


def test_quit_stops_openclaw_browser() -> None:
    """Full quit must request OpenClaw/PartyRock CDP stop."""
    _reset()
    calls: list[dict] = []

    def _fake_kill(
        *, stop_openclaw_browser: bool = True, preserve_fill_cft: bool = False
    ) -> dict:
        calls.append(
            {
                "stop_openclaw": stop_openclaw_browser,
                "preserve_fill_cft": preserve_fill_cft,
            }
        )
        return {
            "chrome_for_testing": [],
            "partyrock_chrome_profile": [],
            "openclaw_browser": None,
            "fill_cft_preserved": preserve_fill_cft,
        }

    srv._kill_jh_associated_browsers = _fake_kill  # type: ignore[assignment]
    try:
        assert srv.shutdown_dashboard_stack("ui shutdown") is True
        assert calls == [{"stop_openclaw": True, "preserve_fill_cft": False}]
    finally:
        srv._kill_jh_associated_browsers = _noop_jh_browsers  # type: ignore[assignment]


def test_launcher_desktop_defaults_lifecycle_on_with_password() -> None:
    """Desktop OmniDex must not auto-detach when password auth is configured."""
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    assert "dashboard_auth_configured" in launcher
    pre_detached = launcher.split("ui_lifecycle_detached()", 1)[0]
    assert "export JOB_HUNTER_UI_LIFECYCLE=0" not in pre_detached
    assert "${JOB_HUNTER_UI_LIFECYCLE:-1}" in launcher


def test_launcher_watches_chrome_exit_for_cmd_q() -> None:
    """Cmd+Q / red-X belt: launcher POSTs shutdown when CfT --app= dies first."""
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    wait_chunk = launcher.split("wait_for_server_exit()", 1)[1].split("\ncleanup_on_exit", 1)[0]
    assert "dashboard_chrome_main_pids" in wait_chunk
    assert "request_server_shutdown" in wait_chunk
    assert "Chrome exited" in wait_chunk


def test_launcher_quit_stops_supervised_launchagent() -> None:
    """Desktop quit must bootout LaunchAgent and kill any JH :8787 listener."""
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    assert "stop_all_dashboard_servers" in launcher
    assert "bootout_dashboard_launchagent" in launcher
    assert "com.jobhunter.dashboard-server" in launcher
    assert "launchctl bootout" in launcher
    assert "kill_our_dashboard_listeners" in launcher
    assert "--stop-all-dashboard" in launcher
    quit_chunk = launcher.split("cleanup_on_exit()", 1)[1].split("\non_signal", 1)[0]
    assert "stop_all_dashboard_servers" in quit_chunk
    assert "ui_lifecycle_detached" in quit_chunk
    signal_chunk = launcher.split("on_signal()", 1)[1].split("\n# Traps before lock", 1)[0]
    assert "stop_all_dashboard_servers" in signal_chunk


def test_launcher_desktop_takeover_supervised_on_start() -> None:
    """Desktop start must bootout KeepAlive LaunchAgent and respawn lifecycle=1."""
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    assert "prepare_desktop_dashboard_session" in launcher
    prep = launcher.split("prepare_desktop_dashboard_session()", 1)[1].split(
        "\nkill_our_dashboard_listeners", 1
    )[0]
    assert "export JOB_HUNTER_UI_LIFECYCLE=1" in prep
    assert "bootout_dashboard_launchagent" in prep
    assert "prepare_desktop_dashboard_session" in launcher
    assert 'if [[ "$MODE" != "--restart" ]]' in launcher
    assert "prepare_desktop_dashboard_session" in launcher.split("acquire_launcher_lock", 1)[1]
    applescript = (
        Path(srv.__file__).resolve().parent / "JobHunterDashboard.applescript"
    ).read_text()
    assert (
        "export JOB_HUNTER_UI_LIFECYCLE=1" in applescript
        or "jhOpenDashboard" in applescript  # thin-client OmniDex
    )


def test_app_js_cmd_q_shutdown_hooks() -> None:
    """Cmd+Q and window close must wire pagehide/beforeunload → /api/shutdown."""
    app_js = (Path(srv.__file__).resolve().parent / "static" / "app.js").read_text()
    life = app_js.split("// ---------------------------------------------------------- UI lifecycle", 1)[1].split(
        "// Logo hover menu", 1
    )[0]
    assert "_dashboardCmdQInFlight" in life
    assert 'e.key || "").toLowerCase() === "q"' in life
    assert "beaconUiShutdown" in life
    assert 'addEventListener("pagehide"' in life
    assert 'addEventListener("beforeunload"' in life
    assert 'addEventListener("unload"' in life
    assert "payload.force = true" in life
    assert "_dashboardHardReloadInFlight" in life
    assert "_dashboardRestartInFlight" in life


def test_launcher_focuses_existing_ui_not_activate() -> None:
    """Dock/double-click must focus by PID — never Launch Services activate."""
    launcher = (Path(srv.__file__).resolve().parent / "launch_dashboard.sh").read_text()
    assert "focus_dashboard_ui" in launcher
    assert "--focus-ui" in launcher
    assert "whose unix id is" in launcher
    assert 'tell application "Google Chrome for Testing" to activate' not in launcher
    # CHR3-005: fill focus + role inventory (operator confusion mitigation).
    assert "focus_fill_cft" in launcher
    assert "--focus-fill" in launcher
    assert "--cft-roles" in launcher
    assert "print_cft_role_inventory" in launcher
    assert "--remote-debugging-pipe" in launcher
    # open_dashboard_ui must call focus before any re-launch.
    body = launcher.split("open_dashboard_ui()", 1)[1].split("\nrelease_launcher_lock", 1)[0]
    assert "focus_dashboard_ui" in body
    assert "clear_stale_ui_profile_locks" in body
    applescript = (
        Path(srv.__file__).resolve().parent / "JobHunterDashboard.applescript"
    ).read_text()
    assert "on reopen" in applescript
    assert ("--focus-ui" in applescript or "jhOpenDashboard" in applescript)
    # CHR2-009: rebuild injects ROOT; source uses placeholder.
    assert ("__JOB_HUNTER_ROOT__" in applescript or "JOB_HUNTER_DASHBOARD_URL" in applescript)
    # CHR2-010: focus failures must surface (not bare try/end try).
    assert (
        "focus failed" in applescript.lower()
        or "OmniDex focus failed" in applescript
        or "jhOpenDashboard" in applescript
    )
    rebuild = (
        Path(srv.__file__).resolve().parent / "rebuild_desktop_app.sh"
    ).read_text()
    assert "__JOB_HUNTER_ROOT__" in rebuild
    assert "sed" in rebuild
    assert ("--focus-fill" in rebuild or "focus_fill_cft" in rebuild or "Thin client" in rebuild)
    assert ("CHR3-005" in rebuild or "Thin client" in rebuild)
    assert "hide_dashboard_ui_dock_icon" in launcher
    assert "hide_dock_icon.py" in launcher
    assert "ui_browser_lsui_enabled" in launcher
    assert "DASHBOARD_UI_OPENED" in launcher
    stop_chunk = launcher.split("stop_all_dashboard_servers()", 1)[1].split("\n}\n", 1)[0]
    assert "wait_for_port_free" in stop_chunk
    assert "SIGKILL dashboard listener" in stop_chunk


if __name__ == "__main__":
    test_heartbeat_arms_and_endpoint_shape()
    test_closing_one_tab_keeps_stack_if_another_heartbeats()
    test_heartbeat_timeout_does_not_shutdown()
    test_unarmed_server_does_not_timeout()
    test_lifecycle_disable_env()
    test_restart_deferred_while_discovery_running()
    test_restart_sets_flag_and_shutdown()
    test_shutdown_kills_tracked_procs()
    test_kill_pids_term_then_kill_reaps_orphan()
    test_graceful_stop_fill_session_reaps_tracked_proc()
    test_jh_browser_paths_are_dedicated()
    test_dashboard_ui_not_hosted_by_daily_chrome()
    test_chrome_for_testing_teardown_skips_dashboard_ui()
    test_chrome_for_testing_teardown_skips_openclaw_partyrock()
    test_launcher_focuses_existing_ui_not_activate()
    test_restart_skips_openclaw_browser_stop()
    test_restart_preserves_fill_cft_and_procs_on_hold()
    test_signal_term_keeps_partyrock_browser()
    test_quit_stops_openclaw_browser()
    test_launcher_desktop_defaults_lifecycle_on_with_password()
    test_launcher_watches_chrome_exit_for_cmd_q()
    test_launcher_quit_stops_supervised_launchagent()
    test_launcher_desktop_takeover_supervised_on_start()
    test_app_js_cmd_q_shutdown_hooks()
    srv._kill_jh_associated_browsers = _REAL_KILL_JH_BROWSERS  # type: ignore[assignment]
    print("ok: ui lifecycle heartbeat/shutdown/restart smoke passed")
