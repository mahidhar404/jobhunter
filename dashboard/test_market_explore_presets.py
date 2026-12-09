"""Unit tests for market explore filter presets storage."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import market_explore_presets as mep  # noqa: E402


def test_normalize_chip_filters_strips_unknown_mode():
    f = mep.normalize_chip_filters({"mode": ["remote", "bogus", "unknown"], "ats": ["Greenhouse"], "city": "Austin, TX"})
    assert f == {"mode": ["remote"], "ats": ["Greenhouse"], "city": "Austin, TX"}


def test_sanitize_store_caps_and_rejects_bad_version():
    with pytest.raises(ValueError):
        mep.sanitize_store({"version": 99, "presets": []})
    store = mep.sanitize_store({
        "version": 1,
        "presets": [{"id": "a1", "name": "Remote GH", "scope": "active", "filters": {"mode": ["remote"], "ats": ["Greenhouse"], "city": ""}}],
        "active_id": "a1",
        "restore": {"scope": "active", "filters": {"mode": [], "ats": [], "city": "Seattle, WA"}},
    })
    assert store["presets"][0]["alerts"]["stub"] is True
    assert store["presets"][0]["alerts"]["enabled"] is False
    assert store["restore"]["filters"]["city"] == "Seattle, WA"


def test_save_load_round_trip(tmp_path):
    mep.set_presets_path(tmp_path / "market_explore_presets.json")
    try:
        payload = mep.default_store()
        payload["presets"] = [{
            "id": "p1",
            "name": "Remote + Austin",
            "scope": "open",
            "filters": {"mode": ["remote"], "ats": [], "city": "Austin, TX"},
        }]
        mep.save_presets(payload)
        loaded = mep.load_presets()
        assert loaded["presets"][0]["name"] == "Remote + Austin"
        assert loaded["presets"][0]["filters"]["city"] == "Austin, TX"
    finally:
        mep.set_presets_path(None)


def test_alerts_stub_never_outbound():
    stub = mep.alerts_stub()
    assert stub["stub"] is True and stub["outbound"] is False and stub["enabled"] is False
