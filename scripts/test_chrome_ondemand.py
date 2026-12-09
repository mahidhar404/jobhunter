#!/usr/bin/env python3
"""Unit tests for scripts/chrome_ondemand.py (on-demand dedicated Chromes)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from chrome_ondemand import (  # noqa: E402
    LINKEDIN,
    PARTYROCK,
    _cmd_matches,
    linkedin_markers,
    partyrock_markers,
    role_begin,
    role_end,
    start_linkedin_noschtask,
    start_partyrock_noschtask,
    stop_role,
)


class PiSkipsChromeTests(unittest.TestCase):
    def test_pi_linkedin_and_partyrock_return_without_starting(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_INSTANCE": "orangepi",
                "JOBHUNTER_DESKTOP_CHROME": "",
                "JOBHUNTER_DOCTOR_SKIP_CDP": "",
            },
            clear=False,
        ):
            with mock.patch("chrome_ondemand._run_open_ps1") as run:
                linkedin = start_linkedin_noschtask()
                party = start_partyrock_noschtask()
        run.assert_not_called()
        self.assertEqual(linkedin.get("reason"), "desktop_only")
        self.assertEqual(party.get("reason"), "desktop_only")
        self.assertFalse(linkedin.get("started"))
        self.assertFalse(party.get("started"))


class MarkerTests(unittest.TestCase):
    def test_partyrock_marker_matches_profile_not_daily_chrome(self) -> None:
        markers = partyrock_markers()
        cmd = (
            r'"C:\Program Files\Google\Chrome\Application\chrome.exe" '
            r'--user-data-dir=C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock '
            r"--remote-debugging-port=18800"
        )
        self.assertTrue(_cmd_matches(cmd, markers))
        daily = (
            r'"C:\Program Files\Google\Chrome\Application\chrome.exe" '
            r"--profile-directory=Default"
        )
        self.assertFalse(_cmd_matches(daily, markers))
        quoted = (
            r'"C:\Program Files\Google\Chrome\Application\chrome.exe" '
            r'--user-data-dir="C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock" '
            r"--remote-debugging-port=18800"
        )
        self.assertTrue(_cmd_matches(quoted, markers))

    def test_linkedin_marker_matches_resolve_profile(self) -> None:
        markers = linkedin_markers()
        cmd = (
            "chrome.exe --user-data-dir=C:\\Users\\yoges\\AppData\\Local\\"
            "JobHunter\\ChromeLinkedInResolve --remote-debugging-port=18801"
        )
        self.assertTrue(_cmd_matches(cmd, markers))


class StartHelperTests(unittest.TestCase):
    def test_start_partyrock_when_port_down_invokes_noschtask_ps1(self) -> None:
        with mock.patch("chrome_for_testing.cdp_port_open", return_value=False), mock.patch(
            "chrome_for_testing.open_partyrock_windows_ps1",
            return_value=Path(__file__).resolve().parent / "open_partyrock_windows.ps1",
        ), mock.patch(
            "chrome_ondemand.partyrock_is_session0_only", return_value=False
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=1
        ), mock.patch("chrome_ondemand._run_open_ps1", return_value={"ok": True}) as run:
            out = start_partyrock_noschtask(url="https://partyrock.aws/")
        self.assertTrue(out.get("ok"))
        run.assert_called_once()
        extra = run.call_args[0][1]
        self.assertIn("-NoWait", extra)
        self.assertTrue(run.call_args.kwargs.get("no_schtask", False))

    def test_start_partyrock_session0_caller_uses_schtasks_it(self) -> None:
        with mock.patch("chrome_for_testing.cdp_port_open", return_value=False), mock.patch(
            "chrome_for_testing.open_partyrock_windows_ps1",
            return_value=Path(__file__).resolve().parent / "open_partyrock_windows.ps1",
        ), mock.patch(
            "chrome_ondemand.partyrock_is_session0_only", return_value=False
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=0
        ), mock.patch(
            "chrome_ondemand._run_open_ps1", return_value={"ok": True, "started": True}
        ) as run:
            out = start_partyrock_noschtask()
        run.assert_called_once()
        self.assertFalse(run.call_args.kwargs.get("no_schtask", True))
        self.assertTrue(out.get("ok"))

    def test_start_partyrock_session0_ghost_stops_and_relaunches(self) -> None:
        with mock.patch("chrome_for_testing.cdp_port_open", return_value=False), mock.patch(
            "chrome_for_testing.open_partyrock_windows_ps1",
            return_value=Path(__file__).resolve().parent / "open_partyrock_windows.ps1",
        ), mock.patch(
            "chrome_ondemand.partyrock_is_session0_only", return_value=True
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=0
        ), mock.patch(
            "chrome_ondemand.stop_role", return_value={"ok": True, "killed": [9]}
        ) as stop, mock.patch(
            "chrome_ondemand._run_open_ps1", return_value={"ok": True, "started": True}
        ) as run:
            out = start_partyrock_noschtask()
        stop.assert_called_once_with("partyrock")
        run.assert_called_once()
        self.assertFalse(run.call_args.kwargs.get("no_schtask", True))
        self.assertTrue(out.get("stopped_session0"))

    def test_start_linkedin_skips_when_cdp_up(self) -> None:
        with mock.patch(
            "linkedin_resolve_profile.cdp_port_open", return_value=True
        ), mock.patch(
            "chrome_ondemand.linkedin_is_session0_only", return_value=False
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=1
        ), mock.patch("chrome_ondemand._run_open_ps1", return_value={"ok": True}) as run, mock.patch(
            "linkedin_resolve_profile.reuse_linkedin_session_tab",
            return_value={"ok": True, "reused": True, "created": False, "kept_id": "T1"},
        ) as reuse, mock.patch("partyrock_tabs.create_tab") as create:
            out = start_linkedin_noschtask()
        self.assertTrue(out.get("ok"))
        self.assertEqual(out.get("via"), "already_running")
        self.assertFalse(out.get("started"))
        run.assert_not_called()
        create.assert_not_called()
        reuse.assert_called_once()
        self.assertFalse(reuse.call_args.kwargs.get("create_if_missing", True))

    def test_start_linkedin_session0_only_stops_and_relaunches(self) -> None:
        cdp = {"up": True}

        def _cdp_up() -> bool:
            return bool(cdp["up"])

        def _stop(_role: str) -> dict:
            cdp["up"] = False
            return {"ok": True, "killed": [9]}

        with mock.patch(
            "chrome_ondemand.linkedin_cdp_up", side_effect=_cdp_up
        ), mock.patch(
            "chrome_ondemand.linkedin_is_session0_only", return_value=True
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=1
        ), mock.patch(
            "chrome_ondemand.stop_role", side_effect=_stop
        ) as stop, mock.patch(
            "chrome_ondemand._run_open_ps1", return_value={"ok": True, "started": True}
        ) as run:
            out = start_linkedin_noschtask()
        stop.assert_called_once_with("linkedin")
        run.assert_called_once()
        self.assertTrue(run.call_args.kwargs.get("no_schtask", True))
        self.assertTrue(out.get("stopped_session0"))
        self.assertTrue(out.get("ok"))

    def test_start_linkedin_session0_caller_uses_schtasks_it(self) -> None:
        with mock.patch(
            "linkedin_resolve_profile.cdp_port_open", return_value=False
        ), mock.patch(
            "chrome_ondemand.linkedin_is_session0_only", return_value=False
        ), mock.patch(
            "chrome_ondemand.current_session_id", return_value=0
        ), mock.patch(
            "chrome_ondemand._run_open_ps1", return_value={"ok": True, "started": True}
        ) as run:
            out = start_linkedin_noschtask()
        run.assert_called_once()
        self.assertFalse(run.call_args.kwargs.get("no_schtask", True))
        self.assertTrue(out.get("ok"))


class FillCapWindowsTests(unittest.TestCase):
    def test_windows_chrome_exe_fill_main_counts(self) -> None:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from browser_launch import _is_fill_chrome_main_line, count_fill_chrome_mains

        line = (
            r'4401 "C:\Program Files\Google\Chrome\Application\chrome.exe" '
            r"--user-data-dir=C:\Users\yoges\job-hunter\job_hunter_fill_profiles\job_1"
        )
        renderer = line + " --type=renderer"
        party = (
            r'4402 chrome.exe --user-data-dir=C:\Users\yoges\AppData\Local'
            r"\JobHunter\ChromePartyRock --remote-debugging-port=18800"
        )
        self.assertTrue(_is_fill_chrome_main_line(line, headed_only=True))
        self.assertFalse(_is_fill_chrome_main_line(renderer, headed_only=True))
        self.assertFalse(_is_fill_chrome_main_line(party, headed_only=True))
        with mock.patch(
            "browser_launch._fill_chrome_process_lines",
            return_value=[line, renderer, party],
        ):
            self.assertEqual(count_fill_chrome_mains(headed_only=True), [4401])


class StopRoleTests(unittest.TestCase):
    def test_stop_role_only_terminates_marked_pids(self) -> None:
        with mock.patch(
            "chrome_ondemand.pids_for_role", return_value=[111, 222]
        ), mock.patch("jobhunter.platform.spawn.terminate_pid", return_value=True) as term:
            out = stop_role(PARTYROCK)
        self.assertTrue(out["ok"])
        self.assertEqual(out["killed"], [111, 222])
        self.assertEqual(term.call_count, 2)

    def test_close_if_idle_skips_linkedin_when_keep_open(self) -> None:
        from chrome_ondemand import close_if_idle

        with mock.patch.dict(
            os.environ, {"JOBHUNTER_LINKEDIN_KEEP_OPEN": "1"}, clear=False
        ), mock.patch("chrome_ondemand.is_idle", return_value=True), mock.patch(
            "chrome_ondemand.stop_role"
        ) as stop:
            out = close_if_idle(LINKEDIN)
            stop.assert_not_called()
        self.assertEqual(out.get("skipped"), "keep_open")

    def test_close_if_idle_still_closes_linkedin_when_not_keep_open(self) -> None:
        from chrome_ondemand import close_if_idle

        with mock.patch.dict(
            os.environ,
            {"JOBHUNTER_LINKEDIN_KEEP_OPEN": "0", "JOBHUNTER_INSTANCE": ""},
            clear=False,
        ), mock.patch("chrome_ondemand.is_idle", return_value=True), mock.patch(
            "chrome_ondemand.pids_for_role", return_value=[7]
        ), mock.patch(
            "chrome_ondemand.stop_role", return_value={"ok": True, "killed": [7]}
        ) as stop:
            out = close_if_idle(LINKEDIN)
            stop.assert_called_once()
        self.assertEqual(out.get("killed"), [7])

    def test_close_if_idle_partyrock_unaffected_by_keep_open(self) -> None:
        from chrome_ondemand import close_if_idle

        with mock.patch.dict(
            os.environ, {"JOBHUNTER_LINKEDIN_KEEP_OPEN": "1"}, clear=False
        ), mock.patch("chrome_ondemand.is_idle", return_value=True), mock.patch(
            "chrome_ondemand.pids_for_role", return_value=[9]
        ), mock.patch(
            "chrome_ondemand.stop_role", return_value={"ok": True, "killed": [9]}
        ) as stop:
            close_if_idle(PARTYROCK)
            stop.assert_called_once()

    def test_pids_for_role_includes_cdp_listener_when_snapshot_empty(self) -> None:
        from chrome_ondemand import pids_for_role

        with mock.patch(
            "jobhunter.platform.process.process_snapshot", return_value=[]
        ), mock.patch("chrome_ondemand.cdp_listener_pids", return_value=[282096]):
            pids = pids_for_role(PARTYROCK, fresh=True)
        self.assertEqual(pids, [282096])

    def test_role_begin_increments_under_lock(self) -> None:
        state: dict = {}
        with mock.patch("chrome_ondemand._read_state", return_value=state), mock.patch(
            "chrome_ondemand._write_state", side_effect=lambda d: state.update(d)
        ):
            role_begin(PARTYROCK)
            role_begin(PARTYROCK)
        self.assertEqual(state.get("partyrock_in_flight"), 2)

    def test_role_end_closes_when_last_in_flight(self) -> None:
        state: dict = {}
        with mock.patch("chrome_ondemand._read_state", return_value=state), mock.patch(
            "chrome_ondemand._write_state", side_effect=lambda d: state.update(d)
        ), mock.patch("chrome_ondemand.stop_role", return_value={"ok": True, "killed": [9]}):
            role_begin(PARTYROCK)
            out = role_end(PARTYROCK, close=True)
        self.assertEqual(out.get("killed"), [9])

    def test_role_end_close_false_keeps_used_at_for_idle(self) -> None:
        state: dict = {}
        with mock.patch("chrome_ondemand._read_state", return_value=state), mock.patch(
            "chrome_ondemand._write_state", side_effect=lambda d: state.update(d)
        ), mock.patch("chrome_ondemand.stop_role") as stop:
            role_begin(LINKEDIN)
            out = role_end(LINKEDIN, close=False)
        stop.assert_not_called()
        self.assertEqual(out.get("skipped"), "no_close")
        self.assertIsNotNone(state.get("linkedin_used_at"))
        self.assertEqual(state.get("linkedin_in_flight"), 0)


if __name__ == "__main__":
    unittest.main()
