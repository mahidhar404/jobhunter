#!/usr/bin/env python3
"""Unit tests: empty about:blank must not beat main page; iCIMS notFound is job_closed."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from iframe_ctx import (
    detect_job_closed_url,
    form_reached_from_signal,
    list_fill_contexts,
    pick_fill_context,
    run_auth_gate_before_pack,
)


def test_detect_job_closed_icims_not_found():
    url = (
        "https://careers-cotiviti.icims.com/jobs/search?"
        "ss=1&notFound=1&in_iframe=1"
    )
    assert detect_job_closed_url(url)
    assert not detect_job_closed_url("https://careers-cotiviti.icims.com/jobs/19808/job")


def test_form_reached_false_on_icims_not_found_search():
    url = "https://x.icims.com/jobs/search?notFound=1"
    assert not form_reached_from_signal([], 5, url)
    assert not form_reached_from_signal(["input[type='email']"], 2, url)


def test_list_fill_contexts_prefers_main_over_empty_about_blank():
    page = MagicMock()
    page.url = "https://jobs.lever.co/co/abc"
    blank = MagicMock()
    blank.url = "about:blank"
    blank.name = ""
    page.main_frame = page
    page.frames = [page, blank]

    page.evaluate = AsyncMock(return_value=0)
    blank.evaluate = AsyncMock(return_value=0)

    ranked = asyncio.run(list_fill_contexts(page, []))
    assert ranked[0]["kind"] == "page"
    assert ranked[0]["frame"] is page


def test_list_fill_contexts_skips_icims_not_found_iframe():
    page = MagicMock()
    page.url = "https://careers.example.icims.com/jobs/1/job"
    bad = MagicMock()
    bad.url = "https://careers.example.icims.com/jobs/search?notFound=1&in_iframe=1"
    bad.name = "icims_content_iframe"
    good = MagicMock()
    good.url = "https://careers.example.icims.com/jobs/1/login"
    good.name = "icims_content_iframe"
    page.main_frame = page
    page.frames = [page, bad, good]

    call_counts = {"page": 0, "bad": 0, "good": 0}

    async def _page_eval(js, *args):
        call_counts["page"] += 1
        if "for (const sel of sels)" in js:
            return []
        return 0

    async def _good_eval(js, *args):
        call_counts["good"] += 1
        if "for (const sel of sels)" in js:
            return ["input[name='css_loginName']"]
        return 2

    async def _bad_eval(js, *args):
        call_counts["bad"] += 1
        return 99

    page.evaluate = AsyncMock(side_effect=_page_eval)
    good.evaluate = AsyncMock(side_effect=_good_eval)
    bad.evaluate = AsyncMock(side_effect=_bad_eval)

    ranked = asyncio.run(list_fill_contexts(page, []))
    assert call_counts["bad"] == 0
    assert ranked[0]["kind"] == "frame"
    assert ranked[0]["frame"] is good


def test_pick_fill_context_job_closed_blocker():
    page = MagicMock()
    page.url = "https://careers.example.icims.com/jobs/1/job"
    page.main_frame = page
    page.frames = [page]
    page.is_closed = MagicMock(return_value=False)

    async def _eval(js, *args):
        if "for (const sel of sels)" in js:
            return []
        return 4

    page.evaluate = AsyncMock(side_effect=_eval)
    not_found = MagicMock()
    not_found.url = "https://careers.example.icims.com/jobs/search?notFound=1"
    not_found.name = ""
    page.frames = [page, not_found]
    not_found.evaluate = AsyncMock(side_effect=_eval)

    ctx = asyncio.run(pick_fill_context(page, []))
    assert ctx.get("blocker") == "job_closed"
    assert not ctx.get("reached")


def test_run_auth_gate_job_closed_skips_pack():
    page = MagicMock()
    page.url = "https://careers.example.icims.com/jobs/1/job"
    bad = MagicMock()
    bad.url = "https://careers.example.icims.com/jobs/search?notFound=1&in_iframe=1"
    page.frames = [bad]

    out = asyncio.run(run_auth_gate_before_pack(page, {}, fill_target=bad))
    assert out.get("blocker") == "job_closed"
    assert out.get("skip_app_pack") is True
