#!/usr/bin/env python3
"""Offline regressions: Workday family expand (dates, FoS, how_heard).

Lessons.md misses: offscreen_skip / empty_required_date_*, educationSection_fieldOfStudy
no_matching_option, hierarchical_no_chip. Dummy-only. No live browser.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def test_date_spin_lists_offscreen_inputs_in_scope() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._list_date_inputs)
    assert ':visible' in src
    assert 'if n == 0 and root is not None' in src
    assert 'dateSectionMonth-input' in src or "dateSectionMonth-input" in src


def test_offscreen_path_tries_display_alternate_once() -> None:
    import exp_workday_selectors as wd

    fill_src = inspect.getsource(wd._fill_date_spin)
    assert "_type_month_year_via_display" in fill_src
    assert "display_retry" in fill_src
    assert "display_alt:" in fill_src
    disp_src = inspect.getsource(wd._type_month_year_via_display)
    assert "_paired_display_for_input" in disp_src
    assert ".fill(" not in disp_src


def test_reclaim_maps_formfield_start_end() -> None:
    from exp_workday_selectors import _dummy_month_year_for_date_leftover

    m, y, fo, to, aid = _dummy_month_year_for_date_leftover(
        {"id": "formField-startDate", "label": "From*"}
    )
    assert (m, y, fo, to) == ("01", "2022", True, False)
    assert "start" in aid.lower()
    m2, y2, fo2, to2, aid2 = _dummy_month_year_for_date_leftover(
        {"id": "formField-endDate", "label": "To*"}
    )
    assert to2 is True and fo2 is False
    assert "end" in aid2.lower()


def test_qnity_year_to_actual_expected_maps_education_end() -> None:
    from exp_workday_selectors import _dummy_month_year_for_date_leftover
    from workday_date_readback import is_required_experience_date_leftover

    row = {
        "label": "Year â€” To (Actual or Expected)",
        "selector": 'input[data-automation-id="dateSectionYear-input"]:visible',
        "reason": "unclassified",
    }
    assert is_required_experience_date_leftover(row) is True
    m, y, fo, to, aid = _dummy_month_year_for_date_leftover(
        row, {"EDUCATION_END_YEAR": "2019", "EDUCATION_START_YEAR": "2017"}
    )
    assert (m, y, fo, to, aid) == ("05", "2019", False, True, "education/endDate")


def test_date_empty_reasons_include_offscreen_and_field() -> None:
    from workday_date_readback import (
        WORKDAY_DATE_EMPTY_REASONS,
        is_required_experience_date_leftover,
        is_workday_date_empty_reason,
    )

    assert "offscreen_skip" in WORKDAY_DATE_EMPTY_REASONS
    assert "empty_required_date_field" in WORKDAY_DATE_EMPTY_REASONS
    assert is_workday_date_empty_reason("empty_required_date_spin")
    assert is_required_experience_date_leftover(
        {
            "automation_id": "educationSection_fieldOfStudy",
            "reason": "offscreen_skip",
            "type": "FIELD_OF_STUDY",
        }
    ) is False
    assert is_required_experience_date_leftover(
        {"automation_id": "education/endDate", "reason": "offscreen_skip"}
    )


def test_fos_candidates_include_science_computer_aliases() -> None:
    from exp_workday_selectors import _FOS_CS_KNOWN_ALIASES, _fos_candidates

    cands = _fos_candidates({})
    assert "Science-Computer" in cands
    for alias in _FOS_CS_KNOWN_ALIASES:
        assert alias in cands


def test_fos_aliases_from_rows_use_visible_options_only() -> None:
    from exp_workday_selectors import _fos_aliases_from_option_rows

    rows = [
        (None, "Arts-Other"),
        (None, "Science-Computer"),
        (None, "Accounting"),
    ]
    got = _fos_aliases_from_option_rows(rows, "Computer Science")
    assert got == ["Science-Computer"]
    assert "Accounting" not in got
    assert "Arts-Other" not in got


def test_fos_commit_merges_row_aliases() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._commit_fos_type_filter_chip)
    assert "_fos_aliases_from_option_rows" in src


def test_hierarchical_no_chip_tries_checkbox_once() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._fill_how_heard_impl)
    assert "_try_how_heard_checkbox_commit_once" in src
    assert "hierarchical_no_chip" in src
    assert "_how_heard_checkbox_once" in src
    cb_src = inspect.getsource(wd._try_how_heard_checkbox_commit_once)
    assert "commit_how_heard_option_click" in cb_src
    assert "how_heard_checkbox_once" in cb_src


def test_settle_before_stop_still_wired() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_b_contact)
    assert "_settle_how_heard_before_stop" in src


def main() -> int:
    test_date_spin_lists_offscreen_inputs_in_scope()
    test_offscreen_path_tries_display_alternate_once()
    test_reclaim_maps_formfield_start_end()
    test_qnity_year_to_actual_expected_maps_education_end()
    test_date_empty_reasons_include_offscreen_and_field()
    test_fos_candidates_include_science_computer_aliases()
    test_fos_aliases_from_rows_use_visible_options_only()
    test_fos_commit_merges_row_aliases()
    test_hierarchical_no_chip_tries_checkbox_once()
    test_settle_before_stop_still_wired()
    print("test_workday_family_expand: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
