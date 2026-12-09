"""How-heard settle_reprobe must honor fill_values HOW_HEARD intent."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def test_settle_reprobe_source_checks_intent_before_clearing_hh_block() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._phase_b_contact)
    assert "how_heard_settle_reprobe" in src
    settle_idx = src.index("_settle_how_heard_before_stop")
    clear_idx = src.index("hh_block = []", settle_idx)
    intent_idx = src.index("_how_heard_keep_matches_intent", settle_idx, clear_idx)
    assert intent_idx < clear_idx


def test_settle_reprobe_intent_matching_behavior() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent

    assert (
        _how_heard_keep_matches_intent("AGH Job Fairs", "Internet job board") is False
    )
    assert (
        _how_heard_keep_matches_intent(
            "1 item selected, Internet job board", "Internet job board"
        )
        is True
    )
