"""Never-submit safety card payload (LLM-free)."""

from __future__ import annotations

from typing import Any


def build_card() -> dict[str, Any]:
    return {
        "ok": True,
        "llm_free": True,
        "title": "Never submit",
        "headline": "Automation fills and uploads — you submit.",
        "rules": [
            "Do not click final Submit, Apply, or Send on any ATS step.",
            "Stop at ready-for-review with never_submit: true in the fill report.",
            "Never solve CAPTCHA — set blocked_captcha and hand off to a human.",
            "Never invent EEO, demographics, or work-authorization answers.",
            "Test Mode uses dummy profile + fixture resume only.",
        ],
        "strict_pass": (
            "Headed run + ready_for_review + never_submit + submit_clicked false "
            "(Hive strict PASS — the only booked tier)."
        ),
        "forbidden": [
            "Submitting from TURBO_RESULTS.jsonl or nested workday.verdict alone",
            "Treating EXIT 0 or nested SUCCESS as PASS without ready_for_review",
        ],
        "cta": "Review the form in headed Chrome, then submit yourself off-system.",
    }
