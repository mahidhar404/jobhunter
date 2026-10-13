#!/usr/bin/env python3
"""Unit tests for scripts/chrome_for_testing.py (CHR2-001 + PartyRock Windows/WSL)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from chrome_for_testing import (  # noqa: E402
    CFT_QUIET_QUIT_ARGS,
    OPENCLAW_USER_DATA,
    WIN_PARTYROCK_USER_DATA,
    WSL_PARTYROCK_USER_DATA,
    _clear_stale_singleton,
    cft_quiet_quit_env,
    ensure_partyrock_browser_direct,
    is_daily_google_chrome,
    kick_partyrock_browser,
    launch_partyrock_interactive_windows,
    partyrock_user_data_dir,
    path_for_chrome_argv,
    playwright_chromium_revision,
    resolve_chrome_for_testing,
    windows_path_to_wsl,
)


class ChromeMarkerTests(unittest.TestCase):
    def test_is_daily_google_chrome(self):
        self.assertTrue(
            is_daily_google_chrome(
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
            )
        )
        self.assertFalse(
            is_daily_google_chrome(
                "/Users/x/Library/Caches/ms-playwright/chromium-1/chrome-mac-arm64/"
                "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
            )
        )
        self.assertFalse(
            is_daily_google_chrome("/Applications/Chromium.app/Contents/MacOS/Chromium")
        )
        self.assertFalse(is_daily_google_chrome(None))
        # Windows chrome.exe is the PartyRock binary — not a macOS Dock-hijack daily Chrome.
        self.assertFalse(
            is_daily_google_chrome(
                r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            )
        )
        self.assertFalse(
            is_daily_google_chrome(
                "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
            )
        )

    def test_windows_path_to_wsl(self):
        self.assertEqual(
            windows_path_to_wsl(
                r"C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
            ),
            Path("/mnt/c/Users/yoges/AppData/Local/JobHunter/ChromePartyRock"),
        )

    def test_path_for_chrome_argv_win_exe(self):
        ud = "/mnt/c/Users/yoges/AppData/Local/JobHunter/ChromePartyRock"
        browser = "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"
        self.assertTrue(path_for_chrome_argv(ud, browser=browser).startswith("C:\\"))

    def test_cft_quiet_quit_args_disable_crash_reporter(self):
        joined = " ".join(CFT_QUIET_QUIT_ARGS)
        self.assertIn("--disable-crash-reporter", joined)
        self.assertIn("--disable-breakpad", joined)
        self.assertIn("Crashpad", joined)
        env = cft_quiet_quit_env()
        self.assertTrue(env.get("BREAKPAD_DUMP_LOCATION"))

    def test_launch_cft_without_url_uses_no_startup_window(self) -> None:
        src = (ROOT / "scripts" / "chrome_for_testing.py").read_text(encoding="utf-8")
        block = src.split("def launch_cft_with_openclaw_profile(", 1)[1].split(
            "\ndef ensure_partyrock_browser_direct", 1
        )[0]
        self.assertIn("--no-startup-window", block)
        self.assertIn("if url:", block)
        self.assertIn("CFT_QUIET_QUIT_ARGS", block)
        self.assertIn("cft_quiet_quit_env", block)
        # Windows must use schtasks /IT — never Session 0 Popen.
        self.assertIn("is_windows_partyrock_host", block)
        self.assertIn("launch_partyrock_interactive_windows", block)
        self.assertIn("Never fall through to Session 0", block)

    def test_windows_partyrock_ensure_uses_schtasks_it(self) -> None:
        src = (ROOT / "scripts" / "chrome_for_testing.py").read_text(encoding="utf-8")
        self.assertIn("PARTYROCK_SCHTASK_NAME", src)
        self.assertIn("JobHunterPartyRockChrome", src)
        self.assertIn("launch_partyrock_interactive_windows", src)
        ensure = src.split("def ensure_partyrock_browser_direct(", 1)[1].split(
            "\ndef ensure_openclaw_partyrock_browser", 1
        )[0]
        self.assertIn("noschtask", ensure)
        self.assertIn("is_windows_partyrock_host", ensure)
        self.assertIn("already_running", ensure)
        self.assertIn("wait_for_cdp", ensure)
        self.assertIn("noschtask_nowait", ensure)
        bat = ROOT / "scripts" / "open_partyrock_windows.bat"
        vbs = ROOT / "scripts" / "open_partyrock_windows.vbs"
        self.assertTrue(bat.is_file(), "open_partyrock_windows.bat required for Chrome launch")
        self.assertTrue(vbs.is_file(), "open_partyrock_windows.vbs required for hidden /TR")
        bat_txt = bat.read_text(encoding="utf-8")
        self.assertIn("ChromePartyRock", bat_txt)
        self.assertIn("18800", bat_txt)
        self.assertIn('start "" "%CHROME%"', bat_txt)
        ps1 = (ROOT / "scripts" / "open_partyrock_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("/IT", ps1)
        self.assertIn("JobHunterPartyRockChrome", ps1)
        self.assertIn("Session 0", ps1)
        # CDP already up: open the PartyRock URL via /IT (Session 1), not a
        # second Session-0 Chrome. /Run is how the existing task is kicked.
        already = ps1.split("if ($cdpUp) {", 1)[1].split("exit 0", 1)[0]
        self.assertIn("opening PartyRock tab", already)
        self.assertIn("/IT", ps1)
        self.assertIn("NoWait", ps1)
        self.assertNotIn("Start-Sleep -Seconds 8", ps1)

    def test_playwright_chromium_revision_from_path(self):
        self.assertEqual(
            playwright_chromium_revision(
                "/Users/x/Library/Caches/ms-playwright/chromium-1234/chrome-mac-arm64/"
                "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
            ),
            1234,
        )
        self.assertEqual(
            playwright_chromium_revision("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            0,
        )
        self.assertEqual(playwright_chromium_revision(None), 0)


class PartyRockProfileTests(unittest.TestCase):
    def tearDown(self) -> None:
        for key in (
            "PARTYROCK_CHROME_USER_DATA_DIR",
            "JOB_HUNTER_PARTYROCK_USER_DATA",
            "JOB_HUNTER_PARTYROCK_BROWSER",
        ):
            os.environ.pop(key, None)

    def test_partyrock_user_data_dir_env_posix(self):
        os.environ["PARTYROCK_CHROME_USER_DATA_DIR"] = (
            r"C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
        )
        with mock.patch("chrome_for_testing.is_wsl", return_value=False):
            p = partyrock_user_data_dir()
        self.assertIn("ChromePartyRock", str(p))

    def test_partyrock_user_data_dir_env_maps_win_path_on_wsl(self):
        os.environ["PARTYROCK_CHROME_USER_DATA_DIR"] = (
            r"C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
        )
        with mock.patch("chrome_for_testing.is_wsl", return_value=True):
            p = partyrock_user_data_dir()
        self.assertEqual(
            p,
            Path("/mnt/c/Users/yoges/AppData/Local/JobHunter/ChromePartyRock"),
        )

    def test_partyrock_user_data_dir_job_hunter_env_alias(self):
        os.environ.pop("PARTYROCK_CHROME_USER_DATA_DIR", None)
        os.environ["JOB_HUNTER_PARTYROCK_USER_DATA"] = "/tmp/partyrock-fixture-profile"
        with mock.patch("chrome_for_testing.is_wsl", return_value=False), \
             mock.patch("chrome_for_testing.is_windows_partyrock_host", return_value=False):
            p = partyrock_user_data_dir()
        self.assertEqual(p, Path("/tmp/partyrock-fixture-profile"))

    def test_default_wsl_profile_is_chrome_partyrock(self):
        os.environ.pop("PARTYROCK_CHROME_USER_DATA_DIR", None)
        os.environ.pop("JOB_HUNTER_PARTYROCK_USER_DATA", None)
        with mock.patch("chrome_for_testing.is_wsl", return_value=True), \
             mock.patch("chrome_for_testing.is_windows_partyrock_host", return_value=True):
            p = partyrock_user_data_dir()
        if sys.platform == "win32":
            self.assertEqual(p, Path(WIN_PARTYROCK_USER_DATA))
        else:
            self.assertEqual(p, WSL_PARTYROCK_USER_DATA)
        self.assertIn("ChromePartyRock", str(p))

    def test_default_macos_profile_is_openclaw(self):
        os.environ.pop("PARTYROCK_CHROME_USER_DATA_DIR", None)
        os.environ.pop("JOB_HUNTER_PARTYROCK_USER_DATA", None)
        with mock.patch("chrome_for_testing.is_wsl", return_value=False), \
             mock.patch("chrome_for_testing.is_windows_partyrock_host", return_value=False):
            p = partyrock_user_data_dir()
        self.assertEqual(p, OPENCLAW_USER_DATA)


class SingletonLockSafetyTests(unittest.TestCase):
    def test_never_unlink_locks_on_windows_partyrock_host(self):
        with tempfile.TemporaryDirectory() as td:
            profile = Path(td)
            lock = profile / "SingletonLock"
            sock = profile / "SingletonSocket"
            cookie = profile / "SingletonCookie"
            for p in (lock, sock, cookie):
                p.write_text("x", encoding="utf-8")
            with mock.patch(
                "chrome_for_testing.is_windows_partyrock_host", return_value=True
            ), mock.patch("subprocess.check_output") as pgrep:
                _clear_stale_singleton(profile)
            pgrep.assert_not_called()
            self.assertTrue(lock.is_file())
            self.assertTrue(sock.is_file())
            self.assertTrue(cookie.is_file())

    def test_macos_clears_stale_locks_when_no_pgrep_match(self):
        import subprocess

        with tempfile.TemporaryDirectory() as td:
            profile = Path(td)
            lock = profile / "SingletonLock"
            lock.write_text("x", encoding="utf-8")
            with mock.patch(
                "chrome_for_testing.is_windows_partyrock_host", return_value=False
            ), mock.patch(
                "subprocess.check_output",
                side_effect=subprocess.CalledProcessError(1, "pgrep"),
            ):
                _clear_stale_singleton(profile)
            self.assertFalse(lock.exists())


class PartyRockEnsureHotPathTests(unittest.TestCase):
    def test_ensure_already_running_skips_windows_launch(self) -> None:
        with mock.patch("chrome_for_testing.resolve_partyrock_browser", return_value=Path("/tmp/chrome")), \
             mock.patch("chrome_for_testing.partyrock_user_data_dir", return_value=Path("/tmp/ud")), \
             mock.patch("chrome_for_testing.cdp_port_open", return_value=True), \
             mock.patch("chrome_for_testing.is_windows_partyrock_host", return_value=True), \
             mock.patch("chrome_for_testing.launch_partyrock_interactive_windows") as launch:
            out = ensure_partyrock_browser_direct(url="https://partyrock.example.test/")
        self.assertTrue(out["ok"])
        self.assertEqual(out["via"], "already_running")
        launch.assert_not_called()

    def test_kick_is_nowait(self) -> None:
        with mock.patch(
            "chrome_for_testing.ensure_partyrock_browser_direct",
            return_value={"ok": True, "via": "schtasks_it_nowait"},
        ) as ens:
            out = kick_partyrock_browser(url="https://partyrock.example.test/")
        self.assertTrue(out["ok"])
        self.assertFalse(ens.call_args.kwargs["wait_for_cdp"])
        self.assertEqual(ens.call_args.kwargs["wait_s"], 0.0)

    def test_launch_returns_already_running_without_powershell(self) -> None:
        with mock.patch("chrome_for_testing.cdp_port_open", return_value=True), \
             mock.patch("chrome_for_testing.subprocess") as sp:
            out = launch_partyrock_interactive_windows(url="https://partyrock.aws/")
        self.assertEqual(out["via"], "already_running")
        sp.run.assert_not_called()
        sp.Popen.assert_not_called()

    def test_launch_cmd_uses_noschtask(self) -> None:
        ps1 = Path("scripts/open_partyrock_windows.ps1")
        with mock.patch("chrome_for_testing.cdp_port_open", return_value=False), \
             mock.patch("chrome_for_testing.open_partyrock_windows_ps1", return_value=ps1), \
             mock.patch("chrome_for_testing.is_wsl", return_value=False), \
             mock.patch("chrome_for_testing.subprocess.Popen") as popen:
            out = launch_partyrock_interactive_windows(
                url="https://partyrock.aws/", wait_for_cdp=False
            )
        self.assertTrue(out["ok"])
        cmd = popen.call_args[0][0]
        self.assertIn("-NoSchTask", cmd)
        self.assertIn("-NoWait", cmd)


class ResolveCftTests(unittest.TestCase):
    def test_resolve_cft_finds_playwright_cache(self):
        cft = resolve_chrome_for_testing()
        if cft is None:
            self.skipTest("Playwright Chrome for Testing not installed on this machine")
        self.assertTrue(cft.is_file())
        self.assertTrue(
            "Chrome for Testing" in str(cft) or "Chromium" in str(cft)
        )
        self.assertFalse(is_daily_google_chrome(cft))

    def test_resolve_cft_prefers_highest_revision_not_mtime(self):
        """Regression: newer-mtime older chromium-* must not beat higher revision."""
        cft = resolve_chrome_for_testing()
        if cft is None:
            self.skipTest("Playwright Chrome for Testing not installed")
        cache = Path.home() / "Library" / "Caches" / "ms-playwright"
        if not cache.is_dir():
            self.skipTest("no ms-playwright cache")
        revs = []
        for p in cache.glob(
            "chromium-*/chrome-mac-*/Google Chrome for Testing.app/Contents/MacOS/"
            "Google Chrome for Testing"
        ):
            if p.is_file():
                revs.append(playwright_chromium_revision(p))
        if len(revs) < 2:
            self.skipTest("need >=2 chromium revisions to compare")
        self.assertEqual(
            playwright_chromium_revision(cft),
            max(revs),
            f"expected highest revision {max(revs)}, got {cft}",
        )


if __name__ == "__main__":
    unittest.main()
