"""LinkedIn offset and Indeed page-cap fixes. No live board calls."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scout_paging import (  # noqa: E402
    indeed_fetch_cap,
    linkedin_card_posted_date,
    linkedin_next_offset,
    linkedin_page_is_blocked,
    run_indeed_scrape,
)


def test_linkedin_offset_advances_by_page_not_cumulative():
    # Page size 10, results accumulate. Old JobSpy did start += len(job_list):
    # 0 -> 10 -> 30 -> 60, skipping 20-29 and 40-59.
    start = 0
    collected = 0
    offsets = [start]
    for _page in range(4):
        cards = 10
        collected += cards
        start = linkedin_next_offset(start, cards)
        offsets.append(start)
    assert offsets == [0, 10, 20, 30, 40]
    assert collected == 40


def test_indeed_cap_keeps_the_graphql_page():
    assert indeed_fetch_cap(50) == 100
    assert indeed_fetch_cap(100) == 100
    assert indeed_fetch_cap(120) == 120


def test_indeed_scrape_restores_caller_wanted():
    class _Input:
        results_wanted = 50

    seen = {}

    def original(_self, scraper_input):
        seen["during"] = scraper_input.results_wanted
        return "page"

    inp = _Input()
    assert run_indeed_scrape(original, None, inp) == "page"
    assert seen["during"] == 100
    assert inp.results_wanted == 50


def test_linkedin_429_is_not_an_empty_result():
    assert linkedin_page_is_blocked(429, "<html>meta") is True
    assert linkedin_page_is_blocked(200, "<div class='base-search-card'></div>") is False
    body = '<html><meta http-equiv="refresh" content="1;url=https://www.linkedin.com" />'
    assert linkedin_page_is_blocked(429, body) is True


def test_linkedin_posted_date_reads_any_time_datetime():
    class _Tag:
        def __init__(self, attrs):
            self._attrs = attrs

        def get(self, key, default=None):
            return self._attrs.get(key, default)

    class _Card:
        def find_all(self, name):
            assert name == "time"
            return [_Tag({"datetime": "2026-12-08"})]

    posted = linkedin_card_posted_date(_Card())
    assert posted is not None
    assert posted.strftime("%Y-%m-%d") == "2026-12-08"


def test_paging_install_is_idempotent():
    pytest.importorskip("jobspy")
    from scout_paging import install_jobspy_paging_fixes

    install_jobspy_paging_fixes()
    install_jobspy_paging_fixes()
    from jobspy.indeed import Indeed
    from jobspy.linkedin import LinkedIn

    assert getattr(LinkedIn.scrape, "_jh_paging", False) is True
    assert getattr(Indeed.scrape, "_jh_paging", False) is True
