"""LLM-free interview prep matching engine and question bank loader.

Deterministic mapping of job title patterns (Data Scientist, ML Eng, DE)
to canned question banks loaded from JSON. Strictly no LLM calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
JSON_PATH = HERE / "prep_questions.json"

# Compile deterministic patterns for title detection.
# Priority:
# 1. ML Eng / Machine Learning Engineer
# 2. Data Scientist
# 3. Data Engineer (DE)

_PATTERNS_ML: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:machine\s+learning(?:\s+eng(?:ineer)?)?)\b", re.I), "machine learning engineer"),
    (re.compile(r"\bml\s*eng(?:ineer)?\b", re.I), "ml engineer"),
    (re.compile(r"\bmlops\b", re.I), "mlops"),
    (re.compile(r"\bai\s*eng(?:ineer)?\b", re.I), "ai engineer"),
    (re.compile(r"\bdeep\s+learning(?:\s+eng(?:ineer)?)?\b", re.I), "deep learning engineer"),
    (re.compile(r"\b(?:computer\s+vision|nlp|llm)\s+eng(?:ineer)?\b", re.I), "vision/nlp/llm engineer"),
    (re.compile(r"\bml\s+(?:infrastructure|platform|systems?)\b", re.I), "ml infrastructure"),
    (re.compile(r"\bapplied\s+ml\b", re.I), "applied ml"),
    (re.compile(r"\bml\s+(?:specialist|developer|architect)\b", re.I), "ml role"),
]

_PATTERNS_DS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdata\s+scien(?:tist|ce)\b", re.I), "data scientist"),
    (re.compile(r"\bapplied\s+scien(?:tist|ce)\b", re.I), "applied scientist"),
    (re.compile(r"\bdecision\s+scien(?:tist|ce)\b", re.I), "decision scientist"),
    (re.compile(r"\bstatistician\b", re.I), "statistician"),
    (re.compile(r"\bquantitative\s+(?:analyst|researcher)\b", re.I), "quantitative researcher"),
    (re.compile(r"\bresearch\s+scientist\b", re.I), "research scientist"),
]

_PATTERNS_DE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bdata\s+eng(?:ineer(?:ing)?)?\b", re.I), "data engineer"),
    (re.compile(r"\banalytics\s+engineer(?:ing)?\b", re.I), "analytics engineer"),
    (re.compile(r"\betl(?:\s+(?:developer|engineer))?\b", re.I), "etl engineer"),
    (re.compile(r"\bbig\s+data(?:\s+engineer)?\b", re.I), "big data engineer"),
    (re.compile(r"\bdata\s+(?:platform|infrastructure|pipeline|warehouse)\s+eng(?:ineer)?\b", re.I), "data platform engineer"),
    (re.compile(r"\bdatabase\s+engineer\b", re.I), "database engineer"),
    # DE acronym (e.g., 'Senior DE', 'DE II', 'Lead DE', 'DE - Data Platform', or standalone 'DE')
    (re.compile(r"(?:^|\b(?:sr\.?|senior|lead|staff|principal|junior|jr\.?|associate)\s+)(?:de)\b(?!\s+(?:projet|cuisine|partie|mission|service))", re.I), "de abbreviation"),
    (re.compile(r"\bde\s+(?:ii|iii|iv|v|lead|team\s*lead)\b", re.I), "de level"),
    (re.compile(r"^\s*de\s*$", re.I), "exact de"),
]

_CACHE_JSON: dict[str, Any] | None = None


def load_question_banks() -> dict[str, Any]:
    """Load question banks from JSON file (cached)."""
    global _CACHE_JSON
    if _CACHE_JSON is not None:
        return _CACHE_JSON

    if not JSON_PATH.is_file():
        # Fallback minimal dictionary if file is missing
        _CACHE_JSON = {"version": "0.0.0", "tracks": {}}
        return _CACHE_JSON

    with JSON_PATH.open("r", encoding="utf-8") as f:
        _CACHE_JSON = json.load(f)
    return _CACHE_JSON


def clear_cache() -> None:
    """Clear cached question banks (useful for tests)."""
    global _CACHE_JSON
    _CACHE_JSON = None


def match_title_to_track(title: str | None) -> dict[str, Any]:
    """Map a raw job title string to a candidate track using regex patterns.

    Returns a dict with:
      matched: bool
      track_id: str ("data_scientist" | "ml_engineer" | "data_engineer" | "general")
      pattern_matched: str | None
      matched_keyword: str | None
      confidence: "high" | "medium" | "fallback"
      all_matches: list[str]
    """
    raw = (title or "").strip()
    if not raw:
        return {
            "matched": False,
            "track_id": "general",
            "pattern_matched": None,
            "matched_keyword": None,
            "confidence": "fallback",
            "all_matches": [],
        }

    all_matches: list[tuple[str, str, str]] = []

    # Check ML Eng patterns
    for pat, label in _PATTERNS_ML:
        m = pat.search(raw)
        if m:
            all_matches.append(("ml_engineer", pat.pattern, m.group(0)))
            break

    # Check Data Scientist patterns
    for pat, label in _PATTERNS_DS:
        m = pat.search(raw)
        if m:
            all_matches.append(("data_scientist", pat.pattern, m.group(0)))
            break

    # Check Data Engineer (DE) patterns
    for pat, label in _PATTERNS_DE:
        m = pat.search(raw)
        if m:
            all_matches.append(("data_engineer", pat.pattern, m.group(0)))
            break

    if all_matches:
        # First match defines primary track
        primary = all_matches[0]
        # Distinguish high confidence (e.g. multi-word exact match) from medium
        confidence = "high"
        return {
            "matched": True,
            "track_id": primary[0],
            "pattern_matched": primary[1],
            "matched_keyword": primary[2],
            "confidence": confidence,
            "all_matches": [m[0] for m in all_matches],
        }

    return {
        "matched": False,
        "track_id": "general",
        "pattern_matched": None,
        "matched_keyword": None,
        "confidence": "fallback",
        "all_matches": [],
    }


def list_tracks() -> list[dict[str, Any]]:
    """Return summary of all available question bank tracks."""
    data = load_question_banks()
    tracks_data = data.get("tracks", {})
    results = []
    for tid, tinfo in tracks_data.items():
        results.append({
            "id": tid,
            "name": tinfo.get("name", tid),
            "short_name": tinfo.get("short_name", tid),
            "description": tinfo.get("description", ""),
            "question_count": len(tinfo.get("questions", [])),
            "categories": tinfo.get("categories", []),
        })
    return results


def get_prep_for_title(
    *,
    title: str = "",
    track_override: str | None = None,
    category: str | None = None,
    difficulty: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Retrieve full prep payload for a job title or explicit track override.

    Filters questions by category, difficulty, or search substring if provided.
    Strictly deterministic and LLM-free.
    """
    data = load_question_banks()
    tracks = data.get("tracks", {})

    if track_override and track_override in tracks:
        match_info = {
            "matched": True,
            "track_id": track_override,
            "pattern_matched": "manual_override",
            "matched_keyword": track_override,
            "confidence": "high",
            "all_matches": [track_override],
        }
    else:
        match_info = match_title_to_track(title)

    track_id = match_info["track_id"]
    track_dict = tracks.get(track_id) or tracks.get("general") or {}

    raw_questions = track_dict.get("questions", [])
    filtered_questions = []

    q_lower = (query or "").strip().lower()
    cat_lower = (category or "").strip().lower()
    diff_lower = (difficulty or "").strip().lower()

    for item in raw_questions:
        if cat_lower and item.get("category", "").lower() != cat_lower:
            continue
        if diff_lower and item.get("difficulty", "").lower() != diff_lower:
            continue
        if q_lower:
            haystack = (
                item.get("question", "")
                + " "
                + " ".join(item.get("key_points", []))
                + " "
                + " ".join(item.get("pitfalls", []))
            ).lower()
            if q_lower not in haystack:
                continue
        filtered_questions.append(item)

    # Legacy family mapping for backward compatibility with applicant_tools
    family_map = {
        "ml_engineer": "ml",
        "data_engineer": "data",
        "data_scientist": "data_science",
        "general": "default",
    }

    return {
        "ok": True,
        "title": title or None,
        "family": family_map.get(track_id, "default"),
        "match": match_info,
        "track": {
            "id": track_id,
            "name": track_dict.get("name", track_id),
            "short_name": track_dict.get("short_name", track_id),
            "description": track_dict.get("description", ""),
            "total_questions": len(raw_questions),
        },
        "available_tracks": list_tracks(),
        "categories": track_dict.get("categories", []),
        "questions": filtered_questions,
        "questions_count": len(filtered_questions),
        "total_track_questions": len(raw_questions),
        "source": "canned_json_v1",
        "llm_free": True,
    }
