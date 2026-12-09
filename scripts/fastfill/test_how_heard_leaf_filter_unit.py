#!/usr/bin/env python3
"""Pure How-Heard leaf filtering + report-backed advance (no Chrome)."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

pytestmark = pytest.mark.fast_unit


def test_how_heard_leaf_rows_filters_categories_and_placeholders() -> None:
    from verified_select import _how_heard_leaf_rows

    opts = [
        {"text": "Website >", "is_category": True},
        {"text": "Select One"},
        {"text": "Advertisement", "is_category": True},
        {"text": "Recruitment Event", "has_checkbox": True},
        {"text": "Joveo"},
        {"text": ""},
    ]
    leaves = _how_heard_leaf_rows(opts)
    texts = [str(o.get("text") or "") for o in leaves]
    assert texts == ["Recruitment Event", "Joveo"]


def test_how_heard_leaf_rows_keeps_checkbox_category_rows() -> None:
    from verified_select import _how_heard_leaf_rows

    opts = [
        {"text": "Social Media >", "is_category": True},
        {"text": "LinkedIn", "is_category": True, "has_checkbox": True},
    ]
    leaves = [o["text"] for o in _how_heard_leaf_rows(opts)]
    assert leaves == ["LinkedIn"]


def test_how_heard_report_chip_allows_advance_flags() -> None:
    from verified_select import how_heard_report_chip_allows_advance as allows

    assert allows(None) is False
    assert allows({"filled": [{"type": "HOW_HEARD", "readback": "LinkedIn"}]}) is False
    assert (
        allows(
            {
                "filled": [
                    {
                        "type": "HOW_HEARD",
                        "skipped_already_correct": True,
                        "readback": "1 item selected, LinkedIn",
                    }
                ]
            }
        )
        is True
    )
    assert (
        allows(
            {
                "filled": [
                    {
                        "type": "HOW_HEARD",
                        "committed": True,
                        "value": "Job Board",
                        "readback": "0 items selected",
                    }
                ]
            }
        )
        is False
    )
    assert (
        allows(
            {
                "filled": [
                    {
                        "type": "FIELD_OF_STUDY",
                        "verified": True,
                        "readback": "Science-Computer",
                    }
                ]
            }
        )
        is False
    )


def test_how_heard_chip_clears_listbox_guards(monkeypatch) -> None:
    import verified_select as vs

    class _Page:
        pass

    async def fos_open(_page):
        return True

    monkeypatch.setattr(vs, "fos_widget_expanded", fos_open)

    async def run():
        page = _Page()
        assert await vs.how_heard_chip_clears_listbox(page, {}) is False

    asyncio.run(run())


def test_how_heard_chip_clears_listbox_when_chip_on_report(monkeypatch) -> None:
    import verified_select as vs

    class _Page:
        pass

    async def fos_closed(_page):
        return False

    async def has_hh(_page):
        return True

    async def chip_on_page(_page):
        return False

    monkeypatch.setattr(vs, "fos_widget_expanded", fos_closed)
    monkeypatch.setattr(vs, "page_has_how_heard_field", has_hh)
    monkeypatch.setattr(vs, "how_heard_chip_committed_on_page", chip_on_page)

    report = {
        "filled": [
            {
                "type": "HOW_HEARD",
                "verified": True,
                "readback": "1 item selected, Staffing Partner",
            }
        ]
    }

    async def run():
        assert await vs.how_heard_chip_clears_listbox(_Page(), report) is True

    asyncio.run(run())


def test_norm_how_heard_label_strips_drill_chevron() -> None:
    from verified_select import _norm_how_heard_label

    assert _norm_how_heard_label("Website >") == "website"
    assert _norm_how_heard_label("Employee Referral ›") == "employee referral"
