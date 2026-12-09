"""Gartner 112849: HH expanded but ``options_dump`` empty — row discovery.

Rows that are not ``promptOption`` / ``role=option`` (menuitem / treeitem /
plain ``li`` in an ``activeListContainer`` portal) must be discovered
structurally and normalized to ``role=option`` so click/commit paths work.

Unit tests use a fake page (no Chrome). ``@pytest.mark.browser`` fixtures are
opt-in (``--run-browser``) and were NOT run for this change.
Dummy data only; never submits.
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import verified_select as vs  # noqa: E402


def _run(coro):
    return asyncio.run(coro)


class _Scope:
    def __init__(self, sel):
        self.sel = sel


class _Page:
    def __init__(self, found: bool):
        self.found = found
        self.evals: list[str] = []

    def locator(self, sel):
        return _Scope(sel)

    async def evaluate(self, js, *args):
        self.evals.append(js)
        if "removeAttribute" in js:
            return None
        return self.found


def test_structural_noop_when_widget_not_expanded(monkeypatch) -> None:
    async def not_expanded(page):
        return False

    monkeypatch.setattr(vs, "how_heard_widget_expanded", not_expanded)
    calls: list = []

    async def collect(scope, **kw):
        calls.append(kw)

    page = _Page(found=True)
    out = _run(vs._list_how_heard_options_structural(page, collect=collect))
    assert out == [] and calls == [] and page.evals == []


def test_structural_noop_when_no_popup_container(monkeypatch) -> None:
    async def expanded(page):
        return True

    monkeypatch.setattr(vs, "how_heard_widget_expanded", expanded)
    calls: list = []

    async def collect(scope, **kw):
        calls.append(kw)

    page = _Page(found=False)
    _run(vs._list_how_heard_options_structural(page, collect=collect))
    assert calls == []


def test_structural_collects_with_extra_sels_and_cleans_marker(monkeypatch) -> None:
    async def expanded(page):
        return True

    monkeypatch.setattr(vs, "how_heard_widget_expanded", expanded)
    seen: list = []

    async def collect(scope, *, prefer_hh_wrap, sels=None):
        seen.append((scope.sel, prefer_hh_wrap, sels))

    page = _Page(found=True)
    _run(vs._list_how_heard_options_structural(page, collect=collect))
    assert len(seen) == 1
    scope_sel, prefer, sels = seen[0]
    assert "data-jh-hh-struct" in scope_sel
    assert prefer is False
    assert sels == vs._HOW_HEARD_EXTRA_ROW_SELS
    # marker removed afterwards
    assert any("removeAttribute" in js for js in page.evals)


def test_extra_row_sels_cover_gartner_shapes() -> None:
    sels = " ".join(vs._HOW_HEARD_EXTRA_ROW_SELS)
    for needle in ("menuitem", "treeitem", "menuItem", "li"):
        assert needle in sels, needle
    # standard selectors stay first-class and untouched
    assert '[data-automation-id="promptOption"]' in vs._HOW_HEARD_OPTION_SELS


def test_extra_sels_only_used_in_structural_scoped_path() -> None:
    src = (ROOT / "verified_select.py").read_text(encoding="utf-8")
    uses = [m.start() for m in re.finditer(r"_HOW_HEARD_EXTRA_ROW_SELS", src)]
    # definition + exactly one use (inside the structural helper)
    assert len(uses) == 2, len(uses)
    fn_start = src.index("async def _list_how_heard_options_structural")
    assert uses[1] > fn_start


def test_structural_js_guards_phone_chips_and_dial() -> None:
    src = (ROOT / "verified_select.py").read_text(encoding="utf-8")
    start = src.index("async def _normalize_how_heard_row")
    end = src.index("async def _list_how_heard_options_structural")
    norm_js = src[start:end]
    assert "selectedItem" in norm_js  # never normalize committed chips
    assert 'role="combobox"' in norm_js or "[role=\"combobox\"]" in norm_js
    struct = src[end : src.index("WIDGET_OPEN_WAIT_MS = ", end)]
    assert "countryPhoneCode" in struct
    assert "formField-country" in struct
    assert "selectedItem" in struct


def test_list_options_falls_through_to_structural_last(monkeypatch) -> None:
    """Chain order: standard sels (popup, wrap, page) first, structural last."""
    src = (ROOT / "verified_select.py").read_text(encoding="utf-8")
    fn = src[src.index("async def _list_how_heard_options(") :]
    fn = fn[: fn.index("async def _normalize_how_heard_row")]
    assert fn.index("await _collect(page, prefer_hh_wrap=True)") < fn.index(
        "_list_how_heard_options_structural"
    )


# --- real-DOM fixtures (opt-in; not run in unit-only pass) -----------------

_GARTNER_ROWS_HTML = """
<html><body>
<div data-automation-id="contactInformationPage">
  <div data-automation-id="formField-source" id="hh-wrap">
    <label>How Did You Hear About Us?*</label>
    <div data-automation-id="multiSelectContainer">
      <span id="chip-chrome">0 items selected</span>
      <input id="hh-input" name="source--source" data-automation-id="source--source"
             role="combobox" aria-expanded="false" aria-controls="hh-list" value="" />
    </div>
  </div>
  <div data-automation-id="formField-country"><button>United States of America</button></div>
</div>
<div id="portal"></div>
<script>
const input = document.getElementById('hh-input');
const portal = document.getElementById('portal');
const CATS = ['Career Site', 'Employee Referral', 'Social Media'];
const LEAVES = {'Social Media': ['LinkedIn', 'Facebook'], 'Career Site': ['Gartner Careers']};
function row(label, onclick) {
  const li = document.createElement('li');
  li.setAttribute('data-automation-id', '%ROW_AID%');
  if ('%ROW_ROLE%') li.setAttribute('role', '%ROW_ROLE%');
  li.textContent = label;
  li.onclick = onclick;
  return li;
}
function paint(items) {
  portal.innerHTML = '';
  const box = document.createElement('div');
  box.setAttribute('data-automation-id', 'activeListContainer');
  const ul = document.createElement('ul');
  ul.id = 'hh-list';
  items.forEach(i => ul.appendChild(i));
  box.appendChild(ul);
  portal.appendChild(box);
}
function top() {
  paint(CATS.map(c => row(c + ' >', () => {
    paint((LEAVES[c] || ['Other']).map(l => row(l, () => pick(l))));
  })));
}
function pick(l) {
  document.getElementById('chip-chrome').textContent = '1 item selected, ' + l;
  portal.innerHTML = '';
  input.setAttribute('aria-expanded', 'false');
}
input.addEventListener('click', () => { input.setAttribute('aria-expanded', 'true'); top(); });
</script>
</body></html>
"""


@pytest.mark.browser
@pytest.mark.parametrize(
    "aid,role",
    [("menuItem", "menuitem"), ("", "treeitem"), ("hhRow", "")],
)
def test_browser_non_option_rows_discovered_and_committed(aid: str, role: str) -> None:
    from playwright.async_api import async_playwright

    html = _GARTNER_ROWS_HTML.replace("%ROW_AID%", aid or "x").replace(
        "%ROW_ROLE%", role
    )

    async def go() -> None:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            inp = page.locator("#hh-input")
            await inp.click()
            opts = await vs._list_how_heard_options(page)
            texts = [o["text"] for o in opts]
            assert texts, "options_dump must not be empty"
            assert not any("United States" in t for t in texts)
            res = await vs.fill_hierarchical_how_heard(
                page,
                inp,
                leaf_candidates=["LinkedIn"],
                category_candidates=["Social Media"],
            )
            assert res.get("committed"), res
            chip = await page.locator("#chip-chrome").inner_text()
            assert "linkedin" in chip.lower(), chip
            await browser.close()

    asyncio.run(go())
