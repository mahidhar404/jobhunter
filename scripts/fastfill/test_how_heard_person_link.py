"""Cisive/Ingram How-Heard person-link traps (name/email follow-up).

Pure units — never starts Chrome.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from field_done import field_is_done_from_readback, field_is_done_from_row
from field_map import HOW_HEARD
from fill_verify import (
    is_how_heard_concrete_trap,
    is_how_heard_tenant_referral_leaf,
    is_verified_fill_row,
    pick_how_heard_concrete_leaf,
    pick_how_heard_from_options,
)
from verified_select import how_heard_option_text_allowed


CISIVE = "Connection in the company"
CISIVE_CHIP = "1 item selected, Connection in the company"
FOLLOWUP = "What's their name or email address?*"


def test_cisive_connection_is_person_link_trap():
    for t in (
        CISIVE,
        "A connection in the company",
        "Company connection",
        "I have a connection in the company",
        CISIVE_CHIP,
        f"{CISIVE_CHIP} {FOLLOWUP}",
        FOLLOWUP,
        "Know someone at the company",
        "Referred by Employee",
        "Employee Referral",
        "Networking Event",
    ):
        assert is_how_heard_concrete_trap(t), t
        assert not is_how_heard_tenant_referral_leaf(t), t


def test_safe_leaves_are_not_traps():
    for t in ("College", "LinkedIn", "Indeed", "Joveo", "Company Website"):
        assert not is_how_heard_concrete_trap(t), t
    assert is_how_heard_tenant_referral_leaf("Referred by an Aerospace Employee")
    assert not is_how_heard_concrete_trap("Referred by an Aerospace Employee")


def test_self_insider_leaves_are_traps():
    """Gartner 112849: dummy picked 'I am a current Gartner Associate'."""
    for t in (
        "I am a current Gartner Associate",
        "1 item selected, I am a current Gartner Associate",
        "I am a former employee",
        "Current Employee",
        "Former Team Member",
        "Previous Worker",
    ):
        assert is_how_heard_concrete_trap(t), t
        assert how_heard_option_text_allowed(t) is False, t
    # Concrete fallback / job-board leaves must stay usable.
    for t in (
        "Current Clinical Student",
        "Recruitment Event",
        "Job Board: LinkedIn",
        "Referred by an Aerospace Employee",
    ):
        assert not is_how_heard_concrete_trap(t), t


def test_pick_skips_self_insider_leaf():
    opts = ["I am a current Gartner Associate", "Recruitment Event"]
    assert pick_how_heard_concrete_leaf(opts) == "Recruitment Event"
    assert (
        pick_how_heard_concrete_leaf(["I am a current Gartner Associate"]) is None
    )
    assert pick_how_heard_from_options(
        ["I am a current Gartner Associate", "LinkedIn"]
    ) == "LinkedIn"


def test_field_done_rejects_self_insider_chip():
    leaf = "I am a current Gartner Associate"
    row = {
        "type": HOW_HEARD,
        "value": leaf,
        "readback": f"1 item selected, {leaf}",
        "verified": True,
        "ok": True,
    }
    v = field_is_done_from_row(row)
    assert not v.ok
    assert v.reason == "how_heard_person_link_trap"


def test_option_text_allowed_rejects_cisive():
    assert how_heard_option_text_allowed(CISIVE) is False
    assert how_heard_option_text_allowed("College") is True
    assert how_heard_option_text_allowed("LinkedIn") is True


def test_pick_skips_cisive_for_linkedin_or_college():
    opts = [CISIVE, "College", "LinkedIn", "Indeed"]
    assert pick_how_heard_from_options(opts) == "LinkedIn"
    assert pick_how_heard_from_options(
        [CISIVE, "College"], allow_concrete_fallback=True
    ) == "College"
    assert pick_how_heard_concrete_leaf([CISIVE, "College"]) == "College"
    assert pick_how_heard_concrete_leaf([CISIVE, "Referred by Employee"]) is None
    assert pick_how_heard_concrete_leaf([CISIVE]) is None


def test_field_done_rejects_cisive_chip_even_if_picked():
    v = field_is_done_from_readback(
        CISIVE_CHIP,
        {"type": HOW_HEARD, "picked": CISIVE, "value": CISIVE},
        CISIVE,
    )
    assert not v.ok
    assert v.reason == "how_heard_person_link_trap"

    wrap = field_is_done_from_readback(
        f"How Did You Hear About Us?* {CISIVE_CHIP} {FOLLOWUP}",
        {"type": HOW_HEARD},
        "LinkedIn",
    )
    assert not wrap.ok
    assert wrap.reason == "how_heard_person_link_trap"


def test_verified_row_rejects_cisive_even_when_flags_claim_ok():
    row = {
        "type": HOW_HEARD,
        "value": CISIVE,
        "picked": CISIVE,
        "readback": CISIVE_CHIP,
        "verified": True,
        "ok": True,
        "option_clicked": True,
    }
    assert is_verified_fill_row(row) is False
    assert field_is_done_from_row(row).ok is False

    college = {
        "type": HOW_HEARD,
        "value": "College",
        "picked": "College",
        "readback": "1 item selected, College",
        "verified": True,
        "ok": True,
    }
    assert is_verified_fill_row(college) is True


def test_keep_matches_never_holds_cisive_chip():
    import exp_workday_selectors as wd

    assert wd._how_heard_keep_matches_intent(CISIVE_CHIP, "LinkedIn") is False
    assert wd._how_heard_keep_matches_intent(CISIVE_CHIP, CISIVE) is False
    assert wd._how_heard_keep_matches_intent("1 item selected, LinkedIn", "LinkedIn") is True


def test_linkedin_chip_still_verified():
    row = {
        "type": HOW_HEARD,
        "value": "LinkedIn",
        "picked": "LinkedIn",
        "readback": "1 item selected, LinkedIn",
        "verified": True,
        "ok": True,
    }
    assert is_verified_fill_row(row) is True
    bare = field_is_done_from_readback(
        "Connection in the company",
        {"type": HOW_HEARD, "picked": CISIVE, "value": CISIVE},
        CISIVE,
    )
    assert not bare.ok


if __name__ == "__main__":
    test_cisive_connection_is_person_link_trap()
    test_safe_leaves_are_not_traps()
    test_self_insider_leaves_are_traps()
    test_pick_skips_self_insider_leaf()
    test_field_done_rejects_self_insider_chip()
    test_option_text_allowed_rejects_cisive()
    test_pick_skips_cisive_for_linkedin_or_college()
    test_field_done_rejects_cisive_chip_even_if_picked()
    test_verified_row_rejects_cisive_even_when_flags_claim_ok()
    test_keep_matches_never_holds_cisive_chip()
    test_linkedin_chip_still_verified()
    print("test_how_heard_person_link: OK")
