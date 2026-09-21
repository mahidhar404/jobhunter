#!/usr/bin/env python3
"""Generac leftover #1: previous-employee is not SMS opt-in.

Evidence: generac_hh22v3_20260921T1606Z leftover
  label='Are you a previous Generac or Generac Subsidiary employee*'
  reason=unclassified
  selector=[data-automation-id="phone-sms-opt-in"]  (wrong)

Dummy-only. Never submit. Never CAPTCHA.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

GYM = ROOT / "gym/ats/cases/workday_generac_previous_employee/form.html"

GENERAC_PREV_EMP_LABEL = (
    "Are you a previous Generac or Generac Subsidiary employee*"
)
SMS_SELECTOR = '[data-automation-id="phone-sms-opt-in"]'


def test_generac_previous_employee_classifies_worked_here() -> None:
    from field_map import WORKED_HERE_BEFORE, classify_field, is_worked_here_label

    ftype, layer = classify_field(
        {
            "label": GENERAC_PREV_EMP_LABEL,
            "name": "",
            "id": "",
            "type": "checkbox_group",
        }
    )
    assert ftype == WORKED_HERE_BEFORE, (ftype, layer)
    assert is_worked_here_label(GENERAC_PREV_EMP_LABEL) is True
    assert classify_field({"label": GENERAC_PREV_EMP_LABEL})[0] == WORKED_HERE_BEFORE


def test_sms_opt_in_is_not_previous_employee() -> None:
    from field_map import (
        MARKETING_CONSENT,
        WORKED_HERE_BEFORE,
        classify_field,
        is_sms_opt_in_selector,
        leftover_is_sms_miswired_previous_employee,
    )

    assert is_sms_opt_in_selector(SMS_SELECTOR) is True
    assert is_sms_opt_in_selector('[data-automation-id="formField-candidateIsPreviousWorker"]') is False

    sms_ftype, _ = classify_field(
        {
            "label": "I agree to receive SMS updates about my application",
            "id": "phone-sms-opt-in",
            "type": "checkbox",
        }
    )
    assert sms_ftype == MARKETING_CONSENT, sms_ftype
    assert sms_ftype != WORKED_HERE_BEFORE

    leftover = {
        "label": GENERAC_PREV_EMP_LABEL,
        "html_type": "checkbox_group",
        "selector": SMS_SELECTOR,
        "reason": "unclassified",
    }
    assert leftover_is_sms_miswired_previous_employee(leftover) is True
    remapped = leftover_is_sms_miswired_previous_employee(
        {**leftover, "selector": '[data-automation-id="formField-candidateIsPreviousWorker"]'}
    )
    assert remapped is False


def test_promote_keeps_generac_leftover_when_standard_worker_verified() -> None:
    """Miss-scan must not drop the Generac previous-employee leftover."""
    from leftover_miss_scan import merge_miss_leftovers, should_skip_worked_here_leftover

    report = {
        "filled": [
            {
                "type": "WORKED_HERE_BEFORE",
                "automation_id": "worked_here_before",
                "selector": '[data-automation-id="formField-candidateIsPreviousWorker"]',
                "readback": "No",
                "verified": True,
                "ok": True,
            }
        ],
        "leftovers": [],
    }
    miss = {
        "label": GENERAC_PREV_EMP_LABEL,
        "kind": "checkbox_group",
        "reason": "unanswered_choice",
        "selector": SMS_SELECTOR,
    }
    assert should_skip_worked_here_leftover(miss, report) is False
    n = merge_miss_leftovers(report, [miss])
    assert n == 1, report.get("leftovers")
    assert report["leftovers"][0]["label"].startswith("Are you a previous Generac")


def test_sms_miswired_leftover_not_skipped_after_standard_previous_worker() -> None:
    """candidateIsPreviousWorker already filled must not swallow the Generac leftover."""
    from leftover_miss_scan import should_skip_worked_here_leftover

    report = {
        "filled": [
            {
                "type": "WORKED_HERE_BEFORE",
                "automation_id": "worked_here_before",
                "selector": '[data-automation-id="formField-candidateIsPreviousWorker"]',
                "readback": "No",
                "verified": True,
                "ok": True,
            }
        ]
    }
    leftover = {
        "label": GENERAC_PREV_EMP_LABEL,
        "selector": SMS_SELECTOR,
        "reason": "unclassified",
        "html_type": "checkbox_group",
    }
    assert should_skip_worked_here_leftover(leftover, report) is False

    same_control = {
        "label": "Have you previously been employed by O&M?*",
        "selector": '[data-automation-id="formField-candidateIsPreviousWorker"]',
        "automation_id": "worked_here_before",
    }
    assert should_skip_worked_here_leftover(same_control, report) is True


def test_field_lock_does_not_skip_sms_miswired_previous_employee() -> None:
    from field_lock import attach_field_locks, gate_field_action, lock_verified_field

    report: dict = {}
    attach_field_locks(report)
    lock_verified_field(
        report,
        {
            "type": "WORKED_HERE_BEFORE",
            "automation_id": "worked_here_before",
            "readback": "No",
            "verified": True,
            "via": "workday_contact_pack",
        },
        field_type="WORKED_HERE_BEFORE",
        automation_id="worked_here_before",
    )
    g = gate_field_action(
        report,
        field_type="WORKED_HERE_BEFORE",
        label=GENERAC_PREV_EMP_LABEL,
        selector=SMS_SELECTOR,
    )
    assert g is None or g.get("action") != "lock_skip", g


def test_previous_employee_empty_is_contact_required() -> None:
    from exp_workday_selectors import (
        _filter_contact_core_required_empty,
        _is_contact_core_required_empty,
    )

    row = {
        "id": "formField-previousGeneracEmployee",
        "label": GENERAC_PREV_EMP_LABEL,
        "reason": "empty_required_choice_group",
    }
    assert _is_contact_core_required_empty(row) is True
    kept = _filter_contact_core_required_empty([row])
    assert kept == [row], kept
    sms_row = {
        "id": "phone-sms-opt-in",
        "label": "SMS opt-in",
        "reason": "empty_required_checkbox",
    }
    assert _is_contact_core_required_empty(sms_row) is False


def test_gym_fills_generac_no_not_sms() -> None:
    """Live gym: fill dummy No on Generac previous-employee; leave SMS unchecked."""
    html = GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import WORKED_HERE_BEFORE

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            before_sms = await page.locator(SMS_SELECTOR).is_checked()
            unanswered = await wd._live_previous_employee_unanswered(page)
            rr = await wd._fill_previous_employee_by_label(
                page, GENERAC_PREV_EMP_LABEL, "No"
            )
            after_sms = await page.locator(SMS_SELECTOR).is_checked()
            gen_no = await page.locator(
                'input[name="previousGeneracEmployee"][value="false"]'
            ).is_checked()
            still_empty = await wd._live_previous_employee_unanswered(page)
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            hh_chrome = await page.locator("#chip-chrome").inner_text()
            await browser.close()
            return {
                "before_sms": before_sms,
                "after_sms": after_sms,
                "unanswered_before": unanswered,
                "fill": rr,
                "gen_no": gen_no,
                "still_empty": still_empty,
                "empties": empties,
                "hh_chrome": hh_chrome,
                "type": WORKED_HERE_BEFORE,
            }

    out = asyncio.run(_run())
    assert out["unanswered_before"] is True
    assert out["fill"].get("verified") is True, out["fill"]
    assert str(out["fill"].get("readback") or "").lower() == "no"
    assert "phone-sms-opt-in" not in str(out["fill"].get("selector") or "")
    assert out["gen_no"] is True
    assert out["before_sms"] is False
    assert out["after_sms"] is False
    assert out["still_empty"] is False
    prev_empties = [
        e
        for e in out["empties"]
        if "previous" in str(e.get("label") or "").lower()
        and "employee" in str(e.get("label") or "").lower()
    ]
    assert prev_empties == [], prev_empties
    assert "LinkedIn" in (out["hh_chrome"] or "")


def test_gym_empty_previous_employee_blocks_advance() -> None:
    html = GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            live = await wd._live_previous_employee_unanswered(page)
            empties = await wd._required_empty_on_page(page)
            empties = wd._filter_contact_core_required_empty(empties)
            await browser.close()
            return live, empties

    live, empties = asyncio.run(_run())
    assert live is True
    kept = [
        e
        for e in empties
        if "previous" in str(e.get("label") or "").lower()
        and "employee" in str(e.get("label") or "").lower()
    ]
    assert kept, empties
    can_advance = not kept and not live
    assert can_advance is False


def wd_verified(row: dict) -> bool:
    return bool(row.get("verified") or row.get("ok"))


def main() -> int:
    test_generac_previous_employee_classifies_worked_here()
    test_sms_opt_in_is_not_previous_employee()
    test_promote_keeps_generac_leftover_when_standard_worker_verified()
    test_sms_miswired_leftover_not_skipped_after_standard_previous_worker()
    test_field_lock_does_not_skip_sms_miswired_previous_employee()
    test_previous_employee_empty_is_contact_required()
    test_gym_fills_generac_no_not_sms()
    test_gym_empty_previous_employee_blocks_advance()
    print("test_generac_previous_employee: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
