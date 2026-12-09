"""Deterministic, LLM-free cover-letter outline builder from JD title keywords."""

from __future__ import annotations

import re
from dataclasses import dataclass

_STOP_WORDS = {
    "a",
    "an",
    "and",
    "for",
    "in",
    "of",
    "on",
    "to",
    "with",
    "the",
    "or",
    "at",
    "by",
    "from",
    "ii",
    "iii",
    "iv",
    "jr",
    "sr",
    "senior",
    "lead",
    "staff",
    "principal",
}

_PHRASE_RULES = (
    (r"\bmachine learning\b|\bml\b", "Machine Learning"),
    (r"\bartificial intelligence\b|\bai\b", "AI"),
    (r"\bdata science\b|\bdata scientist\b", "Data Science"),
    (r"\bdata engineering\b|\bdata engineer\b", "Data Engineering"),
    (r"\banalytics\b|\banalyst\b", "Analytics"),
    (r"\bpython\b", "Python"),
    (r"\bsql\b", "SQL"),
    (r"\baws\b|\bazure\b|\bgcp\b|\bcloud\b", "Cloud"),
    (r"\bllm\b|\bgenai\b|\bgenerative ai\b", "LLMs"),
    (r"\bdeep learning\b", "Deep Learning"),
    (r"\bnlp\b", "NLP"),
    (r"\bcomputer vision\b", "Computer Vision"),
    (r"\bproduct\b", "Product"),
    (r"\bplatform\b", "Platform"),
    (r"\bresearch\b", "Research"),
)


@dataclass(frozen=True)
class Outline:
    title: str
    company: str
    keywords: list[str]
    lines: list[str]


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip())


def _slug(text: str) -> str:
    token = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return token[:64] or "cover_letter_outline"


def export_filename(title: str) -> str:
    return f"cover_letter_outline_{_slug(_clean(title))}.txt"


def extract_title_keywords(title: str, *, limit: int = 8) -> list[str]:
    raw = _clean(title).lower()
    found: list[str] = []

    for pattern, keyword in _PHRASE_RULES:
        if re.search(pattern, raw):
            found.append(keyword)

    tokens = re.findall(r"[a-z0-9\+\#\.]{2,}", raw)
    for tok in tokens:
        if tok in _STOP_WORDS or tok.isdigit():
            continue
        if tok in {"machine", "learning", "data", "engineer", "scientist"}:
            continue
        found.append(tok.upper() if tok in {"ai", "ml", "nlp", "llm", "aws", "gcp", "sql"} else tok.title())

    deduped: list[str] = []
    seen: set[str] = set()
    for item in found:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= max(1, limit):
            break

    return deduped or ["Data", "Engineering", "Impact"]


def build_outline(title: str, company: str = "") -> Outline:
    role_title = _clean(title)
    org = _clean(company) or "[Company]"
    keywords = extract_title_keywords(role_title)
    lead = ", ".join(keywords[:3])
    bullets = (keywords + ["Execution", "Collaboration", "Results"])[:3]

    lines = [
        "COVER LETTER OUTLINE (LLM-FREE, TEMPLATE ONLY)",
        f"Role title: {role_title or '[Job Title]'}",
        f"Company: {org}",
        f"Keyword anchors: {', '.join(keywords)}",
        "",
        "1) Opening hook (2-3 sentences)",
        f"- State interest in the role and align to: {lead}.",
        "- Mention why this company domain is compelling (use one concrete reason from the JD/company page).",
        "",
        "2) Value proposition (1 short paragraph)",
        "- Summarize fit in one line: skills + outcomes + execution style.",
        "- Keep this factual and specific; avoid generic claims.",
        "",
        "3) Evidence bullets (dummy placeholders - replace with real proof)",
        f"- [DUMMY_METRIC] Improved {bullets[0]} workflow using [DUMMY_TOOL], resulting in [DUMMY_OUTCOME].",
        f"- [DUMMY_METRIC] Shipped {bullets[1]} project in [DUMMY_TIMELINE], impacting [DUMMY_SCOPE].",
        f"- [DUMMY_METRIC] Partnered across teams to deliver {bullets[2]} improvements for [DUMMY_CUSTOMER].",
        "",
        "4) Closing (2 sentences)",
        "- Reaffirm role fit and interest.",
        "- Invite next step and thank the reader.",
    ]
    return Outline(title=role_title, company=org, keywords=keywords, lines=lines)


def outline_payload(title: str, company: str = "") -> dict:
    outline = build_outline(title, company=company)
    return {
        "ok": True,
        "title": outline.title,
        "company": outline.company,
        "keywords": outline.keywords,
        "outline_lines": outline.lines,
        "outline_text": "\n".join(outline.lines).strip() + "\n",
        "llm_free": True,
    }
