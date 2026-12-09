#!/usr/bin/env python3
"""ADDRESS_STATE value-commit readback: must match intent, not merely nonempty.

Dummy-only — no browser, no live ATS, never submit.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from field_map import ADDRESS_STATE

STATE_META = {
    "type": ADDRESS_STATE,
    "automation_id": "addressSection_countryRegion",
}
INTENT = "Illinois"


def test_address_state_wrong_territory_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("American Samoa", STATE_META, INTENT)
    assert not v.ok, v
    assert v.reason == "text_mismatch", v


def test_address_state_illinois_readback_is_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("Illinois", STATE_META, INTENT)
    assert v.ok, v
    assert v.reason == "state_match", v


def test_address_state_il_abbrev_readback_is_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("IL", STATE_META, INTENT)
    assert v.ok, v
    assert v.reason == "state_match", v


def test_address_state_empty_or_placeholder_not_done() -> None:
    from field_done import field_is_done_from_readback

    empty = field_is_done_from_readback("", STATE_META, INTENT)
    assert not empty.ok, empty
    assert empty.reason == "empty_readback", empty

    placeholder = field_is_done_from_readback("Select One", STATE_META, INTENT)
    assert not placeholder.ok, placeholder
    assert placeholder.reason == "placeholder_or_uncommitted", placeholder
