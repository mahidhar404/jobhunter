#!/usr/bin/env python3
"""Unit tests for Workday How Heard leaf→chip and hierarchical Advertisement flow.

Pure unit tests — runs on .venv-win only, never starts Chrome.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import exp_workday_selectors as wd
from field_done import field_is_done_from_row
from fill_verify import (
    how_heard_category_candidates,
    is_how_heard_reject_leaf,
    pick_how_heard_concrete_leaf,
    pick_how_heard_from_options,
)
import verified_select as vs


def test_how_heard_keep_matches_intent_bare_and_named_chips() -> None:
    """Bare N items selected chrome and named leaves match, while wrong leaves reject."""
    # Bare count chrome:
    assert wd._how_heard_keep_matches_intent("1 item selected", "Recruitment Event") is True
    assert wd._how_heard_keep_matches_intent("1 item selected", "Joveo") is True
    assert wd._how_heard_keep_matches_intent("2 items selected", "Recruitment Event") is True

    # Named leaf chrome:
    assert wd._how_heard_keep_matches_intent("1 item selected, Recruitment Event", "Recruitment Event") is True
    assert wd._how_heard_keep_matches_intent("1 item selected, Joveo", "Joveo") is True
    assert wd._how_heard_keep_matches_intent("1 item selected, LinkedIn", "LinkedIn") is True

    # Conflicting leaf chrome rejected:
    assert wd._how_heard_keep_matches_intent("1 item selected, AGH Job Fairs", "LinkedIn") is False
    assert wd._how_heard_keep_matches_intent("1 item selected, Glassdoor", "LinkedIn") is False
    assert wd._how_heard_keep_matches_intent("1 item selected, AGH Job Fairs", "Recruitment Event") is False

    # Uncommitted / empty chrome rejected:
    assert wd._how_heard_keep_matches_intent("0 items selected", "Recruitment Event") is False
    assert wd._how_heard_keep_matches_intent("Select One", "Recruitment Event") is False
    assert wd._how_heard_keep_matches_intent("LinkedIn", "LinkedIn") is False
    assert wd._how_heard_keep_matches_intent("", "Recruitment Event") is False


def test_field_done_honesty_for_leaf_and_chip() -> None:
    """Field done honesty: bare chip or matching leaf is done; mismatch is rejected."""
    # Bare chip on recruitment event
    row_recruit = {
        "type": "HOW_HEARD",
        "value": "Recruitment Event",
        "picked": "Recruitment Event",
        "readback": "1 item selected",
        "verified": True,
        "ok": True,
    }
    assert field_is_done_from_row(row_recruit).ok is True

    # Bare chip on Joveo
    row_joveo = {
        "type": "HOW_HEARD",
        "value": "Joveo",
        "picked": "Joveo",
        "readback": "1 item selected",
        "verified": True,
        "ok": True,
    }
    assert field_is_done_from_row(row_joveo).ok is True

    # Wrong chip rejected (intent LinkedIn, readback Glassdoor)
    row_mismatch = {
        "type": "HOW_HEARD",
        "value": "LinkedIn",
        "picked": "LinkedIn",
        "readback": "1 item selected, Glassdoor",
        "verified": True,
        "ok": True,
    }
    assert field_is_done_from_row(row_mismatch).ok is False


def test_reject_leaf_and_concrete_selection() -> None:
    """Select One and parent Advertisement are rejected as leaves; concrete leaves picked."""
    assert is_how_heard_reject_leaf("Select One") is True
    assert is_how_heard_reject_leaf("Please Select") is True
    assert is_how_heard_reject_leaf("Advertisement") is True
    assert is_how_heard_reject_leaf("Recruitment Event") is False
    assert is_how_heard_reject_leaf("Joveo") is False
    assert is_how_heard_reject_leaf("Job Board") is False

    concrete = pick_how_heard_concrete_leaf(
        ["Select One", "Recruitment Event", "Joveo", "Networking Event"]
    )
    assert concrete == "Recruitment Event"


def test_category_ranking_advertisement_hierarchy() -> None:
    """Advertisement category is ranked and drilled when present in options."""
    cats = how_heard_category_candidates()
    assert cats[0] == "Website"
    assert "Advertisement" in cats

    # On Jefferson where Advertisement is the parent:
    ranked = vs._rank_how_heard_categories(["Advertisement", "Agency"], cats)
    assert ranked[0] == "Advertisement"


def test_source_inspection_unfiltered_skip_removed() -> None:
    """unfiltered_skip must stay removed across verified_select and exp_workday_selectors."""
    wd_src = inspect.getsource(wd)
    vs_src = inspect.getsource(vs)
    assert "unfiltered_skip" not in wd_src
    assert "unfiltered_skip" not in vs_src


def test_source_inspection_checkbox_aria_checked_and_chip() -> None:
    """Commit and checkbox logic must verify aria-checked and N items selected chip."""
    commit_src = inspect.getsource(vs.commit_how_heard_option_click)
    assert "aria-checked" in commit_src
    assert "_real_checked" in commit_src
    assert "_chip_committed" in commit_src
    assert "_close_and_require_chip" in commit_src

    cb_src = inspect.getsource(wd._try_how_heard_checkbox_commit_once)
    assert "commit_how_heard_option_click" in cb_src
    assert "_how_heard_keep_matches_intent" in cb_src
    assert "multiselect_has_chip" in cb_src


if __name__ == "__main__":
    test_how_heard_keep_matches_intent_bare_and_named_chips()
    test_field_done_honesty_for_leaf_and_chip()
    test_reject_leaf_and_concrete_selection()
    test_category_ranking_advertisement_hierarchy()
    test_source_inspection_unfiltered_skip_removed()
    test_source_inspection_checkbox_aria_checked_and_chip()
    print("All test_how_heard_leaf_chip unit tests passed!")
