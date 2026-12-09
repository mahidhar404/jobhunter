#!/usr/bin/env python3
"""Offline: iCIMS job-search iframe must not count as application form reached."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from iframe_ctx import form_reached_from_signal

_ICIMS_SEARCH_URL = (
    "https://careers-cotiviti.icims.com/jobs/search"
    "?ss=1&notFound=1&in_iframe=1&mobile=false&width=1136&height=500"
)
_ICIMS_APPLY_URL = (
    "https://careers-cotiviti.icims.com/jobs/19808/job"
    "?mode=apply&in_iframe=1"
)


def test_icims_search_many_inputs_not_reached():
    assert not form_reached_from_signal([], 5, _ICIMS_SEARCH_URL)
    assert not form_reached_from_signal(
        ["input[type='text']", "input[name='keywords']", "select"],
        4,
        _ICIMS_SEARCH_URL,
    )


def test_icims_notfound_query_alone_not_reached():
    assert not form_reached_from_signal(
        [],
        3,
        "https://careers.example.icims.com/foo?notFound=1&in_iframe=1",
    )


def test_icims_apply_job_path_with_family_evidence_reached():
    assert form_reached_from_signal(
        ["input[name='PersonProfileFields.FirstName']"],
        2,
        _ICIMS_APPLY_URL,
    )
    assert form_reached_from_signal(
        ["input[name='css_loginName']"],
        1,
        "https://careers.example.icims.com/jobs/99/job/login",
    )
