"""Checkbox how-heard verify must match the clicked leaf, not any chip."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def test_how_heard_keep_matches_intent_rejects_wrong_chip() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent

    assert (
        _how_heard_keep_matches_intent("1 item selected, AGH Job Fairs", "LinkedIn")
        is False
    )
    assert _how_heard_keep_matches_intent("1 item selected, LinkedIn", "LinkedIn") is True


def test_checkbox_commit_once_requires_intent_before_verified() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._try_how_heard_checkbox_commit_once)
    idx_intent = src.index("_how_heard_keep_matches_intent")
    idx_verified = src.index('"verified": True')
    assert idx_intent < idx_verified
