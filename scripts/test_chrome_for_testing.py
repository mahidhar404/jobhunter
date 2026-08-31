#!/usr/bin/env python3
"""Unit tests for scripts/chrome_for_testing.py (CHR2-001)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from chrome_for_testing import (  # noqa: E402
    CFT_QUIET_QUIT_ARGS,
    cft_quiet_quit_env,
    is_daily_google_chrome,
    playwright_chromium_revision,
    resolve_chrome_for_testing,
)


def test_is_daily_google_chrome():
    assert is_daily_google_chrome(
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )
    assert not is_daily_google_chrome(
        "/Users/x/Library/Caches/ms-playwright/chromium-1/chrome-mac-arm64/"
        "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
    )
    assert not is_daily_google_chrome("/Applications/Chromium.app/Contents/MacOS/Chromium")
    assert not is_daily_google_chrome(None)


def test_cft_quiet_quit_args_disable_crash_reporter():
    joined = " ".join(CFT_QUIET_QUIT_ARGS)
    assert "--disable-crash-reporter" in joined
    assert "--disable-breakpad" in joined
    assert "Crashpad" in joined
    env = cft_quiet_quit_env()
    assert env.get("BREAKPAD_DUMP_LOCATION")


def test_launch_cft_without_url_uses_no_startup_window() -> None:
    src = (ROOT / "scripts" / "chrome_for_testing.py").read_text()
    block = src.split("def launch_cft_with_openclaw_profile(", 1)[1].split(
        "\ndef ensure_partyrock_browser_direct", 1
    )[0]
    assert "--no-startup-window" in block
    assert "if url:" in block
    assert "CFT_QUIET_QUIT_ARGS" in block
    assert "cft_quiet_quit_env" in block


def test_playwright_chromium_revision_from_path():
    assert (
        playwright_chromium_revision(
            "/Users/x/Library/Caches/ms-playwright/chromium-1234/chrome-mac-arm64/"
            "Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
        )
        == 1234
    )
    assert playwright_chromium_revision("/Applications/Chromium.app/Contents/MacOS/Chromium") == 0
    assert playwright_chromium_revision(None) == 0


def test_resolve_cft_finds_playwright_cache():
    cft = resolve_chrome_for_testing()
    assert cft is not None, "expected Playwright Chrome for Testing on this machine"
    assert cft.is_file()
    assert "Chrome for Testing" in str(cft) or "Chromium" in str(cft)
    assert not is_daily_google_chrome(cft)


def test_resolve_cft_prefers_highest_revision_not_mtime():
    """Regression: newer-mtime older chromium-* must not beat higher revision."""
    cft = resolve_chrome_for_testing()
    assert cft is not None
    cache = Path.home() / "Library" / "Caches" / "ms-playwright"
    if not cache.is_dir():
        return
    revs = []
    for p in cache.glob(
        "chromium-*/chrome-mac-*/Google Chrome for Testing.app/Contents/MacOS/"
        "Google Chrome for Testing"
    ):
        if p.is_file():
            revs.append(playwright_chromium_revision(p))
    if len(revs) < 2:
        return
    assert playwright_chromium_revision(cft) == max(revs), (
        f"expected highest revision {max(revs)}, got {cft}"
    )


if __name__ == "__main__":
    test_is_daily_google_chrome()
    test_cft_quiet_quit_args_disable_crash_reporter()
    test_launch_cft_without_url_uses_no_startup_window()
    test_playwright_chromium_revision_from_path()
    test_resolve_cft_finds_playwright_cache()
    test_resolve_cft_prefers_highest_revision_not_mtime()
    print("OK test_chrome_for_testing")
