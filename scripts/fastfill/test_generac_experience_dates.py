#!/usr/bin/env python3
"""Generac leftover: Workday experience/education dates must not offscreen_skip.

Evidence: generac_pr24_20260921T1651Z
  workExperience-1/startDate + endDate, education/startDate + endDate
  reason=offscreen_skip; flash_called=false; advance_blocked=experience_dates_incomplete

Dummy-only. Never submit. Never CAPTCHA.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

GYM = ROOT / "gym/ats/cases/workday_generac_experience_dates/form.html"


def test_empty_offscreen_date_leftover_not_invented() -> None:
    """Empty required dates with offscreen_skip stay leftovers until digits commit."""
    from leftover_miss_scan import is_invented_leftover
    from workday_date_readback import is_required_experience_date_leftover

    for aid in (
        "workExperience-1/startDate",
        "workExperience-1/endDate",
        "education/startDate",
        "education/endDate",
    ):
        row = {
            "label": aid,
            "automation_id": aid,
            "reason": "offscreen_skip",
            "type": "EXPERIENCE_DATE",
        }
        assert is_required_experience_date_leftover(row) is True, aid
        assert is_invented_leftover(row, {"filled": [], "leftovers": [row]}) is False, aid


def test_committed_offscreen_date_leftover_still_invented() -> None:
    """After dummy digits commit, offscreen theater leftovers stay invented."""
    from leftover_miss_scan import is_invented_leftover

    report = {
        "filled": [
            {
                "automation_id": "workExperience-1/startDate",
                "type": "EXPERIENCE_DATE",
                "mode": "date_spin",
                "value": "01/2022",
                "readback": "01/2022",
                "verified": True,
                "ok": True,
                "reason": "filled",
            }
        ],
        "leftovers": [],
    }
    row = {
        "label": "workExperience-1/startDate",
        "automation_id": "workExperience-1/startDate",
        "reason": "offscreen_skip",
    }
    assert is_invented_leftover(row, report) is True


def test_month_chrome_still_invented() -> None:
    from leftover_miss_scan import is_invented_leftover
    from workday_date_readback import is_required_experience_date_leftover

    row = {"label": "Month — From*", "reason": "unclassified"}
    assert is_required_experience_date_leftover(row) is False
    assert is_invented_leftover(row, {"filled": [], "leftovers": [row]}) is True


def test_date_leftover_is_deterministic_not_flash() -> None:
    from flash_leftovers import is_deterministic_leftover, partition_flash_leftovers

    row = {
        "label": "workExperience-1/startDate",
        "automation_id": "workExperience-1/startDate",
        "reason": "offscreen_skip",
        "type": "EXPERIENCE_DATE",
    }
    assert is_deterministic_leftover(row, values={"EDUCATION_END_YEAR": "2019"}) is True
    parts = partition_flash_leftovers([row], values={"EDUCATION_END_YEAR": "2019"})
    assert parts["deferred_count"] == 1
    assert parts["flash_count"] == 0


def test_date_fill_reveals_before_offscreen_skip() -> None:
    import exp_workday_selectors as wd

    fill_src = inspect.getsource(wd._fill_date_spin)
    tab_src = inspect.getsource(wd._type_month_year_via_tab)
    type_src = inspect.getsource(wd._type_digits_into)
    assert "_reveal_experience_education_for_dates" in fill_src
    assert "_reveal_date_spin_target" in fill_src
    assert "offscreen_retry" in fill_src
    assert "_reveal_date_spin_target" in tab_src
    assert "offscreen_skip" in tab_src
    assert ".fill(" not in tab_src
    assert "_reveal_date_spin_target" in type_src
    assert ".fill(" not in type_src
    off_block = fill_src.split('if tech == "offscreen_skip"')[1].split("all_skipped")[0]
    assert "optional_miss" not in off_block
    assert "_reveal_experience_education_for_dates" in off_block or "offscreen_retry" in off_block
    exp_src = inspect.getsource(wd._phase_c_experience)
    assert "experience_dates_incomplete" in exp_src
    edu_src = inspect.getsource(wd._phase_education_page)
    assert "experience_dates_incomplete" in edu_src or "required_dates_empty" in edu_src


def test_advance_blocked_when_experience_dates_empty() -> None:
    """Contact/experience gate: required empty dates FAIL before ADVANCE."""
    from leftover_miss_scan import is_invented_leftover
    from exp_workday_selectors import _advance_block_reason

    empties = [
        {
            "id": "formField-startDate",
            "label": "From*",
            "reason": "empty_required_date_field",
        },
        {
            "id": "formField-endDate",
            "label": "To*",
            "reason": "empty_required_date_spin",
        },
    ]
    assert _advance_block_reason(empties) == "required_dates_empty"
    leftover = {
        "label": "workExperience-1/startDate",
        "automation_id": "workExperience-1/startDate",
        "reason": "offscreen_skip",
    }
    assert is_invented_leftover(leftover, {"filled": [], "leftovers": [leftover]}) is False


def test_gym_fills_collapsed_offscreen_dates() -> None:
    html = GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 900, "height": 700})
            await page.set_content(html)
            visible_before = await page.locator(
                '[data-automation-id="dateSectionMonth-input"]:visible'
            ).count()
            report: dict = {"filled": [], "missed": []}
            we_scope = page.locator('[data-automation-id="workExperience-1"]').first
            edu_scope = page.locator('[data-automation-id="educationPanel"]').first
            start = await wd._fill_date_spin(
                page,
                we_scope,
                "01",
                "2022",
                nth=0,
                from_only=True,
                report=report,
                automation_id="workExperience-1/startDate",
            )
            end = await wd._fill_date_spin(
                page,
                we_scope,
                "06",
                "2023",
                nth=0,
                to_only=True,
                report=report,
                automation_id="workExperience-1/endDate",
            )
            edu_start = await wd._fill_date_spin(
                page,
                edu_scope,
                "08",
                "2017",
                nth=0,
                from_only=True,
                report=report,
                automation_id="education/startDate",
                allow_page_fallback=False,
            )
            edu_end = await wd._fill_date_spin(
                page,
                edu_scope,
                "05",
                "2019",
                nth=0,
                to_only=True,
                report=report,
                automation_id="education/endDate",
                allow_page_fallback=False,
            )
            we_m = await page.locator(
                '[data-automation-id="workExperience-1"] '
                '[data-automation-id="formField-startDate"] '
                '[data-automation-id="dateSectionMonth-input"]'
            ).input_value()
            we_y = await page.locator(
                '[data-automation-id="workExperience-1"] '
                '[data-automation-id="formField-startDate"] '
                '[data-automation-id="dateSectionYear-input"]'
            ).input_value()
            we_em = await page.locator(
                '[data-automation-id="workExperience-1"] '
                '[data-automation-id="formField-endDate"] '
                '[data-automation-id="dateSectionMonth-input"]'
            ).input_value()
            we_ey = await page.locator(
                '[data-automation-id="workExperience-1"] '
                '[data-automation-id="formField-endDate"] '
                '[data-automation-id="dateSectionYear-input"]'
            ).input_value()
            edu_m = await page.locator(
                '[data-automation-id="educationPanel"] '
                '[data-automation-id="formField-startDate"] '
                '[data-automation-id="dateSectionMonth-input"]'
            ).input_value()
            edu_y = await page.locator(
                '[data-automation-id="educationPanel"] '
                '[data-automation-id="formField-startDate"] '
                '[data-automation-id="dateSectionYear-input"]'
            ).input_value()
            edu_em = await page.locator(
                '[data-automation-id="educationPanel"] '
                '[data-automation-id="formField-endDate"] '
                '[data-automation-id="dateSectionMonth-input"]'
            ).input_value()
            edu_ey = await page.locator(
                '[data-automation-id="educationPanel"] '
                '[data-automation-id="formField-endDate"] '
                '[data-automation-id="dateSectionYear-input"]'
            ).input_value()
            await browser.close()
            return {
                "visible_before": visible_before,
                "start": start,
                "end": end,
                "edu_start": edu_start,
                "edu_end": edu_end,
                "we": (we_m, we_y, we_em, we_ey),
                "edu": (edu_m, edu_y, edu_em, edu_ey),
            }

    out = asyncio.run(_run())
    assert out["visible_before"] == 0, out
    assert out["start"].get("verified") is True, out["start"]
    assert out["end"].get("verified") is True, out["end"]
    assert out["edu_start"].get("verified") is True, out["edu_start"]
    assert out["edu_end"].get("verified") is True, out["edu_end"]
    assert out["we"] == ("01", "2022", "06", "2023"), out["we"]
    assert out["edu"] == ("08", "2017", "05", "2019"), out["edu"]
    for row in (out["start"], out["end"], out["edu_start"], out["edu_end"]):
        assert row.get("reason") != "offscreen_skip", row


def test_gym_empty_dates_block_advance() -> None:
    html = GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            await page.locator("#we-add").click()
            await page.locator("#edu-add").click()
            empties = await wd._required_empty_on_page(page)
            reason = wd._advance_block_reason(empties)
            committed = await wd._all_date_spins_committed(page)
            await browser.close()
            return empties, reason, committed

    empties, reason, committed = asyncio.run(_run())
    date_empties = [
        e
        for e in empties
        if "date" in str(e.get("reason") or "").lower()
        or "date" in str(e.get("id") or "").lower()
        or str(e.get("label") or "").lower() in {"from*", "to*", "from", "to"}
    ]
    assert date_empties or reason in (
        "required_dates_empty",
        "experience_dates_incomplete",
        "required_fields_empty",
    ), (empties, reason)
    assert committed is False
    assert reason in (
        "required_dates_empty",
        "experience_dates_incomplete",
        "required_fields_empty",
    ), reason


def main() -> int:
    test_empty_offscreen_date_leftover_not_invented()
    test_committed_offscreen_date_leftover_still_invented()
    test_month_chrome_still_invented()
    test_date_leftover_is_deterministic_not_flash()
    test_date_fill_reveals_before_offscreen_skip()
    test_advance_blocked_when_experience_dates_empty()
    test_gym_fills_collapsed_offscreen_dates()
    test_gym_empty_dates_block_advance()
    print("test_generac_experience_dates: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
