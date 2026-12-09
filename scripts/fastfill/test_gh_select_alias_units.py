"""Offline unit tests for Greenhouse select alias/unit hardening."""

from __future__ import annotations

from gh_select import _score_option, aliases_for


def test_notice_period_aliases_cover_unit_variants():
    cands = aliases_for("NOTICE_PERIOD", "2 weeks")
    assert "2 weeks notice" in cands
    assert "14 days" in cands
    assert "1 month" in cands


def test_notice_period_unit_equivalence_and_mismatch():
    assert _score_option("14 days", "2 weeks", field_type="NOTICE_PERIOD") >= 90
    assert _score_option("30 days", "2 weeks", field_type="NOTICE_PERIOD") == 0


def test_years_experience_dynamic_aliases_and_overlap():
    cands = aliases_for("YEARS_EXPERIENCE", "4")
    assert "4 years" in cands
    assert "3-5 years" in cands
    assert _score_option("3-5 years", "4 years", field_type="YEARS_EXPERIENCE") >= 90
    assert _score_option("6-8 years", "4 years", field_type="YEARS_EXPERIENCE") == 0


def test_salary_cadence_prefers_matching_units():
    assert _score_option("Annual salary", "Per year", field_type="SALARY_EXPECTED") >= 90
    assert _score_option("Hourly", "Per year", field_type="SALARY_EXPECTED") == 0
