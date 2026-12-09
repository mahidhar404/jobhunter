#!/usr/bin/env python3
"""Value-commit readback: field_is_done requires committed DOM text, not filter tokens.

Dummy-only — no browser, no live ATS, never submit.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

HOW_HEARD_META = {"type": "HOW_HEARD", "automation_id": "formField-source"}
INTENT = "LinkedIn"
CHIP_READBACK = "1 item selected, LinkedIn"


def test_how_heard_bare_linkedin_without_chip_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("LinkedIn", HOW_HEARD_META, INTENT)
    assert not v.ok, v
    assert v.reason == "how_heard_uncommitted", v


def test_how_heard_chip_chrome_readback_is_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(CHIP_READBACK, HOW_HEARD_META, INTENT)
    assert v.ok, v
    assert v.reason == "how_heard_chip", v


def test_how_heard_empty_readback_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("", HOW_HEARD_META, INTENT)
    assert not v.ok, v
    assert v.reason == "empty_readback", v


def test_how_heard_placeholder_uncommitted_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("0 items selected", HOW_HEARD_META, INTENT)
    assert not v.ok, v
    assert v.reason == "how_heard_uncommitted", v


PHONE_COUNTRY_META = {"type": "PHONE_COUNTRY_CODE", "automation_id": "phoneNumber--countryPhoneCode"}
PHONE_COUNTRY_INTENT = "United States (+1)"


def test_phone_country_committed_us_plus_one_is_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(
        "United States of America (+1)",
        PHONE_COUNTRY_META,
        PHONE_COUNTRY_INTENT,
    )
    assert v.ok, v
    assert v.reason == "phone_country_chip", v


def test_phone_country_bare_united_states_without_plus_one_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(
        "United States",
        PHONE_COUNTRY_META,
        PHONE_COUNTRY_INTENT,
    )
    assert not v.ok, v
    assert v.reason == "phone_country_not_us", v


def test_phone_country_select_one_placeholder_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("Select One", PHONE_COUNTRY_META, PHONE_COUNTRY_INTENT)
    assert not v.ok, v


def test_phone_device_personal_cell_and_country_readback_done() -> None:
    from action_judge import judge_field_action
    from field_done import field_is_done_from_readback, field_is_done_from_row

    # Jefferson Health: "Personal - Cell" satisfies Mobile PHONE_DEVICE intent
    dev = field_is_done_from_readback(
        "Personal - Cell",
        {"type": "PHONE_DEVICE", "automation_id": "phone-device-type"},
        "Mobile",
    )
    assert dev.ok, dev
    j = judge_field_action(
        field="PHONE_DEVICE",
        before="Personal - Cell",
        after="Personal - Cell",
        intent="Mobile",
    )
    assert j["verdict"] == "correct_skip", j

    # Dial code must never verify as PHONE_DEVICE
    dial = field_is_done_from_readback(
        "United States (+1)",
        {"type": "PHONE_DEVICE", "automation_id": "phone-device-type"},
        "Mobile",
    )
    assert not dial.ok, dial

    # ADDRESS_COUNTRY: United States of America satisfies United States; Australia fails
    us_c = field_is_done_from_row(
        {
            "type": "addressSection_country",
            "automation_id": "addressSection_country",
            "value": "United States",
            "readback": "United States of America",
            "verified": True,
            "ok": True,
        }
    )
    assert us_c.ok, us_c
    au_c = field_is_done_from_row(
        {
            "type": "addressSection_country",
            "automation_id": "addressSection_country",
            "value": "United States",
            "readback": "Australia",
            "verified": True,
            "ok": True,
        }
    )
    assert not au_c.ok, au_c

