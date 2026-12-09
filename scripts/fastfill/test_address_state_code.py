"""Reject bogus two-letter state codes (e.g. MW) from resume headers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from address_resolver import (
    extract_resume_city_state,
    resolve_address_from_text,
    resolve_apartment_address,
)


def _bank(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "remote_default": {"city": "Chicago", "state": "IL"},
                "addresses": [],
            }
        )
    )


def test_header_mw_then_il_resolves_to_il() -> None:
    header = """
    Test Dummy
    MSK, MW | dummy@example.test
    Springfield, IL
    """
    assert extract_resume_city_state(header) == ("Springfield", "IL")


def test_header_only_mw_falls_back_to_remote_default_il(tmp_path: Path) -> None:
    bank = tmp_path / "addresses.json"
    _bank(bank)
    header = """
    Test Dummy
    MSK, MW | dummy@example.test
    """
    assert extract_resume_city_state(header) is None
    address = resolve_address_from_text(header, bank_path=bank)
    assert address["state"] == "IL"
    assert address["city"] == "Chicago"


def test_resolve_apartment_address_rejects_unknown_state(tmp_path: Path) -> None:
    bank = tmp_path / "addresses.json"
    _bank(bank)
    with pytest.raises(ValueError, match="unknown US state code"):
        resolve_apartment_address("Nowhere", "MW", bank_path=bank)
