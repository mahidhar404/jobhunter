#!/usr/bin/env python3
"""Focused unit tests for Indian poll sources, India tagging, and Open visibility."""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

import continuous_poll as cp  # noqa: E402
import discovery_filters as df  # noqa: E402
import discovery_sources as ds  # noqa: E402
import poll_units as pu  # noqa: E402
import scrape_adzuna as sa  # noqa: E402
import scrape_expresskaam as se  # noqa: E402
import scrape_internshala as si  # noqa: E402


def test_india_sources_wired_in_catalog_and_poll() -> None:
    for sid in ("internshala", "adzuna", "expresskaam_in"):
        assert sid in ds.DISCOVERY_SOURCE_IDS
        assert sid in ds.INDIA_ONLY_SOURCE_IDS
        assert sid in ds.INDIA_SOURCE_SCRIPTS
        assert sid in cp.FEEDS_FAMILY_IDS
        assert sid in cp.DEFAULT_INTERVALS_S
        assert sid in cp.SOURCE_BUCKET
        assert sid in cp.catalog_source_ids(india=True)
        assert pu.source_mean_s(sid) > 0
        assert pu.source_tmax_s(sid) > 0


def test_expresskaam_in_scrape_cmd_and_normalize() -> None:
    cmd = cp.build_scrape_cmd("expresskaam_in", Path("/tmp/ek-in.json"), lookback_days=2, skip_urls=None)
    assert "--country" in cmd
    assert cmd[cmd.index("--country") + 1] == "India"
    assert se.resolve_country("in") == "India"
    assert se.resolve_country("india") == "India"

    row = se.normalize_job(
        {
            "id": "ek-1",
            "title": "Machine Learning Engineer",
            "url": "https://example.com/jobs/1",
            "description": "Build ML models in Python.",
            "locations": [],
            "remote_type": "Remote",
            "source_name": "Acme",
            "posted_date": "2026-11-27",
        },
        country="India",
    )
    assert row is not None
    assert row["search_term"] == "india:expresskaam"
    assert row["location"] == "Remote, India"
    assert df.is_india_location(row["location"])


def test_adzuna_in_has_independent_fetch_gate_and_term_cursor() -> None:
    now = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        us_gate = td_path / "adzuna_us_fetch_gate.json"
        in_gate = td_path / "adzuna_in_fetch_gate.json"
        with mock.patch.object(cp, "ADZUNA_FETCH_GATE_FILE", us_gate), \
             mock.patch.object(cp, "ADZUNA_IN_FETCH_GATE_FILE", in_gate):
            assert cp.claim_adzuna_fetch_gate(now, source_id="adzuna_us") is True
            # US gate is now claimed, but India gate must NOT be starved.
            assert cp.claim_adzuna_fetch_gate(now, source_id="adzuna_us") is False
            assert cp.claim_adzuna_fetch_gate(now, source_id="adzuna") is True
            assert cp.claim_adzuna_fetch_gate(now, source_id="adzuna") is False

    state = {"adzuna_term_idx": 0, "adzuna_in_term_idx": 0}
    t_us = cp._next_adzuna_term(state, source_id="adzuna_us")
    t_in = cp._next_adzuna_term(state, source_id="adzuna")
    assert t_us == t_in  # both start at term 0 independently
    assert state["adzuna_term_idx"] == 1
    assert state["adzuna_in_term_idx"] == 1
    assert state.get("_adzuna_term_idx_dirty") is True
    assert state.get("_adzuna_in_term_idx_dirty") is True


def test_indeed_scout_includes_india_when_discover_india_on() -> None:
    with mock.patch.object(cp, "load_discover_india", return_value=True):
        cmd_indeed = cp.build_scrape_cmd("indeed", Path("/tmp/indeed.json"), lookback_days=1, skip_urls=None)
        cmd_li = cp.build_scrape_cmd("linkedin", Path("/tmp/li.json"), lookback_days=1, skip_urls=None)
        assert cmd_indeed[cmd_indeed.index("--regions") + 1] == "us,india"
        assert cmd_li[cmd_li.index("--regions") + 1] == "us"
        assert cp._discovery_regions_for_poll() == "us,india"

    with mock.patch.object(cp, "load_discover_india", return_value=False):
        cmd_indeed_us = cp.build_scrape_cmd("indeed", Path("/tmp/indeed.json"), lookback_days=1, skip_urls=None)
        assert cmd_indeed_us[cmd_indeed_us.index("--regions") + 1] == "us"


def test_india_tagging_cities_and_source_hints() -> None:
    for city in ("Hosur", "Navi Mumbai", "Faridabad", "Mohali", "Greater Noida", "Dehradun"):
        assert df.is_india_location(city), f"expected India location for {city}"
        assert df.region_for_job(title="ML Engineer", location=city) == "india"

    # Generic location from India-only source / URL / search_term must still tag India.
    assert df.region_for_job(title="ML Engineer", location="Work from home", source="internshala") == "india"
    assert df.region_for_job(
        title="Data Scientist",
        location="Remote",
        source="adzuna",
        url="https://www.adzuna.in/details/5980462891",
    ) == "india"
    assert df.region_for_job(
        title="AI Engineer",
        location="",
        source="expresskaam",
        search_term="india:expresskaam",
    ) == "india"

    # India job must NOT be pruned as non_us_location when India region is enabled.
    reason = df.auto_delete_reason(
        title="Machine Learning Engineer",
        location="Bengaluru, Karnataka",
        description="Build ML pipelines.",
        regions=("us", "india"),
    )
    assert reason is None


def test_internshala_and_adzuna_in_normalize_generic_locations() -> None:
    html = """
    <div class="individual_internship" data-href="/job/detail/ml-eng-123">
      <h3 class="job-internship-name">ML Engineer</h3>
      <p class="company-name">Acme</p>
      <div class="locations"><a>Work from home</a></div>
    </div>
    """
    rows = si.parse_html(html, search_term="machine learning")
    assert len(rows) == 1
    assert rows[0]["location"] == "Work from home, India"
    assert df.is_india_location(rows[0]["location"])

    arows = sa.normalize_results(
        {
            "results": [
                {
                    "id": "999",
                    "title": "Data Scientist",
                    "redirect_url": "https://www.adzuna.in/details/999",
                    "company": {"display_name": "Acme"},
                    "location": {"display_name": "Remote"},
                    "description": "Python ML",
                    "created": "2026-11-27T01:00:00Z",
                }
            ]
        },
        search_term="data scientist",
        country="in",
    )
    assert len(arows) == 1
    assert arows[0]["location"] == "Remote, India"
    assert df.is_india_location(arows[0]["location"])
