#!/usr/bin/env python3
"""HTTP 429 backoff state (pattern from scrape_builtin.py)."""
from __future__ import annotations

DELAY_CAP_S = 8.0
DELAY_GROWTH = 1.6
SUCCESS_STREAK_TO_DECAY = 5
DELAY_DECAY = 0.85
MAX_429_RETRIES = 3
RETRY_BACKOFF_S = (3, 8, 20)


class BackoffState:
    """Adaptive delay + retry schedule for transient rate limits."""

    def __init__(self, *, base_delay_s: float = 1.2) -> None:
        self.base_delay_s = base_delay_s
        self._current_delay_s = base_delay_s
        self._success_streak = 0

    @property
    def current_delay_s(self) -> float:
        return self._current_delay_s

    def record_429(self) -> None:
        """Raise adaptive delay after a 429 (mirrors scrape_builtin pacing)."""
        self._success_streak = 0
        self._current_delay_s = min(
            DELAY_CAP_S,
            max(self._current_delay_s, self.base_delay_s) * DELAY_GROWTH,
        )

    def record_success(self) -> None:
        """Decay delay after a run of successful fetches."""
        self._success_streak += 1
        if (
            self._success_streak >= SUCCESS_STREAK_TO_DECAY
            and self._current_delay_s > self.base_delay_s
        ):
            self._current_delay_s = max(
                self.base_delay_s, self._current_delay_s * DELAY_DECAY
            )
            self._success_streak = 0

    def delay_seconds(self) -> float:
        """Current inter-request delay."""
        return self._current_delay_s

    def should_retry(self, attempt: int) -> bool:
        """True when another 429 retry is allowed (0-based attempt index)."""
        return attempt < MAX_429_RETRIES

    def retry_wait_seconds(self, attempt: int) -> float:
        """Sleep duration before retry ``attempt`` (0-based)."""
        if attempt < 0:
            return RETRY_BACKOFF_S[0]
        idx = min(attempt, len(RETRY_BACKOFF_S) - 1)
        return float(RETRY_BACKOFF_S[idx])
