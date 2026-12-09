#!/usr/bin/env python3
"""filled_rows_not_honest must name the offending row (dummy data, no Chrome)."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _bad_row() -> dict:
    # Claims verified but readback disagrees with the value.
    return {
        "label": "Dummy Text Field",
        "type": "TEXT",
        "selector": "#dummy",
        "value": "Alpha",
        "readback": "Beta",
        "verified": True,
        "ok": True,
    }


def test_first_dishonest_row_none_when_clean():
    from field_done import filled_rows_honest, first_dishonest_row

    report = {"filled": [{"label": "x", "verified": False, "reason": "not_in_dom"}]}
    assert first_dishonest_row(report) is None
    assert filled_rows_honest(report) is True


def test_first_dishonest_row_names_offender():
    from field_done import filled_rows_honest, first_dishonest_row

    report = {"filled": [_bad_row()]}
    off = first_dishonest_row(report)
    assert off is not None
    assert off["label"] == "Dummy Text Field"
    assert off["reason"]
    assert filled_rows_honest(report) is False


def test_advance_blocked_records_row_in_report_and_metrics():
    import fill_contract

    report: dict = {"filled": [_bad_row()]}
    dec = asyncio.run(fill_contract.advance_page_if_ready(MagicMock(), report))
    assert dec.ready is False
    assert dec.reason == "filled_rows_not_honest"
    detail = report["advance_blocked_detail"]
    assert detail["label"] == "Dummy Text Field"
    assert detail["gate"] == "filled_rows_not_honest"
    assert report["advance_blocked_rows"][-1]["label"] == "Dummy Text Field"
    assert report["metrics"]["dishonest_row_label"] == "Dummy Text Field"
    assert report["metrics"]["dishonest_row_reason"] == detail["reason"]
    assert "leftovers" not in report or not report["leftovers"]


# ---------------------------------------------------------------------------
# O15: mid-run record → finalize wipe must keep the offender (no Chrome).
# ---------------------------------------------------------------------------


def _inner_and_outer(tmp_path):
    """Outer fast_fill report (flight attached) + inner Workday report."""
    from flight_recorder import attach_flight_recorder

    outer: dict = {
        "url": "https://example.invalid/dummy",
        "platform": "workday",
        "dummy": True,
        "filled": [],
        "leftovers": [],
        "pages_seen": [],
        "entry_prepass": {"final_clicks": 0},
        "extracted_count": 1,
        "flight_recorder": True,
        "report_path": str(tmp_path / "report.json"),
    }
    assert attach_flight_recorder(outer, out_dir=tmp_path, run_id="o15", force=True)
    inner: dict = {
        "filled": [_bad_row()],
        "metrics": {"advanced": False},
        "_step_report": outer,
        "never_submit": True,
        "submit_clicked": False,
    }
    return outer, inner


def _wipe_like_workday_finalize(inner: dict) -> None:
    """Same shape as exp_workday_selectors finalize: metrics replaced wholesale,
    transient dishonest row gone from filled[]."""
    from fill_contract import reassert_dishonest_metrics

    prior = inner.get("metrics") if isinstance(inner.get("metrics"), dict) else {}
    inner["filled"] = []  # row vanished before final report
    inner["metrics"] = {"advanced": False, "verdict": "FAIL"}  # wholesale replace
    reassert_dishonest_metrics(inner, extra_metrics=prior)


def test_reassert_survives_wholesale_metrics_replace():
    import fill_contract

    report: dict = {"filled": [_bad_row()]}
    asyncio.run(fill_contract.advance_page_if_ready(MagicMock(), report))
    _wipe_like_workday_finalize(report)
    assert report["advance_blocked_detail"]["label"] == "Dummy Text Field"
    assert report["metrics"]["dishonest_row_label"] == "Dummy Text Field"
    assert report["metrics"]["dishonest_row_count"] == 1
    assert report["metrics"]["verdict"] == "FAIL"  # rebuild itself kept


def test_reassert_restores_metrics_from_prior_when_detail_missing():
    from fill_contract import reassert_dishonest_metrics

    report: dict = {"metrics": {"verdict": "FAIL"}}
    reassert_dishonest_metrics(
        report,
        extra_metrics={
            "dishonest_row_label": "L",
            "dishonest_row_reason": "r",
            "dishonest_row_count": 2,
        },
    )
    assert report["metrics"]["dishonest_row_label"] == "L"
    assert report["metrics"]["dishonest_row_count"] == 2
    # nothing to restore -> no phantom keys
    clean: dict = {"metrics": {"verdict": "FAIL"}}
    reassert_dishonest_metrics(clean)
    assert "dishonest_row_count" not in clean["metrics"]


def test_record_mirrors_to_outer_report_and_flight_log(tmp_path):
    import fill_contract

    outer, inner = _inner_and_outer(tmp_path)
    asyncio.run(fill_contract.advance_page_if_ready(MagicMock(), inner))
    assert outer["advance_blocked_detail"]["label"] == "Dummy Text Field"
    assert outer["metrics"]["dishonest_row_label"] == "Dummy Text Field"
    log = (tmp_path / "flight.log").read_text(encoding="utf-8")
    assert "Dummy Text Field" in log
    events = [
        json.loads(x) for x in (tmp_path / "flight.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    dis = [e for e in events if e.get("event") == "dishonest_row"]
    assert dis and "Dummy Text Field" in (dis[0]["gate"]["reason"] or "")


def test_merge_then_finalize_keeps_detail_in_report_json(tmp_path):
    """Inner records, inner finalize wipes, outer merge + _finalize + JSON dump."""
    import fill_contract
    from fast_fill import _finalize, _merge_workday_into_report, report_for_json

    outer, inner = _inner_and_outer(tmp_path)
    asyncio.run(fill_contract.advance_page_if_ready(MagicMock(), inner))
    # Simulate outer having lost its mirror too (e.g. a later outer rebuild).
    for k in ("advance_blocked_detail", "advance_blocked_rows", "metrics"):
        outer.pop(k, None)
    _wipe_like_workday_finalize(inner)
    inner.pop("_step_report")  # wd dict returned to caller
    inner["advance_blocked_reason"] = "filled_rows_not_honest"

    _merge_workday_into_report(outer, inner, {})
    assert outer["advance_blocked_detail"]["label"] == "Dummy Text Field"
    assert outer["workday"]["advance_blocked_detail"]["label"] == "Dummy Text Field"

    out = _finalize(outer, close_step_log=False)
    dumped = json.loads(json.dumps(report_for_json(out)))
    assert dumped["advance_blocked_detail"]["label"] == "Dummy Text Field"
    assert dumped["advance_blocked_detail"]["gate"] == "filled_rows_not_honest"
    assert dumped["advance_blocked_rows"][-1]["label"] == "Dummy Text Field"
    assert dumped["metrics"]["dishonest_row_label"] == "Dummy Text Field"
    assert dumped["metrics"]["dishonest_row_reason"]
    assert dumped["metrics"]["dishonest_row_count"] >= 1
    # merge/finalize must not double-count history
    assert len(dumped["advance_blocked_rows"]) == 1


def test_finalize_recovers_from_nested_workday_only(tmp_path):
    from fast_fill import _finalize

    nested = {
        "advance_blocked_detail": {"label": "X", "reason": "r", "gate": "filled_rows_not_honest"},
        "advance_blocked_rows": [{"label": "X", "reason": "r"}],
    }
    out = _finalize({"workday": nested, "entry_prepass": {"final_clicks": 0}})
    assert out["advance_blocked_detail"]["label"] == "X"
    assert out["metrics"]["dishonest_row_label"] == "X"
    assert out["metrics"]["dishonest_row_count"] == 1

