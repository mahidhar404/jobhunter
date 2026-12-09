"""Offline regressions for delayed Workday Review mounting.

These tests use a tiny async fake page. They never launch Chrome and never
touch a real application.
"""
from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, "scripts/fastfill")

import fast_fill as F  # noqa: E402


class _DelayedReviewPage:
    def __init__(self, *, ready_after: int) -> None:
        self.ready_after = ready_after
        self.probes = 0
        self.load_waits = 0

    async def wait_for_load_state(self, state: str, *, timeout: int) -> None:
        assert state == "domcontentloaded"
        self.load_waits += 1

    async def evaluate(self, _script: str) -> bool:
        self.probes += 1
        return self.probes >= self.ready_after


class _NoLoadEventPage(_DelayedReviewPage):
    async def wait_for_load_state(self, state: str, *, timeout: int) -> None:
        raise RuntimeError("spa no load event")


def test_review_waits_for_delayed_spa_mount_without_browser() -> None:
    page = _DelayedReviewPage(ready_after=3)
    ready = asyncio.run(F._wait_for_workday_review(page, timeout_ms=100, poll_ms=1))

    assert ready is True
    assert page.load_waits == 1
    assert page.probes >= 3


def test_review_wait_times_out_when_review_never_mounts() -> None:
    page = _DelayedReviewPage(ready_after=999)
    ready = asyncio.run(F._wait_for_workday_review(page, timeout_ms=3, poll_ms=1))

    assert ready is False


def test_review_wait_still_polls_when_load_event_missing() -> None:
    page = _NoLoadEventPage(ready_after=2)
    ready = asyncio.run(F._wait_for_workday_review(page, timeout_ms=100, poll_ms=1))

    assert ready is True
    assert page.probes >= 2
