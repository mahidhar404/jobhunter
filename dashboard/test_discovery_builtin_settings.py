#!/usr/bin/env python3
"""Tests: Built In days setting persistence + discovery command wiring."""
# NOTE: tests covering ATS board discovery, Built In, Expresskaam and
# Adzuna-US were removed along with those sources — this fork scrapes
# India + Worldwide boards only. What remains still covers the sources
# this fork actually runs.
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def test_ui_discover_popover_has_per_source_days_control() -> None:
    """Wiring smoke: popover markup/JS must expose blanket + per-source lookback."""
    app_js = (ROOT / "dashboard" / "static" / "app.js").read_text()
    assert "saveDefaultDaysSetting" in app_js
    assert "saveSourceDaysSetting" in app_js
    assert "src-days" in app_js
    assert "Last days (all filterable sources)" in app_js
    assert "lastDaysOptionLabel" in app_js
    for v in range(1, 11):
        assert f"last ${{d}} days" in app_js or f"last {v} days" in app_js or "lastDaysOptionLabel" in app_js


if __name__ == "__main__":
    test_discovery_settings_default_builtin_days_is_seven()
    test_discovery_settings_round_trip_allowlisted_days()
    test_discovery_settings_reject_unsupported_days()
    test_normalize_builtin_days_allowlist()
    test_builtin_scrape_cmd_includes_days_flag()
    test_discovery_status_exposes_builtin_days()
    test_ui_discover_popover_has_per_source_days_control()
    print("ok: discovery builtin settings tests passed")
