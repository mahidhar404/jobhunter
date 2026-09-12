#!/usr/bin/env python3
"""Discovery catalog / listing-path tests for new sources."""
# NOTE: tests covering ATS board discovery, Built In, Expresskaam and
# Adzuna-US were removed along with those sources — this fork scrapes
# India + Worldwide boards only. What remains still covers the sources
# this fork actually runs.
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def test_us_feed_sources_not_india_only() -> None:
    for sid in srv.US_FEED_SOURCE_IDS:
        assert sid not in srv.INDIA_ONLY_SOURCE_IDS


def test_us_feed_scripts_exist() -> None:
    for sid, path in srv.US_FEED_SOURCE_SCRIPTS.items():
        assert path.is_file(), f"missing scraper for {sid}: {path}"


def test_expresskaam_scrape_cmd_includes_filters_and_days() -> None:
    listing = Path("/tmp/fake-expresskaam.json")
    cmd = srv._expresskaam_scrape_cmd(listing, skip_urls_file=None, days=7)
    assert str(srv.EXPRESSKAAM_SCRIPT) in cmd
    assert "--country" in cmd and "United States" in cmd
    assert "--job-category" in cmd and "Technology" in cmd
    assert "--days" in cmd and "7" in cmd
    assert "--out" in cmd and str(listing) in cmd


def test_js_catalog_matches_server_defs() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text()
    start = js.index("const DISCOVERY_SOURCE_CATALOG = [")
    block = js[start: js.index("];", start) + 2]
    js_ids = []
    for line in block.splitlines():
        if 'id: "' not in line:
            continue
        js_ids.append(line.split('id: "', 1)[1].split('"', 1)[0])
    assert js_ids == list(srv.DISCOVERY_SOURCE_IDS)


if __name__ == "__main__":
    test_new_discovery_sources_in_catalog()
    test_ats_sources_include_new_platforms()
    test_us_feed_sources_not_india_only()
    test_listing_paths_for_new_sources()
    test_pre_ats_includes_feeds_not_ats()
    test_expresskaam_script_exists()
    test_expresskaam_scrape_cmd_includes_filters_and_days()
    test_expresskaam_parse_wrote_listings_log_line()
    test_us_feed_scripts_exist()
    test_js_catalog_matches_server_defs()
    test_us_feed_log_lines_map_to_source_ids()
    print("ok: discovery source defs tests passed")
