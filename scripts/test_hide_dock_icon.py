#!/usr/bin/env python3
"""Tests for scripts/hide_dock_icon.py."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import hide_dock_icon as hdi  # noqa: E402


def test_hide_pid_rejects_invalid() -> None:
    assert hdi.hide_pid_from_dock(0) is False
    assert hdi.hide_pid_from_dock(-1) is False


def test_hide_pid_non_darwin_noop() -> None:
    if sys.platform == "darwin":
        return
    assert hdi.hide_pid_from_dock(4242) is False


def test_hide_pid_darwin_roundtrip() -> None:
    if sys.platform != "darwin":
        return
    pid = os.getpid()
    assert hdi.hide_pid_from_dock(pid) is True
    # Restore foreground so test runners keep a normal Dock policy if any.
    from ctypes import Structure, c_int, c_uint, byref
    import ctypes

    class ProcessSerialNumber(Structure):
        _fields_ = [("highLongOfPSN", c_uint), ("lowLongOfPSN", c_uint)]

    lib = ctypes.CDLL(
        "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
    )
    psn = ProcessSerialNumber()
    assert lib.GetProcessForPID(pid, byref(psn)) == 0
    assert lib.TransformProcessType(byref(psn), 1) == 0  # foreground


def test_launcher_wires_hide_helper() -> None:
    launcher = (ROOT / "dashboard" / "launch_dashboard.sh").read_text()
    assert "hide_dashboard_ui_dock_icon" in launcher
    assert "hide_dock_icon.py" in launcher
    assert "ui_browser_lsui_enabled" in launcher
    open_chunk = launcher.split("open_dashboard_ui() {", 1)[1].split("\n}\n", 1)[0]
    assert "hide_dashboard_ui_dock_icon" in open_chunk
    assert "DASHBOARD_UI_OPENED=1" in open_chunk
    focus_chunk = launcher.split("focus_dashboard_ui() {", 1)[1].split("\n}\n", 1)[0]
    assert "hide_dashboard_ui_dock_icon" in focus_chunk
    hide_chunk = launcher.split("hide_dashboard_ui_dock_icon() {", 1)[1].split("\n}\n", 1)[0]
    assert "--retry" in hide_chunk


if __name__ == "__main__":
    test_hide_pid_rejects_invalid()
    test_hide_pid_non_darwin_noop()
    test_hide_pid_darwin_roundtrip()
    test_launcher_wires_hide_helper()
    print("ok")
