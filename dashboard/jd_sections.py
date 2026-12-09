"""Split a job description on heading lines. LLM-free.

Recognized headings map to Responsibilities, Requirements, Benefits, or About.
Everything else stays ``unsectioned`` — including the preamble and headings
this list does not know. Does not score the applicant or read profile data.
"""

from __future__ import annotations

import re
from typing import Any

MAX_SCAN_CHARS = 50_000
BULLET_CAP = 12

_SECTIONS = ("responsibilities", "requirements", "benefits", "about")

_ALIASES: dict[str, tuple[str, ...]] = {
    "responsibilities": (
        "responsibilities",
        "key responsibilities",
        "your responsibilities",
        "role responsibilities",
        "what you'll do",
        "what you will do",
        "what you'll be doing",
        "what you will be doing",
        "duties",
        "job duties",
    ),
    "requirements": (
        "requirements",
        "job requirements",
        "qualifications",
        "basic qualifications",
        "minimum qualifications",
        "required qualifications",
        "preferred qualifications",
        "what you'll need",
        "what you will need",
        "what you need",
        "required skills",
        "must have",
        "must haves",
    ),
    "benefits": (
        "benefits",
        "employee benefits",
        "benefits and perks",
        "perks",
        "perks and benefits",
        "what we offer",
        "compensation and benefits",
        "pay and benefits",
    ),
    "about": (
        "about",
        "about us",
        "about the company",
        "about the team",
        "who we are",
        "our company",
    ),
}

_LOOKUP: dict[str, str] = {
    alias: key for key, names in _ALIASES.items() for alias in names
}

_LEAD = re.compile(r"^[#>*\-\d\.\)\s]+")
_BULLET = re.compile(r"^(?:[-*•]|\d{1,2}[.)])\s+")


def _heading_key(line: str) -> str | None:
    text = line.strip()
    if not text or len(text) > 80:
        return None
    text = _LEAD.sub("", text).strip().rstrip(":").strip()
    text = text.replace("’", "'").replace("`", "'").lower()
    text = re.sub(r"\s+", " ", text)
    if not text or len(text) > 48 or "." in text:
        return None
    return _LOOKUP.get(text)


def split_sections(text: Any) -> dict[str, Any]:
    """Bucket body text under recognized headings. Preamble stays unsectioned."""
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    body = text[:MAX_SCAN_CHARS].replace("\r\n", "\n").replace("\r", "\n")
    buckets: dict[str, list[str]] = {name: [] for name in _SECTIONS}
    buckets["unsectioned"] = []
    found: list[str] = []
    current = "unsectioned"
    for line in body.split("\n"):
        key = _heading_key(line)
        if key:
            current = key
            if key not in found:
                found.append(key)
            continue
        buckets[current].append(line)

    sections = {name: "\n".join(buckets[name]).strip() for name in _SECTIONS}
    unsectioned = "\n".join(buckets["unsectioned"]).strip()
    return {
        "ok": True,
        "llm_free": True,
        "sections": sections,
        "unsectioned": unsectioned,
        "found": found,
        "chars": {name: len(sections[name]) for name in _SECTIONS},
        "unsectioned_chars": len(unsectioned),
        "truncated_input": len(text) > MAX_SCAN_CHARS,
    }


def requirement_bullets(text: Any, *, limit: int = BULLET_CAP) -> dict[str, Any]:
    """Up to 12 non-empty lines under a Requirements heading.

    Empty ``bullets`` and ``present`` false when that heading is absent.
    Lines are returned in order with bullet markers stripped. The function
    does not decide whether the applicant meets them.
    """
    cap = int(limit)
    if cap < 1 or cap > BULLET_CAP:
        raise ValueError(f"limit must be 1..{BULLET_CAP}")
    split = split_sections(text)
    if "requirements" not in split["found"]:
        return {
            "ok": True,
            "llm_free": True,
            "present": False,
            "bullets": [],
            "truncated": False,
            "total": 0,
        }
    lines: list[str] = []
    for raw in split["sections"]["requirements"].split("\n"):
        line = _BULLET.sub("", raw.strip()).strip()
        if line:
            lines.append(line)
    return {
        "ok": True,
        "llm_free": True,
        "present": True,
        "bullets": lines[:cap],
        "truncated": len(lines) > cap,
        "total": len(lines),
    }
