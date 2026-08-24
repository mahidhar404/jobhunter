"""Title / JD-head relevance for discovery listings.

Shared by dedup_listings.py and eval_discovery_filters.py. Conservative:
generic titles pass when a RELEVANT_KEYWORDS hit appears in the title OR the
first ~500 characters of the description. A few high-value title synonyms are
gated (e.g. bare ``staff engineer`` / ``mts`` require ML/data context nearby).
"""
from __future__ import annotations

import re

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


def _keyword_hit(text: str, keywords: list[str]) -> bool:
    t = str(text or "").lower()
    return any(kw in t for kw in keywords)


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
