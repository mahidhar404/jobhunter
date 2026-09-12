"""Title / JD-head relevance for discovery listings.

Shared by dedup_listings.py and eval_discovery_filters.py. Conservative:
generic titles pass when a RELEVANT_KEYWORDS hit appears in the title OR the
first ~500 characters of the description. A few high-value title synonyms are
gated (e.g. bare ``staff engineer`` / ``mts`` require ML/data context nearby).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_ONET_KEYWORDS_FILE = _ROOT / "data" / "onet" / "ai_ml_keywords.json"

# Kept in sync with scrape_ats.py / dedup_listings (data/AI/ML circle).
RELEVANT_KEYWORDS = [
    # Machine learning / AI - engineering & research
    "machine learning", "ml engineer", "mle", "ml ops", "mlops",
    "ml platform", "ml infrastructure", "ml research", "ai engineer",
    "ai infrastructure", "artificial intelligence", "ai researcher",
    "ai/ml", "applied scientist", "research scientist", "research engineer",
    "deep learning", "reinforcement learning", "computer vision",
    "nlp", "natural language processing", "llm", "generative ai", "genai",
    "prompt engineer", "conversational ai", "foundation model",
    "recommender system", "recommendation system", "ranking engineer",
    "search relevance", "speech recognition", "speech scientist",
    "ai safety", "responsible ai", "feature engineering",
    "perception engineer", "model training", "model deployment",
    "predictive analytics", "predictive model", "time series",
    "anomaly detection", "data annotation", "data labeling",
    # Data science / analysis
    "data scientist", "data science", "data analyst", "data analysis",
    "data analytics", "analytics engineer", "statistician",
    "business intelligence",
    # Data engineering / infrastructure
    "data engineer", "data engineering", "data platform",
    "data infrastructure", "data pipeline", "data architect",
    "data warehouse", "data lake", "data modeling", "database engineer",
    "etl", "elt", "dataops", "big data", "data cleaning", "data quality",
    "data wrangling",
]


def _load_onet_keywords() -> list[str]:
    if not _ONET_KEYWORDS_FILE.exists():
        return []
    try:
        raw = json.loads(_ONET_KEYWORDS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    return [str(kw).strip().lower() for kw in raw if str(kw).strip()]


_ONET_KEYWORDS = _load_onet_keywords()
RELEVANT_KEYWORDS = list(
    dict.fromkeys([*RELEVANT_KEYWORDS, *_ONET_KEYWORDS])
)

# Safe as standalone title hits (no extra context gate).
EXTRA_TITLE_KEYWORDS = [
    "member of technical staff",
    "applied ml",
    "applied machine learning",
]

DESCRIPTION_RELEVANCE_CHARS = 500

_ML_DATA_CONTEXT_RE = re.compile(
    r"\b("
    r"machine learning|\bml\b|artificial intelligence|\bai\b|deep learning|"
    r"data sci(?:ence|entist)?|data eng(?:ineer|ineering)?|"
    r"nlp|llm|generative ai|computer vision|model training|"
    r"analytics engineer|data platform|data pipeline"
    r")\b",
    re.I,
)

_CONTEXT_GATED_TITLE_RES: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (re.compile(r"\bstaff engineer\b", re.I), _ML_DATA_CONTEXT_RE),
    (re.compile(r"\bmts\b", re.I), _ML_DATA_CONTEXT_RE),
)


# Short alpha tokens ("mle", "etl", "nlp") must not match inside unrelated
# words ("teamleider" contains "mle"). Longer phrases stay substring matches.
_SHORT_KW_MAX = 3
_SHORT_KW_RE_CACHE: dict[str, re.Pattern[str]] = {}


def _keyword_present(text: str, kw: str) -> bool:
    if not kw:
        return False
    if len(kw) <= _SHORT_KW_MAX and kw.isalnum():
        pat = _SHORT_KW_RE_CACHE.get(kw)
        if pat is None:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", re.I)
            _SHORT_KW_RE_CACHE[kw] = pat
        return bool(pat.search(text))
    return kw in text


def _keyword_hit(text: str, keywords: list[str]) -> bool:
    t = str(text or "").lower()
    return any(_keyword_present(t, kw) for kw in keywords)


def _matched_keywords(text: str, keywords: list[str]) -> list[str]:
    t = str(text or "").lower()
    hits = [kw for kw in keywords if _keyword_present(t, kw)]
    # Prefer longer / more specific tags first.
    return sorted(dict.fromkeys(hits), key=len, reverse=True)


def match_skill_tags(title: str | None, description: str | None = "") -> list[str]:
    """Return up to three matched AI/ML/data skill tags from title + JD head."""
    blob = f"{title or ''} {str(description or '')[:DESCRIPTION_RELEVANCE_CHARS]}"
    hits = _matched_keywords(blob, RELEVANT_KEYWORDS)
    extra = _matched_keywords(blob, EXTRA_TITLE_KEYWORDS)
    merged = list(dict.fromkeys([*hits, *extra]))
    return merged[:3]


def is_relevant(title: str | None) -> bool:
    """Title-only relevance (legacy scrape_ats / pre-description behavior)."""
    return is_relevant_listing(title, description="", title_only=True)


def is_relevant_listing(
    title: str | None,
    description: str | None = "",
    *,
    title_only: bool = False,
) -> bool:
    """Pass when title or (unless title_only) JD head matches relevance keywords."""
    t = str(title or "").lower()
    desc_head = str(description or "")[:DESCRIPTION_RELEVANCE_CHARS].lower()
    gate_blob = f"{t} {desc_head}"

    if _keyword_hit(t, RELEVANT_KEYWORDS) or _keyword_hit(t, EXTRA_TITLE_KEYWORDS):
        return True
    for title_re, ctx_re in _CONTEXT_GATED_TITLE_RES:
        if title_re.search(t) and ctx_re.search(gate_blob):
            return True

    if title_only:
        return False

    if _keyword_hit(desc_head, RELEVANT_KEYWORDS) or _keyword_hit(
        desc_head, EXTRA_TITLE_KEYWORDS
    ):
        return True
    return False
