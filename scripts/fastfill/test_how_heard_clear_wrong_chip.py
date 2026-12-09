"""Clear wrong how-heard chip before hierarchical checkbox commit once."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

AGH_CHIP = "1 item selected, AGH Job Fairs"
INTERNET_INTENT = "Internet job board"
INTERNET_CHIP = "1 item selected, Internet job board"


def test_agh_chip_with_internet_intent_should_clear() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert _how_heard_wrong_chip_should_clear(AGH_CHIP, INTERNET_INTENT) is True


def test_bare_agh_filter_without_chip_must_not_clear() -> None:
    """Bare leaf in wrap text without chip chrome is filter residue, not a wrong chip."""
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert _how_heard_wrong_chip_should_clear("AGH Job Fairs", INTERNET_INTENT) is False


NVIDIA_WRONG_CHIP = "1 item selected, 104 Job Bank"
LINKEDIN_INTENT = "LinkedIn"


def test_nvidia_job_bank_chip_with_linkedin_intent_should_clear() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert _how_heard_wrong_chip_should_clear(NVIDIA_WRONG_CHIP, LINKEDIN_INTENT) is True


def test_uncommitted_typeahead_must_not_clear() -> None:
    """Partial hierarchical filter (NVIDIA Datongxueba) is not a committed wrong chip."""
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert _how_heard_wrong_chip_should_clear("Datongxueba", LINKEDIN_INTENT) is False
    assert _how_heard_wrong_chip_should_clear("104 Job Bank", LINKEDIN_INTENT) is False
    assert _how_heard_wrong_chip_should_clear("LinkedIn", LINKEDIN_INTENT) is False


def test_matching_internet_chip_should_not_clear() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert (
        _how_heard_wrong_chip_should_clear(INTERNET_CHIP, INTERNET_INTENT) is False
    )


def test_empty_intent_never_clears_wrong_chip() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    assert _how_heard_wrong_chip_should_clear(AGH_CHIP, "") is False


def test_fill_how_heard_clears_wrong_chip_before_checkbox_once() -> None:
    import exp_workday_selectors as wd

    # ``_fill_how_heard`` is a budget wrapper; the body lives in ``_fill_how_heard_impl``.
    src = inspect.getsource(wd._fill_how_heard_impl)
    idx_early = src.index("_clear_how_heard_wrong_chip_if_needed")
    idx_cb = src.index("_try_how_heard_checkbox_commit_once")
    assert idx_early < idx_cb
    # Early clear after keep probe; final hierarchical_no_chip path clears again.
    assert src.count("_clear_how_heard_wrong_chip_if_needed") >= 2


def test_checkbox_commit_clears_wrong_chip_first() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._try_how_heard_checkbox_commit_once)
    idx_clear = src.index("_clear_how_heard_wrong_chip_if_needed")
    idx_loop = src.index("for text in try_texts")
    assert idx_clear < idx_loop


def test_checkbox_commit_prefers_priority_leaves() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._try_how_heard_checkbox_commit_once)
    assert "how_heard_leaf_candidates" in src
    assert "_how_heard_keep_matches_intent(readback, primary)" in src


def test_click_wrong_chip_delete_once_uses_delete_selected() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._click_how_heard_wrong_chip_delete_once)
    assert "DELETE_charm" in src
    assert "deleteSelected" in src
    assert "Backspace" in src
    assert '[data-automation-id*="selectedItem"]' not in src


def test_should_clear_predicate_requires_committed_chip() -> None:
    from exp_workday_selectors import _how_heard_wrong_chip_should_clear

    src = inspect.getsource(_how_heard_wrong_chip_should_clear)
    assert "how_heard_source_committed" in src


WRONG_CHIP_FIXTURE = (
    ROOT / "gym/ats/cases/workday_how_heard_wrong_chip_reclaim/form.html"
)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "OPEN POLICY CONFLICT (QUALITY.md D7): exp_workday_selectors._fill_how_heard_impl has a "
        "LEAD early-return 'once the hierarchical pass left ANY real concrete chip STOP' "
        "(any_keep via _probe_how_heard_already_committed(page, [])), so the prefilled AGH Job "
        "Fairs chip is kept as already_correct_keep instead of being reclaimed to LinkedIn "
        "(BBH wrong-chip gym). Predicates (_how_heard_wrong_chip_should_clear) still say "
        "'clear'. Lead must decide keep-any vs reclaim-wrong. strict=True so a fix XPASSes."
    ),
)
def test_wrong_agh_chip_gym_reclaims_linkedin_chip() -> None:
    """BBH-shaped: prefilled AGH must clear before checkbox commit sticks LinkedIn."""
    import asyncio

    from verified_select import how_heard_source_committed

    html = WRONG_CHIP_FIXTURE.read_text(encoding="utf-8")

    async def _run():
        from playwright.async_api import async_playwright

        import exp_workday_selectors as wd
        from field_map import HOW_HEARD

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(html)
            values = {HOW_HEARD: INTERNET_INTENT}
            report: dict = {"filled": []}
            hh = await wd._fill_how_heard(page, values, report=report)
            chrome = await page.locator("#chip-chrome").inner_text()
            await browser.close()
            return hh, chrome

    try:
        hh, chrome = asyncio.run(_run())
    except Exception as exc:
        if "Executable doesn't exist" in str(exc):
            import pytest

            pytest.skip("playwright browser not installed")
        raise
    assert "agh" not in (chrome or "").lower(), chrome
    assert "linkedin" in (chrome or "").lower(), chrome
    assert how_heard_source_committed(chrome, ["LinkedIn"]), chrome
    assert hh.get("status") == "filled" and hh.get("verified") is not False, hh
