"""Gartner gartner_hh_1793345922: options_dump parents=[] leaves=[].

The How Heard control read ``Expanded`` and painted no promptOption rows.
The list icon is not ``promptIcon`` / ``promptSearchButton``. A scoped
fallback must open it. Fake page only — no Chrome.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import verified_select as vs  # noqa: E402


class _Loc:
    def __init__(self, page, sel: str):
        self.page = page
        self.sel = sel

    @property
    def first(self):
        return self

    async def count(self):
        # Gartner list glyph is multiSelectPromptIcon / wd-icon-prompts,
        # not promptIcon. The combined selector must name that glyph.
        hit = "multiSelectPromptIcon" in self.sel or "wd-icon-prompts" in self.sel
        return 1 if self.page.icon_present and hit else 0

    async def is_visible(self, timeout=0):
        return await self.count() > 0

    async def click(self, timeout=0, force=False):
        self.page.icon_clicks += 1
        self.page.open = True


class _Page:
    def __init__(self):
        self.icon_present = True
        self.icon_clicks = 0
        self.open = False

    def locator(self, sel):
        return _Loc(self, sel)

    async def wait_for_timeout(self, ms):
        return None


def _run(coro):
    return asyncio.run(coro)


def test_empty_gartner_dump_clicks_non_prompt_icon(monkeypatch) -> None:
    """parents=[] leaves=[] until the scoped list icon is clicked."""
    page = _Page()

    async def fake_list(p, max_n=40):
        if p.open:
            return [
                {"text": "Job Board", "is_category": True},
                {"text": "Social Media", "is_category": True},
            ]
        return []

    async def fake_nudge(*_a, **_k):
        return None

    monkeypatch.setattr(vs, "_list_how_heard_options", fake_list)
    monkeypatch.setattr(vs, "nudge_listbox_after_type", fake_nudge)
    opts = _run(
        vs._wait_for_how_heard_options(
            page, filter_input=object(), timeout_ms=240, wait_ms=240
        )
    )
    texts = [o["text"] for o in opts]
    parents = [t for t in texts if t in {"Job Board", "Social Media"}]
    assert parents, texts
    assert page.icon_clicks == 1
    assert "formField-" in vs._HOW_HEARD_PROMPT_ICON_SEL


def test_structural_scan_names_moniker_popup() -> None:
    src = (ROOT / "verified_select.py").read_text(encoding="utf-8")
    start = src.index("async def _list_how_heard_options_structural")
    end = src.index("WIDGET_OPEN_WAIT_MS = ", start)
    block = src[start:end]
    assert "monikerPrompt" in block
    assert "multiSelectPromptIcon" in vs._HOW_HEARD_PROMPT_ICON_SEL
