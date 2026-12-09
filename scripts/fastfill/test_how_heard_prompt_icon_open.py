"""Gartner 112849: HH typeahead multiselect opens only via the scoped list icon.

Input click => aria-expanded=true but zero rows (options_dump parents=[] leaves=[]).
Units only — fake page, no Chrome, dummy data.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import verified_select as vs  # noqa: E402


class _Loc:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    @property
    def first(self):
        return self

    async def count(self):
        return 1 if self.page.icon_present and "promptIcon" in self.sel else 0

    async def is_visible(self, timeout=0):
        return True

    async def click(self, timeout=0, force=False):
        self.page.sel_clicked.append(self.sel)
        self.page.icon_clicks += 1
        self.page.open = True


class _Page:
    def __init__(self, icon_present=True):
        self.icon_present = icon_present
        self.icon_clicks = 0
        self.sel_clicked: list[str] = []
        self.open = False

    def locator(self, sel):
        return _Loc(self, sel)

    async def wait_for_timeout(self, ms):
        return None


def _run(coro):
    return asyncio.run(coro)


def test_icon_selector_is_scoped_to_how_heard_only() -> None:
    for part in vs._HOW_HEARD_PROMPT_ICON_SEL.split(","):
        assert "formField-" in part, part
        assert any(k in part for k in ("source", "how_heard", "howDidYouHear", "candidateSource"))


def test_empty_open_clicks_scoped_icon_then_returns_parents(monkeypatch) -> None:
    page = _Page()

    async def fake_list(p, max_n=40):
        if p.open:
            return [{"text": "Social Media", "is_category": True}]
        return []

    async def fake_nudge(*a, **k):
        return None

    monkeypatch.setattr(vs, "_list_how_heard_options", fake_list)
    monkeypatch.setattr(vs, "nudge_listbox_after_type", fake_nudge)
    opts = _run(
        vs._wait_for_how_heard_options(
            page, filter_input=object(), timeout_ms=240, wait_ms=240
        )
    )
    assert [o["text"] for o in opts] == ["Social Media"]
    assert page.icon_clicks == 1
    assert "formField-" in page.sel_clicked[0]


def test_options_already_visible_never_clicks_icon(monkeypatch) -> None:
    page = _Page()

    async def fake_list(p, max_n=40):
        return [{"text": "LinkedIn", "is_category": False}]

    monkeypatch.setattr(vs, "_list_how_heard_options", fake_list)
    opts = _run(vs._wait_for_how_heard_options(page, timeout_ms=240, wait_ms=240))
    assert opts and page.icon_clicks == 0


def test_no_icon_present_stays_empty_without_crash(monkeypatch) -> None:
    page = _Page(icon_present=False)

    async def fake_list(p, max_n=40):
        return []

    monkeypatch.setattr(vs, "_list_how_heard_options", fake_list)
    opts = _run(vs._wait_for_how_heard_options(page, timeout_ms=240, wait_ms=240))
    assert opts == [] and page.icon_clicks == 0
