"""How-heard type-filter verified fill must match intent leaf, not any chip."""

from __future__ import annotations

import inspect
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def test_how_heard_keep_matches_intent_for_type_filter_readbacks() -> None:
    from exp_workday_selectors import _how_heard_keep_matches_intent

    assert not _how_heard_keep_matches_intent("1 item selected, AGH Job Fairs", "LinkedIn")
    assert _how_heard_keep_matches_intent("1 item selected, LinkedIn", "LinkedIn")


def test_fill_how_heard_type_filter_requires_intent_match_in_source() -> None:
    import exp_workday_selectors as wd

    src = inspect.getsource(wd._fill_how_heard_type_filter)
    compact = re.sub(r"\s+", " ", src)
    assert "_how_heard_keep_matches_intent" in src
    assert (
        "chip_ok = bool(how_heard_source_committed(readback)) and _how_heard_keep_matches_intent"
        in compact
    )
    assert not re.search(
        r"chip_ok\s*=\s*bool\s*\(\s*how_heard_source_committed\s*\(\s*readback\s*\)\s*\)\s*;",
        compact,
    )
