"""Pre-declared JD structure and fidelity metrics. No network."""

from __future__ import annotations

import re

BANNED = (
    "equal opportunity",
    "without regard to",
    "competitive salary",
    "competitive compensation",
    "comprehensive benefits",
    "visa sponsorship",
    "ph.d",
    "phd required",
    "401(k)",
    "health, dental",
)

FENCE_RE = re.compile(r"^```(?:markdown|md|html)?\s*|\s*```$", re.I)
TAG_RE = re.compile(r"</?(?:p|div|li|ul|ol|html|br|table|span)\b", re.I)
HEAD_RE = re.compile(r"^#{1,4} ", re.M)
BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\S", re.M)
WORD_RE = re.compile(r"[a-z0-9][a-z0-9'+/#.\-]{3,}")
THINK_RE = re.compile(r"<think>.*?</think>", re.I | re.S)


def strip_model_text(text: str) -> str:
    text = THINK_RE.sub("", text or "")
    text = text.strip()
    text = FENCE_RE.sub("", text).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?", "", text, count=1, flags=re.I)
        text = re.sub(r"\n?```$", "", text)
    return text.strip()


def words(text: str) -> list[str]:
    cleaned = strip_model_text(text).lower()
    cleaned = re.sub(r"[#>*_]", " ", cleaned)
    return WORD_RE.findall(cleaned)


def layout(text: str) -> dict:
    body = strip_model_text(text)
    headings = len(HEAD_RE.findall(body))
    bullets = len(BULLET_RE.findall(body))
    leftover = bool(TAG_RE.search(body))
    max_line = 0
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        if BULLET_RE.match(stripped):
            stripped = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", stripped)
        max_line = max(max_line, len(stripped))
    if max_line == 0:
        max_line = len(body)
    score = 0
    if not leftover:
        score += 1
    if headings >= 1:
        score += 1
    if bullets >= 2:
        score += 1
    if max_line <= 480:
        score += 1
    if (headings >= 2 and max_line <= 480) or (bullets >= 4 and max_line <= 360):
        score += 1
    messy = max_line > 500 or (len(body) > 700 and headings == 0 and bullets < 2)
    return {
        "structure": score,
        "messy": messy,
        "max_line": max_line,
        "headings": headings,
        "bullets": bullets,
        "leftover_html": leftover,
        "chars": len(body),
    }


def content_recall(source: str, output: str) -> float:
    src = set(words(source))
    if not src:
        return 1.0
    out = set(words(output))
    return len(src & out) / len(src)


def novel_rate(source: str, output: str) -> float:
    src_words = words(source)
    out_words = words(output)
    if len(out_words) < 4:
        return 0.0
    src_grams = {tuple(src_words[i : i + 4]) for i in range(len(src_words) - 3)}
    out_grams = [tuple(out_words[i : i + 4]) for i in range(len(out_words) - 3)]
    if not out_grams:
        return 0.0
    novel = sum(1 for gram in out_grams if gram not in src_grams)
    return novel / len(out_grams)


def banned_hits(source: str, output: str) -> list[str]:
    src = strip_model_text(source).lower()
    out = strip_model_text(output).lower()
    hits = []
    for phrase in BANNED:
        if phrase in out and phrase not in src:
            hits.append(phrase)
    return hits


def fidelity(source: str, output: str) -> dict:
    recall = content_recall(source, output)
    novel = novel_rate(source, output)
    banned = banned_hits(source, output)
    score = 5.0
    if recall < 0.55:
        score -= 3
    elif recall < 0.75:
        score -= 2
    elif recall < 0.88:
        score -= 1
    if novel > 0.25:
        score -= 2
    elif novel > 0.12:
        score -= 1
    if banned:
        score -= 2
    score = max(0.0, min(5.0, score))
    return {
        "fidelity": score,
        "recall": round(recall, 4),
        "novel4": round(novel, 4),
        "banned": banned,
    }


def score_pair(source: str, output: str) -> dict:
    row = layout(output)
    row.update(fidelity(source, output))
    row["messy"] = bool(row["messy"])
    return row


def gate_rejects(scored: dict) -> bool:
    """P5 rule declared before the run."""
    return bool(scored["banned"]) or scored["novel4"] > 0.12 or scored["recall"] < 0.75
