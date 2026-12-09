"""LLM-free catalog for /tools index + GET /api/tools/index (read-only)."""

from __future__ import annotations

from typing import Any

_APPLICANT_PAGES: tuple[tuple[str, str, str], ...] = (
    ("/kit", "Applicant kit", "Salary, commute, keyword gap, saved searches (owner only)."),
    ("/applicant/dashboard", "Applicant hub", "Checklist pipeline, ATS difficulty, queue aging."),
    ("/applicant/funnel", "Application funnel", "Queue + checklist conversion from jobs.db."),
    ("/applicant/checklist", "Application checklist", "Discovered, ready, filled per job."),
    ("/applicant/prep", "Interview prep", "Title-pattern question bank."),
    ("/applicant/gap", "Keyword gap (fixture)", "Dummy skill lexicon vs title."),
    ("/applicant/signals", "Applicant signals", "Ghost-job radar, skill calendar, duplicates."),
    ("/cover-letter", "Cover letter outline", "JD keyword template."),
)

_REFERENCE_PAGES: tuple[tuple[str, str, str], ...] = (
    ("/tools/glossary", "Applicant glossary", "Queues, fill safety, Hive, follow-up terms."),
    ("/tools/glossary#follow-ups", "Follow-ups glossary", "Business-day checkpoints vs calendar due."),
    ("/market/explore", "Market explorer", "Map, skills, LLM-free panels."),
    ("/market", "Market intel", "Metro brief (owner export)."),
    ("/hive", "Hive analytics", "Strict fill scoreboard (owner only)."),
)

_READ_APIS: tuple[tuple[str, str, str], ...] = (
    ("/api/tools/index", "Tools catalog JSON", "Link index for this hub; guest OK."),
    ("/api/tools/glossary", "Glossary JSON", "Optional q filter; guest OK."),
    ("/api/tools/never-submit", "Never-submit card", "Fill safety rules; guest OK."),
    ("/api/applicant/holidays?year=", "US federal holidays", "Business-day follow-up calendar."),
    ("/api/applicant/follow-up-plan?applied_on=", "Follow-up checkpoints", "3 / 7 / 14 business days."),
    ("/api/applicant/follow-up-plan.ics?applied_on=", "Follow-up calendar", "text/calendar of the three dates. No send."),
    ("/api/tools/offer-compare", "Offer compare (POST)", "USD only; nothing persisted."),
)


def _rows(items: tuple[tuple[str, str, str], ...]) -> list[dict[str, str]]:
    return [{"href": h, "label": label, "note": note} for h, label, note in items]


def build_index_payload() -> dict[str, Any]:
    return {
        "ok": True,
        "llm_free": True,
        "title": "Applicant tools",
        "note": (
            "Deterministic helpers only. No agent or external inference on these routes. "
            "Automation uses dummy/fixture PII unless Test Mode is off."
        ),
        "applicant_pages": _rows(_APPLICANT_PAGES),
        "reference_pages": _rows(_REFERENCE_PAGES),
        "read_apis": _rows(_READ_APIS),
    }
