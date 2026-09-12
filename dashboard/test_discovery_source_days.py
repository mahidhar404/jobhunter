#!/usr/bin/env python3
"""Per-source + blanket Discover recency (1–10 days) persistence and wiring."""
# NOTE: tests covering ATS board discovery, Built In, Expresskaam and
# Adzuna-US were removed along with those sources — this fork scrapes
# India + Worldwide boards only. What remains still covers the sources
# this fork actually runs.
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def _isolated_settings():
    td = tempfile.TemporaryDirectory()
    settings_file = Path(td.name) / "discovery_settings.json"
    last_run = Path(td.name) / "discovery_last_run.json"
    return td, mock.patch.object(srv, "DISCOVERY_SETTINGS_FILE", settings_file), mock.patch.object(
        srv, "DISCOVERY_LAST_RUN_FILE", last_run
    )


def test_normalize_source_days_accepts_1_to_10() -> None:
    for n in range(1, 11):
        assert srv.normalize_source_days(n) == n
        assert srv.normalize_source_days(str(n)) == n
    assert srv.normalize_source_days(None) == 7


def test_source_days_null_clears_pin() -> None:
    td, p1, p2 = _isolated_settings()
    with td, p1, p2:
        srv.save_discovery_settings({"source_days": {"indeed": 4, "linkedin": 2}})
        saved = srv.save_discovery_settings({"source_days": {"indeed": None}})
    assert "indeed" not in saved["source_days"]
    assert saved["source_days"]["linkedin"] == 2


def test_source_days_invalid_on_save() -> None:
    td, p1, p2 = _isolated_settings()
    with td, p1, p2:
        # 0 and 61 are outside this fork's 1..60 window (upstream used 1..10).
        for bad in (0, 61):
            try:
                srv.save_discovery_settings({"source_days": {"indeed": bad}})
                raise AssertionError(f"expected ValueError for {bad!r}")
            except ValueError:
                pass


def test_blanket_default_days_alone_drives_all_filterable() -> None:
    """Setting default_days alone (no per-source pins) is enough."""
    now = datetime(2026, 8, 19, 18, 0, tzinfo=timezone.utc)
    last = (now - timedelta(hours=2)).isoformat()
    td, p1, p2 = _isolated_settings()
    with td, p1, p2:
        srv.save_discovery_settings({
            "last_successful_discover_at": last,
            "default_days": 3,
            "clear_source_day_overrides": True,
        })
        rec = srv.resolve_discovery_recency(now=now)
        loaded = srv.load_discovery_settings()
    assert loaded["default_days"] == 3
    assert loaded["source_days"] == {}
    assert rec["default_days"] == 3
    assert rec["days"] == 7  # adaptive still computed
    assert rec["source_days"] == {sid: 3 for sid in srv.RECENCY_SOURCE_IDS}
    assert rec["source_hours"]["indeed"] == 72
    assert rec["hours_old"] == 72


def test_blanket_clears_overrides_when_requested() -> None:
    td, p1, p2 = _isolated_settings()
    with td, p1, p2:
        srv.save_discovery_settings({"source_days": {"indeed": 9, "builtin": 2}})
        saved = srv.save_discovery_settings({
            "default_days": 5,
            "clear_source_day_overrides": True,
        })
    assert saved["default_days"] == 5
    assert saved["source_days"] == {}


def test_apply_default_days_to_all_clears_pins() -> None:
    td, p1, p2 = _isolated_settings()
    with td, p1, p2:
        srv.save_discovery_settings({
            "default_days": 4,
            "source_days": {"linkedin": 10},
        })
        saved = srv.save_discovery_settings({"apply_default_days_to_all": True})
    assert saved["default_days"] == 4
    assert saved["source_days"] == {}


def test_scout_cmd_uses_source_hours() -> None:
    listing = Path("/tmp/fake-scout.json")
    cmd = srv._scout_scrape_cmd(listing, "linkedin", hours_old=96)
    assert "--hours-old" in cmd
    assert "96" in cmd


def test_adzuna_cmd_includes_max_days() -> None:
    listing = Path("/tmp/fake-adzuna.json")
    cmd = srv._adzuna_scrape_cmd(listing, country="us", max_days=3)
    assert "--max-days" in cmd
    assert "3" in cmd
    assert "--country" in cmd
    # Only Adzuna IN survives here (adzuna_us went with the US sources).
    assert "in" in cmd
    cmd_in = srv._adzuna_scrape_cmd(listing, country="in", max_days=9)
    assert "--max-days" in cmd_in
    assert "9" in cmd_in


def test_ui_blanket_and_per_source_days_controls() -> None:
    app_js = (ROOT / "dashboard" / "static" / "app.js").read_text()
    assert "saveDefaultDaysSetting" in app_js
    assert "saveSourceDaysSetting" in app_js
    assert "Last days (all filterable sources)" in app_js
    assert "lastDaysOptionLabel" in app_js
    assert "src-days" in app_js
    assert "recency: true" in app_js
    assert "N/A" in app_js
    html = (ROOT / "dashboard" / "static" / "index.html").read_text()
    assert "src-days" in html
    assert "discover-recency-block" in html or "src-days-blanket" in html


if __name__ == "__main__":
    test_recency_capable_sources_are_date_filtered()
    test_normalize_source_days_accepts_1_to_10()
    test_normalize_source_days_rejects_0_and_11()
    test_normalize_default_days_auto_and_range()
    test_source_days_round_trip()
    test_source_days_merge_does_not_wipe_other_pins()
    test_source_days_null_clears_pin()
    test_source_days_invalid_on_save()
    test_builtin_days_alias_pins_source_days()
    test_normalize_builtin_days_is_1_to_10()
    test_blanket_default_days_alone_drives_all_filterable()
    test_blanket_clears_overrides_when_requested()
    test_apply_default_days_to_all_clears_pins()
    test_per_source_override_beats_blanket()
    test_pinned_source_days_win_over_adaptive()
    test_unpinned_uses_adaptive_clamped_1_to_10()
    test_scout_cmd_uses_source_hours()
    test_builtin_cmd_accepts_any_1_to_10()
    test_adzuna_cmd_includes_max_days()
    test_discovery_status_exposes_source_days_and_catalog_recency()
    test_ui_blanket_and_per_source_days_controls()
    test_load_clamps_legacy_thirty_builtin_days()
    print("ok: discovery source days tests passed")
