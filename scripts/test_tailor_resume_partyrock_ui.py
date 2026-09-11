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
    assert callable(tr.paste_job_description)
    assert callable(tr.pick_jd_input_candidate)
    assert callable(tr.jd_value_is_empty)
    assert callable(tr.find_latex_code)
    assert callable(tr.pick_latex_candidate)
    assert callable(tr.wait_for_partyrock_ready)


def test_extract_finds_v3_text_widget_without_code_tag() -> None:
    """v3 may emit LaTeX in a text/pre widget; Testing used <code> only."""
    stub = "1\\documentclass{article}"
    complete = (
        "\\documentclass[11pt]{article}\n"
        "\\begin{document}\n"
        "Test Dummy\n"
        "\\end{document}"
    )
    jd_only = "Role Title: Dummy\nJob Description:\nBuild production ML systems."
    assert tr.pick_latex_candidate([jd_only]) is None
    assert tr.pick_latex_candidate([jd_only, stub, complete]) == complete
    assert "documentclass" in tr.pick_latex_candidate([stub])


def test_extract_js_scans_pre_and_widget_cards() -> None:
    assert "widget-card" in tr._FIND_LATEX_CANDIDATES_JS
    assert "textarea" in tr._FIND_LATEX_CANDIDATES_JS
    assert "monaco-editor" in tr._FIND_LATEX_CANDIDATES_JS
    assert "documentclass" in tr._FIND_LATEX_CANDIDATES_JS
    assert "locator(\"code\")" in SRC  # fallback still present
    assert "wait_for_partyrock_ready" in SRC
    assert "attached page url=" in SRC
    assert "waiting for LaTeX in v3/Testing widgets" in SRC
    assert "ignoring leftover LaTeX on reused tab" in SRC
    assert "latex_text != leftover_latex" in SRC


# Screenshot 2026-09-09 12:44: Whiskers sidebar + empty "job description" widget
# (placeholder with leading arrow) + empty "final latex resume".
V3_SCREENSHOT_NODES = [
    {
        "id": "whiskers-chat",
        "widget_title": "",
        "in_whiskers": True,
        "placeholder": "",
        "value": "",
        "tag": "textarea",
    },
    {
        "id": "jd-widget",
        "widget_title": "job description",
        "in_whiskers": False,
        "placeholder": (
            "→ Paste the complete job description here "
            "(include all requirements, responsibilities, and qualifications)"
        ),
        "value": "",
        "tag": "textarea",
    },
    {
        "id": "latex-widget",
        "widget_title": "final latex resume",
        "in_whiskers": False,
        "placeholder": "",
        "value": "Fill in [job description] to generate content.",
        "tag": "pre",
    },
]


def test_pick_jd_skips_whiskers_and_uses_job_description_widget() -> None:
    picked = tr.pick_jd_input_candidate(V3_SCREENSHOT_NODES)
    assert picked is not None
    assert picked["id"] == "jd-widget"
    assert picked["widget_title"] == "job description"
    assert picked["in_whiskers"] is False


def test_placeholder_arrow_text_counts_as_empty_not_filled() -> None:
    arrow = (
        "→ Paste the complete job description here "
        "(include all requirements, responsibilities, and qualifications)"
    )
    assert tr.jd_value_is_empty("")
    assert tr.jd_value_is_empty(arrow)
    assert tr.jd_value_is_empty("Paste the complete job description here")
    assert not tr.jd_value_is_empty(
        "Role Title: Dummy\nCompany: Fixture\nLocation: Remote\n\n"
        "Job Description:\nBuild production ML systems."
    )


def test_paste_js_targets_named_widget_and_fires_input_events() -> None:
    js = tr._PASTE_JD_JS
    assert "job description" in js.lower()
    assert "whiskers" in js.lower()
    assert "InputEvent" in js
    assert "insertFromPaste" in js
    assert "HTMLTextAreaElement" in js
    assert "data-jh-jd-target" in tr._MARK_JD_INPUT_JS
    assert "Hello. I'm Whiskers" in tr._MARK_JD_INPUT_JS


def test_extract_js_prefers_final_latex_resume_widget() -> None:
    js = tr._FIND_LATEX_CANDIDATES_JS.lower()
    assert "final latex resume" in js
    latex = (
        "\\documentclass[11pt]{article}\n"
        "\\begin{document}\nDummy\n\\end{document}"
    )
    assert tr.pick_latex_candidate(
        ["Fill in [job description] to generate content.", latex]
    ) == latex


def test_main_pastes_via_widget_helper_not_generic_textarea() -> None:
    main = SRC.split("def main", 1)[1]
    assert "paste_job_description" in main
    assert "wait_cdp_ready" in main
    assert "final latex resume" in SRC.lower()


if __name__ == "__main__":
    test_play_uses_accessible_name_not_has_text()
    test_pause_detection_uses_accessible_name()
    test_dismiss_overlays_targets_cookie_accept_and_whiskers()
    test_retry_play_after_overlay_clear()
    test_helpers_exported()
    test_extract_finds_v3_text_widget_without_code_tag()
    test_extract_js_scans_pre_and_widget_cards()
    test_pick_jd_skips_whiskers_and_uses_job_description_widget()
    test_placeholder_arrow_text_counts_as_empty_not_filled()
    test_paste_js_targets_named_widget_and_fires_input_events()
    test_extract_js_prefers_final_latex_resume_widget()
    test_main_pastes_via_widget_helper_not_generic_textarea()
    print("OK test_tailor_resume_partyrock_ui")
