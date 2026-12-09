"""Static Workday ATS form / widget glossary (LLM-free, fastfill-aligned)."""

from __future__ import annotations

from typing import Any

# (term, definition, group)
_ENTRIES: tuple[tuple[str, str, str], ...] = (
    (
        "formField",
        "Wrapper around a labeled question — hosts label text, required marker, and the input widget.",
        "DOM",
    ),
    (
        "searchSelect / typeahead",
        "Async combobox: type to filter, pick from promptOption rows; often needs Tab or fiber commit to stick.",
        "Widgets",
    ),
    (
        "promptOption",
        "Single row in an open Workday listbox (role=option); may portal under document body, not inside the field.",
        "DOM",
    ),
    (
        "promptList",
        "Hierarchical menu container for nested How Heard / taxonomy drills.",
        "DOM",
    ),
    (
        "promptCheckbox",
        "Checkbox column in multiselect lists — often visually hidden (opacity/size 0); click the row or left gutter.",
        "Widgets",
    ),
    (
        "multiSelectContainer",
        "Chip-based multiselect shell — shows committed tokens; do not confuse with unrelated containers reusing the class.",
        "Widgets",
    ),
    (
        "Country Phone Code",
        "Dial-code picker paired with phone — filter input can look like a plain text box; commit before moving on.",
        "Widgets",
    ),
    (
        "Field of Study (FoS)",
        "Education taxonomy (e.g. Science-Computer); searchable list with Suggested chips — match intent, not substring noise.",
        "Education",
    ),
    (
        "How Heard / Source",
        "Category → leaf hierarchy; wrong chip must be cleared before a new leaf sticks.",
        "Widgets",
    ),
    (
        "dateInputWrapper",
        "Month/day/year spinners for education or experience — scope to the active section; avoid global date fills.",
        "Dates",
    ),
    (
        "Apply Manually",
        "Guest apply path on sign-in gate — prefer over Sign In when filling without credentials (dummy profile).",
        "Gate",
    ),
    (
        "Review and Submit",
        "Final step — automation stops at ready-for-review; never click Submit / Apply (never_submit).",
        "Safety",
    ),
    (
        "Honeypot / robot field",
        "Hidden or 'do not fill' trap — skip even when classified wrong; filling can silently discard the application.",
        "Safety",
    ),
    (
        "Previous employee / worked here",
        "Screening radio — distinct from SMS opt-in and from 'previous employer' address history.",
        "Screening",
    ),
    (
        "Application Questions",
        "Mid-flow custom questions — EEO / work-auth / sponsorship types must not be invented; ask the human.",
        "Screening",
    ),
    (
        "Resume / My Documents",
        "Upload widget — fixture resume in Test Mode; verify chip or filename readback before advancing.",
        "Documents",
    ),
    (
        "My Experience / My Education",
        "Repeatable sections — Add button opens subforms; date and FoS ownership per row.",
        "Sections",
    ),
    (
        "Voluntary Disclosures",
        "EEO and demographics — never guess; leave for human or skip per playbook.",
        "Safety",
    ),
    (
        "page ADVANCE",
        "Step transition — field locks from the prior page clear; wait for form fields to mount before filling.",
        "Navigation",
    ),
    (
        "body-portal listbox",
        "Dropdown options rendered outside the field iframe — queries must search document body, not only the formField subtree.",
        "DOM",
    ),
)


def build_payload(*, query: str = "") -> dict[str, Any]:
    q = (query or "").strip().casefold()
    entries: list[dict[str, str]] = []
    for term, definition, group in _ENTRIES:
        blob = f"{term} {definition} {group}".casefold()
        if q and q not in blob:
            continue
        entries.append({"term": term, "definition": definition, "group": group})
    groups = sorted({e["group"] for e in entries})
    return {
        "ok": True,
        "llm_free": True,
        "platform": "workday",
        "query": query or None,
        "groups": groups,
        "entries": entries,
        "count": len(entries),
        "note": "Curated from fastfill Workday selectors — update when new widget classes ship.",
    }
