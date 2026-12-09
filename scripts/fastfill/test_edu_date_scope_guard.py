"""Education From/To must never resolve to WE-1 (nth=0 page-wide false verify)."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import exp_workday_selectors as wd  # noqa: E402


class _Loc:
    def __init__(self, n):
        self._n = n
        self.first = self

    async def count(self):
        return self._n


class _Page:
    def __init__(self, containers):
        self._containers = containers

    def locator(self, sel):
        return _Loc(1 if sel in self._containers else 0)


def test_degree_text_master_variants():
    for t in ("MS", "Masters Degree", "Master's Degree", "M.S.", "MBA"):
        assert wd._degree_text_is_master(t), t
    for t in ("", "Select One", "Bachelor's Degree", "Post Graduate Diploma"):
        assert not wd._degree_text_is_master(t), t


def test_degree_visible_text_rejects_internal_id_and_placeholder():
    from verified_select import degree_commit_ok, degree_display_matches_intent

    intent = "Master's Degree"
    assert not degree_display_matches_intent("2788cf62", intent)
    assert not degree_commit_ok("Select One", intent)
    assert not degree_commit_ok("2788cf62", intent)


def test_degree_visible_text_accepts_master_label_family():
    from verified_select import degree_commit_ok, degree_display_matches_intent

    intent = "Master's Degree"
    assert degree_display_matches_intent("Degree*\nMaster of Science", intent)
    assert degree_commit_ok("Degree*\nMaster of Science", intent)
    assert not degree_commit_ok("Bachelor's Degree", intent)


def test_page_fallback_uses_last_pair_not_zero(monkeypatch):
    async def fake_list(page, which, *, mode, root=None, allow_page_fallback=True):
        # No education container: page pool = 3 WE pairs + 1 edu pair
        return [object()] * 4

    monkeypatch.setattr(wd, "_list_date_inputs", fake_list)
    scope, nth = asyncio.run(wd._edu_date_scope_and_nth(_Page(set()), "to"))
    assert nth == 3, "education must use the last pair, never WE-1 (0)"


def test_container_found_uses_scoped_zero(monkeypatch):
    async def fake_list(page, which, *, mode, root=None, allow_page_fallback=True):
        return [object()]

    monkeypatch.setattr(wd, "_list_date_inputs", fake_list)
    page = _Page({'[data-automation-id="educationSection"]'})
    scope, nth = asyncio.run(wd._edu_date_scope_and_nth(page, "from"))
    assert nth == 0 and scope is not page
