#!/usr/bin/env python3
"""Generac leftover: School or University*, Role Description*, any How-Heard chip.

Dummy-only. Never submit. Never CAPTCHA.
Dates are not exercised here.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

SCHOOL = "University of Alabama, Tuscaloosa"
ROLE = (
    "Supported data pipelines, model evaluation, and reporting for applied AI/ML work."
)

PAGE = """
<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Gym school role how-heard</title></head>
<body>
  <div data-automation-id="myExperiencePage">
    <div data-automation-id="workExperience-1">
      <label for="title">Job Title*</label>
      <input id="title" data-automation-id="jobTitle" value="Applied AI/ML Analyst" />
    </div>
    <label for="workExperience-4--roleDescription">Role Description*</label>
    <textarea id="workExperience-4--roleDescription" name="workExperience-4--roleDescription" aria-required="true"></textarea>
    <label for="workExperience-20--roleDescription">Role Description*</label>
    <textarea id="workExperience-20--roleDescription" name="workExperience-20--roleDescription" aria-required="true"></textarea>
    <label for="workExperience-76--roleDescription">Role Description*</label>
    <textarea id="workExperience-76--roleDescription" name="workExperience-76--roleDescription" aria-required="true"></textarea>
    <label for="workExperience-9--roleDescription">Role Description</label>
    <textarea id="workExperience-9--roleDescription" name="workExperience-9--roleDescription"></textarea>
    <label for="essay">Why do you want this role?*</label>
    <textarea id="essay" aria-required="true"></textarea>
    <div class="field" data-automation-id="formField-school" id="school-field">
      <label for="school-filter">School or University*</label>
      <input id="school-filter" data-automation-id="schoolName" aria-required="true"
             role="combobox" aria-expanded="false" value="" />
      <div id="school-menu" role="listbox" hidden></div>
      <span id="school-chip"></span>
    </div>
    <div class="field" data-automation-id="formField-source" id="hh-field">
      <label for="hh-input">How Did You Hear About Us?*</label>
      <span id="chip-chrome">0 items selected</span>
      <button id="hh-btn" type="button" aria-haspopup="listbox" aria-required="true">Select One</button>
      <input id="hh-input" name="source--source" data-automation-id="source--source"
             role="combobox" aria-required="true" value="" />
      <div id="hh-menu" role="listbox" hidden></div>
    </div>
  </div>
  <script>
    const school = document.getElementById('school-filter');
    const schoolMenu = document.getElementById('school-menu');
    const schoolChip = document.getElementById('school-chip');
    const SCHOOLS = [
      'University of Alabama, Tuscaloosa',
      'Other State College'
    ];
    function renderSchools(q) {
      schoolMenu.innerHTML = '';
      const needle = (q || '').toLowerCase();
      const rows = SCHOOLS.filter(s => !needle || s.toLowerCase().includes(needle));
      rows.forEach(label => {
        const el = document.createElement('div');
        el.setAttribute('role', 'option');
        el.setAttribute('data-automation-id', 'promptOption');
        el.textContent = label;
        el.addEventListener('click', (e) => {
          if (e.target === cb) return;
          school.value = label;
        });
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.setAttribute('data-automation-id', 'promptCheckbox');
        cb.addEventListener('click', (e) => {
          e.stopPropagation();
          school.value = '';
          schoolChip.textContent = label;
          schoolChip.setAttribute('data-automation-id', 'selectedItem');
          schoolMenu.innerHTML = '';
          schoolMenu.hidden = true;
        });
        el.appendChild(cb);
        schoolMenu.appendChild(el);
      });
      schoolMenu.hidden = rows.length === 0;
    }
    school.addEventListener('focus', () => renderSchools(school.value));
    school.addEventListener('input', () => renderSchools(school.value));
    school.addEventListener('blur', () => {
      schoolMenu.innerHTML = '';
      schoolMenu.hidden = true;
    });

    const HH = ['Campus Event Booth', 'Staffing Partner'];
    const filter = document.getElementById('hh-input');
    const menu = document.getElementById('hh-menu');
    const chrome = document.getElementById('chip-chrome');
    const btn = document.getElementById('hh-btn');
    function renderHH(q) {
      menu.innerHTML = '';
      const needle = (q || '').toLowerCase();
      const rows = needle.includes('linkedin') ? [] : HH.filter(s => !needle || s.toLowerCase().includes(needle));
      rows.forEach(label => {
        const el = document.createElement('div');
        el.setAttribute('role', 'option');
        el.setAttribute('data-automation-id', 'promptOption');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.setAttribute('data-automation-id', 'promptCheckbox');
        cb.addEventListener('click', (e) => { e.stopPropagation(); commit(label); });
        const span = document.createElement('span');
        span.textContent = label;
        el.appendChild(cb);
        el.appendChild(span);
        el.addEventListener('click', (e) => {
          if (e.target === cb) return;
          filter.value = label;
        });
        menu.appendChild(el);
      });
      menu.hidden = false;
    }
    function commit(label) {
      chrome.textContent = '1 item selected, ' + label;
      chrome.setAttribute('data-automation-id', 'selectedItem');
      btn.textContent = label;
      filter.value = '';
      menu.hidden = true;
    }
    document.getElementById('hh-field').addEventListener('click', (e) => {
      if (e.target.closest('[role="option"]')) return;
      renderHH(filter.value);
    });
    btn.addEventListener('click', (e) => { e.stopPropagation(); renderHH(filter.value); filter.focus(); });
    filter.addEventListener('focus', () => renderHH(filter.value));
    filter.addEventListener('input', () => renderHH(filter.value));
  </script>
</body></html>
"""


def test_never_invent_gate_flips_only_for_required_role_description() -> None:
    import inspect

    import exp_workday_selectors as wd

    src = inspect.getsource(wd.required_role_description_invent_allowed)
    assert "never invent" in src.lower()
    assert "roleDescription" in src
    assert wd.required_role_description_invent_allowed(
        "workExperience-76--roleDescription", required=True
    )
    assert wd.required_role_description_invent_allowed(
        "Role Description*", required=True
    )
    assert not wd.required_role_description_invent_allowed(
        "workExperience-76--roleDescription", required=False
    )
    assert not wd.required_role_description_invent_allowed(
        "Why do you want this role?", required=True
    )
    assert wd._dummy_answer_for_wd_label("Describe your experience") == []
    phase_src = inspect.getsource(wd._phase_c_experience)
    assert "_invent_required_role_descriptions" in phase_src
    assert "school_dummy_text" not in inspect.getsource(wd._commit_school_or_university)


def test_policy_any_how_heard_chip() -> None:
    from dummy_answers import SHARED_FILL_POLICY, how_heard_accepts_any_committed_chip
    from verified_select import how_heard_source_committed

    pref = SHARED_FILL_POLICY["custom_question_answers"]["how_heard_preference"]
    assert pref == "first_committable_chip"
    assert how_heard_accepts_any_committed_chip() is True
    assert how_heard_source_committed(
        "1 item selected, Campus Event Booth", ["LinkedIn"]
    )
    assert not how_heard_source_committed("Campus Event Booth", ["LinkedIn"])
    assert not how_heard_source_committed("0 items selected", ["LinkedIn"])
    assert not how_heard_source_committed("LinkedIn", ["LinkedIn"])


def test_gym_school_role_and_any_how_heard() -> None:
    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD, SCHOOL

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(PAGE)
            report: dict = {"filled": [], "missed": []}
            phase: dict = {"filled": [], "missed": []}
            values = {
                SCHOOL: "University of Alabama, Tuscaloosa",
                HOW_HEARD: "Internet job board",
            }
            role_phase: dict = {"filled": [], "missed": []}
            await wd._invent_required_role_descriptions(page, role_phase, report)
            await wd._fill_education_section(page, values, phase, report=report)
            hh = await wd._fill_how_heard(page, values, report=report)
            roles = {}
            for aid in (
                "workExperience-4--roleDescription",
                "workExperience-20--roleDescription",
                "workExperience-76--roleDescription",
                "workExperience-9--roleDescription",
                "essay",
            ):
                roles[aid] = await page.locator(f'[id="{aid}"]').input_value()
            school_chip = await page.locator("#school-chip").inner_text()
            chrome = await page.locator("#chip-chrome").inner_text()
            empties = await wd._required_empty_on_page(page)
            await browser.close()
            return role_phase, phase, hh, roles, school_chip, chrome, empties

    role_phase, phase, hh, roles, school_chip, chrome, empties = asyncio.run(_run())
    for aid in (
        "workExperience-4--roleDescription",
        "workExperience-20--roleDescription",
        "workExperience-76--roleDescription",
    ):
        assert ROLE in roles[aid], (aid, roles[aid], role_phase)
    assert roles["workExperience-9--roleDescription"] == "", roles
    assert roles["essay"] == "", roles
    invented = [
        r
        for r in (role_phase.get("filled") or [])
        if r.get("mode") == "role_description_invent"
    ]
    assert len(invented) == 3, role_phase
    school_rows = [
        r
        for r in (phase.get("filled") or [])
        if "school" in str(r.get("automation_id") or "").lower()
        or str(r.get("type") or "").upper() == "SCHOOL"
    ]
    assert school_rows and school_rows[-1].get("verified"), (school_rows, phase)
    assert school_rows[-1].get("mode") == "school_prompt_option", school_rows[-1]
    assert school_rows[-1].get("option_clicked") is True, school_rows[-1]
    assert "Alabama" in school_chip, school_chip
    assert "1 item selected" in chrome, (hh, chrome)
    assert "linkedin" not in chrome.lower(), chrome
    from verified_select import how_heard_source_committed

    assert how_heard_source_committed(chrome, ["LinkedIn"]), chrome
    assert hh.get("verified") or hh.get("committed") or hh.get("skipped_already_correct"), hh
    interesting = [
        e
        for e in empties
        if any(
            n in str(e.get("label") or e.get("id") or "").lower()
            for n in ("school", "role", "how did you hear", "source")
        )
    ]
    assert interesting == [], interesting


def main() -> int:
    test_never_invent_gate_flips_only_for_required_role_description()
    test_policy_any_how_heard_chip()
    test_gym_school_role_and_any_how_heard()
    print("test_generac_school_role_hh: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
