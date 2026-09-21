#!/usr/bin/env python3
"""Workday How-Heard type-filter (National Indemnity) + FAIL-before-ADVANCE.

Dummy DOM only — never live ATS, never submit.
"""
from __future__ import annotations

import asyncio
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

TYPE_FILTER_FIXTURE = ROOT / "gym/ats/cases/workday_how_heard_type_filter/form.html"


def test_how_heard_filter_tokens_are_linkedin_not_category() -> None:
    from verified_select import how_heard_filter_tokens

    toks = how_heard_filter_tokens("Internet job board", ["Internet job board"])
    assert toks, toks
    assert any("linkedin" in t.lower() for t in toks), toks
    assert all("internet job board" not in t.lower() for t in toks), toks
    assert all(t.lower() not in ("internet", "job board") for t in toks), toks


def test_how_heard_empty_is_contact_required() -> None:
    """Live empty How-Heard must survive core-required filtering (FAIL-before-ADVANCE)."""
    from exp_workday_selectors import (
        _filter_contact_core_required_empty,
        _is_contact_core_required_empty,
    )

    rows = [
        {
            "id": "source--source",
            "label": "How Did You Hear About Us?",
            "reason": "empty_required_combobox",
        },
        {
            "id": "formField-howDidYouHear",
            "label": "How Did You Hear About Us?*",
            "reason": "empty_required_multiselect",
        },
        {
            "id": "addressSection_addressLine2",
            "label": "Apt",
            "reason": "empty_required_input",
        },
    ]
    assert _is_contact_core_required_empty(rows[0]), rows[0]
    assert _is_contact_core_required_empty(rows[1]), rows[1]
    assert not _is_contact_core_required_empty(rows[2]), rows[2]
    kept = _filter_contact_core_required_empty(rows)
    ids = {str(r.get("id") or "") for r in kept}
    assert "source--source" in ids, kept
    assert "formField-howDidYouHear" in ids, kept
    assert "addressSection_addressLine2" not in ids, kept


def test_how_heard_type_filter_path_not_hierarchical_only() -> None:
    import exp_workday_selectors as wd
    import verified_select as vs

    combo = inspect.getsource(vs.fill_workday_combobox)
    assert "fill_hierarchical_how_heard" in combo
    assert "_how_heard_type_filter_then_click" in inspect.getsource(
        vs.typable_dropdown_narrow_and_click
    )
    assert "force_close_how_heard_widget" in combo
    fill_src = inspect.getsource(wd._fill_how_heard)
    assert "how_heard_type_filter" in fill_src
    assert "hierarchical_how_heard_only" not in fill_src
    assert "fill_workday_combobox" in fill_src


def test_how_heard_type_filter_selects_linkedin_without_arrowdown() -> None:
    """National Indemnity: type LinkedIn, click leaf — never ArrowDown-scroll."""
    from verified_select import how_heard_source_committed

    html = TYPE_FILTER_FIXTURE.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD
        from verified_select import how_heard_source_committed

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            await page.evaluate(
                """() => {
                  window.__hhArrow = 0;
                  window.__hhFilterTypes = [];
                  document.addEventListener('keydown', (e) => {
                    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                      window.__hhArrow += 1;
                    }
                  }, true);
                  const inp = document.getElementById('hh-input');
                  if (inp) {
                    inp.addEventListener('input', () => {
                      window.__hhFilterTypes.push(inp.value);
                    });
                  }
                }"""
            )
            values = {HOW_HEARD: "Internet job board"}
            report: dict = {"filled": []}
            hh = await wd._fill_how_heard(page, values, report=report)
            chrome = ""
            try:
                chrome = await page.locator("#chip-chrome").inner_text()
            except Exception:
                chrome = ""
            arrows = await page.evaluate("() => window.__hhArrow || 0")
            typed = await page.evaluate("() => window.__hhFilterTypes || []")
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            await browser.close()
            return hh, chrome, arrows, typed, empties

    hh, chrome, arrows, typed, empties = asyncio.run(_run())
    blob = (chrome or "").lower()
    assert "linkedin" in blob, (hh, chrome)
    assert "1 item selected" in blob, chrome
    assert how_heard_source_committed(chrome, ["LinkedIn"]), chrome
    assert wd_verified(hh), hh
    assert arrows == 0, f"ArrowDown/Up thrash: {arrows}"
    assert any("linkedin" in str(t or "").lower() for t in typed), typed
    hh_empty = [
        e
        for e in empties
        if "how did you hear" in str(e.get("label") or "").lower()
        or "source" in str(e.get("id") or "").lower()
    ]
    assert hh_empty == [], hh_empty


def wd_verified(row: dict) -> bool:
    from exp_workday_selectors import _is_verified_fill

    return _is_verified_fill(row)


def test_how_heard_select_one_type_filters_linkedin() -> None:
    """Leftover path: select_one How Did You Hear must type-filter, not no_matching_option."""
    html = TYPE_FILTER_FIXTURE.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD
        from fill_verify import how_heard_candidates
        from verified_select import how_heard_source_committed

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            cands = how_heard_candidates({HOW_HEARD: "Internet job board"})
            row = await wd._fill_select_one_by_label(
                page, "How Did You Hear About Us?", cands
            )
            chrome = await page.locator("#chip-chrome").inner_text()
            await browser.close()
            return row, chrome

    row, chrome = asyncio.run(_run())
    assert row.get("verified") or row.get("status") == "filled", row
    assert how_heard_source_committed(chrome, ["LinkedIn"]), (row, chrome)
    assert row.get("reason") != "no_matching_option", row


def test_empty_how_heard_blocks_advance_filter() -> None:
    """Empty How-Heard required_empty is not stripped — FAIL before ADVANCE."""
    from exp_workday_selectors import _filter_contact_core_required_empty

    required_empty = [
        {
            "id": "source--source",
            "label": "How Did You Hear About Us?",
            "reason": "empty_required_combobox",
        }
    ]
    kept = _filter_contact_core_required_empty(required_empty)
    assert kept, "How-Heard empty must block Contact Next"
    can_advance = not kept
    assert can_advance is False


if __name__ == "__main__":
    from verified_select import how_heard_source_committed  # noqa: F401

    test_how_heard_filter_tokens_are_linkedin_not_category()
    test_how_heard_empty_is_contact_required()
    test_how_heard_type_filter_path_not_hierarchical_only()
    test_empty_how_heard_blocks_advance_filter()
    test_how_heard_type_filter_selects_linkedin_without_arrowdown()
    test_how_heard_select_one_type_filters_linkedin()
    print("test_workday_how_heard_type_filter: OK")
