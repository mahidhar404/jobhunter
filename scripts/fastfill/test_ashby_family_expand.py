#!/usr/bin/env python3
"""Offline unit tests: Ashby screening family expand + zip policy (no browser)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from field_map import INTEREST, SPONSORSHIP, TERMS_CONSENT, YEARS_EXPERIENCE, classify_field  # noqa: E402

from ashby_widgets import (  # noqa: E402
    ASHBY_AI_TOOLS,
    ASHBY_ENGLISH,
    ASHBY_ML_EXPERIENCE,
    ashby_fixup_field_type,
    ashby_screening_choice_value,
    ashby_screening_dummy_answer,
    ashby_yesno_want,
    is_privacy_notice_readonly_label,
    is_terms_consent_label,
    years_experience_option_score,
)


def _vals():
    return {
        "SPONSORSHIP": "No",
        "YEARS_EXPERIENCE": "3.0",
        "TERMS_CONSENT": "Yes",
        "ENGLISH_PROFICIENCY": "Fluent",
        "ASHBY_ML_EXPERIENCE": "I have shipped ML to production",
    }


def test_yesno_five_plus_years_with_dummy_three():
    lab = (
        "Do you have 5+ years of data engineering experience, "
        "including hands-on ownership"
    )
    assert ashby_yesno_want(lab, YEARS_EXPERIENCE, _vals()) is False


def test_yesno_sponsorship_from_values():
    lab = (
        "Do you, now or in the future, require sponsorship to work "
        "in the country you currently reside?"
    )
    assert ashby_yesno_want(lab, SPONSORSHIP, _vals()) is False


def test_how_many_years_not_yesno_default():
    lab = "How many years of professional experience do you have as an engineer?"
    assert ashby_yesno_want(lab, YEARS_EXPERIENCE, _vals()) is None


def test_privacy_notice_not_consent():
    assert is_privacy_notice_readonly_label("privacy_consent")
    assert is_privacy_notice_readonly_label("Privacy Notice")
    assert not is_terms_consent_label("Privacy Notice")
    assert is_terms_consent_label("I agree to the terms and conditions")


def test_fixup_interest_to_ai_tools():
    lab = "Select a response that accurately describes your level of experience with AI tools"
    ftype, _ = classify_field({"label": lab, "name": "", "id": "", "type": "radio_group"})
    assert ftype == INTEREST
    assert ashby_fixup_field_type(lab, ftype) == ASHBY_AI_TOOLS


def test_fixup_english_proficiency():
    lab = "What is your level of English proficiency for professional communication?"
    assert ashby_fixup_field_type(lab, None) == ASHBY_ENGLISH
    assert ashby_screening_choice_value(lab, None, _vals()) == "Fluent"


def test_fixup_ml_experience():
    lab = "Which best describes your experience with machine learning systems?"
    fixed = ashby_fixup_field_type(lab, INTEREST)
    assert fixed == ASHBY_ML_EXPERIENCE
    assert "production" in ashby_screening_choice_value(lab, INTEREST, _vals()).lower()


def test_unclassified_choice_no_guess():
    assert ashby_screening_choice_value("Why are you interested in this role?", None, _vals()) is None
    assert ashby_screening_dummy_answer("Why are you interested in this role?", _vals()) == ""


def test_years_bucket_scoring():
    assert years_experience_option_score("3-5 years", 3.0) >= 90
    assert years_experience_option_score("5+ years", 3.0) < 50
    assert years_experience_option_score("5+ years", 6.0) >= 85


def test_classified_years_value_for_radios():
    lab = "How many years of professional experience do you have as an engineer?"
    assert ashby_screening_choice_value(lab, YEARS_EXPERIENCE, _vals()) == "3.0"


if __name__ == "__main__":
    test_yesno_five_plus_years_with_dummy_three()
    test_yesno_sponsorship_from_values()
    test_how_many_years_not_yesno_default()
    test_privacy_notice_not_consent()
    test_fixup_interest_to_ai_tools()
    test_fixup_english_proficiency()
    test_fixup_ml_experience()
    test_unclassified_choice_no_guess()
    test_years_bucket_scoring()
    test_classified_years_value_for_radios()
    print("test_ashby_family_expand: OK")
