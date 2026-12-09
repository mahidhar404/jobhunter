"""Lever entry + fill-context: blank iframe demotion and apply boost (no Playwright)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from button_map import FINAL, classify_button
from fast_fill import (
    PORTFOLIO,
    classify_controls,
    lever_apply_destination,
    lever_boost_entry_controls,
    lever_continue_fill_under_captcha,
    lever_demote_blank_fill_target,
    lever_pack_allows_repeat_type,
    pick_click_candidates,
)


class _FakeCtx:
    def __init__(self, url: str) -> None:
        self.url = url


class _FakePage:
    def __init__(self, url: str) -> None:
        self.url = url


def test_lever_apply_destination_appends_apply() -> None:
    posting = "https://jobs.lever.co/Grid/835ebab1-aa70-44da-be98-2329b32eba4c"
    assert lever_apply_destination(posting) == posting + "/apply"
    assert lever_apply_destination(posting + "/apply") is None
    assert lever_apply_destination("https://jobs.ashbyhq.com/acme/job") is None


def test_lever_demote_blank_frame_to_main_page() -> None:
    page = _FakePage(
        "https://jobs.lever.co/utilityglobal/ba22d077-faeb-4665-8b49-a178a66c9021"
    )
    blank = _FakeCtx("about:blank")
    assert lever_demote_blank_fill_target(page, blank) is page
    assert lever_demote_blank_fill_target(page, page) is page


def test_lever_boost_unknown_apply_to_entry_and_clickable() -> None:
    raw = [
        {
            "tag": "a",
            "text": "Apply to Utility Global",
            "type": "",
            "aria_label": "",
            "href": "",
            "role": "",
        }
    ]
    classified = classify_controls(raw)
    assert classified[0]["kind"] == "UNKNOWN"
    boosted = lever_boost_entry_controls(classified)
    assert boosted[0]["kind"] == "ENTRY"
    assert boosted[0]["gate_ok"] is True
    cands = pick_click_candidates(boosted, allow_advance=True)
    assert cands and cands[0]["text"] == "Apply to Utility Global"


def test_submit_refused_not_boosted_to_entry() -> None:
    raw = [
        {
            "tag": "button",
            "text": "Submit application",
            "type": "submit",
            "aria_label": "",
            "href": "",
            "role": "",
        }
    ]
    classified = classify_controls(raw)
    assert classify_button("Submit application") == FINAL
    boosted = lever_boost_entry_controls(classified)
    assert boosted[0]["kind"] == FINAL
    cands = pick_click_candidates(boosted, allow_advance=True)
    assert cands == []


def test_lever_captcha_does_not_abort_fill() -> None:
    assert lever_continue_fill_under_captcha("lever", "captcha") is True
    assert lever_continue_fill_under_captcha("lever", "hcaptcha") is True
    assert lever_continue_fill_under_captcha("lever", "cloudflare") is False
    assert lever_continue_fill_under_captcha("greenhouse", "captcha") is False
    assert lever_continue_fill_under_captcha("workday", "captcha") is False


def test_lever_pack_repeats_portfolio_for_other_url() -> None:
    assert lever_pack_allows_repeat_type("lever", PORTFOLIO) is True
    assert lever_pack_allows_repeat_type("lever", "EMAIL") is False
    assert lever_pack_allows_repeat_type("greenhouse", PORTFOLIO) is False


def test_non_lever_host_keeps_blank_frame() -> None:
    page = _FakePage("https://boards.greenhouse.io/example/jobs/1")
    blank = _FakeCtx("about:blank")
    assert lever_demote_blank_fill_target(page, blank) is blank
