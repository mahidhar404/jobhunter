"""Workday postal live readback must not use empty Ashby zip probe."""

from __future__ import annotations

from fast_fill import workday_zip_demote_decision


def test_ashby_empty_probe_demotes() -> None:
    assert workday_zip_demote_decision("ashby", "", None) is True
    assert workday_zip_demote_decision("ashby", "   ", None) is True


def test_workday_nonempty_postal_not_demoted_despite_empty_ashby_probe() -> None:
    assert workday_zip_demote_decision("workday", "", "10001") is False
    assert workday_zip_demote_decision("workday", "", "90210") is False


def test_workday_empty_postal_demotes() -> None:
    assert workday_zip_demote_decision("workday", "", "") is True
    assert workday_zip_demote_decision("workday", "99999", "") is True
