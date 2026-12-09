import asyncio, sys
sys.path.insert(0, "scripts/fastfill")
import exp_workday_selectors as E
from playwright.async_api import async_playwright

WE_ONLY = """<h2>Work Experience</h2><h4>Work Experience 1</h4><h4>From*</h4>
<div data-automation-id="formField-startDate"><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>
<h4>To*</h4><div data-automation-id="formField-endDate"><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>
<h4>Work Experience 2</h4>
<div><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>
<div><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>
<h2>Education</h2><h4>Education 1</h4><div data-automation-id="formField-degree"><button>Select One</button></div>"""

WE_AND_EDU = WE_ONLY + """<div><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>
<div><input data-automation-id="dateSectionMonth-input"><input data-automation-id="dateSectionYear-input"></div>"""


async def _run(html):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True)
        pg = await b.new_page()
        await pg.set_content(html)
        r = await pg.evaluate(E._EDU_DATE_OWNERSHIP_JS)
        scope, nth = await E._edu_date_scope_and_nth(pg, "to")
        await b.close()
        return r, scope, nth


def test_aero_style_no_education_dates_skips():
    r, scope, nth = asyncio.run(_run(WE_ONLY))
    assert r["we"] == 4 and r["edu"] == 0
    assert scope is None and nth == -1


def test_education_with_own_dates_still_uses_last_pair():
    r, scope, nth = asyncio.run(_run(WE_AND_EDU))
    assert r["edu"] == 2
    assert scope is not None and nth >= 0


def test_we_pairs_js_classifies_from_to_and_sections():
    async def go():
        async with async_playwright() as pw:
            b = await pw.chromium.launch(headless=True)
            pg = await b.new_page()
            await pg.set_content(WE_ONLY)
            r = await pg.evaluate(E._WE_DATE_PAIRS_JS)
            await b.close()
            return r

    r = asyncio.run(go())
    assert len(r) == 4 and all(x["sec"] == "we" for x in r)
    assert r[0]["kind"] == "from" and r[1]["kind"] == "to"
