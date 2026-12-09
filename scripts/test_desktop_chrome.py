"""Pi leaves LinkedIn/PartyRock Chrome for a desktop, and poll can take a scope."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobhunter.desktop_chrome import (  # noqa: E402
    browser_phase_action,
    desktop_chrome_enabled,
    linkedin_drip_enabled,
    linkedin_keep_open,
)
from jobhunter.supervisor import poll_memory_scope_command  # noqa: E402


class DesktopChromeTests(unittest.TestCase):
    def test_pi_instance_disables_desktop_chrome(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "JOBHUNTER_INSTANCE": "orangepi",
                "JOBHUNTER_DESKTOP_CHROME": "",
                "JOBHUNTER_DOCTOR_SKIP_CDP": "",
            },
            clear=False,
        ):
            self.assertFalse(desktop_chrome_enabled())
            self.assertEqual(
                browser_phase_action(needs_browser=True, pending=0),
                "defer",
            )

    def test_pi_keeps_linkedin_browser_open_and_drip_off_by_default(self) -> None:
        env = {"JOBHUNTER_INSTANCE": "orangepi", "JOBHUNTER_LINKEDIN_KEEP_OPEN": "",
               "JOBHUNTER_LINKEDIN_DRIP": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertTrue(linkedin_keep_open())
            self.assertFalse(linkedin_drip_enabled())
        with mock.patch.dict(
            os.environ,
            {**env, "JOBHUNTER_LINKEDIN_DRIP": "1", "JOBHUNTER_LINKEDIN_KEEP_OPEN": "0"},
            clear=False,
        ):
            self.assertTrue(linkedin_drip_enabled())
            self.assertFalse(linkedin_keep_open())

    def test_desktop_host_defaults_unchanged(self) -> None:
        env = {"JOBHUNTER_INSTANCE": "", "JOBHUNTER_LINKEDIN_KEEP_OPEN": "",
               "JOBHUNTER_LINKEDIN_DRIP": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertFalse(linkedin_keep_open())
            self.assertTrue(linkedin_drip_enabled())

    def test_explicit_override_and_clicks_first(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"JOBHUNTER_DESKTOP_CHROME": "1", "JOBHUNTER_INSTANCE": "orangepi"},
            clear=False,
        ):
            self.assertTrue(desktop_chrome_enabled())
        self.assertEqual(
            browser_phase_action(needs_browser=True, pending=3, desktop=True),
            "release",
        )
        self.assertEqual(
            browser_phase_action(needs_browser=True, pending=0, desktop=True),
            "run",
        )
        self.assertEqual(
            browser_phase_action(needs_browser=False, pending=0, desktop=False),
            "skip",
        )


class PollMemoryScopeTests(unittest.TestCase):
    def test_linux_wraps_poll_in_a_memory_scope(self) -> None:
        argv = ["python", "-u", "continuous_poll.py"]
        with mock.patch.dict(os.environ, {"JOBHUNTER_POLL_MEMORY_SCOPE": "1"}, clear=False):
            wrapped = poll_memory_scope_command(
                argv, platform="linux", systemd_run="/usr/bin/systemd-run"
            )
        self.assertEqual(wrapped[0], "/usr/bin/systemd-run")
        self.assertIn("--scope", wrapped)
        self.assertIn("--unit=jobhunter-poll-mem", wrapped)
        self.assertTrue(any(part.startswith("--property=MemoryHigh=") for part in wrapped))
        self.assertTrue(any(part.startswith("--property=MemoryMax=") for part in wrapped))
        self.assertEqual(wrapped[-3:], argv)

    def test_mac_and_opt_out_leave_the_argv_alone(self) -> None:
        argv = ["python", "continuous_poll.py"]
        self.assertEqual(
            poll_memory_scope_command(argv, platform="darwin", systemd_run="/usr/bin/systemd-run"),
            argv,
        )
        with mock.patch.dict(os.environ, {"JOBHUNTER_POLL_MEMORY_SCOPE": "0"}, clear=False):
            self.assertEqual(
                poll_memory_scope_command(
                    argv, platform="linux", systemd_run="/usr/bin/systemd-run"
                ),
                argv,
            )


if __name__ == "__main__":
    unittest.main()
