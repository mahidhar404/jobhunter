"""Hierarchical how-heard verify must match the intended leaf, not any chip."""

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


def test_hierarchical_block_requires_intent_before_verified() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._fill_how_heard)
    start = src.index("fill_hierarchical_how_heard")
    verified_at = src.index('"verified": True', start)
    block = src[start:verified_at]
    assert "_how_heard_keep_matches_intent" in block
    assert "readback_mismatch_picked" in src[start : src.index("hierarchical_no_chip", start)]
