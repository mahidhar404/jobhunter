"""BambooHR family: apply-URL routing + camelCase pack (offline, dummy only).

No browser, no network, no profile.json/credentials. Regression for the
zero-fill where ``ensure_bamboohr_job_apply_url`` was defined but never
called, its inline scorer preferred a detail page's self-link over the
apply href, and BAMBOOHR_PACK missed the live camelCase field names.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from bamboohr_url import (  # noqa: E402
    is_bamboohr_job_url,
    is_bamboohr_listing_url,
    pick_bamboohr_apply_href,
)
from fast_fill import BAMBOOHR_PACK  # noqa: E402
from field_map import NAME_FIRST, NAME_LAST, PORTFOLIO, SALARY_EXPECTED, SCHOOL  # noqa: E402

LISTING = "https://acme.bamboohr.com/careers"
DETAIL = "https://acme.bamboohr.com/careers/36"


def test_listing_picks_first_job_href():
    hrefs = [LISTING, f"{DETAIL}", "https://acme.bamboohr.com/careers/42"]
    assert pick_bamboohr_apply_href(hrefs, LISTING) == DETAIL


def test_detail_prefers_apply_href_over_self_link():
    hrefs = [DETAIL, f"{DETAIL}/apply", LISTING]
    assert pick_bamboohr_apply_href(hrefs, DETAIL) == f"{DETAIL}/apply"


def test_detail_self_link_only_is_noop():
    assert pick_bamboohr_apply_href([DETAIL, f"{DETAIL}#apply"], DETAIL) == ""


def test_foreign_and_empty_hrefs_ignored():
    assert pick_bamboohr_apply_href(["", "https://example.com/careers/1"], LISTING) == ""
    assert pick_bamboohr_apply_href([], LISTING) == ""


def test_url_shapes():
    assert is_bamboohr_listing_url(LISTING) and is_bamboohr_listing_url(LISTING + "/")
    assert not is_bamboohr_listing_url(DETAIL)
    assert is_bamboohr_job_url(DETAIL) and not is_bamboohr_job_url(LISTING)


def test_pack_covers_live_camelcase_names():
    by_type = {}
    for sel, ftype, _mode in BAMBOOHR_PACK:
        by_type.setdefault(ftype, []).append(sel)
    assert any("firstName" in s for s in by_type[NAME_FIRST])
    assert any("lastName" in s for s in by_type[NAME_LAST])
    assert any("websiteUrl" in s for s in by_type[PORTFOLIO])
    assert any("desiredPay" in s for s in by_type[SALARY_EXPECTED])
    assert any("educationInstitutionName" in s for s in by_type[SCHOOL])


def test_ensure_helper_is_wired_into_run():
    # Dead-helper regression: run_fast_fill must actually call it.
    src = (ROOT / "fast_fill.py").read_text(encoding="utf-8", errors="ignore")
    assert src.count("ensure_bamboohr_job_apply_url(page)") >= 1
    assert 'report["bamboohr_job_apply_url"]' in src


class _FakePage:
    """Minimal page double: evaluate() pops queued results, goto() records."""

    def __init__(self, url, results):
        self.url = url
        self._results = list(results)
        self.gone_to = []

    async def evaluate(self, _js, *_a):
        return self._results.pop(0) if self._results else 0

    async def goto(self, dest, **_kw):
        self.gone_to.append(dest)
        self.url = dest

    async def wait_for_timeout(self, _ms):
        return None


def test_ensure_navigates_from_listing_and_detail():
    import asyncio

    from fast_fill import ensure_bamboohr_job_apply_url

    async def _run():
        listing = _FakePage(LISTING, [[LISTING, DETAIL]])
        out = await ensure_bamboohr_job_apply_url(listing)
        assert out["navigated"] and listing.gone_to == [DETAIL], out

        detail = _FakePage(DETAIL, [0, [DETAIL, f"{DETAIL}/apply"]])
        out = await ensure_bamboohr_job_apply_url(detail)
        assert out["navigated"] and detail.gone_to == [f"{DETAIL}/apply"], out

        # Form already visible on the detail page: no navigation.
        form_page = _FakePage(DETAIL, [7])
        out = await ensure_bamboohr_job_apply_url(form_page)
        assert not out["navigated"] and form_page.gone_to == [], out

    asyncio.run(_run())


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
    print("test_bamboohr_family: OK")
