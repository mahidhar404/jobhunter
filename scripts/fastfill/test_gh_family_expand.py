"""Pure-function tests for GH react-select family expand (offline, no browser)."""

from __future__ import annotations

import re

from gh_select import (
    _gh_readback_ok,
    _location_aliases_for_value,
    _score_fn_for,
    _score_option,
    aliases_for,
    gh_how_heard_committed,
    is_decline_like_alias,
)


def test_how_heard_committed_requires_chip_not_filter():
    assert gh_how_heard_committed("LinkedIn", ["LinkedIn", "Indeed"])
    assert gh_how_heard_committed("Indeed", ["LinkedIn", "Indeed", "Job Board"])
    # Typed filter without chip must not pass (empty / placeholder).
    assert not gh_how_heard_committed("", ["LinkedIn"])
    assert not gh_how_heard_committed("Select...", ["LinkedIn"])
    # Country / phone chrome is not how-heard.
    assert not gh_how_heard_committed("United States (+1)", ["LinkedIn"])


def test_location_aliases_include_state_country():
    loc = aliases_for("ADDRESS_CITY", "Springfield")
    assert "Springfield, Illinois, United States" in loc
    assert _location_aliases_for_value("Springfield")[0].startswith("Springfield")


def test_location_score_rejects_country_without_city():
    score = _score_fn_for("ADDRESS_CITY")
    assert score("United States", "Springfield") == 0
    assert score("United States +1", "Springfield, IL") == 0
    assert score("Springfield, Missouri, United States", "Springfield, Illinois, United States") == 0
    assert (
        score(
            "Springfield, Illinois, United States",
            "Springfield, IL, United States",
        )
        >= 70
    )


def test_gh_readback_ok_race_decline_and_sponsorship_no():
    race_cands = aliases_for("RACE", "Decline to self identify")
    assert "Not Specified" in race_cands
    assert "Not Declaring" in race_cands
    assert _gh_readback_ok(
        "I don't wish to answer",
        "I don't wish to answer",
        race_cands,
        field_type="RACE",
    )
    assert _gh_readback_ok(
        "Not Specified",
        "Not Specified",
        race_cands,
        field_type="RACE",
    )
    assert _gh_readback_ok(
        "Not Declaring",
        "Not Declaring",
        race_cands,
        field_type="RACE",
    )
    assert is_decline_like_alias("I don't wish to answer")
    assert not _gh_readback_ok("Asian", "Asian", race_cands, field_type="RACE")

    sponsor_cands = aliases_for("SPONSORSHIP", "No")
    assert _gh_readback_ok("No", "No", sponsor_cands, field_type="SPONSORSHIP")
    trap = "No, I will require visa sponsorship"
    assert _score_option(trap, "No", field_type="SPONSORSHIP") == 0
    assert not _gh_readback_ok(trap, trap, sponsor_cands, field_type="SPONSORSHIP")


def test_label_needle_location_and_sponsorship_substrings():
    from gh_select import _label_needle

    loc = _label_needle("Location (City)*")
    assert "location" in loc.lower() or "city" in loc.lower()
    sp = _label_needle(
        "Will you now or in the future require sponsorship to work in the United States?*"
    )
    assert "require sponsorship" in sp.lower()


def test_how_heard_aliases_priority_starts_linkedin():
    cands = aliases_for("HOW_HEARD", "Internet job board")
    assert cands[0] == "LinkedIn" or "LinkedIn" in cands[:3]


def test_terms_consent_aliases_cover_confirm_consent():
    cands = aliases_for("TERMS_CONSENT", "Yes")
    low = {c.lower() for c in cands}
    assert "confirm consent" in low
    assert "i agree to the terms and conditions" in low


def test_location_display_synthetic_html_style_option_list():
    """Score ranked options like GH Places menu (synthetic strings)."""
    options = [
        "Springfield, Missouri, United States",
        "Springfield, Illinois, United States",
        "Springfield, Massachusetts, United States",
        "United States",
    ]
    cands = aliases_for("LOCATION", "Springfield")
    score = _score_fn_for("LOCATION")
    intent = "Springfield, Illinois, United States"
    ranked = sorted(
        ((score(opt, intent), opt) for opt in options),
        reverse=True,
    )
    best_score, best_opt = ranked[0]
    assert best_score >= 70
    assert "Illinois" in best_opt
    assert not re.search(r"^United States$", best_opt)
