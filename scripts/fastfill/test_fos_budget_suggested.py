"""FoS budget + (Suggested) normalization (Ingram class). Pure/async mocks, no browser."""
import asyncio
import importlib

import pytest

sel = importlib.import_module("exp_workday_selectors")


def test_strip_suggested():
    assert sel._strip_fos_suggested("Data Lineage (Suggested)") == "Data Lineage"
    assert sel._strip_fos_suggested("Computer Science (suggested) ") == "Computer Science"
    assert sel._strip_fos_suggested("Data Lineage Suggested") == "Data Lineage"
    assert sel._strip_fos_suggested("Computer Science") == "Computer Science"


def test_option_score_ignores_suggested_marker():
    assert sel._fos_option_score("Computer Science (Suggested)") == sel._fos_option_score("Computer Science")
    assert sel._fos_option_score("Data Lineage Suggested", intent="Data Lineage") == sel._fos_option_score(
        "Data Lineage", intent="Data Lineage"
    )


def test_committed_fos_accepts_suggested_marker():
    from verified_select import field_of_study_committed

    assert field_of_study_committed(
        "Field of Study* Data Lineage (Suggested) ×",
        ["Data Lineage"],
        dom_chip=True,
    )
    assert field_of_study_committed(
        "Field of Study* Data Lineage Suggested ×",
        ["Data Lineage"],
        dom_chip=True,
    )


def test_strip_suggested_is_suffix_only():
    assert sel._strip_fos_suggested("Suggested Computer Science") == "Suggested Computer Science"
    assert sel._strip_fos_suggested("Computer Science (Suggestion)") == "Computer Science (Suggestion)"


def test_option_score_rejects_placeholder_rows():
    assert sel._fos_option_score("Select One") < 0
    assert sel._fos_option_score("0 items selected") < 0


def test_option_score_prefers_taxonomy_match():
    assert (
        sel._fos_option_score("Computer Science (Suggested)", intent="Computer Science")
        > sel._fos_option_score("Other", intent="Computer Science")
    )


class _Page:
    def __init__(self):
        self.timeouts = []
        self.keyboard = self

    def set_default_timeout(self, ms):
        self.timeouts.append(ms)

    async def press(self, _k):
        return None


def test_fos_budget_bails_and_restores_timeout(monkeypatch):
    async def hang(page, values, phase, *, report=None):
        await asyncio.sleep(60)

    async def no_chips(_page):
        return []

    monkeypatch.setattr(sel, "_fill_education_field_of_study_impl", hang)
    monkeypatch.setattr(sel, "_collect_fos_chip_readbacks", no_chips)
    monkeypatch.setattr(sel, "FOS_BUDGET_S", 0.3)
    page, phase, report = _Page(), {}, {}
    asyncio.run(sel._fill_education_field_of_study(page, {}, phase, report=report))
    assert phase["missed"][0]["reason"] == "fos_budget_timeout"
    assert report["missed"][0]["reason"] == "fos_budget_timeout"
    assert page.timeouts[-1] == 30000


def test_fos_budget_timeout_keeps_verified_chip(monkeypatch):
    async def hang(page, values, phase, *, report=None):
        await asyncio.sleep(60)

    async def committed_chip(_page):
        return ["Computer Science (Suggested)"]

    monkeypatch.setattr(sel, "_fill_education_field_of_study_impl", hang)
    monkeypatch.setattr(sel, "_collect_fos_chip_readbacks", committed_chip)
    monkeypatch.setattr(sel, "FOS_BUDGET_S", 0.3)
    page, phase, report = _Page(), {}, {}
    asyncio.run(sel._fill_education_field_of_study(page, {}, phase, report=report))
    assert phase["filled"][0]["reason"] == "fos_chip_committed_after_budget"
    assert report["filled"][0]["verified"] is True
