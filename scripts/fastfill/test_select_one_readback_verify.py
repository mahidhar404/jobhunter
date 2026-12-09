#!/usr/bin/env python3
"""Units: select-one verify needs visible readback; wrong rows are superseded.

Dummy-only. No work-auth/EEO answers are invented here — candidates are the
existing ones (sponsorship -> No).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

NO_CANDS = ["No", "No, I do not", "I do not require sponsorship"]


def test_picked_no_does_not_verify_visible_yes():
    from exp_workday_selectors import select_one_soft_ok

    # Qnity: value=No, clicked picked=No, but the button shows Yes.
    assert not select_one_soft_ok(NO_CANDS, "Yes", "No")


def test_visible_no_verifies():
    from exp_workday_selectors import select_one_soft_ok

    assert select_one_soft_ok(NO_CANDS, "No", "No")
    assert select_one_soft_ok(NO_CANDS, "No, I do not require sponsorship", "")


def test_placeholder_or_empty_readback_never_verifies():
    from exp_workday_selectors import select_one_soft_ok

    assert not select_one_soft_ok(NO_CANDS, "", "No")
    assert not select_one_soft_ok(NO_CANDS, "Select One", "No")


def test_chip_widgets_keep_picked_fallback():
    from exp_workday_selectors import select_one_soft_ok

    assert select_one_soft_ok(["Computer Science"], "", "Computer Science", visible_only=False)


def _row(value, readback, **kw):
    r = {
        "automation_id": "select_one:Do you require sponsorship",
        "type": "SELECT_ONE",
        "mode": "select_one",
        "value": value,
        "readback": readback,
        "verified": True,
        "ok": True,
    }
    r.update(kw)
    return r


def test_wrong_row_alone_is_dishonest():
    from field_done import filled_rows_honest

    assert not filled_rows_honest({"filled": [_row("No", "Yes")]})


def test_later_honest_row_supersedes_wrong_row():
    from field_done import filled_rows_honest

    rep = {"filled": [_row("No", "Yes"), _row("No", "No")]}
    assert filled_rows_honest(rep)


def test_unverified_or_wrong_later_row_does_not_supersede():
    from field_done import filled_rows_honest

    assert not filled_rows_honest(
        {"filled": [_row("No", "Yes"), _row("No", "Yes", verified=False, ok=False)]}
    )
    assert not filled_rows_honest({"filled": [_row("No", "Yes"), _row("No", "Yes")]})


def test_other_question_honest_row_does_not_supersede():
    from field_done import filled_rows_honest

    other = _row("No", "No", automation_id="select_one:Other question")
    assert not filled_rows_honest({"filled": [_row("No", "Yes"), other]})


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-q"]))
