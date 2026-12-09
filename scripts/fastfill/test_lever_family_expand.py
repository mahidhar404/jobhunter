"""Lever widget family expand: scan hardening + gh_select how-heard + EEO radios.

Dummy/fixture only. No live ATS URLs. No network.
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from field_map import GENDER, HOW_HEARD, LGBTQIA, PRONOUNS, SPONSORSHIP, WORK_AUTH
from lever_widgets import (
    _LEVER_SCAN_JS,
    classify_lever_question,
    pick_eeo_radio_option,
    pick_radio_option,
    radio_already_matches_desired,
)

class _FakeLocator:
    def __init__(self, page: "_FakePage", selector: str) -> None:
        self._page = page
        self._selector = selector

    @property
    def first(self) -> "_FakeLocator":
        return self

    async def count(self) -> int:
        return 1

    async def scroll_into_view_if_needed(self, **_: Any) -> None:
        return None

    async def input_value(self, **_: Any) -> str:
        return self._page._values.get(self._selector, "")

    async def fill(self, value: str, **_: Any) -> None:
        self._page._values[self._selector] = value

    async def get_attribute(self, name: str) -> str | None:
        if name == "id" and "value='Male'" in self._selector:
            return "g-m"
        return None

    async def is_checked(self) -> bool:
        return self._page._checked.get(self._selector, False)

    async def check(self, **_: Any) -> None:
        self._page._checked[self._selector] = True

    async def click(self, **_: Any) -> None:
        self._page._checked[self._selector] = True

    def locator(self, xpath: str) -> "_FakeLocator":
        return self

    def filter(self, **_: Any) -> "_FakeLocator":
        return self


class _FakePage:
    def __init__(self, scan_rows: list[dict]) -> None:
        self._scan_rows = scan_rows
        self._checked: dict[str, bool] = {}
        self._values: dict[str, str] = {}

    async def evaluate(self, _js: str, *_args: Any) -> Any:
        return list(self._scan_rows)

    def locator(self, selector: str) -> _FakeLocator:
        return _FakeLocator(self, selector)


def test_classify_lgbtqia_and_how_heard() -> None:
    assert (
        classify_lever_question("Do you identify as part of the LGBTQIA+ community?")
        == LGBTQIA
    )
    assert classify_lever_question("How did you first hear about us?") == HOW_HEARD
    assert classify_lever_question("Pronouns", name="cards[pronouns]") == PRONOUNS


def test_pick_gender_male_not_female() -> None:
    opts = [
        {"label": "Female", "value": "Female"},
        {"label": "Male", "value": "Male"},
        {"label": "Non-binary", "value": "Non-binary"},
    ]
    pick = pick_eeo_radio_option(GENDER, "Male", opts)
    assert pick and pick["value"] == "Male"


def test_sponsorship_no_rejects_yes_require() -> None:
    pick = pick_radio_option(
        SPONSORSHIP,
        "No",
        [{"label": "Yes, I will require sponsorship", "value": "Yes"}],
    )
    assert pick is None


def test_radio_polarity_guard() -> None:
    wrong = [
        {"label": "Yes", "value": "Yes", "checked": True},
        {"label": "No", "value": "No", "checked": False},
    ]
    assert radio_already_matches_desired(WORK_AUTH, "Yes", wrong) is True
    assert radio_already_matches_desired(SPONSORSHIP, "No", wrong) is False


def test_lever_scan_js_declares_label_per_section() -> None:
    """Regression: scan must not throw ReferenceError: label is not defined."""
    assert "let label = ''" in _LEVER_SCAN_JS or "let label =" in _LEVER_SCAN_JS
    assert _LEVER_SCAN_JS.count("try {") >= 4
    assert "kind: 'gh_select'" in _LEVER_SCAN_JS
    assert not re.search(r"for \(const name of radioNames\)", _LEVER_SCAN_JS)


def test_fill_lever_widgets_clicks_gender_male_mock() -> None:
    from lever_widgets import fill_lever_widgets

    scan = [
        {
            "kind": "radio",
            "name": "eeo[gender]",
            "label": "Gender",
            "anyChecked": False,
            "options": [
                {"label": "Female", "value": "Female", "checked": False},
                {"label": "Male", "value": "Male", "checked": False},
                {"label": "Non-binary", "value": "Non-binary", "checked": False},
            ],
        }
    ]
    page = _FakePage(scan)

    async def _run() -> None:
        rows = await fill_lever_widgets(page, {GENDER: "Male"})
        assert any(
            r.get("type") == GENDER and r.get("ok") and r.get("verified")
            for r in rows
            if isinstance(r, dict)
        )

    asyncio.run(_run())


def test_fill_lever_widgets_commits_how_heard_mock() -> None:
    from lever_widgets import fill_lever_widgets

    scan = [
        {
            "kind": "gh_select",
            "name": "",
            "label": "How did you hear about this role?",
            "shown": "",
            "placeholderish": True,
        }
    ]
    page = _FakePage(scan)
    gh_result = {
        "ok": True,
        "verified": True,
        "picked": "LinkedIn",
        "shown": "LinkedIn",
        "readback": "LinkedIn",
        "value": "LinkedIn",
        "aliases_tried": ["LinkedIn"],
    }

    async def _run() -> None:
        with patch(
            "gh_select.fill_gh_select",
            AsyncMock(return_value=gh_result),
        ):
            rows = await fill_lever_widgets(page, {HOW_HEARD: "LinkedIn"})
        assert any(
            r.get("type") == HOW_HEARD and r.get("ok") and r.get("verified")
            for r in rows
            if isinstance(r, dict)
        )

    asyncio.run(_run())


def test_lgbtqia_skipped_when_values_missing_mock() -> None:
    from lever_widgets import fill_lever_widgets

    scan = [
        {
            "kind": "radio",
            "name": "lgbt",
            "label": "Do you identify as part of the LGBTQIA+ community?",
            "anyChecked": False,
            "options": [
                {"label": "Yes", "value": "Yes", "checked": False},
                {"label": "No", "value": "No", "checked": False},
            ],
        }
    ]
    page = _FakePage(scan)

    async def _run() -> None:
        rows = await fill_lever_widgets(page, {})
        assert any(
            r.get("reason") == "lgbtqia_no_value" for r in rows if isinstance(r, dict)
        )

    asyncio.run(_run())


def test_work_auth_radio_verified_mock() -> None:
    from lever_widgets import fill_lever_widgets

    scan = [
        {
            "kind": "radio",
            "name": "cards[work_auth]",
            "label": "Are you legally authorized to work in the United States?",
            "anyChecked": False,
            "options": [
                {"label": "Yes", "value": "Yes", "checked": False},
                {"label": "No", "value": "No", "checked": False},
            ],
        }
    ]
    page = _FakePage(scan)

    async def _run() -> None:
        rows = await fill_lever_widgets(page, {WORK_AUTH: "Yes"})
        assert any(
            r.get("type") == WORK_AUTH and r.get("verified")
            for r in rows
            if isinstance(r, dict)
        )

    asyncio.run(_run())


def test_lever_scan_skips_yes_option_as_question_label() -> None:
    """Eval leftover label was exactly 'Yes' from the option's first line."""
    assert "substantiveQuestionLine" in _LEVER_SCAN_JS
    assert ".application-label" in _LEVER_SCAN_JS
    assert "split('\\n')[0]" not in _LEVER_SCAN_JS
    assert "split('\n')[0]" not in _LEVER_SCAN_JS


def test_unclassified_company_url_still_fills() -> None:
    """urls[Other] labeled with the company name does not classify; still fill."""
    from field_map import PORTFOLIO
    from lever_widgets import classify_lever_question, fill_lever_widgets

    label = "Utility Global"
    name = "urls[Other]"
    assert classify_lever_question(label, name=name) is None
    page = _FakePage(
        [
            {
                "kind": "url",
                "name": name,
                "label": label,
                "empty": True,
                "value": "",
            }
        ]
    )

    async def _run() -> None:
        rows = await fill_lever_widgets(
            page, {PORTFOLIO: "https://github.com/test-dummy-account"}
        )
        assert any(
            r.get("type") == PORTFOLIO and r.get("ok") and r.get("verified")
            for r in rows
            if isinstance(r, dict)
        )
        assert any(
            v.startswith("https://github.com/test-dummy-account")
            for v in page._values.values()
        )

    asyncio.run(_run())
