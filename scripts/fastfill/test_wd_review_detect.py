import asyncio, sys
sys.path.insert(0, "scripts/fastfill")
import fast_fill as F
from playwright.async_api import async_playwright

REVIEW = """<ol><li>completed step 5 of 6 Voluntary Disclosures</li><li>current step 6 of 6 Review</li></ol><h2>Review</h2><button>Submit</button>"""
NOT_REVIEW = REVIEW.replace("current step 6 of 6", "step 6 of 6").replace("completed step 5 of 6", "current step 5 of 6")
ERR = REVIEW + "<h3>Errors Found</h3>"


async def _go(html):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True)
        pg = await b.new_page()
        await pg.set_content(html)
        r = await F._wd_on_review_page(pg)
        await b.close()
        return r


def test_review_detector():
    assert asyncio.run(_go(REVIEW)) is True
    assert asyncio.run(_go(NOT_REVIEW)) is False
    assert asyncio.run(_go(ERR)) is False
