"""Title / JD-head relevance for discovery listings.

Shared by dedup_listings.py and eval_discovery_filters.py. Conservative:
generic titles pass when a RELEVANT_KEYWORDS hit appears in the title OR the
first ~500 characters of the description. A few high-value title synonyms are
gated (e.g. bare ``staff engineer`` / ``mts`` require ML/data context nearby).

Compound data titles (``Data Integration Analyst``, ``Reporting & Analytics``)
and ampersand phrases (``Data & Analytics``) are treated as in-circle.

Hard non-DS titles (delivery driver, customer service, clinical data
abstractor, …) always fail. Generic SWE / DevOps / frontend titles without
ML/data *in the title* do not pass on description alone — that path pulled
too many unrelated roles.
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
    "data analytics", "data and analytics", "analytics engineer",
    "statistician", "business intelligence",
    # Data engineering / infrastructure / integration / governance
    "data engineer", "data engineering", "data platform",
    "data infrastructure", "data pipeline", "data architect",
    "data warehouse", "data lake", "data modeling", "database engineer",
    "data integration", "data management", "data migration",
    "data remediation", "data reporting", "data services",
    "data collection", "master data", "reporting and analytics",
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
    "applied ml",
    "applied machine learning",
]

DESCRIPTION_RELEVANCE_CHARS = 500

# Titles like "Data Integration Analyst" / "Credit, Reporting & Analytics"
# where a role word sits between "data" and "analyst", or bare analytics.
# Do NOT use engineer/scientist → data reverse matches — that pulls every
# "Software Engineer, Data …" before the generic-eng gate can reject.
_DATA_ROLE_TITLE_RE = re.compile(
    r"\bdata\b.{0,48}\b("
    r"analyst|analytics|engineer|engineering|scientist|science|"
    r"architect|architecture|integration|platform|pipeline|governance|"
    r"quality|modeling|warehouse|lake|ops|steward(?:ship)?|management|"
    r"remediation|migration|reporting|services|collection|auditor"
    r")\b|"
    r"\b(analyst|analytics).{0,48}\bdata\b|"
    r"\banalytics\b|"
    # Explicit data-track SWE markers: "(Data)", ", Data …", "- Data …"
    r"\b(?:software\s+)?(?:engineer|developer)\b[^.\n]{0,40}"
    r"(?:\(\s*data\s*\)|[,–—-]\s*data\b)",
    re.I,
)

_ML_DATA_CONTEXT_RE = re.compile(
    r"(?:"
    r"\bmachine learning\b|\bml\b|\bartificial intelligence\b|\bai\b|"
    r"\bdeep learning\b|"
    r"\bdata sci(?:ence|entist)?\b|\bdata eng(?:ineer|ineering)?\b|"
    r"\bdata integration\b|\bdata analytics\b|\bdata management\b|"
    r"\bdata platform\b|\bdata pipeline\b|\bdata analyst\b|"
    r"\bnlp\b|\bllm\b|\bgenerative ai\b|\bgenai\b|"
    r"\bcomputer vision\b|\bmodel training\b|\banalytics engineer\b|"
    r"\bmlops\b|\bai/ml\b|\banalytics\b|"
    # Title signals that LinkedIn/Indeed return for our queries but that
    # the older keyword list treated as out of circle (empty LinkedIn
    # descriptions never got a second chance).
    r"\bperception\b|\bmachine vision\b|\brobotics\b|\bimage analysis\b|"
    r"\bagentic\b|\bagent systems\b|\bapplied research|"
    r"\bpre-?training\b|\bpost-?training\b|\breinforcement learning\b|\brl\b|"
    r"\bremote sensing\b|\bcomputational scientist\b|\bforward deployed\b|"
    r"\balgorithm\b"
    r")",
    re.I,
)


def _normalize_relevance_text(text: str) -> str:
    """Lowercase and treat ``&`` as a word break so 'Data & Analytics' matches."""
    t = str(text or "").lower().replace("&", " ")
    return re.sub(r"\s+", " ", t).strip()

# Clearly outside the AI/ML/DS circle — never rescue via JD keywords.
_ALWAYS_IRRELEVANT_TITLE_RE = re.compile(
    r"\b("
    r"delivery\s+(driver|expert|associate|consultant)|"
    r"customer\s+service(\s+rep(resentative)?)?|"
    r"medical\s+assistant|shelter\s+\w+|enrollment\s+(rep|specialist|associate)|"
    r"fulfillment\s+technician|residential\s+assistant|"
    r"cashier|barista|warehouse\s+(associate|worker|tech|picker)|"
    r"truck\s+driver|\bcdl\b|nurse|nursing|teacher|tutor|"
    r"office\s+manager|legal\s+counsel|paralegal|"
    r"graphic\s+design(er)?|ux\s+designer|ui\s+designer|"
    r"mechanical\s+engineer|civil\s+engineer|electrical\s+engineer|"
    r"account\s+executive|sales\s+associate|inside\s+sales|"
    r"sales\s+engineer|pre[\s-]?sales|"
    r"benefits?\s+enrollment|complex\s+care\s+coordinator|"
    r"help\s+desk|service\s+desk|desktop\s+support|"
    r"retail\s+(associate|manager)|restaurant\s+manager|"
    r"dental\s+hygienist|phlebotomist|real\s+estate|"
    r"property\s+manager|forklift|janitor|custodian|"
    r"receptionist|hr\s+generalist|talent\s+acquisition|"
    r"business\s+development(\s+manager|\s+rep)?|"
    r"customer\s+success\s+manager|"
    # Clinical / medical-ops "data" titles — not DS/DE/analytics careers.
    r"clin(?:ical)?\s+data\s+(abstractor|operator|coordinator|specialist)|"
    r"data\s+abstractor|medical\s+records?\s+(abstractor|clerk|specialist)"
    r")\b",
    re.I,
)

# Generic eng titles: require ML/data signal *in the title* (no desc-only pass).
_GENERIC_ENG_TITLE_RE = re.compile(
    r"\b("
    r"devops(\s+engineer)?|site\s+reliability(\s+engineer)?|\bsre\b|"
    r"frontend\s+(engineer|developer)|front[\s-]?end\s+(engineer|developer)|"
    r"backend\s+(engineer|developer)|back[\s-]?end\s+(engineer|developer)|"
    r"full[\s-]?stack\s+(engineer|developer)|fullstack\s+(engineer|developer)|"
    r"software\s+(engineer|developer)|software\s+dev\b|"
    r"ios\s+(engineer|developer)|android\s+(engineer|developer)|"
    r"security\s+engineer|network\s+engineer|support\s+engineer|"
    r"cloud\s+support\s+engineer|qa\s+engineer|quality\s+assurance|"
    r"product\s+manager|project\s+manager|"
    r"technical\s+recruiter|\brecruiter\b|"
    r"marketing\s+(engineer|manager|analyst|coordinator)|"
    r"salesforce\s+\w+"
    r")\b",
    re.I,
)

_CONTEXT_GATED_TITLE_RES: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (re.compile(r"\bstaff engineer\b", re.I), _ML_DATA_CONTEXT_RE),
    (re.compile(r"\bmts\b", re.I), _ML_DATA_CONTEXT_RE),
    (re.compile(r"\bmember of technical staff\b", re.I), _ML_DATA_CONTEXT_RE),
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
    blob = _normalize_relevance_text(
        f"{title or ''} {str(description or '')[:DESCRIPTION_RELEVANCE_CHARS]}"
    )
    hits = _matched_keywords(blob, RELEVANT_KEYWORDS)
    extra = _matched_keywords(blob, EXTRA_TITLE_KEYWORDS)
    merged = list(dict.fromkeys([*hits, *extra]))
    return merged[:3]


def title_relevance_needs_jd(title: str | None) -> bool:
    """True when an empty description must not be a not-relevant verdict.

    Generic software-engineering titles stay a title verdict: a JD mention
    does not rescue them. Perception, RL, agentic, and research titles are
    already decided by ``is_relevant_listing`` once those words are in the
    title. What remains is a non-generic title we cannot score without text.
    """
    t = _normalize_relevance_text(title or "")
    if not t or _ALWAYS_IRRELEVANT_TITLE_RE.search(t):
        return False
    if is_relevant_listing(title, "", title_only=True):
        return False
    if _GENERIC_ENG_TITLE_RE.search(t) and not _ML_DATA_CONTEXT_RE.search(t):
        return False
    return True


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
    t = _normalize_relevance_text(title or "")
    desc_head = _normalize_relevance_text(
        str(description or "")[:DESCRIPTION_RELEVANCE_CHARS]
    )
    gate_blob = f"{t} {desc_head}"

    if _ALWAYS_IRRELEVANT_TITLE_RE.search(t):
        return False

    title_kw = _keyword_hit(t, RELEVANT_KEYWORDS) or _keyword_hit(t, EXTRA_TITLE_KEYWORDS)
    if title_kw:
        return True
    # Bare AI/ML/data signal in the title (e.g. "Senior AI Developer", "… Ai Ml").
    if _ML_DATA_CONTEXT_RE.search(t):
        return True
    # Compound data titles: "Data Integration Analyst", "… Reporting & Analytics".
    if _DATA_ROLE_TITLE_RE.search(t):
        return True
    for title_re, ctx_re in _CONTEXT_GATED_TITLE_RES:
        if title_re.search(t) and ctx_re.search(gate_blob):
            return True

    if title_only:
        return False

    # Generic SWE/DevOps/… titles: pass only when the *title* itself carries
    # an AI/ML/data signal (e.g. "AI Full-Stack Engineer"). JD alone is too noisy.
    if _GENERIC_ENG_TITLE_RE.search(t):
        return bool(_ML_DATA_CONTEXT_RE.search(t))

    if _keyword_hit(desc_head, RELEVANT_KEYWORDS) or _keyword_hit(
        desc_head, EXTRA_TITLE_KEYWORDS
    ):
        return True
    return False
