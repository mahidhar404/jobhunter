#!/usr/bin/env python3
"""PartyRock UI helpers: aria Play App, overlay dismiss, no Whiskers thrash."""

from pathlib import Path

import tailor_resume as tr

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "tailor_resume.py").read_text(encoding="utf-8")


def test_play_uses_accessible_name_not_has_text() -> None:
    assert "get_by_role(\"button\", name=\"Play App\")" in SRC
    assert "button[aria-label='Play App']" in SRC
    # Old has-text locator misses empty-text aria-only Play control.
    assert "button:has-text('Play App')" not in SRC


def test_pause_detection_uses_accessible_name() -> None:
    assert "name=\"Pause\"" in SRC or "aria-label='Pause'" in SRC
    assert "button:has-text('Pause')" not in SRC


def test_dismiss_overlays_targets_cookie_accept_and_whiskers() -> None:
    assert "awsccc-cb-btn-accept" in SRC
    assert "Accept all cookies" in SRC
    assert "Hello. I'm Whiskers" in SRC
    assert "dismiss_partyrock_overlays" in SRC
    # Interaction path uses helper, not bare Dismiss click.
    main = SRC.split("def main", 1)[1]
    assert "dismiss_partyrock_overlays(page)" in main
    assert "button:has-text('Dismiss')" not in main


def test_retry_play_after_overlay_clear() -> None:
    assert "dismissing overlays and" in SRC
    assert "retrying click once" in SRC


def test_helpers_exported() -> None:
    assert callable(tr.dismiss_partyrock_overlays)
    assert callable(tr.play_app_control)
    assert callable(tr.pause_app_started)
    assert callable(tr.ensure_desktop_viewport)
    assert callable(tr.find_jd_box)
    assert callable(tr.wait_for_partyrock_ui)
    assert callable(tr.wait_for_cdp_http)
    assert callable(tr.sanitize_titlesec_corruption)


def test_paste_play_marker_and_no_fixed_ready_wait() -> None:
    assert "PASTE_PLAY_STARTED" in SRC
    assert "wait_for_partyrock_ui(page)" in SRC
    assert "page.wait_for_timeout(2000)" not in SRC.split("def main", 1)[1]


if __name__ == "__main__":
    test_play_uses_accessible_name_not_has_text()
    test_pause_detection_uses_accessible_name()
    test_dismiss_overlays_targets_cookie_accept_and_whiskers()
    test_retry_play_after_overlay_clear()
    test_helpers_exported()
    test_paste_play_marker_and_no_fixed_ready_wait()
    print("OK test_tailor_resume_partyrock_ui")
