"""Parse an explicit apply-by / close date from posting text. LLM-free.

Looks only for phrases such as "apply by November 15, 2026" and
"closes 2026-11-01". No phrase, a phrase with no year, or an impossible
calendar day stays ``unspecified``. This module never invents a close date
and does not read the job store or profile.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

MAX_SCAN_CHARS = 20_000

_MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

_MONTH_ALT = (
    "September|Sept|January|February|October|November|December|"
    "August|March|April|June|July|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec|May"
)

_CUE = (
    r"(?:apply\s+by|application\s+deadline|deadline|"
    r"clos(?:e|es|ing)(?:\s+date)?|applications?\s+close(?:s)?(?:\s+on)?)"
)

_ISO = re.compile(
    rf"\b{_CUE}\b\s*[:\-]?\s*(?P<y>20\d{{2}})-(?P<m>\d{{2}})-(?P<d>\d{{2}})\b",
    re.I,
)
_NAMED = re.compile(
    rf"\b{_CUE}\b\s*[:\-]?\s*(?:on\s+)?(?P<mon>{_MONTH_ALT})\.?\s+"
    rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\,?\s+(?P<y>20\d{{2}})\b",
    re.I,
)
_SLASH = re.compile(
    rf"\b{_CUE}\b\s*[:\-]?\s*(?P<m>\d{{1,2}})/(?P<d>\d{{1,2}})/(?P<y>20\d{{2}})\b",
    re.I,
)


def _ymd(year: int, month: int, day: int) -> date | None:
    if year < 1990 or year > 2100:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _from_iso(match: re.Match[str]) -> date | None:
    return _ymd(int(match.group("y")), int(match.group("m")), int(match.group("d")))


def _from_named(match: re.Match[str]) -> date | None:
    month = _MONTHS.get(match.group("mon").lower().rstrip("."))
    if month is None:
        return None
    return _ymd(int(match.group("y")), month, int(match.group("d")))


def _from_slash(match: re.Match[str]) -> date | None:
    """US month/day/year. Does not try day/month."""
    return _ymd(int(match.group("y")), int(match.group("m")), int(match.group("d")))


_PATTERNS: tuple[tuple[re.Pattern[str], Any], ...] = (
    (_ISO, _from_iso),
    (_NAMED, _from_named),
    (_SLASH, _from_slash),
)


def _source(phrase: str) -> str:
    low = phrase.lower()
    if "apply by" in low:
        return "apply_by"
    if "deadline" in low:
        return "deadline"
    if "clos" in low:
        return "closes"
    return "other"


def _hits(text: str) -> list[tuple[int, int, date | None, str]]:
    found: list[tuple[int, int, date | None, str]] = []
    for rx, parser in _PATTERNS:
        for match in rx.finditer(text):
            found.append((match.start(), match.end(), parser(match), match.group(0).strip()))
    found.sort(key=lambda item: (item[0], item[1]))
    kept: list[tuple[int, int, date | None, str]] = []
    last_end = -1
    for item in found:
        if item[0] < last_end:
            continue
        kept.append(item)
        last_end = item[1]
    return kept


def parse_apply_by(text: Any) -> dict[str, Any]:
    """First explicit close phrase wins. Later phrases are counted, not used."""
    if text is None:
        text = ""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    body = text[:MAX_SCAN_CHARS]
    hits = _hits(body)
    base = {
        "ok": True,
        "llm_free": True,
        "status": "unspecified",
        "date": None,
        "phrase": None,
        "source": None,
        "extra_cues": 0,
        "reason": None,
    }
    if not hits:
        return base
    _start, _end, parsed, phrase = hits[0]
    phrase_out = phrase if len(phrase) <= 120 else phrase[:119] + "…"
    base["phrase"] = phrase_out
    base["source"] = _source(phrase)
    base["extra_cues"] = max(0, len(hits) - 1)
    if parsed is None:
        base["reason"] = "invalid_date"
        return base
    base["status"] = "dated"
    base["date"] = parsed.isoformat()
    return base
