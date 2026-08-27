#!/usr/bin/env python3
"""Tests for HTTP 429 backoff state."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import http_backoff as hb  # noqa: E402


def test_record_429_raises_delay():
    state = hb.BackoffState(base_delay_s=1.2)
    before = state.delay_seconds()
    state.record_429()
    assert state.delay_seconds() > before
    assert state.delay_seconds() <= hb.DELAY_CAP_S


def test_should_retry_respects_max():
    state = hb.BackoffState()
    assert state.should_retry(0)
    assert state.should_retry(hb.MAX_429_RETRIES - 1)
    assert not state.should_retry(hb.MAX_429_RETRIES)


def test_retry_wait_seconds_sequence():
    state = hb.BackoffState()
    assert state.retry_wait_seconds(0) == hb.RETRY_BACKOFF_S[0]
    assert state.retry_wait_seconds(1) == hb.RETRY_BACKOFF_S[1]
    assert state.retry_wait_seconds(99) == hb.RETRY_BACKOFF_S[-1]


def test_decay_after_success_streak():
    state = hb.BackoffState(base_delay_s=1.2)
    state.record_429()
    raised = state.delay_seconds()
    for _ in range(hb.SUCCESS_STREAK_TO_DECAY):
        state.record_success()
    assert state.delay_seconds() < raised
