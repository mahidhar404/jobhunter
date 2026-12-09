#!/usr/bin/env python3
"""Offline tests: iframe / SPA family form discovery (no browser)."""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from iframe_ctx import (
    BOUNDED_DISCOVERY_BUDGET_MS,
    BOUNDED_DISCOVERY_STEP_MS,
    _FORM_FAMILY_EVIDENCE_SELECTORS,
    detect_access_wall_blocker,
    form_reached_from_signal,
    merge_evidence_selectors,
    pick_fill_context,
)


def test_merge_evidence_includes_family_markers():
    merged = merge_evidence_selectors(["input#custom"])
    assert "input[name='css_loginName']" in merged
    assert "input#custom" in merged
    assert merged[0] in _FORM_FAMILY_EVIDENCE_SELECTORS


def test_family_hard_markers_reach_with_one_input():
    assert form_reached_from_signal(
        ["input[name='css_loginName']"], 1, "https://careers.example.com/jobs/1"
    )
    assert form_reached_from_signal(
        ["input[id$='dialogForm-email']"], 1, "https://taleo.example/job"
    )
    assert form_reached_from_signal(
        ["input[id='cntryFields.firstName']"], 1, "https://phenom.example/jobs/1"
    )
    assert form_reached_from_signal(
        ["#field-email"], 1, "https://acme.jobs.personio.com/job/1"
    )
    assert form_reached_from_signal(
        ["input[name='candidate[email]']"], 1, "https://acme.recruitee.com/o/x"
    )
    assert form_reached_from_signal(
        ["input[id*='givenName' i]"], 1, "https://oraclecloud.example/hcmUI/CandidateExperience/"
    )


def test_soft_email_alone_not_reached_on_jd():
    assert not form_reached_from_signal(
        ["input[type='email']"], 1, "https://careers.example.com/jobs/1"
    )


def test_soft_email_reached_on_apply_path_with_two_inputs():
    assert form_reached_from_signal(
        ["input[type='email']"], 2, "https://careers.example.com/apply/1"
    )


def test_detect_akamai_wall_blocker():
    assert detect_access_wall_blocker(
        "Access Denied\nReference #18.akamai",
        url="https://careers.example.com/apply",
    ) == "akamai_wall"
    assert detect_access_wall_blocker("", url="https://x.edgesuite.net/foo") == "akamai_wall"


def test_bounded_poll_constants():
    assert BOUNDED_DISCOVERY_BUDGET_MS == 8000
    assert 200 <= BOUNDED_DISCOVERY_STEP_MS <= 500


def test_pick_fill_context_bounded_poll_stops_without_browser():
    page = MagicMock()
    page.url = "https://careers.example.com/jobs/1"
    page.frames = []
    page.main_frame = page
    page.is_closed = MagicMock(return_value=False)

    async def _eval(js, *args):
        if "for (const sel of sels)" in js:
            return []
        return 0

    page.evaluate = AsyncMock(side_effect=_eval)

    async def _run():
        t0 = time.time()
        ctx = await pick_fill_context(page, bounded_poll_ms=600)
        elapsed_ms = (time.time() - t0) * 1000
        return ctx, elapsed_ms

    ctx, elapsed_ms = asyncio.run(_run())
    assert not ctx.get("reached")
    assert elapsed_ms >= 500
    assert elapsed_ms < 2500
    assert ctx.get("discovery_poll_ms", 0) >= 500


def test_maybe_prefer_top_page_when_iframe_empty():
    import iframe_ctx as ic

    page = MagicMock()
    best = {
        "kind": "frame",
        "reached": False,
        "visible_input_count": 0,
        "url": "https://icims.example.com/iframe",
        "frame": MagicMock(),
    }

    async def _fake_signal(frame, sels=None):
        return {
            "url": "https://careers.example.com/apply",
            "visible_input_count": 2,
            "evidence": ["input[name='css_loginName']"],
        }

    ic.frame_form_signal = _fake_signal
    out = asyncio.run(ic._maybe_prefer_top_page(best, page, []))
    assert out.get("kind") == "page"
    assert out.get("reached")
