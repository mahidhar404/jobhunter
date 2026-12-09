"""Static applicant / OmniDex glossary (LLM-free, no network)."""

from __future__ import annotations

from typing import Any

# (term, definition, group)
_ENTRIES: tuple[tuple[str, str, str], ...] = (
    (
        "Open",
        "Jobs in discovered (or cancelled) status with a usable apply URL — the default work queue.",
        "Queues",
    ),
    (
        "Pipeline",
        "Union of open, in-progress, ready-for-review, and stuck jobs — everything before applied.",
        "Queues",
    ),
    (
        "Ready for review",
        "Fill stopped at never_submit: form filled and resume uploaded; human submits off-system.",
        "Fill safety",
    ),
    (
        "Never submit",
        "Hard rule: automation must not click final Submit / Apply on the ATS.",
        "Fill safety",
    ),
    (
        "Test Mode",
        "Uses dummy profile + fixture resume for fills; real profile.json stays out of automation.",
        "Fill safety",
    ),
    (
        "PartyRock tailor",
        "Windows CDP flow that drafts a tailored resume PDF before fill — LLM-capable, user-triggered.",
        "Tailor",
    ),
    (
        "Fastfill",
        "Layered form fill (selectors → widgets → optional Flash leftovers); dummy PII in automation.",
        "Fill",
    ),
    (
        "Leftovers",
        "Fields the fill pass could not honestly complete; surfaced in checklist and Hive FAIL tags.",
        "Fill",
    ),
    (
        "Strict PASS (Hive)",
        "Headed run with ready_for_review, never_submit, and no submit click — the only booked tier.",
        "Hive",
    ),
    (
        "Substantial (not ready)",
        "Real progress on the form but not strict PASS — upper-bound metric, not booked.",
        "Hive",
    ),
    (
        "FAIL Pareto",
        "Ranked FAIL tags by open URLs still unresolved — targets the next code loop.",
        "Hive",
    ),
    (
        "Crash / kill counts",
        "Run dirs with flight.jsonl or run.log but no report.json — Chrome kill, crash, or abort before write.",
        "Hive",
    ),
    (
        "Application checklist",
        "Three LLM-free steps per job: discovered (URL+JD), ready (resume), filled (attempt).",
        "Applicant tools",
    ),
    (
        "Application funnel",
        "Queue + checklist conversion counts from jobs.db — honest drop-off, no model scores.",
        "Applicant tools",
    ),
    (
        "First check-in",
        "Business-day follow-up checkpoint at 3 weekdays after applied_on (skips weekends and observed US federal holidays).",
        "Follow-ups",
    ),
    (
        "One-week nudge",
        "Business-day checkpoint at 7 weekdays after applied_on — a polite status ping, not an auto-email.",
        "Follow-ups",
    ),
    (
        "Two-week close-the-loop",
        "Business-day checkpoint at 14 weekdays after applied_on — last structured nudge before you deprioritize.",
        "Follow-ups",
    ),
    (
        "Follow-ups due (calendar)",
        "Dashboard KPI list: applied jobs older than 7 calendar days — distinct from business-day checkpoint dates.",
        "Follow-ups",
    ),
    (
        "Stamp list",
        "GET /api/jobs returns slim columns only — no JD disk walk on list path.",
        "API",
    ),
    (
        "Continuous poll",
        "Background discovery cruise on Windows prod; merge mode blocks legacy discover POST.",
        "Discovery",
    ),
    (
        "Prune",
        "Rule-based removal of listings (manual or auto) with permanent tombstones for named reasons.",
        "Discovery",
    ),
    (
        "Guest session",
        "Read-only/redacted dashboard — no profile, destructive POSTs, or owner-only analytics.",
        "Auth",
    ),
)


def group_slug(group: str) -> str:
    return (
        group.strip()
        .lower()
        .replace(" & ", "-")
        .replace(" ", "-")
        .replace("/", "-")
    )


def build_payload(*, query: str = "") -> dict[str, Any]:
    q = (query or "").strip().casefold()
    entries: list[dict[str, str]] = []
    for term, definition, group in _ENTRIES:
        blob = f"{term} {definition} {group}".casefold()
        if q and q not in blob:
            continue
        entries.append(
            {
                "term": term,
                "definition": definition,
                "group": group,
                "group_slug": group_slug(group),
            }
        )
    groups = sorted({e["group"] for e in entries})
    group_anchors = [
        {"group": g, "slug": group_slug(g), "hash": f"#{group_slug(g)}"} for g in groups
    ]
    return {
        "ok": True,
        "llm_free": True,
        "query": query or None,
        "groups": groups,
        "group_anchors": group_anchors,
        "entries": entries,
        "count": len(entries),
        "note": "Curated glossary — update applicant_glossary.py when shipping new surfaces.",
    }
