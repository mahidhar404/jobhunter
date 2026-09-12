#!/usr/bin/env python3
"""Tests for scripts/ensure_ui_browser_app.py."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ensure_ui_browser_app as euba  # noqa: E402
from chrome_for_testing import resolve_chrome_for_testing  # noqa: E402


def test_launcher_wires_lsui_browser() -> None:
    launcher = (ROOT / "dashboard" / "launch_dashboard.sh").read_text()
    assert "ui_browser_lsui_enabled" in launcher
    assert "patch_ui_browser_lsui" in launcher
    assert "ensure_ui_browser_app.py" in launcher
    assert "dashboard/.ui_browser" in euba.UI_BROWSER_DIR.as_posix()


def test_ensure_ui_browser_sets_lsui_element() -> None:
    if sys.platform != "darwin":
        return
    src = resolve_chrome_for_testing()
    assert src is not None, "Playwright CfT required for this test"
    dest_bin = euba.ensure_ui_browser_app(src)
    assert dest_bin.is_file()
    assert ".ui_browser" in dest_bin.as_posix()
    plist = dest_bin.parent.parent / "Info.plist"
    import plistlib

    with plist.open("rb") as fh:
        data = plistlib.load(fh)
    assert data.get("LSUIElement") is True
    # Second call is a no-op rebuild when stamp matches.
    again = euba.ensure_ui_browser_app(src)
    assert again == dest_bin


if __name__ == "__main__":
    test_launcher_wires_lsui_browser()
    test_ensure_ui_browser_sets_lsui_element()
    print("ok")
