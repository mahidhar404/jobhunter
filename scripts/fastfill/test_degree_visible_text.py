"""Degree visible-text reader: hidden Workday id vs MS.

Pure units — never starts Chrome. Aero widgets stash ``2788cf62`` on a
hidden input while the listbox button shows ``MS``.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from field_done import field_is_done_from_readback, field_is_done_from_row
from field_map import DEGREE
from fill_verify import (
    degree_live_readback_ok,
    degree_text_is_master,
    is_verified_fill_row,
    visible_degree_readback,
)
from verified_select import looks_like_workday_internal_id

import exp_workday_selectors as wd


AERO_HASH = "2788cf62"
UUID = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
HEX32 = "8501f3d174481001e77134636df80000"
INTENT = "Master's Degree"


def test_hidden_id_vs_ms_tokens():
    assert looks_like_workday_internal_id(AERO_HASH)
    assert looks_like_workday_internal_id(UUID)
    assert looks_like_workday_internal_id(HEX32)
    assert looks_like_workday_internal_id("8ad570cd421e10e1a4821a0d8ffc2e82")
    for t in ("MS", "M.S.", "MBA", "Master's Degree", "Masters", "20241028"):
        assert not looks_like_workday_internal_id(t), t


def test_visible_reader_prefers_ms_over_hidden_id():
    assert (
        visible_degree_readback(button_text="MS", input_value=AERO_HASH)
        == "MS"
    )
    assert (
        visible_degree_readback(
            button_text="Select One",
            input_value=AERO_HASH,
            wrapper_text="Degree* MS",
        )
        == "MS"
    )
    assert (
        visible_degree_readback(
            button_text="",
            input_value=AERO_HASH,
            wrapper_text=f"Degree* {AERO_HASH}",
        )
        == ""
    )
    assert visible_degree_readback(input_value=AERO_HASH) == ""
    assert visible_degree_readback(button_text=AERO_HASH, wrapper_text="Degree*") == ""
    assert (
        visible_degree_readback(
            button_text="Select One",
            input_value=HEX32,
            wrapper_text=f"Degree* {HEX32}",
        )
        == ""
    )
    assert (
        visible_degree_readback(
            button_text="Master's Degree",
            input_value=UUID,
        )
        == "Master's Degree"
    )


def test_degree_text_is_master_rejects_hash():
    for t in ("MS", "M.S.", "MBA", "Master's Degree", "Masters Degree", "Degree* MS"):
        assert degree_text_is_master(t), t
        assert wd._degree_text_is_master(t), t
    for t in ("", "Select One", "Bachelor's Degree", AERO_HASH, UUID, HEX32,
              f"Degree* {AERO_HASH}", "Degree*"):
        assert not degree_text_is_master(t), t
        assert not wd._degree_text_is_master(t), t


def test_live_readback_ok_hidden_id_vs_ms():
    assert degree_live_readback_ok("MS", INTENT)
    assert degree_live_readback_ok("Degree*\nMaster", INTENT)
    assert degree_live_readback_ok("Master's Degree", INTENT)
    assert not degree_live_readback_ok(AERO_HASH, INTENT)
    assert not degree_live_readback_ok(f"Degree* {AERO_HASH}", INTENT)
    assert not degree_live_readback_ok("", INTENT)
    assert not degree_live_readback_ok("Select One", INTENT)
    assert not degree_live_readback_ok("Apply Manually", INTENT)
    assert not degree_live_readback_ok("Bachelor's Degree", INTENT)


def test_field_done_and_verify_row_hash_vs_ms():
    meta = {"type": DEGREE, "automation_id": "formField-degree"}
    assert field_is_done_from_readback("MS", meta, INTENT).ok
    assert field_is_done_from_readback("Degree*\nMaster", meta, INTENT).ok
    hash_v = field_is_done_from_readback(AERO_HASH, meta, INTENT)
    assert not hash_v.ok
    assert hash_v.reason == "degree_hash_readback"
    wrap = field_is_done_from_readback(f"Degree* {AERO_HASH}", meta, INTENT)
    assert not wrap.ok
    assert wrap.reason == "degree_hash_readback"

    ok_row = {
        "type": DEGREE,
        "value": INTENT,
        "readback": "MS",
        "verified": True,
        "ok": True,
    }
    assert is_verified_fill_row(ok_row) is True
    bad_row = {
        "type": "select_one:Degree",
        "value": INTENT,
        "readback": AERO_HASH,
        "verified": True,
        "ok": True,
    }
    assert is_verified_fill_row(bad_row) is False
    assert field_is_done_from_row(bad_row).ok is False


if __name__ == "__main__":
    test_hidden_id_vs_ms_tokens()
    test_visible_reader_prefers_ms_over_hidden_id()
    test_degree_text_is_master_rejects_hash()
    test_live_readback_ok_hidden_id_vs_ms()
    test_field_done_and_verify_row_hash_vs_ms()
    print("test_degree_visible_text: OK")
