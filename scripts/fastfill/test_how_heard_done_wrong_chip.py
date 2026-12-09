#!/usr/bin/env python3
"""How-Heard chip must match intent — wrong leaf is not done (BBH AGH vs LinkedIn).

Dummy-only — no browser, no live ATS, never submit.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

HOW_HEARD_META = {"type": "HOW_HEARD", "automation_id": "formField-source"}
WRONG_CHIP = "1 item selected, AGH Job Fairs"
NVIDIA_WRONG_CHIP = "1 item selected, 104 Job Bank"
RIGHT_CHIP = "1 item selected, LinkedIn"
INTENT = "LinkedIn"


def test_how_heard_wrong_chip_with_linkedin_intent_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(WRONG_CHIP, HOW_HEARD_META, INTENT)
    assert not v.ok, v
    assert v.reason == "how_heard_chip_wrong", v


def test_nvidia_job_bank_chip_with_linkedin_intent_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(NVIDIA_WRONG_CHIP, HOW_HEARD_META, INTENT)
    assert not v.ok, v
    assert v.reason == "how_heard_chip_wrong", v


def test_partial_typeahead_readback_not_done() -> None:
    from field_done import field_is_done_from_readback

    for rb in ("Datongxueba", "104 Job Bank", "LinkedIn"):
        v = field_is_done_from_readback(rb, HOW_HEARD_META, INTENT)
        assert not v.ok, (rb, v)


def test_how_heard_matching_chip_with_linkedin_intent_is_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(RIGHT_CHIP, HOW_HEARD_META, INTENT)
    assert v.ok, v
    assert v.reason == "how_heard_chip", v


def test_how_heard_bare_linkedin_filter_not_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback("LinkedIn", HOW_HEARD_META, INTENT)
    assert not v.ok, v


def test_how_heard_wrong_chip_without_intent_still_done() -> None:
    from field_done import field_is_done_from_readback

    v = field_is_done_from_readback(WRONG_CHIP, HOW_HEARD_META, None)
    assert v.ok, v
    assert v.reason == "how_heard_chip", v
