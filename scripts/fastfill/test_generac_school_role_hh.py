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
      <input id="school-filter" data-automation-id="schoolName" aria-required="true"
             role="combobox" aria-expanded="false" value="" />
      <div id="school-menu" role="listbox" hidden></div>
      <span id="school-chip"></span>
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
        el.appendChild(document.createTextNode(label));
        schoolMenu.appendChild(el);
      });
      schoolMenu.hidden = rows.length === 0;
    }
    school.addEventListener('focus', () => renderSchools(school.value));
    school.addEventListener('input', () => renderSchools(school.value));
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

    toks = wd._school_filter_tokens("University of Alabama, Tuscaloosa")
    assert toks[0] == "University of Alabama", toks
    assert "Alabama" in toks
    assert "University" not in toks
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


def main() -> int:
    test_never_invent_gate_flips_only_for_required_role_description()
    test_gym_invent_orphan_roles_and_school_chip()
    test_school_filter_text_is_not_a_commit()
    test_school_filter_tokens_prefer_university_of_alabama()
    test_gym_portaled_school_chip_and_empty_blocks_advance()
    test_policy_any_how_heard_chip()
    test_how_heard_report_chip_requires_committed_chrome()
    test_hh_chip_closes_listbox_and_can_advance()
    print("test_generac_school_role_hh: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
