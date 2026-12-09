"""STAR story scaffold + action-verb bank for behavioral interviews (LLM-free)."""

from __future__ import annotations

from typing import Any

_FRAMEWORK: tuple[tuple[str, str, str], ...] = (
    (
        "Situation",
        "S",
        "One or two sentences: team, product, scale, constraint, or deadline. No backstory dump.",
    ),
    (
        "Task",
        "T",
        "Your specific responsibility — not the whole team's goal. What were you accountable for?",
    ),
    (
        "Action",
        "A",
        "What you did, in order. Use strong verbs; name tools, decisions, and tradeoffs you owned.",
    ),
    (
        "Result",
        "R",
        "Outcome with a number, a shipped artifact, or a decision that changed. Optional short lesson.",
    ),
)

# (group label, hint, verbs)
_VERB_BANK: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Leadership & ownership",
        "Scope you drove end-to-end or across teams.",
        (
            "led",
            "owned",
            "drove",
            "spearheaded",
            "championed",
            "mentored",
            "delegated",
            "aligned",
            "facilitated",
            "unblocked",
            "prioritized",
            "roadmapped",
        ),
    ),
    (
        "Technical delivery",
        "Build, ship, and operate systems.",
        (
            "built",
            "designed",
            "implemented",
            "deployed",
            "migrated",
            "refactored",
            "automated",
            "instrumented",
            "optimized",
            "scaled",
            "hardened",
            "debugged",
        ),
    ),
    (
        "Data & ML",
        "Models, pipelines, and measurement.",
        (
            "trained",
            "evaluated",
            "calibrated",
            "feature-engineered",
            "labeled",
            "validated",
            "backtested",
            "monitored",
            "segmented",
            "forecasted",
            "experimented",
            "ab-tested",
        ),
    ),
    (
        "Collaboration",
        "Stakeholders, partners, and cross-functional work.",
        (
            "partnered",
            "negotiated",
            "presented",
            "documented",
            "translated",
            "gathered",
            "consensus",
            "coordinated",
            "onboarded",
            "reviewed",
            "feedback",
            "escalated",
        ),
    ),
    (
        "Impact & outcomes",
        "Results and business movement.",
        (
            "increased",
            "reduced",
            "saved",
            "accelerated",
            "recovered",
            "prevented",
            "converted",
            "retained",
            "cut",
            "grew",
            "improved",
            "delivered",
        ),
    ),
    (
        "Problem-solving",
        "Diagnosis, root cause, and recovery.",
        (
            "diagnosed",
            "root-caused",
            "triaged",
            "mitigated",
            "rollback",
            "patched",
            "reproduced",
            "hypothesized",
            "validated",
            "simplified",
            "standardized",
            "remediated",
        ),
    ),
)

_PROMPTS: tuple[str, ...] = (
    "Tell me about a time you shipped under a tight deadline.",
    "Describe a project you are most proud of.",
    "Tell me about a failure and what you changed afterward.",
    "Give an example of influencing without authority.",
    "Describe a time data quality blocked you and how you handled it.",
)


def build_payload(*, query: str = "") -> dict[str, Any]:
    q = (query or "").strip().casefold()
    groups: list[dict[str, Any]] = []
    for label, hint, verbs in _VERB_BANK:
        matched = [v for v in verbs if not q or q in v.casefold() or q in label.casefold() or q in hint.casefold()]
        if q and not matched and q not in label.casefold() and q not in hint.casefold():
            continue
        groups.append({"group": label, "hint": hint, "verbs": matched if q else list(verbs)})
    framework = [
        {"name": name, "letter": letter, "guidance": guidance}
        for name, letter, guidance in _FRAMEWORK
        if not q or q in name.casefold() or q in guidance.casefold() or q in letter.casefold()
    ]
    prompts = [p for p in _PROMPTS if not q or q in p.casefold()]
    return {
        "ok": True,
        "llm_free": True,
        "query": query or None,
        "framework": framework
        if framework
        else [{"name": n, "letter": l, "guidance": g} for n, l, g in _FRAMEWORK],
        "verb_groups": groups
        if groups
        else [{"group": g[0], "hint": g[1], "verbs": list(g[2])} for g in _VERB_BANK],
        "sample_prompts": prompts if prompts else list(_PROMPTS),
        "note": "Static verb bank for drafting STAR answers — not generated text; pair with /applicant/prep questions.",
    }
