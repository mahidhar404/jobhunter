"""MIT-style USD salary parsing — stdlib + re only.

Handles compact ranges ($120k-$150k), plain annual figures (120000-150000
annually), and single amounts ($100k). Display-only; never used to prune.
"""
from __future__ import annotations

import re

_SALARY_MIN_ANNUAL = 20_000
_SALARY_MAX_ANNUAL = 1_000_000

_NUM = (
    r"(?:\d{2,3}(?:\.\d{1,2})?\s*[kK]"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?"
    r"|\d{5,7})"
)
_AMOUNT = rf"(?:\$|USD\s*)?(?P<num>{_NUM})"
_AMOUNT2 = rf"(?:\$|USD\s*)?(?P<num2>{_NUM})"
_SEP = r"(?:\s*(?:/(?:year|yr)|per\s+year)?\s*[-–—]\s*|\s+to\s+|\s*-\s*)"

_RANGE_RE = re.compile(rf"{_AMOUNT}{_SEP}{_AMOUNT2}", re.I)
_SINGLE_LABELED_RE = re.compile(
    rf"(?:salary|compensation|pay|base)\s*(?:range|:)?\s*{_AMOUNT}\b",
    re.I,
)
_DOLLAR_SINGLE_RE = re.compile(rf"(?:\$|USD\s+){_NUM}\b", re.I)
_BARE_K_RANGE_RE = re.compile(
    r"\b(?P<num>\d{2,3}(?:\.\d{1,2})?\s*[kK])"
    r"(?:\s*(?:/(?:year|yr)|per\s+year)?\s*[-–—]\s*|\s+to\s+|\s*-\s*)"
    r"(?P<num2>\d{2,3}(?:\.\d{1,2})?\s*[kK])\b",
    re.I,
)
_ANNUAL_SUFFIX_RE = re.compile(
    rf"{_AMOUNT}{_SEP}{_AMOUNT2}\s*(?:/?\s*(?:year|yr|annually|annual|p\.?\s*a\.?))\b",
    re.I,
)
_HOURLY_AFTER_RE = re.compile(
    r"^\s*(?:/|\s)*(?:hr|hrs|hour|hours|hourly|per\s+hour|p/?h)\b",
    re.I,
)


def _parse_amount(raw: str | None) -> int | None:
    s = str(raw or "").strip()
    if not s:
        return None
    s = re.sub(r"^(?:\$|USD)\s*", "", s, flags=re.I).strip()
    s = s.replace(",", "").replace(" ", "")
    if re.search(r"[kK]$", s):
        try:
            return int(round(float(s[:-1]) * 1000))
        except ValueError:
            return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def _sane(n: int | None) -> bool:
    return n is not None and _SALARY_MIN_ANNUAL <= n <= _SALARY_MAX_ANNUAL


def _pair(a_raw: str | None, b_raw: str | None) -> dict | None:
    a = _parse_amount(a_raw)
    b = _parse_amount(b_raw) if b_raw else None
    if a is None and b is None:
        return None
    if a is not None and b is not None:
        lo, hi = (a, b) if a <= b else (b, a)
        if not _sane(lo):
            return None
        return {"min": lo, "max": hi if _sane(hi) else None, "period": "year"}
    n = a if a is not None else b
    if not _sane(n):
        return None
    return {"min": n, "max": None, "period": "year"}


def _nums_from_match(m: re.Match) -> tuple[str | None, str | None]:
    gd = m.groupdict()
    a = gd.get("num_a") or gd.get("num")
    b = gd.get("num_b") or gd.get("num2")
    if a is None and m.lastindex:
        a = m.group(0)
    return a, b


def _is_hourly(blob: str, start: int, end: int) -> bool:
    post = blob[end : min(len(blob), end + 24)]
    return bool(_HOURLY_AFTER_RE.search(post))


def parse(text: str | None) -> dict | None:
    """Return {min, max?, period: 'year'} or None."""
    blob = str(text or "").strip()
    if not blob:
        return None
    candidates: list[dict] = []
    for rx in (_ANNUAL_SUFFIX_RE, _RANGE_RE, _BARE_K_RANGE_RE):
        for m in rx.finditer(blob):
            if _is_hourly(blob, m.start(), m.end()):
                continue
            a_raw, b_raw = _nums_from_match(m)
            pair = _pair(a_raw, b_raw)
            if pair:
                candidates.append(pair)
    for rx in (_SINGLE_LABELED_RE, _DOLLAR_SINGLE_RE):
        for m in rx.finditer(blob):
            if _is_hourly(blob, m.start(), m.end()):
                continue
            a_raw, _ = _nums_from_match(m)
            pair = _pair(a_raw, None)
            if pair:
                candidates.append(pair)
    if not candidates:
        return None
    ranged = [c for c in candidates if c.get("max") is not None]
    return ranged[0] if ranged else candidates[0]
