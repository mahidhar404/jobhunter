"""Offline regression for heading-based Workday wizard step detection."""
from __future__ import annotations

import asyncio
import sys

sys.path.insert(0, "scripts/fastfill")

import exp_workday_selectors as E  # noqa: E402


class _HeadingPage:
    def __init__(self) -> None:
        self.calls = 0

    async def evaluate(self, script: str):
        self.calls += 1
        if "data-automation-id" in script:
            return {
                "contact": False,
                "experience": False,
                "education": False,
                "appQ": False,
                "eeo": False,
                "selfId": False,
                "review": False,
                "progress": "completed step 2 of 6 My Information",
            }
        return "Application Questions"


def test_visible_wizard_heading_overrides_completed_progress_label() -> None:
    page = _HeadingPage()
    step, probe = asyncio.run(E._detect_workday_current_step(page))

    assert step == "app_questions"
    assert probe["title_step"] == "application questions"
    assert page.calls == 2
