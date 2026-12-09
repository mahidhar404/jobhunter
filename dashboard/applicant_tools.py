"""LLM-free applicant helper payloads (read-only). No profile PII."""

from __future__ import annotations

_FIXTURE_SKILLS = frozenset(
    {
        "python",
        "sql",
        "spark",
        "pytorch",
        "tensorflow",
        "pandas",
        "numpy",
        "aws",
        "gcp",
        "kubernetes",
        "docker",
        "mlflow",
        "airflow",
        "dbt",
        "snowflake",
        "kafka",
        "llm",
        "nlp",
        "etl",
    }
)

_DEFAULT_CHECKLIST = [
    {"id": "jd_read", "label": "Read full JD (title, reqs, location, pay disclosure)", "done": False},
    {"id": "company", "label": "Skim company / team (careers page, recent news)", "done": False},
    {"id": "resume", "label": "Tailor resume keywords to JD (local diff, no auto-submit)", "done": False},
    {"id": "cover", "label": "Draft cover-letter outline from JD keywords (template)", "done": False},
    {"id": "apply", "label": "Fill ATS to ready-for-review; human submits", "done": False},
    {"id": "track", "label": "Log apply date + channel in OmniDex", "done": False},
]

_PREP_BY_FAMILY: dict[str, list[str]] = {
    "ml": [
        "Walk through a recent model you shipped — metric, baseline, and failure mode.",
        "How do you detect and handle train/serve skew?",
    ],
    "data": [
        "Design a batch pipeline for late-arriving events; how do you backfill?",
        "Explain idempotent writes in your stack.",
    ],
    "default": [
        "Why this company and role — tie to JD keywords you match.",
        "Tell me about a project where you owned end-to-end delivery.",
    ],
}


def _tokenize_title(title: str) -> list[str]:
    raw = (title or "").lower()
    for ch in "/-|,&()[]":
        raw = raw.replace(ch, " ")
    return [p.strip(" .") for p in raw.split() if len(p.strip(" .")) > 2][:40]


def _infer_family(title: str) -> str:
    t = (title or "").lower()
    if any(k in t for k in ("machine learning", "ml engineer", "deep learning", "llm", "nlp")):
        return "ml"
    if any(k in t for k in ("data engineer", "analytics engineer", "etl", "pipeline")):
        return "data"
    return "default"


def checklist_payload() -> dict:
    return {"ok": True, "items": [dict(x) for x in _DEFAULT_CHECKLIST], "source": "template_v1"}


def prep_payload(
    *,
    title: str = "",
    track_override: str | None = None,
    category: str | None = None,
    difficulty: str | None = None,
    query: str | None = None,
) -> dict:
    import interview_prep as ip

    payload = ip.get_prep_for_title(
        title=title,
        track_override=track_override,
        category=category,
        difficulty=difficulty,
        query=query,
    )
    return payload


def gap_payload(*, title: str = "") -> dict:
    tokens = _tokenize_title(title)
    have = sorted(_FIXTURE_SKILLS)
    title_set = set(tokens)
    matched = sorted(s for s in have if any(s in t or t in s for t in title_set))
    missing = sorted(s for s in have if s not in matched)[:24]
    extra = sorted(t for t in tokens if t not in have)[:20]
    return {
        "ok": True,
        "title": title or None,
        "fixture_skills": have,
        "matched": matched,
        "missing_in_fixture": missing,
        "title_tokens_not_in_fixture": extra,
        "note": "Uses dummy fixture skills only — not profile.json.",
    }
