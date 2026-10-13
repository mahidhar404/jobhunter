#!/usr/bin/env python3
"""Generac leftover: invent ALL required orphan Role Description* + school chip.

Evidence: orphan WE aids workExperience-N--roleDescription (N=4,20,76…)
while WE-1 title/company filled. School is schoolName prompt — filter text
is not a commit.

Dummy-only. Never submit. Never CAPTCHA.
"""

from __future__ import annotations

import asyncio
import inspect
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
<html><head><meta charset="utf-8"><title>Gym orphan role + school prompt</title></head>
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
      <span id="school-chip"></span>
      <input id="school-filter" data-automation-id="schoolName" aria-required="true"
             role="combobox" aria-autocomplete="list" aria-expanded="false"
             aria-controls="school-menu" value="" />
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
  <div id="school-menu" role="listbox" hidden></div>
  <script>
    const school = document.getElementById('school-filter');
    const schoolMenu = document.getElementById('school-menu');
    const schoolChip = document.getElementById('school-chip');
    const SCHOOLS = [
      'Alabama State University',
      'The University of Alabama',
      'University of Alabama',
      'Other State College'
    ];
    window.__schoolCheckboxCommits = 0;
    window.__schoolRowClicks = 0;
    function chipText() { return (schoolChip.textContent || '').trim(); }
    function commitSchool(label) {
      school.value = '';
      schoolChip.textContent = label;
      schoolChip.setAttribute('data-automation-id', 'selectedItem');
      schoolMenu.innerHTML = '';
      schoolMenu.hidden = true;
      school.setAttribute('aria-expanded', 'false');
    }
    function renderSchools(q) {
      schoolMenu.innerHTML = '';
      const needle = (q || '').toLowerCase();
      const rows = SCHOOLS.filter(s => !needle || s.toLowerCase().includes(needle));
      rows.forEach(label => {
        const el = document.createElement('div');
        el.setAttribute('role', 'option');
        el.setAttribute('data-automation-id', 'promptOption');
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.setAttribute('data-automation-id', 'promptCheckbox');
        cb.addEventListener('click', (e) => {
          e.stopPropagation();
          if (!e.isTrusted) return;
          window.__schoolCheckboxCommits += 1;
          commitSchool(label);
        });
        const span = document.createElement('span');
        span.textContent = label;
        el.appendChild(cb);
        el.appendChild(span);
        el.addEventListener('click', (e) => {
          if (e.target === cb) return;
          if (!e.isTrusted) return;
          window.__schoolRowClicks += 1;
          school.value = label;
        });
        schoolMenu.appendChild(el);
      });
      schoolMenu.hidden = rows.length === 0;
      school.setAttribute('aria-expanded', rows.length ? 'true' : 'false');
    }
    school.addEventListener('focus', () => {
      if (chipText()) return;
      renderSchools(school.value);
    });
    school.addEventListener('input', () => {
      if (chipText()) return;
      renderSchools(school.value);
    });
    school.addEventListener('blur', () => {
      setTimeout(() => { if (!chipText()) school.value = ''; }, 30);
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


def test_gym_invent_orphan_roles_and_school_chip() -> None:
    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(PAGE)
            report: dict = {"filled": [], "missed": []}
            phase: dict = {"filled": [], "missed": []}
            role_phase: dict = {"filled": [], "missed": []}
            await wd._invent_required_role_descriptions(page, role_phase, report)
            school = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: SCHOOL}, report
            )
            roles = {}
            for aid in (
                "workExperience-4--roleDescription",
                "workExperience-20--roleDescription",
                "workExperience-76--roleDescription",
                "workExperience-9--roleDescription",
                "essay",
            ):
                roles[aid] = await page.locator(f'[id="{aid}"]').input_value()
            we1 = await page.locator("#title").input_value()
            school_chip = await page.locator("#school-chip").inner_text()
            school_filter = await page.locator("#school-filter").input_value()
            await browser.close()
            return role_phase, school, roles, we1, school_chip, school_filter

    role_phase, school, roles, we1, school_chip, school_filter = asyncio.run(_run())
    assert we1 == "Applied AI/ML Analyst"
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
    assert school.get("verified") is True, school
    assert school.get("mode") == "school_prompt_option", school
    assert school.get("option_clicked") is True, school
    assert "Alabama" in school_chip, school_chip
    assert school_filter == "", school_filter


def test_school_filter_text_is_not_a_commit() -> None:
    """Row click copies the school into the filter; no chip → FAIL empty_required."""
    html = """
    <!DOCTYPE html><html><body>
    <div data-automation-id="formField-school">
      <label for="school-filter">School or University*</label>
      <input id="school-filter" data-automation-id="schoolName" role="combobox" value="" />
      <div id="school-menu" role="listbox"></div>
      <span id="school-chip"></span>
    </div>
    <script>
      const school = document.getElementById('school-filter');
      const menu = document.getElementById('school-menu');
      function render(q) {
        menu.innerHTML = '';
        const el = document.createElement('div');
        el.setAttribute('role', 'option');
        el.setAttribute('data-automation-id', 'promptOption');
        el.textContent = 'University of Alabama, Tuscaloosa';
        el.addEventListener('click', () => { school.value = el.textContent; });
        menu.appendChild(el);
      }
      school.addEventListener('focus', () => render(school.value));
      school.addEventListener('input', () => render(school.value));
    </script>
    </body></html>
    """

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            sr = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: SCHOOL}, report={}
            )
            chip = await page.locator("#school-chip").inner_text()
            await browser.close()
            return sr, chip

    sr, chip = asyncio.run(_run())
    assert sr.get("verified") is False, sr
    assert sr.get("reason") == "empty_required", sr
    assert not chip


PORTAL_GYM = ROOT / "gym/ats/cases/workday_generac_school_portal/form.html"


def test_school_filter_tokens_prefer_university_of_alabama() -> None:
    import exp_workday_selectors as wd

    school = "University of Alabama, Tuscaloosa"
    toks = wd._school_filter_tokens(school)
    assert toks[0] == "University of Alabama", toks
    assert "The University of Alabama" in toks
    assert "Alabama" in toks
    assert "University" not in toks
    assert wd._school_option_score("The University of Alabama", school) >= 80
    assert wd._school_option_score("University of Alabama", school) >= 80
    assert wd._school_option_score("Alabama State University", school) == 0
    assert wd._school_option_score("University of Alabama at Birmingham", school) == 0
    assert wd._school_readback_ok("The University of Alabama", school)
    assert wd._school_readback_ok(
        "School or University The University of Alabama", school
    )
    assert wd._school_readback_ok("University of Alabama", school)
    assert wd._school_readback_ok("1 item selected, University of Alabama", school)
    assert not wd._school_readback_ok("Alabama State University", school)
    assert not wd._school_readback_ok("University of Alabama at Birmingham", school)
    assert not wd._school_readback_ok("Alabama", school)
    assert not wd._school_readback_ok("Other State College", school)
    commit_src = inspect.getsource(wd._commit_school_or_university)
    assert "_locate_one_school_prompt" in commit_src
    assert 'input[name="schoolName"]' in inspect.getsource(wd._locate_one_school_prompt)
    assert "_note_school_flight" in commit_src
    src = inspect.getsource(wd._phase_c_experience)
    assert "school_uncommitted" in src
    assert "_commit_school_or_university" in src
    edu_src = inspect.getsource(wd._phase_education_page)
    assert "school_uncommitted" in edu_src


def test_gym_portaled_school_chip_and_empty_blocks_advance() -> None:
    """1857Z: type-filter → portaled promptOption click → chip; empty FAILs Next."""
    html = PORTAL_GYM.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            live0 = await wd._live_school_uncommitted(page)
            empties0 = await wd._required_empty_on_page(page)
            sr = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: SCHOOL}, report={}
            )
            chip = await page.locator("#school-chip").inner_text()
            filt = await page.locator("#school-input").input_value()
            live1 = await wd._live_school_uncommitted(page)
            empties1 = await wd._required_empty_on_page(page)
            await page.set_content(html)
            report: dict = {}
            phase = await wd._phase_education_page(
                page, {SCHOOL_TYPE: SCHOOL}, report
            )
            # Empty school on a dedicated education-looking page, or live probe.
            empty_page = await browser.new_page()
            empty_html = html.replace(
                'id="school-chip"></span>',
                'id="school-chip">0 items selected</span>',
            )
            await empty_page.set_content(empty_html)
            live_empty = await wd._live_school_uncommitted(empty_page)
            reason = wd._advance_block_reason(
                [
                    {
                        "id": "schoolName",
                        "label": "School or University*",
                        "reason": "empty_required_input",
                    }
                ]
            )
            await browser.close()
            return (
                live0,
                empties0,
                sr,
                chip,
                filt,
                live1,
                empties1,
                phase,
                live_empty,
                reason,
            )

    (
        live0,
        empties0,
        sr,
        chip,
        filt,
        live1,
        empties1,
        phase,
        live_empty,
        reason,
    ) = asyncio.run(_run())
    assert live0 is True
    assert any(
        "school" in str(e.get("id") or "").lower()
        or "school" in str(e.get("label") or "").lower()
        for e in empties0
    ), empties0
    assert sr.get("verified") is True, sr
    assert sr.get("option_clicked") is True, sr
    assert "Alabama" in chip, chip
    assert filt == "", filt
    assert live1 is False
    assert not any(
        "schoolName" in str(e.get("id") or "")
        and str(e.get("reason") or "").startswith("empty_required")
        for e in empties1
    ), empties1
    assert live_empty is True
    assert reason == "school_uncommitted", reason


def _hh_open_portal_html(*, chip: str | None) -> str:
    """Body portal stays open unless the How-Heard dismiss path hides it.

    Escape and click-away are ignored so a committed chip must take the
    listbox override (empty How-Heard must not).
    """
    if chip:
        chrome = f"1 item selected, {chip}"
        pill = (
            f'<span id="chip-chrome" data-automation-id="selectedItem">{chrome}</span>'
        )
    else:
        chrome = "0 items selected"
        pill = f'<span id="chip-chrome">{chrome}</span>'
    return f"""
<!DOCTYPE html>
<html><body>
<div data-automation-id="contactInformationPage">
  <div data-automation-id="formField-source" id="hh-field">
    <label for="hh-input">How Did You Hear About Us?*</label>
    {pill}
    <input id="hh-input" name="source--source" data-automation-id="source--source"
           role="combobox" aria-required="true" aria-expanded="true" value="" />
  </div>
  <button data-automation-id="bottom-navigation-next-button">Save and Continue</button>
</div>
<div id="portal" role="listbox" data-automation-id="promptList"
     style="display:block; position:absolute; left:8px; top:80px; width:220px; background:#fff; border:1px solid #ccc;">
  <div role="option" data-automation-id="promptOption">Staffing Partner</div>
  <div role="option" data-automation-id="promptOption">Campus Event Booth</div>
</div>
<script>
  document.addEventListener('keydown', (e) => {{
    if (e.key === 'Escape') e.stopImmediatePropagation();
  }}, true);
  document.addEventListener('click', (e) => {{
    e.stopPropagation();
  }}, true);
</script>
</body></html>
"""


def test_how_heard_report_chip_requires_committed_chrome() -> None:
    from verified_select import how_heard_report_chip_allows_advance

    assert how_heard_report_chip_allows_advance(None) is False
    assert how_heard_report_chip_allows_advance({"filled": []}) is False
    assert (
        how_heard_report_chip_allows_advance(
            {
                "filled": [
                    {
                        "type": "HOW_HEARD",
                        "verified": True,
                        "readback": "0 items selected",
                    }
                ]
            }
        )
        is False
    )
    assert (
        how_heard_report_chip_allows_advance(
            {
                "filled": [
                    {
                        "type": "HOW_HEARD",
                        "verified": True,
                        "readback": "1 item selected, Staffing Partner",
                    }
                ]
            }
        )
        is True
    )


def test_hh_chip_closes_listbox_and_can_advance() -> None:
    """Chip + open portal → dismiss → Contact Next. Empty How-Heard still STOP."""

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from fill_contract import advance_page_if_ready
        from verified_select import listbox_still_open

        chip_report = {
            "filled": [
                {
                    "type": "HOW_HEARD",
                    "verified": True,
                    "ok": True,
                    "committed": True,
                    "readback": "1 item selected, Staffing Partner",
                    "value": "Staffing Partner",
                    "picked": "Staffing Partner",
                }
            ],
            "platform": "workday",
            "fill_values": {"HOW_HEARD": "Staffing Partner"},
        }
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(_hh_open_portal_html(chip="Staffing Partner"))
            assert await listbox_still_open(page), "chip fixture starts with open portal"
            clicks = await wd._click_next_advance(page, chip_report)
            closed = not await listbox_still_open(page)
            clicked = any(c.get("action") == "clicked" for c in clicks)
            blocked = any(c.get("reason") == "listbox_still_open" for c in clicks)

            page2 = await browser.new_page()
            await page2.set_content(_hh_open_portal_html(chip="Staffing Partner"))
            decision = await advance_page_if_ready(page2, dict(chip_report))
            closed_contract = not await listbox_still_open(page2)

            empty = await browser.new_page()
            await empty.set_content(_hh_open_portal_html(chip=None))
            assert await listbox_still_open(empty), "empty fixture starts open"
            empty_report: dict = {"filled": [], "platform": "workday"}
            empty_clicks = await wd._click_next_advance(empty, empty_report)
            empty_still = await listbox_still_open(empty)
            empty_contract = await browser.new_page()
            await empty_contract.set_content(_hh_open_portal_html(chip=None))
            empty_decision = await advance_page_if_ready(
                empty_contract, {"filled": [], "platform": "workday"}
            )
            await browser.close()
            return {
                "clicks": clicks,
                "closed": closed,
                "clicked": clicked,
                "blocked": blocked,
                "decision": decision,
                "closed_contract": closed_contract,
                "empty_clicks": empty_clicks,
                "empty_decision": empty_decision,
                "empty_still": empty_still,
                "empty_reason": empty_report.get("advance_blocked_reason"),
            }

    out = asyncio.run(_run())
    assert out["closed"], out["clicks"]
    assert out["clicked"], out["clicks"]
    assert out["blocked"] is False, out["clicks"]
    assert out["closed_contract"], out["decision"]
    assert out["decision"].reason != "listbox_still_open", out["decision"]
    assert out["decision"].ready is True, out["decision"]
    assert out["empty_still"] is True
    assert any(c.get("reason") == "listbox_still_open" for c in out["empty_clicks"]), out[
        "empty_clicks"
    ]
    assert not any(c.get("action") == "clicked" for c in out["empty_clicks"])
    assert out["empty_decision"].ready is False
    assert out["empty_decision"].reason == "listbox_still_open", out["empty_decision"]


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
            filter_val = await page.locator("#school-filter").input_value()
            chrome = await page.locator("#chip-chrome").inner_text()
            empties = await wd._required_empty_on_page(page)
            counters = await page.evaluate(
                "() => ({cb: window.__schoolCheckboxCommits, row: window.__schoolRowClicks})"
            )
            await browser.close()
            return role_phase, phase, hh, roles, school_chip, chrome, empties, filter_val, counters

    role_phase, phase, hh, roles, school_chip, chrome, empties, filter_val, counters = asyncio.run(_run())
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
    assert school_rows[-1].get("commit_via") == "checkbox", school_rows[-1]
    assert "University of Alabama" in school_chip, school_chip
    assert "Alabama State" not in school_chip, school_chip
    assert filter_val == "", filter_val
    assert counters["cb"] >= 1, counters
    assert counters["row"] == 0, counters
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


GYM = ROOT / "gym/ats/cases/workday_school_prompt_commit/form.html"


def test_gym_file_is_prompt_school_not_plain_input() -> None:
    html = GYM.read_text(encoding="utf-8")
    assert 'data-automation-id="schoolName"' in html
    assert 'role="combobox"' in html
    assert 'aria-controls="school-menu"' in html
    assert "isTrusted" in html
    assert "promptCheckbox" in html
    # Listbox is not nested in the school field (Workday portals it).
    field_at = html.find('id="school-field"')
    field_end = html.find("</div>", html.find('id="school-filter"'))
    menu_at = html.find('id="school-menu"')
    assert field_at > 0 and menu_at > field_end, (field_at, field_end, menu_at)


def test_gym_school_prompt_commits_chip_not_filter() -> None:
    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL

        html = GYM.read_text(encoding="utf-8")
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            before = await wd._required_empty_on_page(page)
            await page.locator("#school-filter").fill("University of Alabama, Tuscaloosa")
            await page.locator("#school-filter").blur()
            await page.wait_for_timeout(80)
            touched = await page.locator("#school-filter").input_value()
            chip_after_touch = (await page.locator("#school-chip").inner_text()).strip()
            still = await wd._required_empty_on_page(page)
            phase: dict = {"filled": [], "missed": []}
            report: dict = {"filled": [], "missed": []}
            await wd._fill_education_section(
                page, {SCHOOL: "University of Alabama, Tuscaloosa"}, phase, report=report
            )
            chip = (await page.locator("#school-chip").inner_text()).strip()
            filter_val = await page.locator("#school-filter").input_value()
            aid_school = await page.locator("#aid-school").input_value()
            aid_edu = await page.locator("#aid-edu").input_value()
            after = await wd._required_empty_on_page(page)
            counters = await page.evaluate(
                "() => ({cb: window.__schoolCheckboxCommits, row: window.__schoolRowClicks, decoy: window.__decoyClicks})"
            )
            await browser.close()
            return (
                before,
                touched,
                chip_after_touch,
                still,
                phase,
                chip,
                filter_val,
                after,
                counters,
                aid_school,
                aid_edu,
            )

    (
        before,
        touched,
        chip_after_touch,
        still,
        phase,
        chip,
        filter_val,
        after,
        counters,
        aid_school,
        aid_edu,
    ) = asyncio.run(_run())
    assert any(e.get("id") == "schoolName" for e in before), before
    assert touched == "", touched
    assert chip_after_touch == ""
    assert any(e.get("id") == "schoolName" and e.get("reason") == "empty_required" for e in still), still
    rows = [
        r
        for r in (phase.get("filled") or [])
        if r.get("mode") == "school_prompt_option"
    ]
    assert rows and rows[-1].get("verified"), (rows, phase)
    assert rows[-1].get("commit_via") == "checkbox", rows[-1]
    assert rows[-1].get("automation_id") == "schoolName", rows[-1]
    assert rows[-1].get("filter_token") == "University of Alabama", rows[-1]
    assert "University of Alabama" in chip, chip
    assert "Alabama State" not in chip, chip
    assert filter_val == "", filter_val
    assert aid_school == "" and aid_edu == "", (aid_school, aid_edu)
    assert counters["cb"] >= 1 and counters["decoy"] == 0, counters
    assert not any(
        str(e.get("id") or "") in ("schoolName", "educationSection_school")
        for e in after
    ), after


def test_education_section_school_aid_commits_chip() -> None:
    """BBH uses educationSection_school, same prompt class as Generac schoolName."""
    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL

        html = GYM.read_text(encoding="utf-8")
        html = html.replace(
            'data-automation-id="formField-school"',
            'data-automation-id="educationSection"',
        ).replace(
            'data-automation-id="schoolName"',
            'data-automation-id="educationSection_school"',
        )
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            before = await wd._required_empty_on_page(page)
            phase: dict = {"filled": [], "missed": []}
            await wd._fill_education_section(
                page, {SCHOOL: "University of Alabama, Tuscaloosa"}, phase
            )
            chip = (await page.locator("#school-chip").inner_text()).strip()
            after = await wd._required_empty_on_page(page)
            await browser.close()
            return before, phase, chip, after

    before, phase, chip, after = asyncio.run(_run())
    assert any(e.get("id") == "educationSection_school" for e in before), before
    rows = [r for r in (phase.get("filled") or []) if r.get("mode") == "school_prompt_option"]
    assert rows and rows[-1].get("verified") and rows[-1].get("commit_via") == "checkbox", rows
    assert "University of Alabama" in chip and "Alabama State" not in chip, chip
    assert not any(e.get("id") == "educationSection_school" for e in after), after


def test_empty_school_blocks_experience_advance() -> None:
    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL

        html = """
        <div data-automation-id="myExperiencePage">
          <div data-automation-id="workExperience-1">
            <input data-automation-id="jobTitle" value="Applied AI/ML Analyst" />
            <div data-automation-id="formField-startDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Month — From" value="01" />
              <input data-automation-id="dateSectionYear-input" aria-label="Year — From" value="2022" />
            </div>
            <div data-automation-id="formField-endDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Month — To" value="06" />
              <input data-automation-id="dateSectionYear-input" aria-label="Year — To" value="2023" />
            </div>
          </div>
          <div data-automation-id="educationSection">
            <div class="field" data-automation-id="formField-school" id="school-field">
              <label for="school-filter">School or University*</label>
              <span id="school-chip"></span>
              <input id="school-filter" data-automation-id="schoolName" aria-required="true"
                     role="combobox" aria-autocomplete="list" aria-controls="school-menu" value="" />
            </div>
            <div data-automation-id="formField-startDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Education Month — From" value="08" />
              <input data-automation-id="dateSectionYear-input" aria-label="Education Year — From" value="2017" />
            </div>
            <div data-automation-id="formField-endDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Education Month — To" value="05" />
              <input data-automation-id="dateSectionYear-input" aria-label="Education Year — To" value="2019" />
            </div>
          </div>
          <button type="button" id="next-btn" data-automation-id="pageFooterNextButton">Next</button>
        </div>
        <div id="school-menu" role="listbox" hidden></div>
        <script>
          const school = document.getElementById('school-filter');
          const menu = document.getElementById('school-menu');
          window.__nextClicks = 0;
          function render() {
            menu.innerHTML = '';
            menu.hidden = false;
            const el = document.createElement('div');
            el.setAttribute('role', 'option');
            el.setAttribute('data-automation-id', 'promptOption');
            el.textContent = 'Other State College';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.addEventListener('click', (e) => {
              e.stopPropagation();
              if (!e.isTrusted) return;
              school.value = 'Other State College';
            });
            el.appendChild(cb);
            menu.appendChild(el);
          }
          school.addEventListener('input', render);
          school.addEventListener('focus', render);
          document.getElementById('next-btn').addEventListener('click', () => { window.__nextClicks += 1; });
        </script>
        """
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            report: dict = {"filled": [], "missed": [], "never_submit": True}
            phase = await wd._phase_c_experience(
                page, {SCHOOL: "University of Alabama, Tuscaloosa"}, report
            )
            clicks = await page.evaluate("() => window.__nextClicks")
            chip = (await page.locator("#school-chip").inner_text()).strip()
            await browser.close()
            return phase, report, clicks, chip

    phase, report, clicks, chip = asyncio.run(_run())
    assert phase.get("advanced") is False, phase
    assert report.get("advance_blocked_reason") == "school_uncommitted", report.get(
        "advance_blocked_reason"
    )
    assert report.get("verdict") == "FAIL", report.get("verdict")
    assert report.get("advanced_incomplete") is False
    assert clicks == 0, clicks
    assert chip == "", chip


def test_collapsed_name_school_checkbox_and_flight() -> None:
    """Generac: name=schoolName under a collapsed Education panel.

    automation-id is not schoolName. Expand, scroll, checkbox the portaled
    promptOption, and flight touch → checkbox → chip_match. One aid only.
    """
    async def _run():
        import tempfile
        from pathlib import Path

        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE
        from flight_recorder import get_flight

        html = """
        <div style="height:2400px">Work Experience filler</div>
        <div data-automation-id="educationSection" id="edu">
          <button type="button" id="edu-toggle" aria-expanded="false">Education</button>
          <div id="edu-body" hidden>
            <div class="field" data-automation-id="formField-school" id="school-field">
              <label for="school-filter">School or University*</label>
              <span id="school-chip"></span>
              <input id="school-filter" name="schoolName" aria-required="true"
                     role="combobox" aria-autocomplete="list" aria-expanded="false"
                     aria-controls="school-menu" value="" />
            </div>
          </div>
        </div>
        <input id="aid-edu" data-automation-id="educationSection_school" value="" />
        <div id="school-menu" role="listbox" hidden></div>
        <script>
          const school = document.getElementById('school-filter');
          const schoolMenu = document.getElementById('school-menu');
          const schoolChip = document.getElementById('school-chip');
          const SCHOOLS = [
            'Alabama State University',
            'The University of Alabama',
            'University of Alabama'
          ];
          window.__schoolCheckboxCommits = 0;
          window.__schoolRowClicks = 0;
          document.getElementById('edu-toggle').addEventListener('click', () => {
            document.getElementById('edu-body').hidden = false;
            document.getElementById('edu-toggle').setAttribute('aria-expanded', 'true');
          });
          function commitSchool(label) {
            school.value = '';
            schoolChip.textContent = label;
            schoolChip.setAttribute('data-automation-id', 'selectedItem');
            schoolMenu.hidden = true;
          }
          function renderSchools(q) {
            schoolMenu.innerHTML = '';
            const needle = (q || '').toLowerCase();
            const rows = SCHOOLS.filter(s => !needle || s.toLowerCase().includes(needle));
            rows.forEach(label => {
              const el = document.createElement('div');
              el.setAttribute('role', 'option');
              el.setAttribute('data-automation-id', 'promptOption');
              const cb = document.createElement('input');
              cb.type = 'checkbox';
              cb.setAttribute('data-automation-id', 'promptCheckbox');
              cb.addEventListener('click', (e) => {
                e.stopPropagation();
                if (!e.isTrusted) return;
                window.__schoolCheckboxCommits += 1;
                commitSchool(label);
              });
              el.appendChild(cb);
              el.appendChild(document.createTextNode(label));
              el.addEventListener('click', (e) => {
                if (e.target === cb) return;
                if (!e.isTrusted) return;
                window.__schoolRowClicks += 1;
                school.value = label;
              });
              schoolMenu.appendChild(el);
            });
            schoolMenu.hidden = rows.length === 0;
            school.setAttribute('aria-expanded', rows.length ? 'true' : 'false');
          }
          school.addEventListener('focus', () => { if (!schoolChip.textContent.trim()) renderSchools(school.value); });
          school.addEventListener('input', () => { if (!schoolChip.textContent.trim()) renderSchools(school.value); });
        </script>
        """
        tmp = Path(tempfile.mkdtemp(prefix="school-flight-"))
        report = {
            "headed": True,
            "flight_recorder": True,
            "url": "https://generac.example/apply",
            "report_path": str(tmp / "report.json"),
            "filled": [],
            "missed": [],
        }
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 720})
            await page.set_content(html)
            hidden_before = await page.locator("#edu-body").get_attribute("hidden")
            sr = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: "University of Alabama, Tuscaloosa"}, report=report
            )
            chip = (await page.locator("#school-chip").inner_text()).strip()
            edu_val = await page.locator("#aid-edu").input_value()
            box = await page.locator("#school-filter").bounding_box()
            counters = await page.evaluate(
                "() => ({cb: window.__schoolCheckboxCommits, row: window.__schoolRowClicks})"
            )
            await browser.close()
        rec = get_flight(report)
        actions = [e.get("action") for e in (rec.read_events() if rec else [])]
        return sr, chip, edu_val, box, counters, actions, hidden_before

    sr, chip, edu_val, box, counters, actions, hidden_before = asyncio.run(_run())
    assert hidden_before is not None
    assert sr.get("verified"), sr
    assert sr.get("automation_id") == "schoolName", sr
    assert sr.get("commit_via") == "checkbox", sr
    assert "University of Alabama" in chip, chip
    assert "Alabama State" not in chip, chip
    assert edu_val == "", edu_val
    assert counters["cb"] >= 1, counters
    assert box and box["y"] < 720, box
    assert actions.index("touch") < actions.index("checkbox") < actions.index("chip_match"), actions


def test_portaled_sibling_checkbox_flight() -> None:
    """Live Generac: checkbox is a sibling of promptOption, not inside it.

    Row click and the 1px input do not commit. The checkbox widget does.
    Flight is touch → checkbox → chip_match. One school aid. Alabama State
    is not the chip. Education starts collapsed; schoolName is scrolled in.
    """

    async def _run():
        import tempfile
        from pathlib import Path

        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE
        from flight_recorder import get_flight

        html = """
        <div style="height:2400px">Work Experience filler</div>
        <div data-automation-id="educationSection" id="edu">
          <button type="button" id="edu-toggle" aria-expanded="false">Education</button>
          <div id="edu-body" hidden>
            <div class="field" data-automation-id="formField-school" id="school-field">
              <label for="school-filter">School or University*</label>
              <span id="school-chip"></span>
              <input id="school-filter" name="schoolName" aria-required="true"
                     role="combobox" aria-autocomplete="list" aria-expanded="false"
                     aria-controls="school-menu" value="" />
            </div>
          </div>
        </div>
        <input id="aid-edu" data-automation-id="educationSection_school" value="" />
        <div id="school-menu" role="listbox" hidden></div>
        <script>
          const school = document.getElementById('school-filter');
          const schoolMenu = document.getElementById('school-menu');
          const schoolChip = document.getElementById('school-chip');
          const SCHOOLS = [
            'Alabama State University',
            'The University of Alabama',
            'University of Alabama'
          ];
          window.__schoolCheckboxCommits = 0;
          window.__schoolInputClicks = 0;
          window.__schoolRowClicks = 0;
          window.__picked = '';
          document.getElementById('edu-toggle').addEventListener('click', () => {
            document.getElementById('edu-body').hidden = false;
            document.getElementById('edu-toggle').setAttribute('aria-expanded', 'true');
          });
          function commitSchool(label) {
            school.value = '';
            schoolChip.textContent = label;
            schoolChip.setAttribute('data-automation-id', 'selectedItem');
            schoolMenu.hidden = true;
          }
          function renderSchools(q) {
            schoolMenu.innerHTML = '';
            const needle = (q || '').toLowerCase();
            const rows = SCHOOLS.filter(s => !needle || s.toLowerCase().includes(needle));
            rows.forEach(label => {
              const row = document.createElement('div');
              row.setAttribute('data-automation-id', 'menuItem');
              const box = document.createElement('div');
              box.setAttribute('data-automation-id', 'checkbox');
              box.setAttribute('role', 'checkbox');
              box.setAttribute('aria-label', label);
              box.style.cssText = 'display:inline-block;width:18px;height:18px;';
              const input = document.createElement('input');
              input.type = 'checkbox';
              input.style.cssText = 'width:1px;height:1px;opacity:0;';
              input.addEventListener('click', (e) => {
                e.stopPropagation();
                if (!e.isTrusted) return;
                window.__schoolInputClicks += 1;
              });
              box.appendChild(input);
              box.addEventListener('click', (e) => {
                if (e.target === input) return;
                if (!e.isTrusted) return;
                window.__schoolCheckboxCommits += 1;
                window.__picked = label;
                commitSchool(label);
              });
              const el = document.createElement('div');
              el.setAttribute('role', 'option');
              el.setAttribute('data-automation-id', 'promptOption');
              el.textContent = label;
              el.addEventListener('click', (e) => {
                if (!e.isTrusted) return;
                window.__schoolRowClicks += 1;
                school.value = label;
              });
              row.appendChild(box);
              row.appendChild(el);
              schoolMenu.appendChild(row);
            });
            schoolMenu.hidden = rows.length === 0;
            school.setAttribute('aria-expanded', rows.length ? 'true' : 'false');
          }
          school.addEventListener('focus', () => {
            if (!schoolChip.textContent.trim()) renderSchools(school.value);
          });
          school.addEventListener('input', () => {
            if (!schoolChip.textContent.trim()) renderSchools(school.value);
          });
        </script>
        """
        tmp = Path(tempfile.mkdtemp(prefix="school-sibling-"))
        report = {
            "headed": True,
            "flight_recorder": True,
            "url": "https://generac.example/apply",
            "report_path": str(tmp / "report.json"),
            "filled": [],
            "missed": [],
        }
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 720})
            await page.set_content(html)
            hidden_before = await page.locator("#edu-body").get_attribute("hidden")
            sr = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: "University of Alabama, Tuscaloosa"}, report=report
            )
            chip = (await page.locator("#school-chip").inner_text()).strip()
            edu_val = await page.locator("#aid-edu").input_value()
            box = await page.locator("#school-filter").bounding_box()
            counters = await page.evaluate(
                "() => ({cb: window.__schoolCheckboxCommits, input: window.__schoolInputClicks,"
                " row: window.__schoolRowClicks, picked: window.__picked})"
            )
            await browser.close()
        rec = get_flight(report)
        actions = [e.get("action") for e in (rec.read_events() if rec else [])]
        return sr, chip, edu_val, box, counters, actions, hidden_before

    sr, chip, edu_val, box, counters, actions, hidden_before = asyncio.run(_run())
    assert hidden_before is not None
    assert sr.get("verified"), sr
    assert sr.get("automation_id") == "schoolName", sr
    assert sr.get("commit_via") == "checkbox", sr
    assert sr.get("reason") == "filled", sr
    assert "University of Alabama" in chip, chip
    assert "Alabama State" not in chip, chip
    assert counters["picked"] in ("The University of Alabama", "University of Alabama"), counters
    assert counters["cb"] >= 1, counters
    assert counters["input"] == 0, counters
    assert edu_val == "", edu_val
    assert box and box["y"] < 720, box
    assert actions.index("touch") < actions.index("checkbox") < actions.index("chip_match"), actions


def test_school_uncommitted_reason_and_phase_order() -> None:
    import inspect

    import exp_workday_selectors as wd

    assert wd._advance_block_reason(
        [{"id": "schoolName", "reason": "empty_required", "label": "School or University*"}]
    ) == "school_uncommitted"
    assert wd._advance_block_reason(
        [{"id": "educationSection_school", "reason": "empty_required"}]
    ) == "school_uncommitted"
    assert wd._advance_block_reason(
        [{"id": "formField-startDate", "reason": "empty_required_date_field"}]
    ) == "required_dates_empty"
    src = inspect.getsource(wd._phase_c_experience)
    assert src.find("school_uncommitted") < src.find("_contract_advance_page")
    assert src.find("_flash_before_school_stop") < src.find('reason = "school_uncommitted"')
    commit_src = inspect.getsource(wd._commit_school_or_university)
    assert "_click_school_checkbox" in commit_src
    assert "has_box and await _click_school_checkbox" not in commit_src
    assert "cb.click()" not in commit_src
    click_src = inspect.getsource(wd._click_school_checkbox)
    assert "_SCHOOL_ROW_CHECKBOX_JS" in click_src
    assert "parentElement" in wd._SCHOOL_ROW_CHECKBOX_JS


def test_plain_school_text_when_catalog_does_not_open() -> None:
    """Generac live: input[name=schoolName] never opens a listbox.

    Trusted open + type leaves plain text. That readback is the commit.
    school_uncommitted only when the field is empty. No chip chrome required.
    """

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import SCHOOL as SCHOOL_TYPE

        html = """
        <div data-automation-id="educationSection">
          <div data-automation-id="formField-school" id="school-field">
            <label for="school-filter">School or University*</label>
            <input id="school-filter" name="schoolName" aria-required="true" value="" />
          </div>
        </div>
        """
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            report = {
                "filled": [],
                "missed": [],
                "never_submit": True,
                "submit_clicked": False,
                "flash_leftovers_requested": False,
            }
            sr = await wd._commit_school_or_university(
                page, {SCHOOL_TYPE: "University of Alabama, Tuscaloosa"}, report=report
            )
            typed = await page.locator("#school-filter").input_value()
            live = await wd._live_school_uncommitted(page)
            chrome = await wd._school_chip_chrome_present(page)
            await browser.close()
            return sr, typed, live, chrome

    sr, typed, live, chrome = asyncio.run(_run())
    assert chrome is False
    assert sr.get("verified"), sr
    assert sr.get("commit_via") == "plain_text", sr
    assert sr.get("portal_opened") is False, sr
    assert "University of Alabama" in typed, typed
    assert "Alabama State" not in typed
    assert live is False, sr
    assert sr.get("reason") == "filled", sr


def test_plain_school_lock_skip_after_verified_readback() -> None:
    """Plain University of Alabama* is one commit. Later passes do not retype.

    Generac live re-fired text_match / plain_text on the same schoolName aid.
    After verified readback, the second and third commits lock-skip (no input).
    Dummy-only. Never submit.
    """

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_lock import get_field_locks
        from field_map import SCHOOL as SCHOOL_TYPE
        from flight_recorder import get_flight

        html = """
        <div data-automation-id="educationSection">
          <div data-automation-id="formField-school" id="school-field">
            <label for="school-filter">School or University*</label>
            <input id="school-filter" name="schoolName" aria-required="true" value="" />
          </div>
        </div>
        <script>
          const school = document.getElementById('school-filter');
          window.__inputs = 0;
          window.__clears = 0;
          window.__alabamaWrites = 0;
          let armed = true;
          school.addEventListener('input', () => {
            window.__inputs += 1;
            if (!school.value) {
              window.__clears += 1;
              armed = true;
              return;
            }
            if (armed && /university of alabama/i.test(school.value)
                && !/birmingham|huntsville|state/i.test(school.value)) {
              window.__alabamaWrites += 1;
              armed = false;
            }
          });
        </script>
        """
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            report = {
                "filled": [],
                "missed": [],
                "never_submit": True,
                "submit_clicked": False,
                "headed": True,
                "flight_recorder": True,
                "url": "https://generac.example/apply",
            }
            values = {SCHOOL_TYPE: "University of Alabama, Tuscaloosa"}
            first = await wd._commit_school_or_university(page, values, report=report)
            after_first = await page.evaluate(
                "() => ({inputs: window.__inputs, clears: window.__clears,"
                " writes: window.__alabamaWrites})"
            )
            typed = await page.locator("#school-filter").input_value()
            second = await wd._commit_school_or_university(page, values, report=report)
            third = await wd._commit_school_or_university(page, values, report=report)
            after_rest = await page.evaluate(
                "() => ({inputs: window.__inputs, clears: window.__clears,"
                " writes: window.__alabamaWrites})"
            )
            still = await page.locator("#school-filter").input_value()
            locked = False
            sess = get_field_locks(report)
            if sess is not None:
                locked = sess.is_locked(
                    field_type=SCHOOL_TYPE, automation_id="schoolName"
                )
            thrash = int(getattr(sess, "thrash_retouches", 0) or 0)
            rec = get_flight(report)
            actions = [e.get("action") for e in (rec.read_events() if rec else [])]
            await browser.close()
            return first, second, third, after_first, after_rest, typed, still, locked, thrash, actions

    (
        first,
        second,
        third,
        after_first,
        after_rest,
        typed,
        still,
        locked,
        thrash,
        actions,
    ) = asyncio.run(_run())
    assert first.get("verified"), first
    assert first.get("commit_via") == "plain_text", first
    assert first.get("reason") == "filled", first
    assert "University of Alabama" in typed, typed
    assert "Alabama State" not in typed
    assert after_first["writes"] == 1, after_first
    assert second.get("skipped_already_correct") is True, second
    assert second.get("reason") == "field_locked_skip", second
    assert second.get("skipped_locked") is True, second
    assert third.get("reason") == "field_locked_skip", third
    assert after_rest == after_first, (after_first, after_rest)
    assert still == typed, (typed, still)
    assert locked is True
    assert thrash == 0, thrash
    assert actions.count("text_match") == 1, actions
    assert actions.count("lock_skip") == 2, actions
    assert "touch" not in actions[actions.index("text_match") + 1 :], actions


def test_empty_plain_school_flashes_before_stop() -> None:
    """Portal of only Alabama State stays empty. Flash runs once, then STOP."""

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        import flash_leftovers
        from field_map import SCHOOL as SCHOOL_TYPE

        html = """
        <div data-automation-id="myExperiencePage">
          <div data-automation-id="workExperience-1">
            <input data-automation-id="jobTitle" value="Applied AI/ML Analyst" />
            <div data-automation-id="formField-startDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Month — From" value="01" />
              <input data-automation-id="dateSectionYear-input" aria-label="Year — From" value="2022" />
            </div>
            <div data-automation-id="formField-endDate">
              <input data-automation-id="dateSectionMonth-input" aria-label="Month — To" value="06" />
              <input data-automation-id="dateSectionYear-input" aria-label="Year — To" value="2023" />
            </div>
          </div>
          <div data-automation-id="educationSection">
            <label for="school-filter">School or University*</label>
            <input id="school-filter" name="schoolName" aria-required="true"
                   role="combobox" aria-controls="school-menu" value="" />
          </div>
          <button type="button" id="next-btn" data-automation-id="pageFooterNextButton">Next</button>
        </div>
        <div id="school-menu" role="listbox" hidden></div>
        <script>
          const school = document.getElementById('school-filter');
          const menu = document.getElementById('school-menu');
          window.__nextClicks = 0;
          window.__llm = 0;
          function render() {
            menu.innerHTML = '';
            menu.hidden = false;
            const el = document.createElement('div');
            el.setAttribute('role', 'option');
            el.setAttribute('data-automation-id', 'promptOption');
            el.textContent = 'Alabama State University';
            menu.appendChild(el);
          }
          school.addEventListener('focus', render);
          school.addEventListener('input', render);
          document.getElementById('next-btn').addEventListener('click', () => {
            window.__nextClicks += 1;
          });
        </script>
        """

        def _no_net(prompt, max_tokens=600):
            return "The University of Alabama"

        orig = flash_leftovers._llm_answer
        flash_leftovers._llm_answer = _no_net
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.set_content(html)
                report = {
                    "filled": [],
                    "missed": [],
                    "never_submit": True,
                    "submit_clicked": False,
                    "flash_leftovers_requested": True,
                    "headed": False,
                }
                phase = await wd._phase_c_experience(
                    page, {SCHOOL_TYPE: "University of Alabama, Tuscaloosa"}, report
                )
                clicks = await page.evaluate("() => window.__nextClicks")
                await browser.close()
                return phase, report, clicks
        finally:
            flash_leftovers._llm_answer = orig

    phase, report, clicks = asyncio.run(_run())
    reclaim = report.get("school_flash_reclaim") or {}
    assert reclaim.get("attempted") is True, report
    assert report.get("flash_called") is True, report
    assert phase.get("advanced") is False, phase
    assert report.get("advance_blocked_reason") == "school_uncommitted", report
    assert report.get("submit_clicked") is not True
    assert clicks == 0, clicks


def main() -> int:
    test_never_invent_gate_flips_only_for_required_role_description()
    test_gym_invent_orphan_roles_and_school_chip()
    test_school_filter_text_is_not_a_commit()
    test_school_filter_tokens_prefer_university_of_alabama()
    test_gym_portaled_school_chip_and_empty_blocks_advance()
    test_policy_any_how_heard_chip()
    test_how_heard_report_chip_requires_committed_chrome()
    test_hh_chip_closes_listbox_and_can_advance()
    test_school_uncommitted_reason_and_phase_order()
    test_gym_file_is_prompt_school_not_plain_input()
    test_gym_school_role_and_any_how_heard()
    test_gym_school_prompt_commits_chip_not_filter()
    test_education_section_school_aid_commits_chip()
    test_empty_school_blocks_experience_advance()
    test_collapsed_name_school_checkbox_and_flight()
    test_portaled_sibling_checkbox_flight()
    test_plain_school_text_when_catalog_does_not_open()
    test_plain_school_lock_skip_after_verified_readback()
    test_empty_plain_school_flashes_before_stop()
    print("test_generac_school_role_hh: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
