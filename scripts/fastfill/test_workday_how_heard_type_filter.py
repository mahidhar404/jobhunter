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
FILTER_TEXT_FIXTURE = (
    ROOT / "gym/ats/cases/workday_how_heard_filter_text_not_chip/form.html"
)
CHECKBOX_FIXTURE = (
    ROOT / "gym/ats/cases/workday_how_heard_checkbox_commit/form.html"
)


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


def test_bare_linkedin_token_is_not_committed() -> None:
    """Generac: filter/readback 'LinkedIn' without chip chrome is uncommitted."""
    from field_done import field_is_done_from_readback
    from field_map import HOW_HEARD
    from fill_verify import is_verified_fill_row
    from verified_select import committed_how_heard_leaf, how_heard_source_committed

    assert committed_how_heard_leaf("LinkedIn") is None
    assert not how_heard_source_committed("LinkedIn", ["LinkedIn"])
    assert how_heard_source_committed("1 item selected, LinkedIn", ["LinkedIn"])
    v = field_is_done_from_readback("LinkedIn", {"type": HOW_HEARD}, "LinkedIn")
    assert not v.ok, v
    assert v.reason == "how_heard_uncommitted", v
    v_chip = field_is_done_from_readback(
        "1 item selected, LinkedIn", {"type": HOW_HEARD}, "LinkedIn"
    )
    assert v_chip.ok, v_chip
    assert is_verified_fill_row(
        {
            "type": HOW_HEARD,
            "value": "LinkedIn",
            "readback": "LinkedIn",
            "verified": True,
            "ok": True,
        }
    ) is False
    assert is_verified_fill_row(
        {
            "type": HOW_HEARD,
            "via": "gh_select",
            "value": "Internet job board",
            "picked": "LinkedIn",
            "shown": "LinkedIn",
            "verified": True,
            "ok": True,
            "aliases_tried": ["LinkedIn", "Indeed"],
        }
    ) is True


def test_role_description_is_not_how_heard() -> None:
    from field_map import HOW_HEARD, classify_field, is_experience_role_description

    fields = [
        {"label": "Role Description*", "name": "", "id": ""},
        {
            "label": "Role Description*",
            "name": "workExperience-20--roleDescription",
            "id": "workExperience-20--roleDescription",
        },
        {
            "label": "workexperience-45--roledescription",
            "name": "workExperience-45--roleDescription",
            "id": "",
        },
    ]
    for field in fields:
        assert is_experience_role_description(field), field
        ftype, _layer = classify_field(field)
        assert ftype != HOW_HEARD, (field, ftype)


def test_hierarchical_no_chip_blocks_contact_advance() -> None:
    """Generac extras miss must block Contact Next even when required_empty is []."""
    from exp_workday_selectors import (
        _contact_pack_blocking_misses,
        _how_heard_miss_blocks_advance,
    )

    missed = [
        {
            "automation_id": "how_heard",
            "type": "HOW_HEARD",
            "status": "missed",
            "reason": "hierarchical_no_chip",
            "verified": False,
        }
    ]
    pack = _contact_pack_blocking_misses(missed, fill_plan=[])
    assert pack, pack
    hh = _how_heard_miss_blocks_advance(missed)
    assert hh, hh
    required_empty: list[dict] = []
    can_advance = not pack and not required_empty and not hh
    assert can_advance is False


def test_uncommitted_how_heard_blocks_advance_filter() -> None:
    """Filter-text LinkedIn / empty How-Heard must FAIL before Contact Next."""
    from exp_workday_selectors import (
        _filter_contact_core_required_empty,
        _is_contact_core_required_empty,
    )

    rows = [
        {
            "id": "source--source",
            "label": "How Did You Hear About Us",
            "reason": "empty_required_multiselect",
        },
        {
            "id": "formField-source",
            "label": "How Did You Hear About Us",
            "reason": "multiselect_uncommitted",
        },
    ]
    for row in rows:
        assert _is_contact_core_required_empty(row), row
    kept = _filter_contact_core_required_empty(rows)
    assert len(kept) == 2, kept
    can_advance = not kept
    assert can_advance is False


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


def test_checkbox_commit_selects_linkedin_chip() -> None:
    """Generac: type-filter then checkbox — chip chrome must stick."""
    from verified_select import how_heard_source_committed

    html = CHECKBOX_FIXTURE.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            values = {HOW_HEARD: "Internet job board"}
            report: dict = {"filled": []}
            hh = await wd._fill_how_heard(page, values, report=report)
            chrome = await page.locator("#chip-chrome").inner_text()
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            live_block = await wd._live_how_heard_uncommitted(page)
            await browser.close()
            return hh, chrome, empties, live_block

    hh, chrome, empties, live_block = asyncio.run(_run())
    assert "1 item selected" in (chrome or "").lower(), chrome
    assert "linkedin" in (chrome or "").lower(), chrome
    assert how_heard_source_committed(chrome, ["LinkedIn"]), chrome
    assert wd_verified(hh), hh
    hh_empty = [
        e
        for e in empties
        if "how did you hear" in str(e.get("label") or "").lower()
        or "source" in str(e.get("id") or "").lower()
        or str(e.get("id") or "") == "how_heard"
    ]
    assert hh_empty == [], hh_empty
    assert live_block is False
    can_advance = not empties
    assert can_advance is True


def test_filter_text_not_chip_fails_before_advance() -> None:
    """Generac gym: type-filter click leaves LinkedIn filter text; no chip → no ADVANCE."""
    from field_done import field_is_done_from_readback
    from field_map import HOW_HEARD
    from verified_select import how_heard_source_committed

    html = FILTER_TEXT_FIXTURE.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD as HH
        from field_map import classify_field

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            values = {HH: "Internet job board"}
            report: dict = {"filled": []}
            hh = await wd._fill_how_heard(page, values, report=report)
            chrome = await page.locator("#chip-chrome").inner_text()
            wrap = ""
            try:
                from verified_select import _read_how_heard_wrap_text

                wrap = await _read_how_heard_wrap_text(page)
            except Exception:
                wrap = chrome
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            rd_type, _ = classify_field(
                {
                    "label": "Role Description*",
                    "name": "workExperience-20--roleDescription",
                    "id": "workExperience-20--roleDescription",
                }
            )
            await browser.close()
            return hh, chrome, wrap, empties, rd_type

    hh, chrome, wrap, empties, rd_type = asyncio.run(_run())
    blob = f"{chrome} {wrap}"
    assert "0 items selected" in blob.lower(), (hh, chrome, wrap)
    assert not how_heard_source_committed(chrome, ["LinkedIn"]), chrome
    assert not how_heard_source_committed(wrap, ["LinkedIn"]), wrap
    assert not wd_verified(hh), hh
    assert not field_is_done_from_readback(
        wrap or chrome or "LinkedIn", {"type": HOW_HEARD}, "LinkedIn"
    ).ok
    hh_empty = [
        e
        for e in empties
        if "how did you hear" in str(e.get("label") or "").lower()
        or "source" in str(e.get("id") or "").lower()
    ]
    assert hh_empty, empties
    from exp_workday_selectors import _how_heard_miss_blocks_advance

    hh_block = _how_heard_miss_blocks_advance([hh] if isinstance(hh, dict) else [])
    can_advance = not empties and not hh_block
    assert can_advance is False
    assert rd_type != HOW_HEARD, rd_type


if __name__ == "__main__":
    from verified_select import how_heard_source_committed  # noqa: F401

    test_how_heard_filter_tokens_are_linkedin_not_category()
    test_how_heard_empty_is_contact_required()
    test_how_heard_type_filter_path_not_hierarchical_only()
    test_empty_how_heard_blocks_advance_filter()
    test_bare_linkedin_token_is_not_committed()
    test_role_description_is_not_how_heard()
    test_uncommitted_how_heard_blocks_advance_filter()
    test_hierarchical_no_chip_blocks_contact_advance()
    test_how_heard_type_filter_selects_linkedin_without_arrowdown()
    test_how_heard_select_one_type_filters_linkedin()
    test_checkbox_commit_selects_linkedin_chip()
    test_filter_text_not_chip_fails_before_advance()
    print("test_workday_how_heard_type_filter: OK")
