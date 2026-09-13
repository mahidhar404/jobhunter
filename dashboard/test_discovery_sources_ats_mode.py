#!/usr/bin/env python3
"""Tests: server-persisted Discover source toggles + HOT/full ATS mode."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import server as srv  # noqa: E402


def _isolated_settings():
    td = tempfile.TemporaryDirectory()
    settings_file = Path(td.name) / "discovery_settings.json"
    return td, mock.patch.object(srv, "DISCOVERY_SETTINGS_FILE", settings_file)


def test_discover_sources_default_none_until_saved() -> None:
    td, p = _isolated_settings()
    with td, p:
        loaded = srv.load_discovery_settings()
        assert loaded["discover_sources"] is None
        assert loaded["ats_fetch_mode"] == "hot"


def test_discover_sources_round_trip() -> None:
    td, p = _isolated_settings()
    with td, p:
        saved = srv.save_discovery_settings({
            "discover_sources": {"indeed": True, "linkedin": False, "greenhouse": True},
        })
        assert saved["discover_sources"]["indeed"] is True
        assert saved["discover_sources"]["linkedin"] is False
        assert saved["discover_sources"]["greenhouse"] is True
        # India-only stay off by default when not mentioned
        assert saved["discover_sources"]["adzuna"] is False
        reloaded = srv.load_discovery_settings()
        assert reloaded["discover_sources"] == saved["discover_sources"]


def test_discover_sources_rejects_all_off() -> None:
    td, p = _isolated_settings()
    with td, p:
        saved = srv.save_discovery_settings({
            "discover_sources": {sid: False for sid in srv.DISCOVERY_SOURCE_IDS},
        })
        assert any(saved["discover_sources"].values())


def test_ats_fetch_mode_round_trip_and_env_sync() -> None:
    td, p = _isolated_settings()
    with td, p:
        with mock.patch.dict(os.environ, {}, clear=False):
            saved = srv.save_discovery_settings({"ats_fetch_mode": "full"})
            assert saved["ats_fetch_mode"] == "full"
            assert os.environ.get("JOBHUNTER_ATS_FETCH_MODE") == "full"
            assert srv._ats_fetch_mode() == "full"
            saved2 = srv.save_discovery_settings({"ats_fetch_mode": "hot"})
            assert saved2["ats_fetch_mode"] == "hot"
            assert os.environ.get("JOBHUNTER_ATS_FETCH_MODE") == "hot"


def test_ats_fetch_mode_aliases() -> None:
    assert srv._normalize_ats_fetch_mode("delta") == "hot"
    assert srv._normalize_ats_fetch_mode("cold") == "full"
    assert srv._normalize_ats_fetch_mode("FULL") == "full"


def test_apply_dashboard_env_defaults_prefers_settings() -> None:
    td, p = _isolated_settings()
    with td, p:
        srv.save_discovery_settings({"ats_fetch_mode": "full"})
        with mock.patch.dict(os.environ, {}, clear=True):
            srv._apply_dashboard_env_defaults()
            assert os.environ["JOBHUNTER_ATS_FETCH_MODE"] == "full"
        # Explicit env without a saved key would win; with saved key, settings win.
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_FETCH_MODE": "hot"}, clear=True):
            srv._apply_dashboard_env_defaults()
            assert os.environ["JOBHUNTER_ATS_FETCH_MODE"] == "full"


def test_apply_dashboard_env_defaults_disables_listing_conditional() -> None:
    td, p = _isolated_settings()
    with td, p:
        with mock.patch.dict(os.environ, {
            "JOBHUNTER_LISTING_CONDITIONAL": "1",
            "JOBHUNTER_FINGERPRINT_GATE": "1",
        }, clear=True):
            srv._apply_dashboard_env_defaults()
            assert os.environ["JOBHUNTER_ATS_FETCH_MODE"] == "hot"
            assert os.environ["JOBHUNTER_LISTING_CONDITIONAL"] == "0"
            assert os.environ["JOBHUNTER_FINGERPRINT_GATE"] == "0"


def test_discovery_status_exposes_sources_and_ats_mode() -> None:
    td, p = _isolated_settings()
    with td, p:
        srv.save_discovery_settings({
            "discover_sources": {"linkedin": True, "indeed": False},
            "ats_fetch_mode": "full",
        })
        status = srv.discovery_status()
        assert status["ats_fetch_mode"] == "full"
        assert status["ats_hot_mode"] is False
        assert status["discover_sources_set"] is True
        assert status["discover_sources"]["linkedin"] is True
        assert status["discover_sources"]["indeed"] is False


def test_enabled_sources_from_settings_when_saved() -> None:
    td, p = _isolated_settings()
    with td, p:
        srv.save_discovery_settings({
            "discover_sources": {"linkedin": True, "indeed": False, "greenhouse": True},
        })
        enabled = srv.enabled_sources_from_settings()
        assert "linkedin" in enabled
        assert "greenhouse" in enabled
        assert "indeed" not in enabled


def test_parse_enabled_sources_accepts_discover_sources_map() -> None:
    parsed = srv._parse_enabled_sources({
        "discover_sources": {"indeed": False, "linkedin": True},
    })
    assert parsed == {"linkedin"}


def test_handle_discover_empty_post_uses_saved_toggles() -> None:
    """Cron/scheduler POST {} must honor persisted discover_sources."""
    td, p = _isolated_settings()
    with td, p:
        srv.save_discovery_settings({
            "discover_sources": {
                sid: (sid == "linkedin") for sid in srv.DISCOVERY_SOURCE_IDS
            },
        })
        parsed = srv._parse_enabled_sources({})
        assert parsed is None
        enabled = parsed if parsed is not None else srv.enabled_sources_from_settings()
        assert enabled == {"linkedin"}


def test_write_discovery_skip_urls_reuses_unchanged_mtime() -> None:
    td, p = _isolated_settings()
    with td, p:
        skip = Path(td.name) / "skip.json"
        listing = Path(td.name) / "listing.json"
        listing.write_text("[]\n")
        calls = {"n": 0}

        def fake_load(extra_listing_paths=None):
            calls["n"] += 1
            return {"https://example.com/j/1"}

        def fake_write(path, keys):
            Path(path).write_text("[]\n")

        srv._discovery_skip_urls_cache["key"] = None
        with mock.patch("known_job_urls.load_known_url_keys", fake_load), \
             mock.patch("known_job_urls.write_skip_urls_file", fake_write):
            srv._write_discovery_skip_urls(skip, [listing], force=True)
            srv._write_discovery_skip_urls(skip, [listing], force=False)
        assert calls["n"] == 1


def test_scout_scrape_cmd_region_gap() -> None:
    listing = Path("/tmp/indeed.json")
    cmd = srv._scout_scrape_cmd(listing, "indeed", hours_old=48, regions=["us"])
    assert "--regions" in cmd
    assert cmd[cmd.index("--regions") + 1] == "us"


def test_ui_wires_server_sources_and_ats_toggle() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    assert "syncDiscoverySourcesFromStatus" in js
    assert "saveAtsFetchMode" in js
    assert "discover_sources" in js
    assert "ats-mode-toggle" in js
    assert "ats-mode-btn" in html or "ats-mode-btn" in js
    assert "full catch-up" in js.lower()


if __name__ == "__main__":
    test_discover_sources_default_none_until_saved()
    test_discover_sources_round_trip()
    test_discover_sources_rejects_all_off()
    test_ats_fetch_mode_round_trip_and_env_sync()
    test_ats_fetch_mode_aliases()
    test_apply_dashboard_env_defaults_prefers_settings()
    test_apply_dashboard_env_defaults_disables_listing_conditional()
    test_discovery_status_exposes_sources_and_ats_mode()
    test_enabled_sources_from_settings_when_saved()
    test_parse_enabled_sources_accepts_discover_sources_map()
    test_handle_discover_empty_post_uses_saved_toggles()
    test_write_discovery_skip_urls_reuses_unchanged_mtime()
    test_scout_scrape_cmd_region_gap()
    test_ui_wires_server_sources_and_ats_toggle()
    print("ok: discovery sources + ATS mode tests passed")
