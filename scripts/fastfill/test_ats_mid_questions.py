#!/usr/bin/env python3
"""Fixture coverage for ATS mid-question filling (offline, no browser)."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import ats_mid_questions as amq  # noqa: E402
from field_map import SPONSORSHIP, TERMS_CONSENT, WORK_AUTH  # noqa: E402


class _Page:
    def __init__(self, payload=None, exc: Exception | None = None):
        self.payload = payload
        self.exc = exc

    async def evaluate(self, _js):
        if self.exc is not None:
            raise self.exc
        return self.payload


def test_mid_scan_failure_reports_reason():
    rows = asyncio.run(amq.fill_mid_ats_questions(_Page(exc=RuntimeError("boom")), {}))
    assert rows and rows[0]["ok"] is False
    assert rows[0]["reason"] == "mid_scan_failed:RuntimeError"
    assert rows[0]["via"] == "ats_mid_questions"


def test_radio_retry_falls_back_to_label_click_and_updates_report(monkeypatch):
    found = [
        {
            "kind": "radio",
            "name": "work_auth",
            "label": "Are you legally authorized to work in the United States?",
            "anyChecked": False,
            "options": [
                {"label": "Yes", "value": "yes", "checked": False},
                {"label": "No", "value": "no", "checked": False},
            ],
        }
    ]
    monkeypatch.setattr(amq, "_click_option", AsyncMock(return_value="check"))
    monkeypatch.setattr(amq, "_radio_checked", AsyncMock(side_effect=[False, True]))
    monkeypatch.setattr(amq, "_click_label", AsyncMock(return_value="label"))

    report = {}
    rows = asyncio.run(
        amq.fill_mid_ats_questions(
            _Page(payload=found),
            {WORK_AUTH: "Yes"},
            platform="icims",
            report=report,
        )
    )
    assert len(rows) == 1
    row = rows[0]
    assert row["ok"] is True and row["verified"] is True
    assert row["reason"] == "label"
    assert row["readback"] == "Yes"
    assert report["mid_ats_questions"] == {"platform": "icims", "seen": 1, "rows": 1}


def test_select_already_correct_skips_write(monkeypatch):
    found = [
        {
            "kind": "select",
            "name": "need_sponsor",
            "id": "need_sponsor",
            "label": "Will you now or in the future require sponsorship?",
            "shown": "No",
            "placeholderish": False,
            "options": [
                {"label": "Yes", "value": "yes", "selected": False},
                {"label": "No", "value": "no", "selected": True},
            ],
        }
    ]
    set_select = AsyncMock(return_value=True)
    monkeypatch.setattr(amq, "_select_option", set_select)

    rows = asyncio.run(amq.fill_mid_ats_questions(_Page(payload=found), {SPONSORSHIP: "No"}))
    assert len(rows) == 1
    assert rows[0]["ok"] is True and rows[0]["reason"] == "already_correct_skip"
    assert set_select.await_count == 0


def test_checkbox_already_correct_and_set_path(monkeypatch):
    found = [
        {
            "kind": "checkbox",
            "name": "terms1",
            "id": "terms1",
            "label": "I agree to the terms and conditions",
            "checked": True,
        },
        {
            "kind": "checkbox",
            "name": "terms2",
            "id": "terms2",
            "label": "I agree to the terms and conditions",
            "checked": False,
        },
    ]
    set_box = AsyncMock(return_value=True)
    monkeypatch.setattr(amq, "_set_checkbox", set_box)

    rows = asyncio.run(amq.fill_mid_ats_questions(_Page(payload=found), {TERMS_CONSENT: "Yes"}))
    assert [r["reason"] for r in rows] == ["already_correct_skip", "checkbox_set"]
    assert rows[1]["ok"] is True and rows[1]["verified"] is True
    assert set_box.await_count == 1


def test_no_matching_option_marks_flash_candidate(monkeypatch):
    found = [
        {
            "kind": "radio",
            "name": "work_auth",
            "label": "Are you legally authorized to work in the United States?",
            "anyChecked": False,
            "options": [{"label": "Maybe", "value": "maybe", "checked": False}],
        }
    ]
    monkeypatch.setattr(amq, "_candidates", lambda *_a, **_k: ["Definitely Yes"])

    rows = asyncio.run(amq.fill_mid_ats_questions(_Page(payload=found), {WORK_AUTH: "Yes"}))
    assert len(rows) == 1
    assert rows[0]["ok"] is False and rows[0]["verified"] is False
    assert rows[0]["reason"] == "no_matching_option"
    assert rows[0]["flash_candidate"] is True
