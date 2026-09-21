#!/usr/bin/env python3
"""PartyRock UI helpers: aria Play App, overlay dismiss, stale-tab refresh.

Live Ultron-Resume-v3 (production): Play App is often aria-label / role with
empty visible text. A reused CDP tab can paint the JD box and still miss Play
(Pause leftover / overlay / SPA). See scripts/fixtures/partyrock_play_app.html.
"""

from pathlib import Path
from unittest import mock

import tailor_resume as tr

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "tailor_resume.py").read_text(encoding="utf-8")
FIXTURE = ROOT / "scripts" / "fixtures" / "partyrock_play_app.html"


class _Loc:
    def __init__(self, n: int = 0, *, visible: bool = True):
        self._n = n
        self._visible = visible
        self.first = self

    def count(self) -> int:
        return self._n

    def nth(self, _i: int):
        return self

    def is_visible(self) -> bool:
        return self._visible


class _Page:
    """Minimal Playwright-like page for play_app_control discovery."""

    def __init__(self, hits: dict[str, _Loc]):
        self.hits = hits
        self.evaluated = False

    def get_by_role(self, role, name=None):
        key = f"role:{role}:{getattr(name, 'pattern', name)}"
        if key in self.hits:
            return self.hits[key]
        if role == "button" and name == "Play App":
            return self.hits.get("exact", _Loc(0))
        return _Loc(0)

    def locator(self, sel: str):
        if "data-jh-play-app" in sel:
            return self.hits.get("marked", _Loc(0))
        if "aria-label" in sel or "title" in sel:
            return self.hits.get("aria", _Loc(0))
        return _Loc(0)

    def evaluate(self, _script):
        self.evaluated = True
        return bool(self.hits.get("dom"))


def test_play_uses_accessible_name_not_has_text() -> None:
    assert "get_by_role(\"button\", name=\"Play App\")" in SRC
    assert "button[aria-label='Play App']" in SRC
    assert "[role='button'][aria-label='Play App']" in SRC
    # Old has-text locator misses empty-text aria-only Play control.
    assert "button:has-text('Play App')" not in SRC
    assert "play(\\s*app)?" in SRC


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
    assert "dismiss_partyrock_overlays(page)" in main or "paste_jd_and_resolve_play" in main
    assert "button:has-text('Dismiss')" not in main


def test_retry_play_after_overlay_clear() -> None:
    assert "dismissing overlays and" in SRC
    assert "retrying click once" in SRC


def test_helpers_exported() -> None:
    assert callable(tr.dismiss_partyrock_overlays)
    assert callable(tr.play_app_control)
    assert callable(tr.play_control_present)
    assert callable(tr.reused_tab_missing_play)
    assert callable(tr.paste_jd_and_resolve_play)
    assert callable(tr.open_fresh_partyrock_tab)
    assert callable(tr.pause_app_started)
    assert callable(tr.ensure_desktop_viewport)
    assert callable(tr.find_jd_box)
    assert callable(tr.wait_for_partyrock_ui)
    assert callable(tr.wait_for_cdp_http)
    assert callable(tr.sanitize_titlesec_corruption)
    assert callable(tr.partyrock_page_blocker)


def test_partyrock_page_blocker_detects_flow_not_found() -> None:
    page = mock.MagicMock()
    page.locator.return_value.inner_text.return_value = (
        "Error 404, Flow not found\n\nThe Flow you are trying to open does not exist."
    )
    msg = tr.partyrock_page_blocker(page)
    assert msg is not None
    assert "Flow not found" in msg


def test_partyrock_page_blocker_none_when_jd_ready() -> None:
    page = mock.MagicMock()
    page.locator.return_value.inner_text.return_value = (
        "Paste the complete job description here\nPlay App"
    )
    assert tr.partyrock_page_blocker(page) is None


def test_paste_play_marker_and_no_fixed_ready_wait() -> None:
    assert "PASTE_PLAY_STARTED" in SRC
    assert "wait_for_partyrock_ui" in SRC
    assert "page.wait_for_timeout(2000)" not in SRC.split("def main", 1)[1]
    assert "paste_jd_and_resolve_play" in SRC
    assert "opening a fresh PartyRock app tab" in SRC
    assert "reloading PartyRock app URL" in SRC
    assert "force_new=True" in SRC


def test_live_play_fixture_documents_aria_role_overlay_stale() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    assert "aria-label=\"Play App\"" in html
    assert "role=\"button\"" in html
    assert "awsccc-cb-btn-accept" in html
    assert "aria-label=\"Pause\"" in html
    assert "Paste the complete job description here" in html
    assert "stale reused" in html.lower() or "Stale reused" in html


def test_play_app_control_finds_exact_role_name() -> None:
    page = _Page({"exact": _Loc(1)})
    got = tr.play_app_control(page)
    assert got is page.hits["exact"]


def test_play_app_control_falls_back_to_aria_selector() -> None:
    page = _Page({"exact": _Loc(0), "aria": _Loc(1)})
    got = tr.play_app_control(page)
    assert got is page.hits["aria"]


def test_play_app_control_marks_dom_when_locators_miss() -> None:
    page = _Page({"exact": _Loc(0), "aria": _Loc(0), "dom": True, "marked": _Loc(1)})
    got = tr.play_app_control(page)
    assert page.evaluated is True
    assert got is page.hits["marked"]


def test_reused_tab_missing_play_true_when_stale() -> None:
    page = mock.MagicMock()
    with mock.patch.object(tr, "play_control_present", return_value=False):
        assert tr.reused_tab_missing_play(page, reused=True) is True
        assert tr.reused_tab_missing_play(page, reused=False) is False
    with mock.patch.object(tr, "play_control_present", return_value=True):
        assert tr.reused_tab_missing_play(page, reused=True) is False


def test_find_latex_code_scores_paragraph_resume_over_bypass_rules() -> None:
    """PartyRock may emit LaTeX as <p> chunks with zero <code> nodes."""
    resume = (
        "\\documentclass[11pt,letterpaper]{article}\n"
        "\\begin{document}\nDummy\n\\end{document}\n"
    )
    rules = (
        "LATEX PREAMBLE & PARTYROCK BYPASS RULES\n"
        "\\documentclass((11pt,letterpaper)){article}\n"
        "\\end{document}\n"
    )
    assert tr._score_latex_candidate(resume) > 0
    assert tr._score_latex_candidate(rules) < 0

    class _EmptyLoc:
        def all(self):
            return []

    class _Page:
        def locator(self, _sel: str):
            return _EmptyLoc()

        def evaluate(self, _script: str):
            return [rules, resume]

    got = tr.find_latex_code(_Page())
    assert got == resume


def test_paste_jd_then_play_fills_at_earliest_interactive() -> None:
    page = mock.MagicMock()
    box = mock.MagicMock()
    box.count.return_value = 1
    play = mock.MagicMock()
    play.count.return_value = 1
    with mock.patch.object(tr, "wait_for_partyrock_ui", return_value=box), mock.patch.object(
        tr, "dismiss_partyrock_overlays"
    ) as dismiss, mock.patch.object(tr, "ensure_desktop_viewport"), mock.patch.object(
        tr, "play_app_control", return_value=play
    ):
        got_box, got_play = tr.paste_jd_and_resolve_play(page, "DUMMY JD")
    assert got_box is box
    assert got_play is play
    box.fill.assert_called_once_with("DUMMY JD")
    dismiss.assert_called()


if __name__ == "__main__":
    test_play_uses_accessible_name_not_has_text()
    test_pause_detection_uses_accessible_name()
    test_dismiss_overlays_targets_cookie_accept_and_whiskers()
    test_retry_play_after_overlay_clear()
    test_helpers_exported()
    test_paste_play_marker_and_no_fixed_ready_wait()
    test_live_play_fixture_documents_aria_role_overlay_stale()
    test_play_app_control_finds_exact_role_name()
    test_play_app_control_falls_back_to_aria_selector()
    test_play_app_control_marks_dom_when_locators_miss()
    test_reused_tab_missing_play_true_when_stale()
    test_find_latex_code_scores_paragraph_resume_over_bypass_rules()
    test_paste_jd_then_play_fills_at_earliest_interactive()
    print("OK test_tailor_resume_partyrock_ui")
