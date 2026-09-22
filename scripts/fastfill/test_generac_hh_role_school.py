#!/usr/bin/env python3
"""Generac leftovers after dates: How-Heard any-option + Role Description + School.

Evidence: generac_pr24_27f46c1_20260921T1814Z
  leftovers: Role Description* empty_required_input (x3), School or University*
  How-Heard: hierarchical_no_chip once, then LinkedIn chip stuck.

Yogesh: How-Heard may use ANY available option — first chip wins. LinkedIn
not required. FAIL before ADVANCE only if chrome still shows 0 items selected.

Dummy-only. Never submit. Never CAPTCHA.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

HH_GYM = ROOT / "gym/ats/cases/workday_how_heard_any_option/form.html"
ROLE_SCHOOL_GYM = ROOT / "gym/ats/cases/workday_generac_role_school/form.html"
HH_LISTBOX_GYM = ROOT / "gym/ats/cases/workday_how_heard_chip_listbox_open/form.html"


def test_how_heard_any_chip_is_committed() -> None:
    from verified_select import how_heard_source_committed

    cands = ["LinkedIn", "Indeed", "BuiltIn"]
    assert how_heard_source_committed("1 item selected, Career Fair", cands)
    assert how_heard_source_committed("1 item selected, Antal Talent", cands)
    assert how_heard_source_committed("1 item selected, Employee Referral", ["LinkedIn"])
    assert not how_heard_source_committed("0 items selected", cands)
    assert not how_heard_source_committed("Career Fair", cands)


def test_zero_items_blocks_advance() -> None:
    from exp_workday_selectors import (
        _advance_block_reason,
        _how_heard_miss_blocks_advance,
    )

    empties = [
        {
            "id": "formField-source",
            "label": "How Did You Hear About Us?",
            "reason": "empty_required_multiselect",
        }
    ]
    assert _advance_block_reason(empties) == "how_heard_uncommitted"
    missed = [
        {
            "automation_id": "how_heard",
            "type": "HOW_HEARD",
            "status": "missed",
            "reason": "hierarchical_no_chip",
            "verified": False,
        }
    ]
    assert _how_heard_miss_blocks_advance(missed)


def test_role_description_classifies_not_how_heard() -> None:
    from field_map import (
        EXPERIENCE_DESCRIPTION,
        HOW_HEARD,
        classify_field,
        is_experience_role_description,
    )

    fields = [
        {"label": "Role Description*", "name": "", "id": ""},
        {
            "label": "Role Description*",
            "name": "workExperience-1--roleDescription",
            "id": "workExperience-1--roleDescription",
        },
        {
            "label": "Role Description*",
            "name": "workExperience-2--roleDescription",
            "id": "",
        },
    ]
    for field in fields:
        assert is_experience_role_description(field), field
        ftype, layer = classify_field(field)
        assert ftype == EXPERIENCE_DESCRIPTION, (field, ftype, layer)
        assert ftype != HOW_HEARD


def test_dummy_role_description_is_stable() -> None:
    from exp_workday_selectors import dummy_role_description
    from field_map import EXPERIENCE_DESCRIPTION

    para = dummy_role_description({})
    assert "dummy" in para.lower() or "applied ai" in para.lower()
    assert len(para) >= 24
    from_values = dummy_role_description({EXPERIENCE_DESCRIPTION: para})
    assert from_values == para


def test_first_visible_leaf_wins_source() -> None:
    from verified_select import _list_how_heard_options, fill_hierarchical_how_heard

    src = inspect.getsource(fill_hierarchical_how_heard)
    assert "first visible leaf" in src.lower() or "_try_leaf_list" in src
    try_src = src.split("async def _try_leaf_list")[1].split("async def")[0]
    assert "is_category" in try_src
    assert "LinkedIn not required" in try_src or "first visible leaf" in try_src.lower()
    list_src = inspect.getsource(_list_how_heard_options)
    assert "hasCheckbox" in list_src
    assert "promptCheckbox" in list_src


def test_gym_how_heard_commits_first_visible_leaf() -> None:
    import exp_workday_selectors as wd
    from verified_select import how_heard_source_committed

    html = HH_GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        from field_map import HOW_HEARD

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            chrome0 = await page.locator("#chip-chrome").inner_text()
            live0 = await wd._live_how_heard_uncommitted(page)
            values = {HOW_HEARD: "Internet job board"}
            report: dict = {"filled": []}
            hh = await wd._fill_how_heard(page, values, report=report)
            chrome = await page.locator("#chip-chrome").inner_text()
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            live = await wd._live_how_heard_uncommitted(page)
            await browser.close()
            return chrome0, live0, hh, chrome, empties, live

    chrome0, live0, hh, chrome, empties, live = asyncio.run(_run())
    assert "0 items selected" in (chrome0 or "").lower(), chrome0
    assert live0 is True
    assert "1 item selected" in (chrome or "").lower(), chrome
    assert how_heard_source_committed(chrome), chrome
    assert "linkedin" not in (chrome or "").lower()
    assert "career fair" in (chrome or "").lower(), chrome
    assert wd._is_verified_fill(hh), hh
    hh_empty = [
        e
        for e in empties
        if "how did you hear" in str(e.get("label") or "").lower()
        or "source" in str(e.get("id") or "").lower()
    ]
    assert hh_empty == [], hh_empty
    assert live is False


def test_gym_empty_how_heard_still_blocks_advance() -> None:
    html = HH_GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            chrome = await page.locator("#chip-chrome").inner_text()
            live = await wd._live_how_heard_uncommitted(page)
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            reason = wd._advance_block_reason(empties) if empties else (
                "how_heard_uncommitted" if live else ""
            )
            await browser.close()
            return chrome, live, empties, reason

    chrome, live, empties, reason = asyncio.run(_run())
    assert "0 items selected" in (chrome or "").lower(), chrome
    assert live is True
    assert reason == "how_heard_uncommitted" or any(
        "how" in str(e.get("label") or "").lower()
        or "source" in str(e.get("id") or "").lower()
        for e in empties
    ), (empties, reason, live)


def test_gym_role_description_and_school() -> None:
    html = ROLE_SCHOOL_GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import EXPERIENCE_DESCRIPTION, SCHOOL

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            values = {
                EXPERIENCE_DESCRIPTION: wd.dummy_role_description({}),
                SCHOOL: "University of Alabama, Tuscaloosa",
            }
            phase: dict = {"filled": [], "missed": []}
            report: dict = {"filled": [], "missed": []}
            await wd._fill_role_description_fields(page, values, phase, report=report)
            school = await wd.commit_school_prompt(page, values, report=report)
            rds = []
            for i in range(3):
                rds.append(await page.locator("textarea").nth(i).input_value())
            school_val = await page.locator("#school-input").input_value()
            school_chip = await page.locator("#school-chip").inner_text()
            await browser.close()
            return phase, school, rds, school_val, school_chip

    phase, school, rds, school_val, school_chip = asyncio.run(_run())
    filled_rd = [
        r
        for r in (phase.get("filled") or [])
        if r.get("type") == "EXPERIENCE_DESCRIPTION" and r.get("verified")
    ]
    assert len(filled_rd) == 3, phase
    dummy = None
    for rb in rds:
        assert rb and len(rb) >= 12, rds
        if dummy is None:
            dummy = rb
        assert rb == dummy, rds
        assert "dummy" in rb.lower() or "applied ai" in rb.lower()
    assert school.get("verified") is True, school
    blob = f"{school_val} {school_chip} {school.get('readback') or ''}".lower()
    assert "alabama" in blob, (school_val, school_chip, school)
    assert "university" in blob, (school_val, school_chip, school)


def test_click_next_closes_how_heard_after_chip() -> None:
    """1843Z: LinkedIn chip + leftover promptList must close before Contact Next."""
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._click_next_advance)
    assert "close_how_heard_before_advance" in src
    adv_src = inspect.getsource(wd)
    assert "close_how_heard_before_advance" in adv_src


def test_gym_chip_plus_open_listbox_allows_next() -> None:
    """Chip committed + leftover portal → force-close → Next not blocked."""
    html = HH_LISTBOX_GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from verified_select import (
            close_how_heard_before_advance,
            how_heard_chip_committed_on_page,
            listbox_still_open,
            settle_before_advance,
        )

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            assert await listbox_still_open(page), "fixture starts with open portal"
            assert await how_heard_chip_committed_on_page(page)
            report: dict = {"filled": [], "missed": []}
            detail = await close_how_heard_before_advance(page)
            still = await listbox_still_open(page)
            settle = await settle_before_advance(page, report)
            clicks = await wd._click_next_advance(page, report)
            await browser.close()
            return detail, still, settle, clicks, report

    detail, still, settle, clicks, report = asyncio.run(_run())
    assert detail.get("chip") is True, detail
    assert detail.get("still_open") is False, detail
    assert still is False
    assert not settle.get("still_open"), settle
    assert report.get("advance_blocked_reason") != "listbox_still_open", report
    assert not any(
        isinstance(c, dict) and c.get("reason") == "listbox_still_open" for c in clicks
    ), clicks


def test_gym_no_chip_open_listbox_blocks_next() -> None:
    """No How-Heard chip + leftover portal → FAIL before Contact Next."""
    html = HH_LISTBOX_GYM.read_text(encoding="utf-8").replace(
        "1 item selected, LinkedIn", "0 items selected"
    )

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from verified_select import (
            close_how_heard_before_advance,
            how_heard_chip_committed_on_page,
            listbox_still_open,
        )

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            assert await listbox_still_open(page)
            assert not await how_heard_chip_committed_on_page(page)
            report: dict = {"filled": [], "missed": []}
            detail = await close_how_heard_before_advance(page)
            clicks = await wd._click_next_advance(page, report)
            await browser.close()
            return detail, clicks, report

    detail, clicks, report = asyncio.run(_run())
    assert detail.get("chip") is False, detail
    assert detail.get("still_open") is True, detail
    assert report.get("advance_blocked_reason") == "listbox_still_open", report
    assert any(
        isinstance(c, dict) and c.get("reason") == "listbox_still_open" for c in clicks
    ), clicks


def test_how_heard_settle_before_stop_accepts_late_chip() -> None:
    """Contact STOP must re-probe. A chip that lands after hierarchical_no_chip continues."""
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_b_contact)
    assert src.find("_settle_how_heard_before_stop") < src.find('action="STOP"'), (
        "settle must run before Contact STOP"
    )

    html = """
    <div data-automation-id="formField-source" id="hh-field">
      <label>How Did You Hear About Us?*</label>
      <span id="chip-chrome" data-automation-id="selectedItem">0 items selected</span>
      <div id="hh-menu" role="listbox">
        <div role="option" data-automation-id="promptOption">Facebook</div>
      </div>
    </div>
    <script>
      setTimeout(() => {
        document.getElementById('chip-chrome').textContent = '1 item selected, Facebook';
        const menu = document.getElementById('hh-menu');
        menu.hidden = true;
        menu.setAttribute('aria-hidden', 'true');
      }, 500);
    </script>
    """

    async def _run():
        from playwright.async_api import async_playwright

        old = wd._HOW_HEARD_SETTLE_BEFORE_STOP_S
        wd._HOW_HEARD_SETTLE_BEFORE_STOP_S = 2.5
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.set_content(html)
                report: dict = {}
                early = await wd._live_how_heard_uncommitted(page)
                ok = await wd._settle_how_heard_before_stop(page, report=report)
                chrome = await page.locator("#chip-chrome").inner_text()
                live = await wd._live_how_heard_uncommitted(page)
                await browser.close()
                return early, ok, chrome, live, report
        finally:
            wd._HOW_HEARD_SETTLE_BEFORE_STOP_S = old

    early, ok, chrome, live, report = asyncio.run(_run())
    assert early is True
    assert ok is True, (ok, chrome)
    assert "facebook" in (chrome or "").lower(), chrome
    assert "1 item selected" in (chrome or "").lower(), chrome
    assert live is False
    assert report.get("how_heard_chip_override") is True, report
    assert report.get("how_heard_leaf") == "Facebook", report


def test_how_heard_settle_still_stops_when_chip_never_lands() -> None:
    import exp_workday_selectors as wd

    html = """
    <div data-automation-id="formField-source">
      <label>How Did You Hear About Us?*</label>
      <span id="chip-chrome">0 items selected</span>
    </div>
    """

    async def _run():
        from playwright.async_api import async_playwright

        old = wd._HOW_HEARD_SETTLE_BEFORE_STOP_S
        wd._HOW_HEARD_SETTLE_BEFORE_STOP_S = 0.4
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.set_content(html)
                ok = await wd._settle_how_heard_before_stop(page, report={})
                await browser.close()
                return ok
        finally:
            wd._HOW_HEARD_SETTLE_BEFORE_STOP_S = old

    assert asyncio.run(_run()) is False


def main() -> int:
    test_how_heard_any_chip_is_committed()
    test_zero_items_blocks_advance()
    test_role_description_classifies_not_how_heard()
    test_dummy_role_description_is_stable()
    test_first_visible_leaf_wins_source()
    test_gym_how_heard_commits_first_visible_leaf()
    test_gym_empty_how_heard_still_blocks_advance()
    test_gym_role_description_and_school()
    test_click_next_closes_how_heard_after_chip()
    test_gym_chip_plus_open_listbox_allows_next()
    test_gym_no_chip_open_listbox_blocks_next()
    test_how_heard_settle_before_stop_accepts_late_chip()
    test_how_heard_settle_still_stops_when_chip_never_lands()
    print("test_generac_hh_role_school: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
