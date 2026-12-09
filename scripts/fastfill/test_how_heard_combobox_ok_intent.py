"""Generic how-heard combobox ok must match intent, not any chip."""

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


def test_combobox_how_heard_ok_calls_intent_before_verified_ok() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._fill_automation_id_impl)
    idx_ok = src.index("how_heard_source_committed(readback)")
    idx_verified = src.index('"verified": ok', idx_ok)
    block = src[idx_ok:idx_verified]
    assert "_how_heard_keep_matches_intent" in block
    assert block.index("_how_heard_keep_matches_intent") < len(block)
