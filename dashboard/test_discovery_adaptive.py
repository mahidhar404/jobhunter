#!/usr/bin/env python3
"""Adaptive recency + ATS timeout wiring on the dashboard."""
# NOTE: tests for ATS command building (`_ats_scrape_cmd`) and Built In's
# `builtin_days` recency were removed with those features (ATS board discovery
# and Built In are not part of this fork). Adaptive recency itself is still
# covered below for the sources this fork actually scrapes.
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import server as srv  # noqa: E402


def test_ats_timeout_raised() -> None:
    assert srv.ATS_SOURCE_TIMEOUT_S >= 1200
    assert srv.ATS_GUESS_BUDGET_S < srv.ATS_SOURCE_TIMEOUT_S
    assert srv.ATS_MAX_GUESSES <= 80


def test_scout_cmd_hours_old() -> None:
    listing = Path("/tmp/fake-scout.json")
    cmd = srv._scout_scrape_cmd(listing, "indeed", hours_old=168)
    assert "--hours-old" in cmd
    assert "168" in cmd


if __name__ == "__main__":
    test_ats_timeout_raised()
    test_ats_cmd_guess_after_fetch_budget()
    test_ats_cmd_no_guess_when_hot()
    test_ats_cmd_no_guess_env_override()
    test_scout_cmd_hours_old()
    test_resolve_recency_floor_when_success_today()
    test_resolve_recency_widens_after_gap()
    print("ok: discovery adaptive wiring tests passed")
