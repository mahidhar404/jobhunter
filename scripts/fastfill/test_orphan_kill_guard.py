"""Racing headed launches must not SIGTERM peer fill Chrome (LEAD_ORCH 2026-10-29)."""
from __future__ import annotations

import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fast_fill  # noqa: E402


def _fake_snapshot(rows=None, boom=False):
    mod = types.ModuleType("jobhunter.platform.process")

    def process_snapshot(*, fresh=False):
        if boom:
            raise RuntimeError("cim down")
        return rows or []

    mod.process_snapshot = process_snapshot
    return mod


def _install(monkeypatch, mod):
    monkeypatch.setitem(sys.modules, "jobhunter.platform.process", mod)
    monkeypatch.setattr(fast_fill.sys, "platform", "win32")
    import captcha_pause

    monkeypatch.setattr(captcha_pause, "captcha_waiting_marker_active", lambda: False)


def test_empty_snapshot_is_treated_as_active(monkeypatch):
    _install(monkeypatch, _fake_snapshot(rows=[]))
    assert fast_fill.fill_hold_or_captcha_active() is True


def test_snapshot_error_is_treated_as_active(monkeypatch):
    _install(monkeypatch, _fake_snapshot(boom=True))
    assert fast_fill.fill_hold_or_captcha_active() is True


def test_peer_fast_fill_detected(monkeypatch):
    _install(monkeypatch, _fake_snapshot(rows=[(999999, "python fast_fill.py https://x")]))
    assert fast_fill.fill_hold_or_captcha_active() is True


def test_windows_orphan_kill_is_opt_in(monkeypatch):
    # Even if no fill is "active", Windows must not kill unless opted in.
    monkeypatch.setattr(fast_fill, "fill_hold_or_captcha_active", lambda: False)
    monkeypatch.setattr(fast_fill.sys, "platform", "win32")
    monkeypatch.delenv("FASTFILL_KILL_ORPHAN_CHROME", raising=False)
    called = []
    monkeypatch.setattr(fast_fill, "count_chrome_for_testing_mains", lambda **k: [1, 2])
    monkeypatch.setattr(fast_fill, "kill_excess_chrome_mains", lambda **k: called.append(1) or [1, 2])
    assert fast_fill.kill_orphan_chrome_mains() == []
    assert not called
    monkeypatch.setenv("FASTFILL_KILL_ORPHAN_CHROME", "1")
    assert fast_fill.kill_orphan_chrome_mains() == [1, 2]


def test_orphan_kill_skips_when_fill_is_active(monkeypatch):
    monkeypatch.setattr(fast_fill, "fill_hold_or_captcha_active", lambda: True)
    monkeypatch.setattr(fast_fill.sys, "platform", "win32")
    monkeypatch.setenv("FASTFILL_KILL_ORPHAN_CHROME", "1")
    called = []
    monkeypatch.setattr(fast_fill, "count_chrome_for_testing_mains", lambda **k: [10, 11])
    monkeypatch.setattr(
        fast_fill, "kill_excess_chrome_mains", lambda **k: called.append(1) or [10, 11]
    )
    assert fast_fill.kill_orphan_chrome_mains() == []
    assert not called


def test_orphan_kill_no_mains_noop(monkeypatch):
    monkeypatch.setattr(fast_fill, "fill_hold_or_captcha_active", lambda: False)
    monkeypatch.setattr(fast_fill.sys, "platform", "linux")
    called = []
    monkeypatch.setattr(fast_fill, "count_chrome_for_testing_mains", lambda **k: [])
    monkeypatch.setattr(
        fast_fill, "kill_excess_chrome_mains", lambda **k: called.append(1) or [99]
    )
    assert fast_fill.kill_orphan_chrome_mains() == []
    assert not called
