#!/usr/bin/env python3
"""Discovery catalog / listing-path tests for new sources."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def test_new_discovery_sources_in_catalog() -> None:
    ids = set(srv.DISCOVERY_SOURCE_IDS)
    for sid in (
        "teamtailor", "jazzhr", "pinpoint",
        "remoteok", "remotive", "himalayas", "jobicy", "rss_feeds",
        "startupjobs", "fourdayweek", "hackernews",
        "expresskaam", "adzuna_us",
    ):
        assert sid in ids, f"missing {sid} in DISCOVERY_SOURCE_DEFS"


def test_ats_sources_include_new_platforms() -> None:
    for sid in ("teamtailor", "jazzhr", "pinpoint"):
        assert sid in srv.ATS_SOURCE_IDS


def test_us_feed_sources_not_india_only() -> None:
    for sid in srv.US_FEED_SOURCE_IDS:
        assert sid not in srv.INDIA_ONLY_SOURCE_IDS


def test_listing_paths_for_new_sources() -> None:
    today = "2026-08-19"
    assert srv._source_listing_path(today, "adzuna_us").name == f"{today}-adzuna-us.json"
    assert srv._source_listing_path(today, "remoteok").name == f"{today}-remoteok.json"
    assert srv._source_listing_path(today, "remotive").name == f"{today}-remotive.json"
    assert srv._source_listing_path(today, "himalayas").name == f"{today}-himalayas.json"
    assert srv._source_listing_path(today, "jobicy").name == f"{today}-jobicy.json"
    assert srv._source_listing_path(today, "rss_feeds").name == f"{today}-rss_feeds.json"
    assert srv._source_listing_path(today, "startupjobs").name == f"{today}-startupjobs.json"
    assert srv._source_listing_path(today, "fourdayweek").name == f"{today}-fourdayweek.json"
    assert srv._source_listing_path(today, "hackernews").name == f"{today}-hackernews.json"
    assert srv._source_listing_path(today, "jobright").name == f"{today}-jobright.json"
    assert srv._source_listing_path(today, "expresskaam").name == f"{today}-expresskaam.json"
    assert srv._source_listing_path(today, "teamtailor").name == f"{today}-ats-teamtailor.json"
    assert srv._source_listing_path(today, "jazzhr").name == f"{today}-ats-jazzhr.json"
    assert srv._source_listing_path(today, "pinpoint").name == f"{today}-ats-pinpoint.json"


def test_pre_ats_includes_feeds_not_ats() -> None:
    pre = set(srv.PRE_ATS_SOURCE_IDS)
    ats = set(srv.ATS_SOURCE_IDS)
    for sid in (
        "remoteok", "remotive", "himalayas", "jobicy", "rss_feeds",
        "startupjobs", "fourdayweek", "hackernews",
        "expresskaam", "adzuna_us",
    ):
        assert sid in pre and sid not in ats
    assert "expresskaam" in pre
    assert "greenhouse" not in pre and "greenhouse" in ats


def test_us_feed_scripts_exist() -> None:
    for sid, path in srv.US_FEED_SOURCE_SCRIPTS.items():
        assert path.is_file(), f"missing scraper for {sid}: {path}"


def test_expresskaam_script_exists() -> None:
    assert srv.EXPRESSKAAM_SCRIPT.is_file()


def test_expresskaam_scrape_cmd_includes_filters_and_days() -> None:
    listing = Path("/tmp/fake-expresskaam.json")
    cmd = srv._expresskaam_scrape_cmd(listing, skip_urls_file=None, days=7)
    assert str(srv.EXPRESSKAAM_SCRIPT) in cmd
    assert "--country" in cmd and "United States" in cmd
    assert "--job-category" in cmd and "Technology" in cmd
    assert "--days" in cmd and "7" in cmd
    assert "--out" in cmd and str(listing) in cmd


def test_expresskaam_parse_wrote_listings_log_line() -> None:
    srv._discovery_state["sources"] = srv._empty_discovery_sources({"expresskaam"})
    srv._parse_discovery_log_line(
        "wrote 42 listings -> /tmp/listings/2026-08-24-expresskaam.json",
        "expresskaam",
    )
    row = next(s for s in srv._discovery_state["sources"] if s["id"] == "expresskaam")
    assert row["count"] == 42
    assert row["status"] == "collecting"


def test_catalog_excludes_deleted_india_boards() -> None:
    for sid in ("hirist", "cutshort"):
        assert sid not in srv.DISCOVERY_SOURCE_IDS
        assert sid not in srv.BROKEN_SOURCE_IDS
        assert sid not in srv.PRE_ATS_SOURCE_IDS
        assert sid not in srv.INDIA_ONLY_SOURCE_IDS
        assert sid not in srv.INDIA_SOURCE_SCRIPTS
    assert "internshala" in srv.INDIA_ONLY_SOURCE_IDS
    assert "expresskaam" in srv.PRE_ATS_SOURCE_IDS


def test_js_catalog_matches_server_defs() -> None:
    snap = (ROOT / "dashboard" / "static" / "filters_snapshot.js").read_text(encoding="utf-8")
    start = snap.index("var DISCOVERY_SOURCE_CATALOG = ")
    block = snap[start: snap.index("];", start) + 2]
    js_ids = []
    for line in block.splitlines():
        if '"id": "' not in line:
            continue
        js_ids.append(line.split('"id": "', 1)[1].split('"', 1)[0])
    assert js_ids == list(srv.DISCOVERY_SOURCE_IDS)
    assert len(js_ids) >= 25
    app_js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "window.DISCOVERY_SOURCE_CATALOG" in app_js
    assert "function mergedDiscoverySourceCatalog" in app_js
    assert "function discoverySourceFilterEntries" in app_js
    assert "jobs.flatMap(j => jobSourceNames" not in app_js
    assert "data-catalog-count=" in app_js


def test_idle_status_hydrates_full_source_rows() -> None:
    with srv._discovery_lock:
        srv._discovery_state["sources"] = []
        srv._discovery_state["enabled_sources"] = list(srv.DISCOVERY_SOURCE_IDS)
    status = srv.discovery_status()
    ids = [row["id"] for row in status["sources"]]
    assert ids == list(srv.DISCOVERY_SOURCE_IDS)
    assert [row["id"] for row in status["source_catalog"]] == list(srv.DISCOVERY_SOURCE_IDS)


def test_us_feed_log_lines_map_to_source_ids() -> None:
    samples = {
        "remoteok": "  got 4 relevant results from remoteok/api",
        "remotive": "  got 3 relevant results from remotive/api",
        "jobicy": "  got 2 relevant results from jobicy/api",
        "rss_feeds": "  got 7 relevant results from rss-feeds/all",
        "startupjobs": "  got 6 relevant results from startupjobs/api",
        "fourdayweek": "  got 4 relevant results from fourdayweek/api",
        "hackernews": "  got 2 relevant results from hackernews/api",
        "adzuna_us": "  got 5 results from adzuna-us/data engineer p1",
    }
    srv._discovery_state["sources"] = srv._empty_discovery_sources(set(samples))
    for sid, line in samples.items():
        srv._parse_discovery_log_line(line, "us_feed")
        row = next(s for s in srv._discovery_state["sources"] if s["id"] == sid)
        assert row["count"] > 0, f"{sid} count not updated from {line!r}"
        assert row["status"] == "collecting"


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
    test_idle_status_hydrates_full_source_rows()
    test_catalog_excludes_deleted_india_boards()
    test_us_feed_log_lines_map_to_source_ids()
    print("ok: discovery source defs tests passed")
