"""Market intelligence aggregates from LOCAL job data only (honest by design).

Pure functions over job dicts → ``snapshot`` with three blocks used by the
``/market`` page and ``/api/market/*`` + ``/api/jobs/geo``:

* ``geo``    — city/state bubbles from the offline gazetteer (``market_geo``)
* ``skills`` — skill demand from title + stored JD preview (NOT full JD text)
* ``stats``  — hyper-stats: funnel, ATS/source mix, locations, roles, salary, …

Honesty rules (enforced in tests):
  * every metric carries its own denominator ``n`` and a coverage figure;
  * unknown / unmappable stays in an explicit bucket, never guessed;
  * trend claims need minimum sample sizes and are labelled ``directional``;
  * no network, no profile/credentials/resume reads, no writes to the job store.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import threading
from functools import lru_cache
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import market_geo
from stats_aggregate import queue_bucket

STATS_TZ = ZoneInfo("America/New_York")
SCOPES = ("active", "open", "all")
DEFAULT_TOP_N = 15
JD_BASIS = "title + stored JD preview (payload.job_description); not full jd_full.txt"

# ---------------------------------------------------------------- skill lexicon
# name -> (category, single-token aliases, phrase aliases, regex aliases)
# Tokens match whole lower-cased tokens; phrases match as substrings of the
# lower-cased text (must be unambiguous); regexes are for context-sensitive
# terms (bare "R", "Go").


def _s(cat: str, tokens: tuple = (), phrases: tuple = (), regexes: tuple = ()):
    return (cat, frozenset(tokens), tuple(phrases), tuple(re.compile(r, re.I) for r in regexes))


SKILLS: dict[str, tuple] = {
    # languages
    "Python": _s("Language", ("python", "python3", "pyspark")),
    "SQL": _s("Language", ("sql", "t-sql", "pl/sql", "plsql", "tsql")),
    "R": _s(
        "Language",
        regexes=(
            r"\br programming\b",
            r"\b(?:python|sql|sas|stata|matlab)[,/ ]+(?:and |or )?r\b(?![&\w])",
            r"\br[,/ ]+(?:and |or )?(?:python|sql|sas|stata)\b",
        ),
    ),
    "Java": _s("Language", ("java",)),
    "Scala": _s("Language", ("scala",)),
    "Go": _s("Language", ("golang",), regexes=(r"\bgo \(golang\)", r"\bgo programming\b")),
    "C++": _s("Language", ("c++",)),
    "Rust": _s("Language", ("rust",)),
    "TypeScript": _s("Language", ("typescript",)),
    "JavaScript": _s("Language", ("javascript", "node.js", "nodejs")),
    "Bash/Shell": _s("Language", ("bash",), phrases=("shell script",)),
    # cloud
    "AWS": _s("Cloud", ("aws",), phrases=("amazon web services",)),
    "Azure": _s("Cloud", ("azure",)),
    "GCP": _s("Cloud", ("gcp",), phrases=("google cloud",)),
    "Kubernetes": _s("Cloud", ("kubernetes", "k8s", "eks", "gke", "aks")),
    "Docker": _s("Cloud", ("docker", "containerization", "containerized")),
    "Terraform": _s("Cloud", ("terraform", "iac")),
    "CI/CD": _s("Cloud", ("cicd",), phrases=("ci/cd", "ci-cd", "continuous integration")),
    "Linux": _s("Cloud", ("linux", "unix")),
    # data engineering
    "Spark": _s("Data Eng", ("spark", "pyspark")),
    "Databricks": _s("Data Eng", ("databricks",)),
    "Snowflake": _s("Data Eng", ("snowflake",)),
    "Airflow": _s("Data Eng", ("airflow",)),
    "dbt": _s("Data Eng", ("dbt",)),
    "Kafka": _s("Data Eng", ("kafka", "kinesis")),
    "Flink": _s("Data Eng", ("flink",)),
    "Hadoop": _s("Data Eng", ("hadoop", "hdfs")),
    "BigQuery": _s("Data Eng", ("bigquery",)),
    "Redshift": _s("Data Eng", ("redshift",)),
    "ETL/ELT": _s("Data Eng", ("etl", "elt"), phrases=("data pipeline", "data pipelines")),
    "Data Warehouse": _s("Data Eng", phrases=("data warehouse", "data warehousing", "data lake", "lakehouse")),
    "Data Modeling": _s("Data Eng", phrases=("data model", "data modeling", "data modelling", "dimensional model")),
    # databases
    "PostgreSQL": _s("Database", ("postgres", "postgresql")),
    "MySQL": _s("Database", ("mysql",)),
    "MongoDB": _s("Database", ("mongodb", "mongo")),
    "NoSQL": _s("Database", ("nosql", "dynamodb", "cassandra")),
    "Redis": _s("Database", ("redis",)),
    "Elasticsearch": _s("Database", ("elasticsearch", "opensearch")),
    # ML core
    "Machine Learning": _s("ML", phrases=("machine learning", "ml models", "ml model")),
    "Deep Learning": _s("ML", phrases=("deep learning", "neural network")),
    "PyTorch": _s("ML", ("pytorch",)),
    "TensorFlow": _s("ML", ("tensorflow", "keras")),
    "scikit-learn": _s("ML", ("scikit-learn", "sklearn", "scikit")),
    "XGBoost": _s("ML", ("xgboost", "lightgbm", "catboost")),
    "NLP": _s("ML", ("nlp",), phrases=("natural language processing",)),
    "Computer Vision": _s("ML", phrases=("computer vision", "image recognition")),
    "Reinforcement Learning": _s("ML", phrases=("reinforcement learning",)),
    "Time Series": _s("ML", phrases=("time series", "time-series", "forecasting")),
    "Recommender Systems": _s("ML", phrases=("recommendation system", "recommender", "recommendation engine")),
    "Pandas/NumPy": _s("ML", ("pandas", "numpy", "scipy")),
    "CUDA/GPU": _s("ML", ("cuda", "gpu", "gpus")),
    # statistics / experimentation
    "Statistics": _s("Stats", ("statistics", "statistical", "bayesian")),
    "A/B Testing": _s("Stats", ("experimentation",), phrases=("a/b test", "ab test", "a/b testing", "split test")),
    "Causal Inference": _s("Stats", phrases=("causal inference", "causal modeling", "causal modelling")),
    # GenAI
    "LLMs": _s("GenAI", ("llm", "llms"), phrases=("large language model",)),
    "Generative AI": _s("GenAI", ("genai",), phrases=("generative ai", "gen ai", "generative model")),
    "RAG": _s("GenAI", ("rag",), phrases=("retrieval-augmented", "retrieval augmented")),
    "Agents": _s("GenAI", ("agentic",), phrases=("ai agent", "ai agents", "llm agent", "multi-agent")),
    "LangChain": _s("GenAI", ("langchain", "langgraph", "llamaindex")),
    "OpenAI/GPT": _s("GenAI", ("openai", "gpt", "gpt-4", "gpt-5", "chatgpt", "anthropic")),
    "Vector DB": _s("GenAI", ("pinecone", "weaviate", "pgvector", "faiss", "milvus", "chroma", "qdrant"), phrases=("vector database", "vector store", "embeddings")),
    "Prompt Engineering": _s("GenAI", phrases=("prompt engineering", "prompt design")),
    "Fine-tuning": _s("GenAI", ("rlhf", "lora", "peft"), phrases=("fine-tuning", "fine tuning", "finetuning")),
    "Hugging Face": _s("GenAI", phrases=("hugging face", "huggingface")),
    # MLOps
    "MLOps": _s("MLOps", ("mlops",), phrases=("ml ops", "model deployment", "model serving", "ml platform")),
    "MLflow": _s("MLOps", ("mlflow", "kubeflow", "wandb")),
    "SageMaker": _s("MLOps", ("sagemaker",), phrases=("vertex ai", "azure ml")),
    "Feature Store": _s("MLOps", phrases=("feature store", "feature engineering")),
    # BI
    "Tableau": _s("BI", ("tableau",)),
    "Power BI": _s("BI", phrases=("power bi", "powerbi")),
    "Looker": _s("BI", ("looker", "lookml", "metabase", "superset")),
    "Excel": _s(
        "BI",
        regexes=(
            r"\b(?:ms|microsoft|advanced) excel\b",
            r"\bexcel[,/ ]+(?:and |or )?(?:vba|sql|power ?bi|tableau|powerpoint|word)\b",
            r"\b(?:sql|tableau|power ?bi)[,/ ]+(?:and |or )?excel\b",
            r"\bexcel (?:spreadsheets?|formulas|models?)\b",
        ),
    ),
    # engineering practice
    "REST APIs": _s("Eng", ("restful", "fastapi", "flask", "django"), phrases=("rest api", "rest apis")),
    "Microservices": _s("Eng", ("microservices", "graphql", "grpc")),
    "Git": _s("Eng", ("git", "github", "gitlab")),
    "React": _s(
        "Eng",
        ("reactjs", "react.js"),
        ("react native",),
        (
            r"\b(?:javascript|typescript|angular|vue)[,/ ]+(?:and |or )?react\b",
            r"\breact[,/ ]+(?:and |or )?(?:redux|angular|vue|typescript|javascript|node)",
        ),
    ),
    "Agile": _s("Eng", ("agile", "scrum")),
}

# --------------------------------------------------------- role family / seniority
_ROLE_RULES: tuple[tuple[str, re.Pattern], ...] = tuple(
    (name, re.compile(rx, re.I))
    for name, rx in (
        ("MLOps / ML Platform", r"mlops|ml ops|ml platform|machine learning (?:platform|infra)|ml infra|model ops"),
        ("Data Engineering", r"data engineer|analytics engineer|etl|data platform|data architect|big data|dataops|database engineer|data infrastructure|data pipeline"),
        ("Data Science", r"data scien|applied scien|decision scien|statistician|quantitative|economist|biostatist"),
        ("ML / AI Engineering", r"machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|\bnlp\b|computer vision|\bllm|generative|genai|applied ai|ai/ml|ml/ai|research engineer"),
        ("Research", r"research scientist|researcher|\bresearch\b"),
        ("Analytics / BI", r"data analyst|business intelligence|\bbi\b|analytics|insights|reporting analyst"),
        ("Software / Platform", r"software|backend|back-end|full[- ]?stack|developer|\bsre\b|devops|platform engineer|site reliability|frontend|front-end|swe\b"),
    )
)
_SENIORITY_RULES: tuple[tuple[str, re.Pattern], ...] = tuple(
    (name, re.compile(rx, re.I))
    for name, rx in (
        ("Intern", r"\bintern(?:ship)?\b|co-?op\b"),
        ("Director+", r"\bdirector\b|\bvp\b|vice president|head of|chief"),
        ("Manager", r"\bmanager\b|\bmgr\b"),
        ("Principal / Staff", r"\bprincipal\b|\bstaff\b|distinguished|fellow"),
        ("Lead", r"\blead\b|\bleader\b"),
        ("Senior", r"\bsenior\b|\bsr\b\.?|\biii\b|\biv\b"),
        ("Mid-level", r"\bii\b|\bmid[- ]level\b"),
        ("Junior / Entry", r"\bjunior\b|\bjr\b\.?|entry[- ]level|\bassociate\b|\bnew grad|\bgraduate\b|\b(?:engineer|analyst|scientist|developer) i\b"),
    )
)

_ATS_HOSTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Greenhouse", ("greenhouse.io", "grnh.se")),
    ("Amazon Jobs", ("amazon.jobs",)),
    ("Google Careers", ("careers.google.com",)),
    ("Dice", ("dice.com",)),
    ("ZipRecruiter", ("ziprecruiter.com",)),
    ("ADP", ("adp.com",)),
    ("Rippling", ("rippling.com",)),
    ("Paylocity", ("paylocity.com",)),
    ("UKG / UltiPro", ("ultipro.com", "ukg.com")),
    ("Dayforce", ("dayforcehcm.com",)),
    ("Appcast", ("appcast.io",)),
    ("Lever", ("lever.co",)),
    ("Ashby", ("ashbyhq.com",)),
    ("Workday", ("myworkdayjobs.com", "workday.com", "myworkdaysite.com")),
    ("iCIMS", ("icims.com",)),
    ("SmartRecruiters", ("smartrecruiters.com",)),
    ("Jobvite", ("jobvite.com",)),
    ("BambooHR", ("bamboohr.com",)),
    ("Breezy", ("breezy.hr",)),
    ("Teamtailor", ("teamtailor.com",)),
    ("JazzHR", ("applytojob.com", "jazz.co")),
    ("Workable", ("workable.com",)),
    ("Recruitee", ("recruitee.com",)),
    ("Oracle / Taleo", ("taleo.net", "oraclecloud.com")),
    ("SuccessFactors", ("successfactors.com", "successfactors.eu")),
    ("LinkedIn", ("linkedin.com",)),
    ("Indeed", ("indeed.com",)),
    ("Adzuna", ("adzuna.com",)),
    ("Built In", ("builtin.com",)),
    ("Himalayas", ("himalayas.app",)),
)

# ------------------------------------------------------------------- helpers
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#./\-]*")
_SPLIT_SLASH_RE = re.compile(r"[/]")


def _parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        try:
            dt = datetime.fromisoformat(text[:10])
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v if math.isfinite(v) else None
    return None


def _pct(part: int | float, whole: int | float, nd: int = 1) -> float | None:
    if not whole:
        return None
    return round(100.0 * part / whole, nd)


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _ranked(counter: Counter, n: int, total: int | None = None, key: str = "name") -> list[dict[str, Any]]:
    out = []
    for name, count in counter.most_common(n):
        row: dict[str, Any] = {key: name, "count": count}
        if total:
            row["pct"] = _pct(count, total)
        out.append(row)
    return out


def classify_role(title: Any) -> str:
    text = str(title or "")
    for name, rx in _ROLE_RULES:
        if rx.search(text):
            return name
    return "Other"


def classify_seniority(title: Any) -> str:
    text = str(title or "")
    for name, rx in _SENIORITY_RULES:
        if rx.search(text):
            return name
    return "Unspecified"


def classify_ats(job: dict) -> str:
    """Best-effort apply-URL host → ATS/board name; ``No URL`` / ``Other``."""
    url = str(job.get("apply_url") or job.get("job_url") or "").strip()
    if not url:
        return "No URL"
    try:
        host = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        return "Other"
    for name, hosts in _ATS_HOSTS:
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name
    return "Other"


def extract_skills(text: str) -> set[str]:
    """Skills mentioned in ``text`` (each counted at most once)."""
    low = (text or "").lower()
    if not low:
        return set()
    toks: set[str] = set()
    for tok in _TOKEN_RE.findall(low):
        tok = tok.rstrip(".-/")
        if not tok:
            continue
        toks.add(tok)
        if "/" in tok:
            toks.update(p for p in tok.split("/") if p)
    found: set[str] = set()
    for name, (_cat, tokens, phrases, regexes) in SKILLS.items():
        if tokens and not tokens.isdisjoint(toks):
            found.add(name)
            continue
        if any(p in low for p in phrases):
            found.add(name)
            continue
        if regexes and any(rx.search(low) for rx in regexes):
            found.add(name)
    return found


def _job_text(job: dict) -> str:
    return f"{job.get('title') or ''}\n{job.get('job_description') or ''}"


def _salary_mid(job: dict) -> tuple[float | None, bool]:
    """(midpoint annual USD, implausible_flag). Hourly / junk rates excluded."""
    lo = _num(job.get("salary_min"))
    hi = _num(job.get("salary_max"))
    if lo is None and hi is None:
        lo = _num(job.get("salary_min_fallback"))
        hi = _num(job.get("salary_max_fallback"))
    vals = [v for v in (lo, hi) if v is not None and v > 0]
    if not vals:
        return None, False
    mid = sum(vals) / len(vals)
    if mid < 25_000 or mid > 1_000_000:
        return None, True
    return mid, False


def _salary_mid_disclosed(job: dict) -> tuple[float | None, bool]:
    """Midpoint from primary ``salary_min`` / ``salary_max`` only (no ingest fallbacks)."""
    lo = _num(job.get("salary_min"))
    hi = _num(job.get("salary_max"))
    vals = [v for v in (lo, hi) if v is not None and v > 0]
    if not vals:
        return None, False
    mid = sum(vals) / len(vals)
    if mid < 25_000 or mid > 1_000_000:
        return None, True
    return mid, False


def _pay_percentiles(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "p25": None, "median": None, "p75": None, "min": None, "max": None}
    return {
        "n": len(values),
        "p25": _quantile(values, 0.25),
        "median": _quantile(values, 0.5),
        "p75": _quantile(values, 0.75),
        "min": min(values),
        "max": max(values),
    }


SALARY_INSIGHTS_MIN_GROUP = 5


def _posted_dt(job: dict) -> datetime | None:
    return _parse_dt(job.get("date_posted")) or _parse_dt(job.get("date_posted_fallback"))


def _in_scope(job: dict, scope: str) -> bool:
    bucket = queue_bucket(job.get("status"))
    if scope == "all":
        return True
    if scope == "open":
        return bucket == "open"
    return bucket != "deleted"


# ----------------------------------------------------- derived (prepared) fields
# ``prepare_jobs`` stamps cheap-to-reuse derived fields (``_family``, ``_skills``…)
# on *copies* of the job dicts once per snapshot so the interactive Explorer can
# re-aggregate under filters without re-running regexes. Aggregators below fall
# back to computing on the fly when a job has not been prepared (tests, JSON path).
_MODE_FIELD = {
    "remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite",
    "on_site": "onsite", "on site": "onsite", "in-office": "onsite", "office": "onsite",
}
_RE_MODE_HYBRID = re.compile(r"\bhybrid\b", re.I)
_RE_MODE_REMOTE_LOC = re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b", re.I)
_RE_MODE_REMOTE_JD = re.compile(
    r"\b(?:fully|100%|completely|entirely|this is a|position is|role is|is a)\s+remote\b"
    r"|\bremote[- ](?:first|position|role|opportunity|work|eligible|friendly)\b"
    r"|\bwork(?:ing)? (?:remotely|from home)\b|\bremote within the (?:us|u\.s\.|united states)\b",
    re.I,
)
_RE_MODE_ONSITE_JD = re.compile(r"\bon[- ]?site\b|\bin[- ]?office\b|\bin[- ]person\b|\b5 days (?:a|per) week in\b", re.I)


def infer_work_mode(job: dict) -> tuple[str, str]:
    """(mode, basis): mode in remote/hybrid/onsite/unknown; basis says how we know.

    Field value wins; otherwise conservative regexes over location, title, then the
    stored JD preview. Never guesses from company or description tone.
    """
    raw = str(job.get("work_mode") or "").strip().lower()
    if raw in _MODE_FIELD:
        return _MODE_FIELD[raw], "field"
    loc = job.get("location") if isinstance(job.get("location"), str) else ""
    title = str(job.get("title") or "")
    head = f"{loc} {title}"
    if _RE_MODE_HYBRID.search(head):
        return "hybrid", "location/title"
    if _RE_MODE_REMOTE_LOC.search(head):
        return "remote", "location/title"
    jd = str(job.get("job_description") or "")
    if jd:
        if _RE_MODE_HYBRID.search(jd):
            return "hybrid", "jd"
        if _RE_MODE_REMOTE_JD.search(jd):
            return "remote", "jd"
        if _RE_MODE_ONSITE_JD.search(jd):
            return "onsite", "jd"
    return "unknown", "none"


_TERM_STOP = frozenset(
    "and the for with of in at to a an or on as by from into per via our your you we us usa us-based "
    "engineer engineers engineering developer developers scientist scientists analyst analysts specialist "
    "associate manager director consultant senior sr jr junior lead staff principal intern internship "
    "i ii iii iv remote hybrid onsite contract contractor full time part ft pt new job role position "
    "opportunity temp temporary fulltime w/ ii. level mid".split()
)
_TERM_TOKEN_RE = re.compile(r"[a-z][a-z0-9+#.]*")


def title_tokens(title: Any) -> list[str]:
    """Meaningful lower-case tokens from a job title (stop-words / levels removed)."""
    out = []
    for tok in _TERM_TOKEN_RE.findall(str(title or "").lower()):
        tok = tok.strip(".")
        if len(tok) < 2 or tok in _TERM_STOP:
            continue
        out.append(tok)
    return out


def prepare_jobs(jobs: list[dict], *, now: datetime | None = None) -> list[dict]:
    """Copies of ``jobs`` with derived ``_*`` fields (input is never mutated)."""
    now = now or datetime.now(timezone.utc)
    now_d = now.astimezone(STATS_TZ).date()
    out: list[dict] = []
    for src in jobs:
        j = dict(src)
        title = j.get("title")
        j["_family"] = classify_role(title)
        j["_seniority"] = classify_seniority(title)
        j["_ats"] = classify_ats(j)
        j["_mode"], j["_mode_basis"] = infer_work_mode(j)
        j["_skills"] = frozenset(extract_skills(_job_text(j)))
        j["_bucket"] = queue_bucket(j.get("status"))
        j["_source"] = str(j.get("source") or "unknown").lower()
        j["_created"] = _parse_dt(j.get("created_at")) or _parse_dt(j.get("first_seen"))
        j["_updated"] = _parse_dt(j.get("updated_at")) or _parse_dt(j.get("last_seen"))
        pd = _posted_dt(j)
        j["_age"] = max(0, (now_d - pd.astimezone(STATS_TZ).date()).days) if pd is not None else None
        j["_sal"], j["_sal_bad"] = _salary_mid(j)
        j["_terms"] = tuple(title_tokens(title))
        out.append(j)
    return out


def _fam(job: dict) -> str:
    return job["_family"] if "_family" in job else classify_role(job.get("title"))


def _sen(job: dict) -> str:
    return job["_seniority"] if "_seniority" in job else classify_seniority(job.get("title"))


def _ats_of(job: dict) -> str:
    return job["_ats"] if "_ats" in job else classify_ats(job)


def _mode_of(job: dict) -> str:
    return job["_mode"] if "_mode" in job else infer_work_mode(job)[0]


def _skills_of(job: dict) -> set[str] | frozenset[str]:
    return job["_skills"] if "_skills" in job else extract_skills(_job_text(job))


def _bucket_of(job: dict) -> str:
    return job["_bucket"] if "_bucket" in job else queue_bucket(job.get("status"))


def _created_of(job: dict) -> datetime | None:
    if "_created" in job:
        return job["_created"]
    return _parse_dt(job.get("created_at")) or _parse_dt(job.get("first_seen"))


def _updated_of(job: dict) -> datetime | None:
    if "_updated" in job:
        return job["_updated"]
    return _parse_dt(job.get("updated_at")) or _parse_dt(job.get("last_seen"))


# ------------------------------------------------------------------ geo block
@lru_cache(maxsize=30000)
def _places_cached(raw: str) -> tuple:
    return tuple(market_geo.resolve_location(raw))


def _places(job: dict) -> tuple:
    loc = job.get("location")
    return _places_cached(loc if isinstance(loc, str) else "")


def build_geo(jobs: list[dict], *, top_n: int = 60) -> dict[str, Any]:
    cities: dict[str, dict[str, Any]] = {}
    states: Counter = Counter()
    state_level: Counter = Counter()
    unplotted: Counter = Counter()
    multi = 0
    mentions = 0
    approx_jobs = 0
    for job in jobs:
        places = _places(job)
        if len([p for p in places if p["kind"] == "city"]) > 1:
            multi += 1
        job_approx = False
        for place in places:
            kind = place["kind"]
            mentions += 1
            if kind == "city":
                key = place["label"]
                b = cities.get(key)
                if b is None:
                    b = cities[key] = {
                        "key": key,
                        "label": key,
                        "city": place["city"],
                        "state": place["state"],
                        "lat": place["lat"],
                        "lon": place["lon"],
                        "count": 0,
                        "approx_count": 0,
                        "_roles": Counter(),
                        "_cos": Counter(),
                        "_titles": Counter(),
                        "open": 0,
                    }
                b["count"] += 1
                if place["approx"]:
                    b["approx_count"] += 1
                    job_approx = True
                b["_roles"][_fam(job)] += 1
                b["_cos"][str(job.get("company") or "Unknown")] += 1
                b["_titles"][str(job.get("title") or "")[:80]] += 1
                if _bucket_of(job) == "open":
                    b["open"] += 1
                states[place["state"]] += 1
            elif kind == "state":
                state_level[place["state"]] += 1
                states[place["state"]] += 1
                if place.get("remote"):
                    unplotted["remote_state"] += 1
                else:
                    unplotted["state_only"] += 1
            else:
                unplotted[kind] += 1
        if job_approx:
            approx_jobs += 1
    total = len(jobs)
    bubbles = sorted(cities.values(), key=lambda b: (-b["count"], b["label"]))
    out_b = []
    for b in bubbles[:top_n * 5]:  # cap payload; full table is small (<400)
        out_b.append(
            {
                "key": b["key"],
                "label": b["label"],
                "city": b["city"],
                "state": b["state"],
                "lat": b["lat"],
                "lon": b["lon"],
                "count": b["count"],
                "open": b["open"],
                "approx_count": b["approx_count"],
                "pct": _pct(b["count"], total),
                "roles": dict(b["_roles"].most_common(4)),
                "companies": [c for c, _ in b["_cos"].most_common(4)],
                "titles": [t for t, _ in b["_titles"].most_common(3)],
            }
        )
    state_rows = [
        {
            "state": st,
            "name": market_geo.STATES[st][0],
            "count": cnt,
            "state_level_only": state_level.get(st, 0),
            "lat": market_geo.STATES[st][1],
            "lon": market_geo.STATES[st][2],
        }
        for st, cnt in states.most_common()
        if st in market_geo.STATES
    ]
    plotted_jobs = sum(
        1
        for job in jobs
        if any(p["kind"] == "city" for p in _places(job))
    )
    return {
        "jobs_total": total,
        "jobs_plotted_city": plotted_jobs,
        "city_coverage_pct": _pct(plotted_jobs, total),
        "place_mentions": mentions,
        "multi_city_jobs": multi,
        "approx_city_jobs": approx_jobs,
        "unplotted": {
            "remote": unplotted.get("remote", 0),
            "remote_state": unplotted.get("remote_state", 0),
            "state_only": unplotted.get("state_only", 0),
            "country_only": unplotted.get("country", 0),
            "non_us": unplotted.get("non_us", 0),
            "unknown": unplotted.get("unknown", 0),
        },
        "bubbles": out_b,
        "states": state_rows,
        "note": (
            "Jobs listing several cities count once per city (bubbles can sum above jobs_total). "
            "State-only / remote / country-only jobs are never given fake city coordinates."
        ),
    }


# ---------------------------------------------------------------- skills block
def build_skills(
    jobs: list[dict],
    *,
    now: datetime | None = None,
    top_n: int = 40,
    recent_days: int = 7,
    baseline_days: int = 28,
    min_recent_docs: int = 30,
    min_skill_hits: int = 5,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    recent_cut = now - timedelta(days=recent_days)
    base_cut = now - timedelta(days=recent_days + baseline_days)
    counts: Counter = Counter()
    fam_counts: dict[str, Counter] = defaultdict(Counter)
    fam_docs: Counter = Counter()
    recent_counts: Counter = Counter()
    base_counts: Counter = Counter()
    recent_docs = base_docs = 0
    docs = docs_with_jd = 0
    jd_chars = 0
    pair_counts: Counter = Counter()
    for job in jobs:
        text = _job_text(job)
        if not text.strip():
            continue
        docs += 1
        jd = str(job.get("job_description") or "")
        if jd.strip():
            docs_with_jd += 1
            jd_chars += len(jd)
        found = _skills_of(job)
        fam = _fam(job)
        fam_docs[fam] += 1
        for sk in found:
            counts[sk] += 1
            fam_counts[fam][sk] += 1
        if len(found) >= 2:
            top = sorted(found)
            for i in range(len(top)):
                for j in range(i + 1, len(top)):
                    pair_counts[(top[i], top[j])] += 1
        created = _created_of(job)
        if created is not None:
            if created >= recent_cut:
                recent_docs += 1
                for sk in found:
                    recent_counts[sk] += 1
            elif created >= base_cut:
                base_docs += 1
                for sk in found:
                    base_counts[sk] += 1
    ranked = [
        {
            "skill": sk,
            "category": SKILLS[sk][0],
            "count": c,
            "pct": _pct(c, docs),
        }
        for sk, c in counts.most_common(top_n)
    ]
    cat_counts: Counter = Counter()
    for sk, c in counts.items():
        cat_counts[SKILLS[sk][0]] += c
    by_family = {}
    for fam, n_docs in fam_docs.most_common():
        by_family[fam] = {
            "docs": n_docs,
            "top": [
                {"skill": sk, "count": c, "pct": _pct(c, n_docs)}
                for sk, c in fam_counts[fam].most_common(8)
            ],
        }
    trend: dict[str, Any] = {
        "recent_days": recent_days,
        "baseline_days": baseline_days,
        "recent_docs": recent_docs,
        "baseline_docs": base_docs,
        "min_recent_docs": min_recent_docs,
        "directional": True,
        "rising": [],
        "falling": [],
        "sufficient": bool(recent_docs >= min_recent_docs and base_docs >= min_recent_docs),
        "note": (
            "Share of newly ingested jobs (by created_at) mentioning the skill: last "
            f"{recent_days}d vs the {baseline_days}d before. Ingest mix reflects what discovery "
            "polled, not the whole labor market — directional only."
        ),
    }
    if trend["sufficient"]:
        movers = []
        for sk in set(recent_counts) | set(base_counts):
            r, b = recent_counts.get(sk, 0), base_counts.get(sk, 0)
            if r + b < min_skill_hits:
                continue
            pr, pb = r / recent_docs, b / base_docs
            delta = pr - pb
            movers.append(
                {
                    "skill": sk,
                    "recent_pct": round(100 * pr, 1),
                    "baseline_pct": round(100 * pb, 1),
                    "delta_pp": round(100 * delta, 1),
                    "recent_count": r,
                    "baseline_count": b,
                }
            )
        movers.sort(key=lambda m: -m["delta_pp"])
        trend["rising"] = [m for m in movers if m["delta_pp"] > 0][:10]
        trend["falling"] = [m for m in reversed(movers) if m["delta_pp"] < 0][:10]
    return {
        "basis": JD_BASIS,
        "docs": docs,
        "docs_with_jd_preview": docs_with_jd,
        "jd_preview_coverage_pct": _pct(docs_with_jd, docs),
        "avg_jd_preview_chars": round(jd_chars / docs_with_jd) if docs_with_jd else 0,
        "lexicon_size": len(SKILLS),
        "top": ranked,
        "by_category": [{"category": c, "mentions": n} for c, n in cat_counts.most_common()],
        "by_family": by_family,
        "pairs": [
            {"a": a, "b": b, "count": c}
            for (a, b), c in pair_counts.most_common(15)
        ],
        "trend": trend,
        "caveat": (
            "Counts come from the job title plus the stored JD preview (a few hundred "
            "characters), so deep-requirements lists are under-counted; shares are relative, "
            "not absolute."
        ),
    }


_CSV_DANGER_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in text cells (same rule as market_facets)."""
    if isinstance(value, str) and value.startswith(_CSV_DANGER_PREFIX):
        return "'" + value
    return value


def _csv_writer(buf: Any):
    import csv

    raw = csv.writer(buf, lineterminator="\n")

    class _Guard:
        def writerow(self, row: Iterable[Any]) -> None:
            raw.writerow([csv_cell(c) for c in row])

    return _Guard()


def skills_export_csv(sk: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for JD skill demand block (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market skills demand", f"scope={scope}"])
    w.writerow(["# basis", sk.get("basis", "")])
    w.writerow(["section", "key", "count", "pct", "detail"])
    w.writerow(["kpi", "docs_scanned", sk.get("docs"), "", ""])
    w.writerow(
        [
            "kpi",
            "jd_preview_coverage_pct",
            sk.get("jd_preview_coverage_pct"),
            "",
            f"avg_preview_chars={sk.get('avg_jd_preview_chars', '')}",
        ]
    )
    for row in sk.get("top") or []:
        w.writerow(["skill", row.get("skill"), row.get("count"), row.get("pct"), row.get("category")])
    for row in sk.get("by_category") or []:
        w.writerow(["category", row.get("category"), row.get("mentions"), "", ""])
    for p in sk.get("pairs") or []:
        w.writerow(["pair", f"{p.get('a')}+{p.get('b')}", p.get("count"), "", ""])
    t = sk.get("trend") or {}
    w.writerow(
        [
            "trend_meta",
            "windows",
            "",
            "",
            f"recent_{t.get('recent_days')}d vs baseline_{t.get('baseline_days')}d; sufficient={t.get('sufficient')}",
        ]
    )
    for m in t.get("rising") or []:
        w.writerow(
            [
                "trend_rising",
                m.get("skill"),
                m.get("recent_count"),
                m.get("delta_pp"),
                f"recent={m.get('recent_pct')}% baseline={m.get('baseline_pct')}%",
            ]
        )
    for m in t.get("falling") or []:
        w.writerow(
            [
                "trend_falling",
                m.get("skill"),
                m.get("recent_count"),
                m.get("delta_pp"),
                f"recent={m.get('recent_pct')}% baseline={m.get('baseline_pct')}%",
            ]
        )
    for fam, block in (sk.get("by_family") or {}).items():
        for row in block.get("top") or []:
            w.writerow(
                [
                    "family_skill",
                    fam,
                    row.get("count"),
                    row.get("pct"),
                    row.get("skill"),
                ]
            )
    return buf.getvalue()


# ----------------------------------------------------------------- stats block
def _ingest_series(created_all: Iterable[str], now: datetime, days: int = 30) -> dict[str, Any]:
    today = now.astimezone(STATS_TZ).date()
    by_day: Counter = Counter()
    n = bad = 0
    for raw in created_all:
        dt = _parse_dt(raw)
        if dt is None:
            bad += 1
            continue
        n += 1
        by_day[dt.astimezone(STATS_TZ).date()] += 1
    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        series.append({"date": d.isoformat(), "count": by_day.get(d, 0)})
    last7 = sum(s["count"] for s in series[-7:])
    prev7 = sum(s["count"] for s in series[-14:-7])
    return {
        "n": n,
        "unparseable": bad,
        "tz": "America/New_York",
        "series": series,
        "today": series[-1]["count"] if series else 0,
        "last_7d": last7,
        "prev_7d": prev7,
        "avg_per_day_7d": round(last7 / 7, 1),
        "wow_change_pct": _pct(last7 - prev7, prev7) if prev7 else None,
        "note": "Counts every ingested row (including later-deleted) by created_at, ET calendar day.",
    }


def build_stats(
    jobs: list[dict],
    *,
    now: datetime | None = None,
    status_counts: dict[str, int] | None = None,
    created_all: list[str] | None = None,
    geo: dict | None = None,
    skills: dict | None = None,
    top_n: int = DEFAULT_TOP_N,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    n = len(jobs)
    status_counts = dict(status_counts) if status_counts else dict(Counter(str(j.get("status") or "unknown") for j in jobs))
    all_rows = sum(status_counts.values())
    bucket_counts: Counter = Counter()
    for st, c in status_counts.items():
        bucket_counts[queue_bucket(st)] += c
    deleted = bucket_counts.get("deleted", 0)
    live = all_rows - deleted
    progressed = bucket_counts.get("progress", 0) + bucket_counts.get("ready", 0) + bucket_counts.get("stuck", 0) + bucket_counts.get("applied", 0)
    funnel = {
        "all_rows": all_rows,
        "live": live,
        "deleted": deleted,
        "deleted_pct": _pct(deleted, all_rows),
        "buckets": {b: bucket_counts.get(b, 0) for b in ("open", "progress", "stuck", "ready", "applied", "deleted")},
        "raw_status": [{"status": s, "count": c} for s, c in sorted(status_counts.items(), key=lambda kv: -kv[1])],
        "touched_pct_of_live": _pct(progressed, live),
        "ready_or_applied_pct_of_live": _pct(bucket_counts.get("ready", 0) + bucket_counts.get("applied", 0), live),
        "note": "Bucket mapping is stats_aggregate.queue_bucket (mirrors the UI). 'touched' = progress+stuck+ready+applied.",
    }

    src: Counter = Counter()
    ats: Counter = Counter()
    cos: Counter = Counter()
    roles: Counter = Counter()
    senior: Counter = Counter()
    mode: Counter = Counter()
    region: Counter = Counter()
    flags: Counter = Counter()
    visa: Counter = Counter()
    yoe_vals: list[float] = []
    sal_by_role: dict[str, list[float]] = defaultdict(list)
    salaries: list[float] = []
    implausible = 0
    ages: list[float] = []
    age_known = 0
    desc_missing = 0
    now_d = now.astimezone(STATS_TZ).date()
    age_buckets = Counter()
    for job in jobs:
        src[str(job.get("source") or "unknown").lower()] += 1
        ats[_ats_of(job)] += 1
        cos[str(job.get("company") or "Unknown").strip() or "Unknown"] += 1
        fam = _fam(job)
        roles[fam] += 1
        senior[_sen(job)] += 1
        mode[_mode_of(job)] += 1
        region[str(job.get("region") or "unknown").upper()] += 1
        for flag in ("staffing_agency", "c2c", "clearance", "us_person", "jd_incomplete"):
            if job.get(flag) is True:
                flags[flag] += 1
        vs = job.get("visa_sponsorship")
        visa["yes" if vs is True else "no" if vs is False else "unknown"] += 1
        yoe = _num(job.get("min_yoe"))
        if yoe is None:
            yoe = _num(job.get("min_yoe_fallback"))
        if yoe is not None and 0 <= yoe <= 30:
            yoe_vals.append(yoe)
        mid, bad = _salary_mid(job)
        if bad:
            implausible += 1
        if mid is not None:
            salaries.append(mid)
            sal_by_role[fam].append(mid)
        pd = _posted_dt(job)
        if pd is not None:
            age_known += 1
            age = max(0, (now_d - pd.astimezone(STATS_TZ).date()).days)
            ages.append(age)
            label = (
                "0-1d" if age <= 1 else "2-3d" if age <= 3 else "4-7d" if age <= 7
                else "8-14d" if age <= 14 else "15-30d" if age <= 30 else "30d+"
            )
            age_buckets[label] += 1
        if not str(job.get("job_description") or "").strip():
            desc_missing += 1
    top_cos = cos.most_common(10)
    top10_share = _pct(sum(c for _, c in top_cos), n)
    yoe_b = Counter()
    for v in yoe_vals:
        yoe_b["0-2" if v <= 2 else "3-5" if v <= 5 else "6-8" if v <= 8 else "9+"] += 1
    sal_rows = {
        "n_with_salary": len(salaries),
        "coverage_pct": _pct(len(salaries), n),
        "excluded_implausible": implausible,
        "p25": _quantile(salaries, 0.25),
        "median": _quantile(salaries, 0.5),
        "p75": _quantile(salaries, 0.75),
        "min": min(salaries) if salaries else None,
        "max": max(salaries) if salaries else None,
        "by_role": [
            {"role": r, "n": len(v), "median": round(statistics.median(v))}
            for r, v in sorted(sal_by_role.items(), key=lambda kv: -len(kv[1]))
            if len(v) >= 5
        ],
        "note": "Annual USD midpoint of posted ranges; rates under $25k or over $1M (hourly/junk) excluded and counted.",
    }
    age_order = ["0-1d", "2-3d", "4-7d", "8-14d", "15-30d", "30d+"]
    stats: dict[str, Any] = {
        "scope_rows": n,
        "funnel": funnel,
        "ingest": _ingest_series(created_all or [], now) if created_all is not None else None,
        "sources": _ranked(src, 20, n),
        "ats": _ranked(ats, 20, n),
        "companies": {
            "distinct": len(cos),
            "top": _ranked(cos, top_n, n),
            "top10_share_pct": top10_share,
            "single_job_companies": sum(1 for c in cos.values() if c == 1),
        },
        "roles": _ranked(roles, 12, n),
        "seniority": _ranked(senior, 10, n),
        "work_mode": _ranked(mode, 8, n),
        "region": _ranked(region, 8, n),
        "salary": sal_rows,
        "yoe": {
            "n_with_yoe": len(yoe_vals),
            "coverage_pct": _pct(len(yoe_vals), n),
            "median": _quantile(yoe_vals, 0.5),
            "buckets": [{"bucket": b, "count": yoe_b.get(b, 0)} for b in ("0-2", "3-5", "6-8", "9+")],
        },
        "posted_age": {
            "n_with_date": age_known,
            "coverage_pct": _pct(age_known, n),
            "median_days": _quantile(ages, 0.5),
            "buckets": [{"bucket": b, "count": age_buckets.get(b, 0)} for b in age_order],
        },
        "quality": {
            "staffing_agency": {"count": flags.get("staffing_agency", 0), "pct": _pct(flags.get("staffing_agency", 0), n)},
            "c2c": {"count": flags.get("c2c", 0), "pct": _pct(flags.get("c2c", 0), n)},
            "clearance_required": {"count": flags.get("clearance", 0), "pct": _pct(flags.get("clearance", 0), n)},
            "us_person_required": {"count": flags.get("us_person", 0), "pct": _pct(flags.get("us_person", 0), n)},
            "jd_incomplete": {"count": flags.get("jd_incomplete", 0), "pct": _pct(flags.get("jd_incomplete", 0), n)},
            "missing_jd_preview": {"count": desc_missing, "pct": _pct(desc_missing, n)},
            "visa_sponsorship": dict(visa),
        },
    }
    if geo is not None:
        stats["locations"] = {
            "top_cities": [
                {"name": b["label"], "count": b["count"], "pct": b["pct"]} for b in geo["bubbles"][:top_n]
            ],
            "top_states": [
                {"name": s["name"], "state": s["state"], "count": s["count"]} for s in geo["states"][:top_n]
            ],
            "city_coverage_pct": geo["city_coverage_pct"],
            "unplotted": geo["unplotted"],
        }
    if skills is not None:
        stats["top_skills"] = [
            {"name": s["skill"], "count": s["count"], "pct": s["pct"], "category": s["category"]}
            for s in skills["top"][:top_n]
        ]
    return stats


# ----------------------------------------------------------- llm-free panels
_NGRAM_SIZES = (2, 3)
_APPLY_EASE: dict[str, tuple[str, int]] = {
    "Greenhouse": ("easy", 88),
    "Lever": ("easy", 86),
    "Ashby": ("easy", 87),
    "Breezy": ("easy", 84),
    "Teamtailor": ("easy", 83),
    "Recruitee": ("easy", 82),
    "SmartRecruiters": ("moderate", 68),
    "Workable": ("moderate", 66),
    "JazzHR": ("moderate", 65),
    "BambooHR": ("moderate", 64),
    "Jobvite": ("moderate", 63),
    "Workday": ("heavy", 38),
    "iCIMS": ("heavy", 36),
    "Oracle / Taleo": ("heavy", 34),
    "SuccessFactors": ("heavy", 33),
    "ADP": ("heavy", 40),
    "UKG / UltiPro": ("heavy", 39),
    "Dayforce": ("heavy", 37),
    "Rippling": ("heavy", 42),
    "Paylocity": ("heavy", 41),
    "Amazon Jobs": ("portal", 52),
    "Google Careers": ("portal", 52),
    "LinkedIn": ("aggregator", 48),
    "Indeed": ("aggregator", 46),
    "Dice": ("aggregator", 47),
    "ZipRecruiter": ("aggregator", 45),
    "Built In": ("aggregator", 50),
    "Adzuna": ("aggregator", 44),
    "Himalayas": ("aggregator", 49),
    "Appcast": ("aggregator", 46),
    "No URL": ("unknown", None),
    "Other": ("unknown", None),
}

_TIER_TRAITS: dict[str, tuple[str, ...]] = {
    "easy": ("short_flow", "resume_friendly"),
    "moderate": ("mixed_steps", "some_custom_questions"),
    "heavy": ("multipage", "account_or_profile", "custom_questions"),
    "portal": ("employer_portal", "account_likely"),
    "aggregator": ("offsite_hop", "extra_clicks"),
    "unknown": ("unclassified_host",),
}

_TIER_TIPS: dict[str, tuple[str, ...]] = {
    "easy": (
        "Usually a single-page or short apply form on the ATS host.",
        "Resume upload often pre-fills basics; still verify read-back before review.",
    ),
    "moderate": (
        "Expect a mix of standard fields plus employer-specific screening questions.",
        "Allow time for dropdowns and repeat sections (education/employment).",
    ),
    "heavy": (
        "Plan for a multi-step wizard and possible candidate account creation.",
        "Budget extra time for custom questions and weak resume back-fill.",
    ),
    "portal": (
        "Large-company career portals may gate apply behind search/login.",
        "Confirm you landed on the requisition page, not a generic job search.",
    ),
    "aggregator": (
        "Apply URL is an aggregator — resolve to the company ATS when possible.",
        "Extra redirect hops add friction; direct ATS links score easier.",
    ),
    "unknown": (
        "Apply host is missing or unrecognized — treat flow complexity as unknown.",
        "Resolve or paste a direct ATS apply URL before estimating effort.",
    ),
}

_ATS_TRAITS: dict[str, tuple[str, ...]] = {
    "Workday": ("multipage_wizard", "account_required", "custom_questions", "weak_autofill"),
    "iCIMS": ("multipage", "account_required", "legacy_ui", "weak_autofill"),
    "Oracle / Taleo": ("multipage", "account_required", "enterprise_wizard"),
    "SuccessFactors": ("multipage", "account_required", "enterprise_wizard"),
    "ADP": ("multipage", "account_required", "hris_apply"),
    "UKG / UltiPro": ("multipage", "account_required", "hris_apply"),
    "Dayforce": ("multipage", "account_required", "hris_apply"),
    "Rippling": ("multipage", "account_required"),
    "Paylocity": ("multipage", "account_required"),
    "Greenhouse": ("single_page", "resume_parse", "fast_apply"),
    "Lever": ("single_page", "resume_parse", "fast_apply"),
    "Ashby": ("single_page", "resume_parse", "fast_apply"),
    "SmartRecruiters": ("multipage", "some_custom_questions"),
    "LinkedIn": ("aggregator", "easy_apply_or_offsite"),
    "Indeed": ("aggregator", "offsite_hop"),
}

_ATS_TIPS: dict[str, tuple[str, ...]] = {
    "Workday": (
        "Typical path: My Information → My Experience → Application Questions → Voluntary Disclosures → Review.",
        "Sign in or create a candidate account early — some tenants save progress only when logged in.",
        "Workday often re-asks employment/education blocks; duplicate entries are common without careful review.",
        "Custom screening questions are per-requisition; resume upload rarely fills every required field.",
    ),
    "iCIMS": (
        "Long multi-page apply with mandatory account/profile on many tenants.",
        "File upload and parsed fields frequently disagree — verify each section before submit.",
    ),
    "Oracle / Taleo": (
        "Classic enterprise wizard with repeated work-history sections.",
        "Account creation and password rules can block progress — finish profile setup first.",
    ),
    "SuccessFactors": (
        "SAP-style stepped apply; expect account login and several confirmation pages.",
        "Screening questions and EEO blocks are usually on dedicated steps near the end.",
    ),
    "Greenhouse": (
        "Mostly one-page apply on boards.greenhouse.io / job-boards.greenhouse.io hosts.",
        "Resume attach usually maps name/email/phone; check required custom questions at the bottom.",
    ),
    "Lever": (
        "Compact Lever posting apply — often resume + a few free-text questions.",
        "Cover letter field may be optional but still visible in review.",
    ),
    "Ashby": (
        "Modern single-flow apply similar to Greenhouse/Lever class boards.",
        "Watch for hidden required dropdowns after resume parse.",
    ),
    "SmartRecruiters": (
        "Multi-step SmartRecruiters flow with social apply options on some posts.",
        "Profile import may skip custom employer questions — scroll the full form.",
    ),
    "LinkedIn": (
        "LinkedIn Easy Apply is in-product; offsite posts need a hop to the employer ATS.",
        "Use Resolve ATS on the dashboard when the stored URL is still linkedin.com.",
    ),
    "Indeed": (
        "Indeed often wraps an external apply — follow through to the employer host.",
        "Apply effort depends on the destination ATS, not indeed.com itself.",
    ),
}


def apply_host_of(job: dict) -> str | None:
    """Lowercase apply-URL hostname (best effort); ``None`` when missing."""
    url = str(job.get("apply_url") or job.get("job_url") or "").strip()
    if not url:
        return None
    try:
        return (urlparse(url if "//" in url else "//" + url).hostname or "").lower() or None
    except ValueError:
        return None


def ats_apply_profile(ats: str) -> dict[str, Any]:
    """Static difficulty profile for a classified ATS/board name (host-derived only)."""
    tier, ease = _APPLY_EASE.get(ats, ("unknown", None))
    scored = ease is not None
    traits = list(_ATS_TRAITS.get(ats) or _TIER_TRAITS.get(tier, ()))
    tips = list(_ATS_TIPS.get(ats) or _TIER_TIPS.get(tier, ()))
    return {
        "tier": tier,
        "ease_score": ease,
        "difficulty_score": (100 - int(ease)) if scored else None,
        "scored": scored,
        "traits": traits,
        "tips": tips,
    }


def job_apply_scorecard(job: dict) -> dict[str, Any]:
    """Per-job ATS difficulty card from apply-URL host classification only."""
    ats = _ats_of(job)
    prof = ats_apply_profile(ats)
    return {
        "id": job.get("id"),
        "company": job.get("company"),
        "title": job.get("title"),
        "ats": ats,
        "apply_host": apply_host_of(job),
        **prof,
    }


def _title_ngram_counts(
    jobs: list[dict],
    *,
    sizes: tuple[int, ...] = _NGRAM_SIZES,
    min_count: int = 2,
    top_n: int = 18,
) -> dict[str, Any]:
    counters: dict[int, Counter] = {n: Counter() for n in sizes}
    docs = 0
    for job in jobs:
        toks = list(job["_terms"]) if "_terms" in job else title_tokens(job.get("title"))
        if len(toks) < min(sizes, default=2):
            continue
        docs += 1
        for n in sizes:
            if len(toks) < n:
                continue
            for i in range(len(toks) - n + 1):
                counters[n][" ".join(toks[i : i + n])] += 1
    out: dict[str, Any] = {
        "docs": docs,
        "min_count": min_count,
        "basis": "job title tokens (stop-words removed); each job counted once per distinct n-gram",
        "note": "Phrasing in titles only — not JD text. Directional for tailoring keywords.",
    }
    for n in sizes:
        rows = [
            {"ngram": phrase, "count": c, "pct": _pct(c, docs)}
            for phrase, c in counters[n].most_common(top_n * 3)
            if c >= min_count
        ][:top_n]
        key = "bigrams" if n == 2 else "trigrams" if n == 3 else f"{n}grams"
        out[key] = rows
    return out


def build_source_yield(jobs: list[dict], *, top_n: int = 20) -> dict[str, Any]:
    total: Counter = Counter()
    open_c: Counter = Counter()
    for job in jobs:
        src = job["_source"] if "_source" in job else str(job.get("source") or "unknown").lower()
        total[src] += 1
        if _bucket_of(job) == "open":
            open_c[src] += 1
    n = sum(total.values())
    rows = [
        {
            "source": s,
            "total": cnt,
            "open": open_c[s],
            "open_yield_pct": _pct(open_c[s], cnt),
            "share_pct": _pct(cnt, n),
        }
        for s, cnt in total.most_common(top_n)
    ]
    return {
        "rows": rows,
        "docs": n,
        "open_total": sum(open_c.values()),
        "note": "Open yield = share still in the open queue bucket vs all in-scope rows for that source.",
    }


def build_apply_ease(jobs: list[dict], *, top_n: int = 16, hardest_n: int = 15) -> dict[str, Any]:
    by_ats: Counter = Counter()
    tier_counts: Counter = Counter()
    scores: list[float] = []
    job_scorecards: list[dict[str, Any]] = []
    for job in jobs:
        ats = _ats_of(job)
        by_ats[ats] += 1
        sc = job_apply_scorecard(job)
        job_scorecards.append(sc)
        tier_counts[sc["tier"]] += 1
        if sc["ease_score"] is not None:
            scores.append(float(sc["ease_score"]))
    n = len(jobs)
    dist = []
    for ats, cnt in by_ats.most_common():
        prof = ats_apply_profile(ats)
        row = {
            "ats": ats,
            "count": cnt,
            "pct": _pct(cnt, n),
            "tier": prof["tier"],
            "ease_score": prof["ease_score"],
            "difficulty_score": prof["difficulty_score"],
            "traits": prof["traits"],
            "tips": prof["tips"],
        }
        if len(dist) < top_n:
            dist.append(row)
    scored_cards = [s for s in job_scorecards if s.get("ease_score") is not None]
    hardest_jobs = sorted(scored_cards, key=lambda s: (s["ease_score"], str(s.get("id") or "")))[:hardest_n]
    # Per-job scorecards only feed hardest_jobs; omit from JSON (multi-MB at prod scale).
    return {
        "docs": n,
        "n_scored": len(scores),
        "coverage_pct": _pct(len(scores), n),
        "median_ease": round(_quantile(scores, 0.5) or 0) if scores else None,
        "mean_ease": round(statistics.mean(scores), 1) if scores else None,
        "by_tier": [{"tier": t, "count": tier_counts[t], "pct": _pct(tier_counts[t], n)} for t in sorted(tier_counts)],
        "by_ats": dist,
        "hardest_jobs": hardest_jobs,
        "basis": "Static ATS/board tier table from apply-URL host; not measured fill time or Hive scores.",
        "note": "Higher ease_score = lighter expected apply flow. Host traits in by_ats rows only; per-job cards omitted from JSON.",
    }


def metro_rankings(geo: dict[str, Any], *, top_n: int = 60) -> dict[str, Any]:
    cities = []
    for i, b in enumerate(geo.get("bubbles") or [], 1):
        cities.append(
            {
                "rank": i,
                "label": b.get("label"),
                "city": b.get("city"),
                "state": b.get("state"),
                "jobs": b.get("count"),
                "open": b.get("open"),
                "pct": b.get("pct"),
                "lat": b.get("lat"),
                "lon": b.get("lon"),
                "approx_count": b.get("approx_count", 0),
            }
        )
    states = []
    for i, s in enumerate(geo.get("states") or [], 1):
        if i > top_n:
            break
        states.append(
            {
                "rank": i,
                "state": s.get("state"),
                "name": s.get("name"),
                "jobs": s.get("count"),
                "state_level_only": s.get("state_level_only"),
                "lat": s.get("lat"),
                "lon": s.get("lon"),
            }
        )
    return {
        "cities": cities[:top_n],
        "states": states,
        "jobs_total": geo.get("jobs_total"),
        "city_coverage_pct": geo.get("city_coverage_pct"),
        "note": "City ranks follow geo bubble sort (job count desc). Jobs with multiple cities appear once per city.",
    }


def metros_export_csv(rankings: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for metro/city rankings (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market metro rankings", f"scope={scope}"])
    w.writerow(
        [
            "rank",
            "city_label",
            "city",
            "state",
            "jobs",
            "open",
            "pct_of_scope",
            "lat",
            "lon",
            "approx_city_placements",
        ]
    )
    for r in rankings.get("cities") or []:
        w.writerow(
            [
                r.get("rank"),
                r.get("label"),
                r.get("city"),
                r.get("state"),
                r.get("jobs"),
                r.get("open"),
                r.get("pct"),
                r.get("lat"),
                r.get("lon"),
                r.get("approx_count"),
            ]
        )
    return buf.getvalue()


def build_seniority_mix(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """Breakdown of jobs across seniority levels classified from titles."""
    n = len(jobs)
    seniority_counts: Counter[str] = Counter()
    for job in jobs:
        seniority_counts[_sen(job)] += 1

    hierarchy_order = [
        "Director+",
        "Manager",
        "Principal / Staff",
        "Lead",
        "Senior",
        "Mid-level",
        "Junior / Entry",
        "Intern",
        "Unspecified",
    ]
    all_levels = list(hierarchy_order)
    for lvl in seniority_counts:
        if lvl not in all_levels:
            all_levels.append(lvl)

    levels_hierarchical = [
        {"level": lvl, "count": seniority_counts.get(lvl, 0), "pct": _pct(seniority_counts.get(lvl, 0), n)}
        for lvl in all_levels
        if seniority_counts.get(lvl, 0) > 0 or lvl == "Unspecified"
    ]
    levels_ranked = [
        {"level": lvl, "count": c, "pct": _pct(c, n)}
        for lvl, c in sorted(seniority_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    unspecified = seniority_counts.get("Unspecified", 0)
    specified = n - unspecified

    return {
        "total": n,
        "specified": specified,
        "unspecified": unspecified,
        "coverage_pct": _pct(specified, n),
        "levels": levels_ranked,
        "levels_hierarchical": levels_hierarchical,
        "basis": "job title only (payload.title); classified via deterministic regex",
        "note": "Seniority inferred from title string heuristics only. 'Unspecified' means no explicit seniority qualifier in title.",
    }


def seniority_export_csv(mix: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for seniority mix panel (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market seniority mix (title heuristics)", f"scope={scope}"])
    w.writerow(["section", "key", "count", "pct", "detail"])
    w.writerow(["kpi", "total", mix.get("total"), "", ""])
    w.writerow(["kpi", "specified", mix.get("specified"), mix.get("coverage_pct"), "titles with explicit seniority"])
    w.writerow(["kpi", "unspecified", mix.get("unspecified"), "", ""])
    for lvl in mix.get("levels") or []:
        w.writerow(["level", lvl.get("level"), lvl.get("count"), lvl.get("pct"), "ranked"])
    for lvl in mix.get("levels_hierarchical") or []:
        w.writerow(["level_hierarchical", lvl.get("level"), lvl.get("count"), lvl.get("pct"), ""])
    return buf.getvalue()


_VISA_TITLE_RULES: tuple[tuple[str, str, re.Pattern], ...] = tuple(
    (name, cat, re.compile(rx, re.I))
    for name, cat, rx in (
        ("H-1B", "sponsorship", r"\bh[- ]?1b\b|\bh1-b\b"),
        ("Visa Sponsorship", "sponsorship", r"\bvisa\s+sponsorship\b|\bsponsorship\s+(?:available|offered|provided|supported)\b|\bwill\s+sponsor\b"),
        ("OPT / CPT", "sponsorship", r"\b(?:stem\s+)?opt\b|\bcpt\b"),
        ("TN Visa", "sponsorship", r"\btn\s+visa\b|\btn[- ]status\b|\btn[- ]eligible\b"),
        ("Green Card / GC", "work_auth", r"\bgreen\s*card\b|\bgc[- ]?ead\b|\b(?:usc|citizen)[/ ]+gc\b|\bgc[/ ]+(?:usc|citizen)\b|\bgc\b"),
        ("EAD", "work_auth", r"\bead\b"),
        ("US Citizen / USC", "citizenship", r"\bu\.?s\.?\s*citizens?(?:hip)?(?:\s+only)?\b|\busc\b|\bu\.?s\.?\s*persons?\b"),
        ("No Sponsorship", "restriction", r"\bno\s+(?:visa\s+)?sponsorship\b|\bno\s+visas?\b|\b(?:cannot|unable\s+to|not)\s+sponsor\b|\bno\s+c2c\b"),
        ("Clearance", "restriction", r"\b(?:security\s+)?clearance\b|\bsecret\s+clearance\b|\btop\s+secret\b|\bts[\s/_-]*sci\b"),
    )
)


def build_visa_title_keywords(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """Count visa/work-authorization keywords from job titles ONLY.

    Pure function over job titles. Never inspects descriptions or boilerplate.
    Each keyword is counted at most once per job title.
    """
    n = len(jobs)
    kw_counts: Counter[str] = Counter()
    cat_counts: Counter[str] = Counter()
    titles_with_any = 0
    sample_matches: list[dict[str, Any]] = []

    for job in jobs:
        title = str(job.get("title") or "").strip()
        if not title:
            continue
        matched_in_title: list[str] = []
        matched_cats: set[str] = set()
        for name, cat, rx in _VISA_TITLE_RULES:
            if rx.search(title):
                kw_counts[name] += 1
                matched_in_title.append(name)
                matched_cats.add(cat)
        if matched_in_title:
            titles_with_any += 1
            for cat in matched_cats:
                cat_counts[cat] += 1
            if len(sample_matches) < 15:
                sample_matches.append({
                    "id": str(job.get("id") or ""),
                    "title": title,
                    "matched": matched_in_title,
                })

    keywords = [
        {
            "keyword": name,
            "category": cat,
            "count": kw_counts.get(name, 0),
            "pct": _pct(kw_counts.get(name, 0), n),
        }
        for name, cat, _ in _VISA_TITLE_RULES
    ]
    keywords.sort(key=lambda item: (-item["count"], item["keyword"]))

    categories = [
        {
            "category": cat,
            "count": cat_counts.get(cat, 0),
            "pct": _pct(cat_counts.get(cat, 0), n),
        }
        for cat in ("sponsorship", "restriction", "citizenship", "work_auth")
    ]

    return {
        "total_titles": n,
        "titles_with_any_keyword": titles_with_any,
        "coverage_pct": _pct(titles_with_any, n),
        "keywords": keywords,
        "categories": categories,
        "sample_matches": sample_matches,
        "basis": "title string ONLY (payload.title); does NOT inspect job description or boilerplate",
        "note": "LLM-free regex counts over title strings only. Very few titles mention visa terms explicitly (~0.5-2%); when present, they indicate explicit sponsorship stance or strict work-auth constraints.",
    }


def visa_title_keywords_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for visa title-keyword panel (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market visa keywords (titles only)", f"scope={scope}"])
    w.writerow(["# basis", data.get("basis", "")])
    w.writerow(["section", "key", "count", "pct", "detail"])
    w.writerow(["kpi", "total_titles", data.get("total_titles"), "", ""])
    w.writerow(
        [
            "kpi",
            "titles_with_any_keyword",
            data.get("titles_with_any_keyword"),
            data.get("coverage_pct"),
            "",
        ]
    )
    for kw in data.get("keywords") or []:
        w.writerow(["keyword", kw.get("keyword"), kw.get("count"), kw.get("pct"), kw.get("category")])
    for cat in data.get("categories") or []:
        w.writerow(["category", cat.get("category"), cat.get("count"), cat.get("pct"), ""])
    for sm in data.get("sample_matches") or []:
        w.writerow(
            [
                "sample",
                sm.get("id"),
                "",
                "",
                f"{sm.get('title')} | matched={'; '.join(sm.get('matched') or [])}",
            ]
        )
    return buf.getvalue()


def build_remote_by_metro(
    jobs: list[dict[str, Any]],
    geo: dict[str, Any] | None = None,
    *,
    top_n: int = 25,
) -> dict[str, Any]:
    """Breakdown of work mode (remote, hybrid, onsite, unknown) per city metro.

    Uses offline gazetteer to resolve locations into city metros.
    """
    metro_modes: dict[str, dict[str, Any]] = {}

    for job in jobs:
        mode = _mode_of(job)
        places = _places(job)
        for p in places:
            if p.get("kind") != "city":
                continue
            label = p.get("label") or f"{p.get('city')}, {p.get('state')}"
            if label not in metro_modes:
                metro_modes[label] = {
                    "metro": label,
                    "city": p.get("city") or "",
                    "state": p.get("state") or "",
                    "total": 0,
                    "remote": 0,
                    "hybrid": 0,
                    "onsite": 0,
                    "unknown": 0,
                }
            entry = metro_modes[label]
            entry["total"] += 1
            if mode in ("remote", "hybrid", "onsite"):
                entry[mode] += 1
            else:
                entry["unknown"] += 1

    metro_list: list[dict[str, Any]] = []
    total_metro_jobs = 0
    total_remote = 0
    total_hybrid = 0
    total_onsite = 0

    for label, entry in sorted(metro_modes.items(), key=lambda kv: (-kv[1]["total"], kv[0])):
        t = entry["total"]
        total_metro_jobs += t
        total_remote += entry["remote"]
        total_hybrid += entry["hybrid"]
        total_onsite += entry["onsite"]
        metro_list.append({
            "metro": entry["metro"],
            "city": entry["city"],
            "state": entry["state"],
            "total": t,
            "remote": entry["remote"],
            "remote_pct": _pct(entry["remote"], t),
            "hybrid": entry["hybrid"],
            "hybrid_pct": _pct(entry["hybrid"], t),
            "onsite": entry["onsite"],
            "onsite_pct": _pct(entry["onsite"], t),
            "unknown": entry["unknown"],
            "unknown_pct": _pct(entry["unknown"], t),
        })

    return {
        "total_metro_jobs": total_metro_jobs,
        "distinct_metros": len(metro_modes),
        "overall_remote": total_remote,
        "overall_remote_pct": _pct(total_remote, total_metro_jobs),
        "overall_hybrid": total_hybrid,
        "overall_hybrid_pct": _pct(total_hybrid, total_metro_jobs),
        "overall_onsite": total_onsite,
        "overall_onsite_pct": _pct(total_onsite, total_metro_jobs),
        "metros": metro_list[:top_n],
        "basis": "offline gazetteer (market_geo) resolved cities x work_mode classification",
        "note": "Work mode (remote / hybrid / onsite / unknown) aggregated per resolved city metro from offline gazetteer.",
    }


def build_stale_jobs(
    jobs: list[dict[str, Any]],
    *,
    threshold_days: int = 90,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Identify and aggregate jobs exceeding threshold_days (default 90d) of age.

    Evaluates posting date (date_posted) if present, falling back to created/discovered date.
    Honest, LLM-free aggregation with denominators and breakdown by queue status and source.
    """
    now = now or datetime.now(timezone.utc)
    now_d = now.astimezone(STATS_TZ).date()
    n = len(jobs)

    stale_jobs_list: list[tuple[int, dict[str, Any]]] = []
    by_status: Counter[str] = Counter()
    by_source: Counter[str] = Counter()
    posted_stale_count = 0
    ingest_stale_count = 0

    for job in jobs:
        pd = _posted_dt(job)
        cd = _created_of(job)
        posted_age = max(0, (now_d - pd.astimezone(STATS_TZ).date()).days) if pd else None
        ingest_age = max(0, (now_d - cd.astimezone(STATS_TZ).date()).days) if cd else None

        p_stale = posted_age is not None and posted_age > threshold_days
        i_stale = ingest_age is not None and ingest_age > threshold_days
        if p_stale:
            posted_stale_count += 1
        if i_stale:
            ingest_stale_count += 1

        best_age = posted_age if posted_age is not None else ingest_age
        if best_age is not None and best_age > threshold_days:
            bucket = queue_bucket(job.get("status"))
            by_status[bucket] += 1
            src = str(job.get("source") or job.get("site") or "Unknown").strip() or "Unknown"
            by_source[src] += 1
            stale_jobs_list.append((
                best_age,
                {
                    "id": str(job.get("id") or ""),
                    "company": str(job.get("company") or "Unknown"),
                    "title": str(job.get("title") or "Unknown"),
                    "status": bucket,
                    "source": src,
                    "age_days": best_age,
                    "date_posted": str(job.get("date_posted") or ""),
                    "created_at": str(job.get("created_at") or ""),
                },
            ))

    stale_jobs_list.sort(key=lambda item: (-item[0], item[1]["id"]))
    stale_count = len(stale_jobs_list)

    return {
        "threshold_days": threshold_days,
        "total_evaluated": n,
        "stale_count": stale_count,
        "stale_pct": _pct(stale_count, n),
        "posted_stale_count": posted_stale_count,
        "ingest_stale_count": ingest_stale_count,
        "by_status": [
            {"status": st, "count": c, "pct": _pct(c, stale_count)}
            for st, c in sorted(by_status.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "by_source": [
            {"source": src, "count": c, "pct": _pct(c, stale_count)}
            for src, c in sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "oldest_sample": [item for _, item in stale_jobs_list[:20]],
        "basis": f"jobs with posting or ingest age exceeding {threshold_days} days",
        "note": f"Evaluates date_posted (first preference) and created_at/discovered_at. Stale >{threshold_days}d listings often represent closed or abandoned postings.",
    }


def stale_jobs_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for stale >90d jobs panel (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(
        [
            "# job-hunter market stale jobs",
            f"scope={scope}",
            f"threshold_days={data.get('threshold_days', 90)}",
        ]
    )
    w.writerow(["section", "key", "count", "pct", "detail"])
    w.writerow(["kpi", "total_evaluated", data.get("total_evaluated"), "", ""])
    w.writerow(["kpi", "stale_count", data.get("stale_count"), data.get("stale_pct"), ""])
    w.writerow(["kpi", "posted_stale_count", data.get("posted_stale_count"), "", "posted age axis"])
    w.writerow(["kpi", "ingest_stale_count", data.get("ingest_stale_count"), "", "ingest age axis"])
    for st in data.get("by_status") or []:
        w.writerow(["status", st.get("status"), st.get("count"), st.get("pct"), ""])
    for src in data.get("by_source") or []:
        w.writerow(["source", src.get("source"), src.get("count"), src.get("pct"), ""])
    for item in data.get("oldest_sample") or []:
        w.writerow(
            [
                "listing",
                item.get("id"),
                item.get("age_days"),
                "",
                f"{item.get('company')} | {item.get('title')} | status={item.get('status')} | source={item.get('source')}",
            ]
        )
    return buf.getvalue()


_FRESHNESS_DIGEST_NO_METRO = "(no city metro)"


def _freshness_digest_row(*, metro: str = "", family: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {
        "open": 0,
        "posted_24h": 0,
        "posted_7d": 0,
        "ingested_24h": 0,
        "ingested_7d": 0,
    }
    if metro:
        row["metro"] = metro
    if family:
        row["family"] = family
    return row


def _metros_for_digest(job: dict) -> list[str]:
    labels: list[str] = []
    for p in _places(job):
        if p.get("kind") != "city":
            continue
        labels.append(p.get("label") or f"{p.get('city')}, {p.get('state')}")
    return labels or [_FRESHNESS_DIGEST_NO_METRO]


def _finalize_freshness_digest_rows(rows: list[dict[str, Any]], *, top_n: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        o = row["open"]
        row = dict(row)
        row["posted_24h_pct"] = _pct(row["posted_24h"], o)
        row["posted_7d_pct"] = _pct(row["posted_7d"], o)
        row["ingested_24h_pct"] = _pct(row["ingested_24h"], o)
        row["ingested_7d_pct"] = _pct(row["ingested_7d"], o)
        out.append(row)
    out.sort(key=lambda r: (-r["posted_7d"], -r["open"], r.get("metro") or r.get("family") or ""))
    return out[:top_n]


def build_freshness_digest(
    jobs: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    top_n: int = 25,
) -> dict[str, Any]:
    """Open-queue jobs surfaced in 24h / 7d windows, by city metro and role family."""
    now = now or datetime.now(timezone.utc)
    now_d = now.astimezone(STATS_TZ).date()
    open_jobs = [j for j in jobs if _bucket_of(j) == "open"]
    n_open = len(open_jobs)

    totals = _freshness_digest_row()
    by_metro: dict[str, dict[str, Any]] = {}
    by_family: dict[str, dict[str, Any]] = {}
    n_with_posted = 0

    for job in open_jobs:
        pd = _posted_dt(job)
        posted_age = max(0, (now_d - pd.astimezone(STATS_TZ).date()).days) if pd else None
        if posted_age is not None:
            n_with_posted += 1
        p24 = posted_age is not None and posted_age <= 1
        p7 = posted_age is not None and posted_age <= 7

        cd = _created_of(job)
        ingest_hours = (now - cd).total_seconds() / 3600 if cd else None
        i24 = ingest_hours is not None and ingest_hours <= 24
        i7 = ingest_hours is not None and ingest_hours <= 24 * 7

        if p24:
            totals["posted_24h"] += 1
        if p7:
            totals["posted_7d"] += 1
        if i24:
            totals["ingested_24h"] += 1
        if i7:
            totals["ingested_7d"] += 1

        fam = _fam(job)
        fam_row = by_family.setdefault(fam, _freshness_digest_row(family=fam))
        fam_row["open"] += 1
        if p24:
            fam_row["posted_24h"] += 1
        if p7:
            fam_row["posted_7d"] += 1
        if i24:
            fam_row["ingested_24h"] += 1
        if i7:
            fam_row["ingested_7d"] += 1

        for metro in _metros_for_digest(job):
            metro_row = by_metro.setdefault(metro, _freshness_digest_row(metro=metro))
            metro_row["open"] += 1
            if p24:
                metro_row["posted_24h"] += 1
            if p7:
                metro_row["posted_7d"] += 1
            if i24:
                metro_row["ingested_24h"] += 1
            if i7:
                metro_row["ingested_7d"] += 1

    return {
        "digest_day_et": now_d.isoformat(),
        "open_total": n_open,
        "n_with_posted_date": n_with_posted,
        "posted_coverage_pct": _pct(n_with_posted, n_open),
        "posted_24h": totals["posted_24h"],
        "posted_7d": totals["posted_7d"],
        "posted_24h_pct": _pct(totals["posted_24h"], n_open),
        "posted_7d_pct": _pct(totals["posted_7d"], n_open),
        "ingested_24h": totals["ingested_24h"],
        "ingested_7d": totals["ingested_7d"],
        "ingested_24h_pct": _pct(totals["ingested_24h"], n_open),
        "ingested_7d_pct": _pct(totals["ingested_7d"], n_open),
        "by_metro": _finalize_freshness_digest_rows(list(by_metro.values()), top_n=top_n),
        "by_family": _finalize_freshness_digest_rows(list(by_family.values()), top_n=top_n),
        "basis": "open queue only (stats_aggregate.queue_bucket == open); role family from title heuristics",
        "note": (
            "Posted windows are date-granular in America/New_York (24h means posted today or yesterday). "
            "Ingested windows use created_at / first_seen timestamps. Multi-city listings count once per resolved metro."
        ),
    }


def freshness_digest_export_csv(digest: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for the daily freshness digest (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter daily freshness digest", f"scope={scope}", f"day_et={digest.get('digest_day_et', '')}"])
    w.writerow(
        [
            "section",
            "key",
            "open",
            "posted_24h",
            "posted_7d",
            "ingested_24h",
            "ingested_7d",
            "posted_24h_pct",
            "posted_7d_pct",
            "ingested_24h_pct",
            "ingested_7d_pct",
        ]
    )
    w.writerow(
        [
            "totals",
            "all_open",
            digest.get("open_total"),
            digest.get("posted_24h"),
            digest.get("posted_7d"),
            digest.get("ingested_24h"),
            digest.get("ingested_7d"),
            digest.get("posted_24h_pct"),
            digest.get("posted_7d_pct"),
            digest.get("ingested_24h_pct"),
            digest.get("ingested_7d_pct"),
        ]
    )
    for row in digest.get("by_metro") or []:
        w.writerow(
            [
                "metro",
                row.get("metro"),
                row.get("open"),
                row.get("posted_24h"),
                row.get("posted_7d"),
                row.get("ingested_24h"),
                row.get("ingested_7d"),
                row.get("posted_24h_pct"),
                row.get("posted_7d_pct"),
                row.get("ingested_24h_pct"),
                row.get("ingested_7d_pct"),
            ]
        )
    for row in digest.get("by_family") or []:
        w.writerow(
            [
                "family",
                row.get("family"),
                row.get("open"),
                row.get("posted_24h"),
                row.get("posted_7d"),
                row.get("ingested_24h"),
                row.get("ingested_7d"),
                row.get("posted_24h_pct"),
                row.get("posted_7d_pct"),
                row.get("ingested_24h_pct"),
                row.get("ingested_7d_pct"),
            ]
        )
    return buf.getvalue()


def remote_by_metro_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for remote/hybrid/onsite mix per city metro (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market remote mix by metro", f"scope={scope}"])
    w.writerow(
        [
            "metro",
            "city",
            "state",
            "total",
            "remote",
            "remote_pct",
            "hybrid",
            "hybrid_pct",
            "onsite",
            "onsite_pct",
            "unknown",
            "unknown_pct",
        ]
    )
    for r in data.get("metros") or []:
        w.writerow(
            [
                r.get("metro"),
                r.get("city"),
                r.get("state"),
                r.get("total"),
                r.get("remote"),
                r.get("remote_pct"),
                r.get("hybrid"),
                r.get("hybrid_pct"),
                r.get("onsite"),
                r.get("onsite_pct"),
                r.get("unknown"),
                r.get("unknown_pct"),
            ]
        )
    w.writerow([])
    w.writerow(["kpi", "total_metro_jobs", data.get("total_metro_jobs"), "", ""])
    w.writerow(["kpi", "distinct_metros", data.get("distinct_metros"), "", ""])
    w.writerow(["kpi", "overall_remote_pct", data.get("overall_remote_pct"), "", ""])
    return buf.getvalue()


def salary_insights_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for disclosed-pay percentiles overall, by role family, and by metro."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market salary insights (disclosed pay only)", f"scope={scope}"])
    w.writerow(
        [
            "section",
            "key",
            "jobs",
            "n_disclosed",
            "disclosure_pct",
            "p25_usd",
            "median_usd",
            "p75_usd",
            "detail",
        ]
    )
    ov = data.get("overall") or {}
    w.writerow(
        [
            "overall",
            "all",
            data.get("total_jobs"),
            ov.get("n"),
            data.get("coverage_pct"),
            ov.get("p25"),
            ov.get("median"),
            ov.get("p75"),
            f"excluded_implausible={data.get('excluded_implausible')}",
        ]
    )
    for r in data.get("by_role_family") or []:
        w.writerow(
            [
                "role_family",
                r.get("role_family"),
                r.get("jobs"),
                r.get("n_disclosed"),
                r.get("disclosure_pct"),
                r.get("p25"),
                r.get("median"),
                r.get("p75"),
                "",
            ]
        )
    for r in data.get("by_metro") or []:
        w.writerow(
            [
                "metro",
                r.get("metro"),
                r.get("jobs"),
                r.get("n_disclosed"),
                r.get("disclosure_pct"),
                r.get("p25"),
                r.get("median"),
                r.get("p75"),
                f"{r.get('city')}, {r.get('state')}",
            ]
        )
    return buf.getvalue()


def title_ngrams_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for title bigram/trigram counts (titles only)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market title n-grams", f"scope={scope}"])
    w.writerow(["section", "ngram", "count", "pct", "detail"])
    w.writerow(["kpi", "docs", data.get("docs"), "", data.get("basis", "")])
    w.writerow(["kpi", "min_count", data.get("min_count"), "", ""])
    for key in ("bigrams", "trigrams"):
        for row in data.get(key) or []:
            w.writerow([key.rstrip("s"), row.get("ngram"), row.get("count"), row.get("pct"), ""])
    return buf.getvalue()


def source_yield_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for ingest-source open yield table."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market source yield", f"scope={scope}"])
    w.writerow(["source", "total", "open", "open_yield_pct", "share_pct"])
    w.writerow(["kpi", "docs", data.get("docs"), data.get("open_total"), data.get("note", "")])
    for r in data.get("rows") or []:
        w.writerow(
            [
                r.get("source"),
                r.get("total"),
                r.get("open"),
                r.get("open_yield_pct"),
                r.get("share_pct"),
            ]
        )
    return buf.getvalue()


def apply_ease_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for static ATS apply-ease proxy (host tiers + per-job scorecards)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market apply-ease proxy", f"scope={scope}"])
    w.writerow(["section", "key", "count", "pct", "tier", "ease_score", "detail"])
    w.writerow(
        [
            "kpi",
            "median_ease",
            data.get("median_ease"),
            data.get("coverage_pct"),
            "",
            data.get("mean_ease"),
            data.get("basis", ""),
        ]
    )
    for r in data.get("by_tier") or []:
        w.writerow(["tier", r.get("tier"), r.get("count"), r.get("pct"), r.get("tier"), "", ""])
    for r in data.get("by_ats") or []:
        traits = "; ".join(r.get("traits") or [])
        w.writerow(
            [
                "ats",
                r.get("ats"),
                r.get("count"),
                r.get("pct"),
                r.get("tier"),
                r.get("ease_score"),
                traits,
            ]
        )
    for r in data.get("hardest_jobs") or []:
        w.writerow(
            [
                "hardest_job",
                r.get("id"),
                "",
                "",
                r.get("tier"),
                r.get("ease_score"),
                f"{r.get('company')} | {r.get('title')}",
            ]
        )
    return buf.getvalue()


def title_verbs_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for title action-verb lexicon hits."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market title action verbs", f"scope={scope}"])
    w.writerow(["verb", "count", "pct", "detail"])
    w.writerow(
        [
            "kpi",
            data.get("titles_with_any_verb"),
            data.get("coverage_pct"),
            f"total_titles={data.get('total_titles')}; min_count={data.get('min_count')}",
        ]
    )
    for r in data.get("verbs") or []:
        w.writerow([r.get("verb"), r.get("count"), r.get("pct"), ""])
    return buf.getvalue()


def posting_weekday_heat_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for posting / ingest weekday heat (ET)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market weekday heat (ET)", f"scope={scope}"])
    w.writerow(["series", "weekday", "count", "pct", "detail"])
    labels = data.get("weekdays") or list(WEEKDAY_LABELS)
    posted = data.get("posted") or []
    posted_pct = data.get("posted_pct") or []
    ingested = data.get("ingested") or []
    ingested_pct = data.get("ingested_pct") or []
    for i, day in enumerate(labels):
        w.writerow(["posted", day, posted[i] if i < len(posted) else 0, posted_pct[i] if i < len(posted_pct) else "", ""])
        w.writerow(
            [
                "ingested",
                day,
                ingested[i] if i < len(ingested) else 0,
                ingested_pct[i] if i < len(ingested_pct) else "",
                "",
            ]
        )
    w.writerow(
        [
            "kpi",
            "busiest_posted",
            data.get("busiest_posted_weekday"),
            data.get("posted_coverage_pct"),
            data.get("busiest_ingest_weekday"),
        ]
    )
    w.writerow(["kpi", "ingest_coverage_pct", data.get("ingest_coverage_pct"), data.get("total"), data.get("basis", "")])
    return buf.getvalue()


def employer_concentration_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for employer HHI and top-N share."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market employer concentration", f"scope={scope}"])
    w.writerow(["section", "name", "count", "pct", "cum_pct", "detail"])
    w.writerow(
        [
            "kpi",
            "hhi",
            data.get("hhi"),
            data.get("top1_pct"),
            data.get("top10_pct"),
            f"label={data.get('label')}; distinct={data.get('distinct')}",
        ]
    )
    w.writerow(["kpi", "top5_pct", data.get("top5_pct"), data.get("staffing_agency_pct"), "", data.get("note", "")])
    for r in data.get("top") or []:
        w.writerow(["employer", r.get("name"), r.get("count"), r.get("pct"), r.get("cum_pct"), ""])
    return buf.getvalue()


def title_keyword_density_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import title_keyword_density as tkd

    return tkd.title_keyword_density_export_csv(data, scope=scope)


def sponsorship_stance_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import sponsorship_stance as ss

    return ss.sponsorship_stance_export_csv(data, scope=scope)


def _more_csv(name: str):
    def _fn(data: dict[str, Any], *, scope: str = "active") -> str:
        import market_more as mm

        return getattr(mm, name)(data, scope=scope)

    _fn.__name__ = name
    _fn.__qualname__ = name
    return _fn


posting_hour_heat_export_csv = _more_csv("posting_hour_heat_export_csv")
weekend_share_export_csv = _more_csv("weekend_share_export_csv")
source_concentration_export_csv = _more_csv("source_concentration_export_csv")
ats_concentration_export_csv = _more_csv("ats_concentration_export_csv")
employer_hhi_by_family_export_csv = _more_csv("employer_hhi_by_family_export_csv")
pay_by_seniority_export_csv = _more_csv("pay_by_seniority_export_csv")
remote_share_wow_export_csv = _more_csv("remote_share_wow_export_csv")
title_nouns_export_csv = _more_csv("title_nouns_export_csv")
title_verbs_by_family_export_csv = _more_csv("title_verbs_by_family_export_csv")


def build_salary_insights(
    jobs: list[dict[str, Any]],
    *,
    min_group_n: int = SALARY_INSIGHTS_MIN_GROUP,
    top_metro_n: int = 25,
) -> dict[str, Any]:
    """Disclosed pay percentiles overall and by role family / city metro.

    Uses only primary ``salary_min`` / ``salary_max`` (never fallback stamps).
    """
    n = len(jobs)
    disclosed_mids: list[float] = []
    implausible = 0
    had_disclosed_field = 0
    by_family_jobs: Counter[str] = Counter()
    by_family_pay: dict[str, list[float]] = defaultdict(list)
    metro_jobs: dict[str, dict[str, Any]] = {}
    metro_pay: dict[str, list[float]] = defaultdict(list)

    for job in jobs:
        fam = _fam(job)
        by_family_jobs[fam] += 1
        lo = _num(job.get("salary_min"))
        hi = _num(job.get("salary_max"))
        if lo is not None or hi is not None:
            had_disclosed_field += 1
        for p in _places(job):
            if p.get("kind") != "city":
                continue
            label = p.get("label") or f"{p.get('city')}, {p.get('state')}"
            if label not in metro_jobs:
                metro_jobs[label] = {
                    "metro": label,
                    "city": p.get("city") or "",
                    "state": p.get("state") or "",
                    "jobs": 0,
                }
            metro_jobs[label]["jobs"] += 1
        mid, bad = _salary_mid_disclosed(job)
        if bad:
            implausible += 1
        if mid is not None:
            disclosed_mids.append(mid)
            by_family_pay[fam].append(mid)
            for p in _places(job):
                if p.get("kind") != "city":
                    continue
                label = p.get("label") or f"{p.get('city')}, {p.get('state')}"
                metro_pay[label].append(mid)

    overall = _pay_percentiles(disclosed_mids)
    families: list[dict[str, Any]] = []
    for fam, job_cnt in sorted(by_family_jobs.items(), key=lambda kv: (-kv[1], kv[0])):
        pays = by_family_pay.get(fam) or []
        if len(pays) < min_group_n:
            continue
        pct = _pay_percentiles(pays)
        families.append(
            {
                "role_family": fam,
                "jobs": job_cnt,
                "n_disclosed": pct["n"],
                "disclosure_pct": _pct(pct["n"], job_cnt),
                **pct,
            }
        )
    families.sort(key=lambda row: (-row["n_disclosed"], row["role_family"]))

    metros: list[dict[str, Any]] = []
    for label, meta in metro_jobs.items():
        pays = metro_pay.get(label) or []
        if len(pays) < min_group_n:
            continue
        pct = _pay_percentiles(pays)
        metros.append(
            {
                **meta,
                "n_disclosed": pct["n"],
                "disclosure_pct": _pct(pct["n"], meta["jobs"]),
                **pct,
            }
        )
    metros.sort(key=lambda row: (-row["n_disclosed"], row["metro"]))
    metros = metros[:top_metro_n]

    return {
        "total_jobs": n,
        "n_with_disclosed_fields": had_disclosed_field,
        "n_disclosed_usable": overall["n"],
        "coverage_pct": _pct(overall["n"], n),
        "excluded_implausible": implausible,
        "min_group_n": min_group_n,
        "overall": overall,
        "by_role_family": families,
        "by_metro": metros,
        "distinct_metros_with_pay": len({k for k, v in metro_pay.items() if len(v) >= min_group_n}),
        "basis": "primary salary_min/salary_max only; annual USD midpoint; aggregator fallbacks excluded",
        "note": (
            f"Percentiles need >={min_group_n} disclosed midpoints per family or metro. "
            "Jobs with only salary_*_fallback stamps are excluded from disclosed pay."
        ),
    }


def classify_ghost_job(
    job: dict[str, Any],
    *,
    now: datetime | None = None,
    long_open_days: int = 60,
    low_freshness_days: int = 30,
    repost_gap_days: int = 7,
    cluster_counts: dict[tuple[str, str], int] | None = None,
) -> dict[str, Any]:
    """Deterministic, LLM-free evaluation of ghost-job signals from local dates.

    Signals evaluated:
    1. Long-open: posting or ingest age >= long_open_days (default 60d; >=90d stale).
    2. Low freshness: posting age > low_freshness_days (default 30d) or unverified age.
    3. Repost signals from local dates:
       - Date bump: date_posted is >= repost_gap_days (default 7d) newer than created_at.
       - Extended update span: (updated_at - created_at) >= 30d while active in scope.
       - Cluster recurrence: multiple local listings for the same (company, title).
       - Explicit repost metadata: date_posted_source / fallback / flags indicate repost.
    """
    now = now or datetime.now(timezone.utc)
    now_d = now.astimezone(STATS_TZ).date()

    pd = _posted_dt(job)
    cd = _created_of(job)
    ud = _updated_of(job)

    posted_age = max(0, (now_d - pd.astimezone(STATS_TZ).date()).days) if pd else None
    created_age = max(0, (now_d - cd.astimezone(STATS_TZ).date()).days) if cd else None
    best_age = posted_age if posted_age is not None else created_age

    # 1. Long-open signal
    is_long_open = False
    if best_age is not None and best_age >= long_open_days:
        is_long_open = True
    elif created_age is not None and created_age >= long_open_days:
        is_long_open = True

    # 2. Low freshness signal (jobs older than 30d window or lacking date evidence)
    is_low_freshness = False
    if best_age is None:
        is_low_freshness = True
    elif best_age > low_freshness_days:
        is_low_freshness = True

    # 3. Repost signals from local dates
    repost_signals: list[str] = []
    if pd is not None and cd is not None:
        pd_date = pd.astimezone(STATS_TZ).date()
        cd_date = cd.astimezone(STATS_TZ).date()
        bump_days = (pd_date - cd_date).days
        if bump_days >= repost_gap_days:
            repost_signals.append(f"Posting date refreshed (+{bump_days}d after initial discovery)")

    if ud is not None and cd is not None:
        ud_date = ud.astimezone(STATS_TZ).date()
        cd_date = cd.astimezone(STATS_TZ).date()
        span_days = (ud_date - cd_date).days
        if span_days >= 30:
            repost_signals.append(f"Extended scrape span ({span_days}d between discovery and update)")

    p_src = str(job.get("date_posted_source") or "").lower()
    p_fb = str(job.get("date_posted_fallback") or "").lower()
    if "repost" in p_src or "repost" in p_fb:
        repost_signals.append("Explicit repost in date source")
    if str(job.get("deleted_reason") or "").lower() == "repost":
        repost_signals.append("Marked with repost deleted reason")
    if bool(job.get("repost")) or bool(job.get("is_repost")):
        repost_signals.append("Repost flag on job record")

    co = str(job.get("company") or "").strip().lower()
    ti = str(job.get("title") or "").strip().lower()
    if cluster_counts and co and ti and cluster_counts.get((co, ti), 0) >= 2:
        cnt = cluster_counts[(co, ti)]
        repost_signals.append(f"Recurring listing cluster ({cnt} postings from {job.get('company')})")

    has_repost = len(repost_signals) > 0

    reasons: list[str] = []
    if is_long_open:
        open_d = best_age if (best_age is not None and best_age >= long_open_days) else created_age
        reasons.append(f"Long-open ({open_d}d >= {long_open_days}d threshold)")
    if is_low_freshness:
        age_str = f"{best_age}d" if best_age is not None else "unverified"
        reasons.append(f"Low freshness (posting age {age_str} > {low_freshness_days}d window)")
    if repost_signals:
        reasons.extend(repost_signals)

    confidence: str | None = None
    is_ghost = False

    if is_long_open and is_low_freshness and has_repost:
        confidence = "high"
        is_ghost = True
    elif has_repost and (
        (best_age is not None and best_age >= 90) or (created_age is not None and created_age >= 90)
    ):
        confidence = "high"
        is_ghost = True
    elif is_long_open and is_low_freshness:
        confidence = "medium"
        is_ghost = True
    elif has_repost and is_low_freshness and (created_age is not None and created_age >= 45):
        confidence = "medium"
        is_ghost = True
    elif has_repost and is_long_open:
        confidence = "medium"
        is_ghost = True

    return {
        "is_ghost": is_ghost,
        "confidence": confidence,
        "signals": {
            "long_open": is_long_open,
            "low_freshness": is_low_freshness,
            "repost": has_repost,
        },
        "reasons": reasons,
        "repost_signals": repost_signals,
        "age_days": best_age,
        "posted_age": posted_age,
        "created_age": created_age,
    }


def build_ghost_jobs(
    jobs: list[dict[str, Any]],
    *,
    long_open_days: int = 60,
    low_freshness_days: int = 30,
    repost_gap_days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Aggregate ghost-job heuristic metrics and flagged samples over jobs.

    LLM-free: purely based on local date arithmetic, freshness windows,
    and repost/cluster signals. Denominators and coverage are fully disclosed.
    """
    now = now or datetime.now(timezone.utc)
    n = len(jobs)

    if not jobs:
        return {
            "threshold_long_open_days": long_open_days,
            "threshold_low_freshness_days": low_freshness_days,
            "total_evaluated": 0,
            "ghost_count": 0,
            "ghost_pct": None,
            "high_confidence_count": 0,
            "high_confidence_pct": None,
            "medium_confidence_count": 0,
            "medium_confidence_pct": None,
            "signals_breakdown": {
                "long_open_count": 0,
                "long_open_pct": None,
                "low_freshness_count": 0,
                "low_freshness_pct": None,
                "repost_signal_count": 0,
                "repost_signal_pct": None,
                "all_three_signals_count": 0,
                "all_three_signals_pct": None,
            },
            "by_status": [],
            "by_company": [],
            "by_family": [],
            "sample_flagged": [],
            "disclaimer": (
                "LLM-free disclaimer: Ghost-job flags are generated using a deterministic rule-based heuristic "
                "over local dates and metadata only (posting age >=60d, low freshness >30d, and local repost/bump signals). "
                "No LLM, no AI inference, and no external verification are used. "
                "Listings may still be actively hiring."
            ),
            "basis": (
                f"Evaluates local date fields (date_posted, created_at, updated_at) across three signals: "
                f"long-open (>={long_open_days}d), low freshness (>{low_freshness_days}d), and repost/bump signals."
            ),
            "note": (
                "Advisory flags to identify stale, lingering, or repeatedly reposted listings "
                "that may represent phantom openings."
            ),
        }

    cluster_counts: Counter[tuple[str, str]] = Counter()
    for j in jobs:
        co = str(j.get("company") or "").strip().lower()
        ti = str(j.get("title") or "").strip().lower()
        if co and ti:
            cluster_counts[(co, ti)] += 1

    classified: list[tuple[tuple[int, int, str], dict[str, Any]]] = []
    by_status: Counter[str] = Counter()
    by_company: Counter[str] = Counter()
    by_family: Counter[str] = Counter()

    long_open_count = 0
    low_freshness_count = 0
    repost_signal_count = 0
    all_three_count = 0
    high_conf_count = 0
    med_conf_count = 0

    for j in jobs:
        c = classify_ghost_job(
            j,
            now=now,
            long_open_days=long_open_days,
            low_freshness_days=low_freshness_days,
            repost_gap_days=repost_gap_days,
            cluster_counts=cluster_counts,
        )
        sig = c["signals"]
        if sig["long_open"]:
            long_open_count += 1
        if sig["low_freshness"]:
            low_freshness_count += 1
        if sig["repost"]:
            repost_signal_count += 1
        if sig["long_open"] and sig["low_freshness"] and sig["repost"]:
            all_three_count += 1

        if c["is_ghost"]:
            if c["confidence"] == "high":
                high_conf_count += 1
            else:
                med_conf_count += 1

            bucket = queue_bucket(j.get("status"))
            by_status[bucket] += 1
            co_name = str(j.get("company") or "Unknown").strip() or "Unknown"
            by_company[co_name] += 1
            fam = _fam(j)
            by_family[fam] += 1

            age = c["age_days"] or 0
            conf_weight = 2 if c["confidence"] == "high" else 1
            classified.append((
                (conf_weight, age, str(j.get("id") or "")),
                {
                    "id": str(j.get("id") or ""),
                    "company": co_name,
                    "title": str(j.get("title") or "Unknown"),
                    "status": bucket,
                    "age_days": c["age_days"],
                    "confidence": c["confidence"],
                    "signals": c["signals"],
                    "reasons": c["reasons"],
                    "date_posted": str(j.get("date_posted") or ""),
                    "created_at": str(j.get("created_at") or ""),
                },
            ))

    classified.sort(key=lambda item: (-item[0][0], -item[0][1], item[0][2]))
    ghost_count = len(classified)

    return {
        "threshold_long_open_days": long_open_days,
        "threshold_low_freshness_days": low_freshness_days,
        "total_evaluated": n,
        "ghost_count": ghost_count,
        "ghost_pct": _pct(ghost_count, n),
        "high_confidence_count": high_conf_count,
        "high_confidence_pct": _pct(high_conf_count, ghost_count),
        "medium_confidence_count": med_conf_count,
        "medium_confidence_pct": _pct(med_conf_count, ghost_count),
        "signals_breakdown": {
            "long_open_count": long_open_count,
            "long_open_pct": _pct(long_open_count, n),
            "low_freshness_count": low_freshness_count,
            "low_freshness_pct": _pct(low_freshness_count, n),
            "repost_signal_count": repost_signal_count,
            "repost_signal_pct": _pct(repost_signal_count, n),
            "all_three_signals_count": all_three_count,
            "all_three_signals_pct": _pct(all_three_count, n),
        },
        "by_status": [
            {"status": st, "count": cnt, "pct": _pct(cnt, ghost_count)}
            for st, cnt in sorted(by_status.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "by_company": [
            {"company": co, "count": cnt, "pct": _pct(cnt, ghost_count)}
            for co, cnt in sorted(by_company.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
        ],
        "by_family": [
            {"family": fam, "count": cnt, "pct": _pct(cnt, ghost_count)}
            for fam, cnt in sorted(by_family.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
        ],
        "sample_flagged": [item for _, item in classified[:20]],
        "disclaimer": (
            "LLM-free disclaimer: Ghost-job flags are generated using a deterministic rule-based heuristic "
            "over local dates and metadata only (posting age >=60d, low freshness >30d, and local repost/bump signals). "
            "No LLM, no AI inference, and no external verification are used. "
            "Listings may still be actively hiring."
        ),
        "basis": (
            f"Evaluates local date fields (date_posted, created_at, updated_at) across three signals: "
            f"long-open (>={long_open_days}d), low freshness (>{low_freshness_days}d), and repost/bump signals."
        ),
        "note": (
            "Advisory flags to identify stale, lingering, or repeatedly reposted listings "
            "that may represent phantom openings."
        ),
    }


def ghost_jobs_export_csv(ghost_data: dict[str, Any], *, scope: str = "active") -> str:
    """CSV for ghost-job heuristic flags (UTF-8, no BOM)."""
    import csv
    import io

    buf = io.StringIO()
    w = _csv_writer(buf)
    w.writerow(["# job-hunter market ghost jobs (LLM-free heuristic)", f"scope={scope}"])
    w.writerow(["# disclaimer", ghost_data.get("disclaimer", "")])
    w.writerow(["section", "key", "count", "pct", "detail"])
    w.writerow(["kpi", "total_evaluated", ghost_data.get("total_evaluated"), "", ""])
    w.writerow(["kpi", "ghost_count", ghost_data.get("ghost_count"), ghost_data.get("ghost_pct"), "flagged ghost jobs"])
    w.writerow(["kpi", "high_confidence", ghost_data.get("high_confidence_count"), ghost_data.get("high_confidence_pct"), ""])
    w.writerow(["kpi", "medium_confidence", ghost_data.get("medium_confidence_count"), ghost_data.get("medium_confidence_pct"), ""])
    sb = ghost_data.get("signals_breakdown") or {}
    for sig, cnt in sb.items():
        if sig.endswith("_count"):
            name = sig[:-6]
            pct = sb.get(f"{name}_pct")
            w.writerow(["signal", name, cnt, pct, ""])
    for st in ghost_data.get("by_status") or []:
        w.writerow(["status", st.get("status"), st.get("count"), st.get("pct"), ""])
    for co in ghost_data.get("by_company") or []:
        w.writerow(["company", co.get("company"), co.get("count"), co.get("pct"), ""])
    for fam in ghost_data.get("by_family") or []:
        w.writerow(["family", fam.get("family"), fam.get("count"), fam.get("pct"), ""])
    for item in ghost_data.get("sample_flagged") or []:
        reasons_str = "; ".join(item.get("reasons") or [])
        w.writerow([
            "sample",
            item.get("id"),
            item.get("age_days"),
            item.get("confidence"),
            f"{item.get('company')} | {item.get('title')} | status={item.get('status')} | {reasons_str}",
        ])
    return buf.getvalue()


WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_TITLE_ACTION_VERBS = frozenset(
    "analyze architect automate build champion collaborate configure coordinate create "
    "deliver deploy design develop direct drive enable establish evaluate execute "
    "facilitate forecast govern grow implement improve innovate integrate launch lead "
    "maintain manage mentor migrate model modernize monitor optimize own prototype "
    "research scale secure spearhead streamline support test train transform troubleshoot "
    "validate".split()
)


def _company_name(job: dict) -> str:
    return str(job.get("company") or "Unknown").strip() or "Unknown"


def build_posting_weekday_heat(jobs: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    """Posting and ingest volume by day-of-week (America/New_York)."""
    now = now or datetime.now(timezone.utc)
    n = len(jobs)
    posted = [0] * 7
    ingested = [0] * 7
    n_posted = 0
    n_ingested = 0
    for job in jobs:
        pd = _posted_dt(job)
        if pd is not None:
            posted[pd.astimezone(STATS_TZ).weekday()] += 1
            n_posted += 1
        cd = _created_of(job)
        if cd is not None:
            ingested[cd.astimezone(STATS_TZ).weekday()] += 1
            n_ingested += 1

    def _busiest(counts: list[int], denom: int) -> str | None:
        if not denom:
            return None
        i = max(range(7), key=lambda j: (counts[j], -j))
        return WEEKDAY_LABELS[i]

    return {
        "total": n,
        "n_with_posted_date": n_posted,
        "posted_coverage_pct": _pct(n_posted, n),
        "n_with_ingest_timestamp": n_ingested,
        "ingest_coverage_pct": _pct(n_ingested, n),
        "weekdays": list(WEEKDAY_LABELS),
        "posted": posted,
        "posted_pct": [_pct(c, n_posted) for c in posted],
        "ingested": ingested,
        "ingested_pct": [_pct(c, n_ingested) for c in ingested],
        "busiest_posted_weekday": _busiest(posted, n_posted),
        "busiest_ingest_weekday": _busiest(ingested, n_ingested),
        "basis": "date_posted (date-granular) and created_at/first_seen ingest timestamps, ET calendar weekday",
        "note": (
            "Heat = share of dated rows landing on each weekday. Posted dates are day-only; "
            "ingest uses full timestamps converted to ET."
        ),
    }


def build_employer_concentration(jobs: list[dict], *, top_n: int = 15) -> dict[str, Any]:
    """Employer share and Herfindahl index for the in-scope job set."""
    n = len(jobs)
    cos: Counter[str] = Counter(_company_name(j) for j in jobs)
    ranked = cos.most_common(top_n)
    cum = 0
    top: list[dict[str, Any]] = []
    for name, c in ranked:
        cum += c
        top.append({"name": name, "count": c, "pct": _pct(c, n), "cum_pct": _pct(cum, n)})
    top10 = _pct(sum(c for _, c in cos.most_common(10)), n)
    top5 = _pct(sum(c for _, c in cos.most_common(5)), n)
    top1 = _pct(ranked[0][1], n) if ranked else None
    hhi = round(sum((100.0 * c / n) ** 2 for c in cos.values())) if n else None
    label = None
    if top10 is not None:
        label = "diffuse" if top10 < 25 else "moderate" if top10 < 50 else "concentrated"
    staffing = sum(1 for j in jobs if j.get("staffing_agency") is True)
    return {
        "n": n,
        "distinct": len(cos),
        "top": top,
        "top1_pct": top1,
        "top5_pct": top5,
        "top10_pct": top10,
        "hhi": hhi,
        "label": label,
        "single_job_companies": sum(1 for c in cos.values() if c == 1),
        "staffing_agency_pct": _pct(staffing, n),
        "note": (
            "Label by top-10 share (<25% diffuse, <50% moderate, else concentrated). "
            "HHI = sum of squared percentage shares (0–10000)."
        ),
    }


def build_title_verbs(jobs: list[dict], *, top_n: int = 20, min_count: int = 2) -> dict[str, Any]:
    """Action-verb hits in job titles (lexicon match, at most once per title per verb)."""
    n = len(jobs)
    counts: Counter[str] = Counter()
    titles_with_any = 0
    for job in jobs:
        title = str(job.get("title") or "")
        if not title:
            continue
        matched: set[str] = set()
        for tok in _TERM_TOKEN_RE.findall(title.lower()):
            tok = tok.strip(".")
            if tok in _TITLE_ACTION_VERBS:
                matched.add(tok)
        if matched:
            titles_with_any += 1
        for verb in matched:
            counts[verb] += 1
    rows = [
        {"verb": verb, "count": c, "pct": _pct(c, n)}
        for verb, c in counts.most_common(top_n * 3)
        if c >= min_count
    ][:top_n]
    return {
        "total_titles": n,
        "titles_with_any_verb": titles_with_any,
        "coverage_pct": _pct(titles_with_any, n),
        "min_count": min_count,
        "verbs": rows,
        "basis": "job title tokens matched against a fixed action-verb lexicon (no LLM)",
        "note": "Each verb counted at most once per title. Generic role nouns and seniority tokens are not verbs.",
    }


def build_panels(
    jobs: list[dict],
    geo: dict[str, Any],
    *,
    ngram_min_count: int = 2,
    now: datetime | None = None,
) -> dict[str, Any]:
    import market_more as mm
    import sponsorship_stance as ss
    import title_keyword_density as tkd

    panels = {
        "title_keyword_density": tkd.build_title_keyword_density(
            jobs, prepared=True, scope="active"
        ),
        "sponsorship_stance": ss.build_sponsorship_stance_rollups(jobs),
        "title_ngrams": _title_ngram_counts(jobs, min_count=ngram_min_count),
        "title_verbs": build_title_verbs(jobs),
        "posting_weekday_heat": build_posting_weekday_heat(jobs, now=now),
        "employer_concentration": build_employer_concentration(jobs),
        "source_yield": build_source_yield(jobs),
        "apply_ease": build_apply_ease(jobs),
        "metro_rankings": metro_rankings(geo),
        "seniority_mix": build_seniority_mix(jobs),
        "visa_title_keywords": build_visa_title_keywords(jobs),
        "remote_by_metro": build_remote_by_metro(jobs, geo),
        "stale_jobs": build_stale_jobs(jobs, threshold_days=90, now=now),
        "freshness_digest": build_freshness_digest(jobs, now=now),
        "salary_insights": build_salary_insights(jobs),
        "ghost_jobs": build_ghost_jobs(jobs, now=now),
    }
    panels.update(mm.build_more_panels(jobs, now=now))
    return panels


# ------------------------------------------------------------------- snapshot
def build_snapshot(
    jobs: list[dict],
    *,
    scope: str = "active",
    now: datetime | None = None,
    status_counts: dict[str, int] | None = None,
    created_all: list[str] | None = None,
    pool_out: list | None = None,
) -> dict[str, Any]:
    """Full market payload for ``scope``; ``jobs`` is the (already loaded) pool.

    Scope filtering happens here so JSON-store callers can pass everything.
    When ``pool_out`` is a list it receives the *prepared* in-scope jobs so the
    Explorer can re-aggregate under filters without re-extracting skills.
    """
    scope = scope if scope in SCOPES else "active"
    now = now or datetime.now(timezone.utc)
    if status_counts is None:
        status_counts = dict(Counter(str(j.get("status") or "unknown") for j in jobs))
    if created_all is None:
        created_all = [str(j.get("created_at") or "") for j in jobs]
    scoped = prepare_jobs([j for j in jobs if _in_scope(j, scope)], now=now)
    if pool_out is not None:
        pool_out[:] = scoped
    geo = build_geo(scoped)
    skills = build_skills(scoped, now=now)
    stats = build_stats(
        scoped, now=now, status_counts=status_counts, created_all=created_all, geo=geo, skills=skills
    )
    panels = build_panels(scoped, geo, now=now)
    return {
        "ok": True,
        "scope": scope,
        "generated_at": now.astimezone(STATS_TZ).isoformat(timespec="seconds"),
        "rows_in_scope": len(scoped),
        "source": "local jobs store (no external APIs)",
        "geo": geo,
        "skills": skills,
        "stats": stats,
        "panels": panels,
    }


# --------------------------------------------------------------------- loader
_JSON_PATHS = (
    "$.job_description", "$.work_mode", "$.region", "$.min_yoe", "$.min_yoe_fallback",
    "$.staffing_agency", "$.c2c", "$.clearance", "$.us_person", "$.visa_sponsorship",
    "$.jd_incomplete",
)
_JSON_KEYS = (
    "job_description", "work_mode", "region", "min_yoe", "min_yoe_fallback",
    "staffing_agency", "c2c", "clearance", "us_person", "visa_sponsorship", "jd_incomplete",
)


def load_from_jobs_db(db_path: Path | str | None = None) -> dict[str, Any]:
    """Read-only pull from ``jobs.db``: light columns + selected payload fields.

    Returns ``{"jobs": [...], "status_counts": {...}, "created_all": [...]}``.
    Uses a read-only handle (never the write lock) with a bounded busy timeout.
    """
    import jobs_db  # scripts/ is on sys.path in the dashboard process

    path = Path(db_path) if db_path is not None else None
    conn = jobs_db.connect_readonly(path, timeout=8.0, busy_timeout_ms=4000)
    try:
        status_counts = {
            (r[0] or "unknown"): r[1]
            for r in conn.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")
        }
        created_all = [r[0] or "" for r in conn.execute("SELECT created_at FROM jobs")]
        col_names = {r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        has_updated = "updated_at" in col_names
        has_src = "date_posted_source" in col_names

        sql = (
            "SELECT id, company, title, status, location, source, date_posted, "
            "date_posted_fallback, created_at, apply_url, job_url, salary_min, salary_max, "
            "salary_min_fallback, salary_max_fallback, "
            + ("updated_at, " if has_updated else "NULL, ")
            + ("date_posted_source, " if has_src else "NULL, ")
            + f"json_extract(payload_json, {', '.join(repr(p) for p in _JSON_PATHS)}) "
            "FROM jobs WHERE COALESCE(status,'') NOT IN ('deleted')"
        )
        jobs: list[dict] = []
        for row in conn.execute(sql):
            job = {
                "id": row[0], "company": row[1], "title": row[2], "status": row[3],
                "location": row[4], "source": row[5], "date_posted": row[6],
                "date_posted_fallback": row[7], "created_at": row[8], "apply_url": row[9],
                "job_url": row[10], "salary_min": row[11], "salary_max": row[12],
                "salary_min_fallback": row[13], "salary_max_fallback": row[14],
                "updated_at": row[15], "date_posted_source": row[16],
            }
            try:
                extra = json.loads(row[17]) if row[17] else []
            except (TypeError, ValueError):
                extra = []
            for k, v in zip(_JSON_KEYS, extra):
                job[k] = v
            jobs.append(job)
    finally:
        conn.close()
    return {"jobs": jobs, "status_counts": status_counts, "created_all": created_all}


def load_from_job_dicts(jobs: list[dict]) -> dict[str, Any]:
    jobs = [j for j in jobs if isinstance(j, dict)]
    return {
        "jobs": jobs,
        "status_counts": dict(Counter(str(j.get("status") or "unknown") for j in jobs)),
        "created_all": [str(j.get("created_at") or "") for j in jobs],
    }


def load_market_data(read_jobs: Callable[[], dict] | None = None) -> dict[str, Any]:
    """Prefer SQLite when the store is on; else the injected JSON ``read_jobs``."""
    try:
        import jobs_db

        if jobs_db.use_jobs_db():
            return load_from_jobs_db()
    except Exception:
        if read_jobs is None:
            raise
    if read_jobs is None:
        return load_from_job_dicts([])
    return load_from_job_dicts(list((read_jobs() or {}).get("jobs", [])))


# ----------------------------------------------------------------------- cache
_cache_lock = threading.Lock()
_cache: dict[str, dict[str, Any]] = {}
CACHE_TTL_S = 180.0


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _build_entry(scope: str, loader: Callable[[], dict[str, Any]]) -> tuple[dict[str, Any], list]:
    t0 = time.time()
    data = loader()
    pool: list = []
    snap = build_snapshot(
        data["jobs"],
        scope=scope,
        status_counts=data.get("status_counts"),
        created_all=data.get("created_all"),
        pool_out=pool,
    )
    snap["compute_ms"] = int((time.time() - t0) * 1000)
    return snap, pool


def cached_entry(
    scope: str,
    loader: Callable[[], dict[str, Any]],
    *,
    ttl: float = CACHE_TTL_S,
    force: bool = False,
    clock: Callable[[], float] = time.time,
) -> tuple[dict[str, Any], list, dict]:
    """TTL cache, single-flight, stale-while-revalidate → ``(snapshot, prepared_pool, memo)``.

    Heavy compute happens off the request path after the first fill: a stale
    entry is served immediately while one background thread refreshes it.
    ``memo`` is a per-entry dict (dropped when the entry is rebuilt) the Explorer
    uses to memoise filtered aggregates.
    """
    scope = scope if scope in SCOPES else "active"
    now = clock()
    with _cache_lock:
        ent = _cache.get(scope)
        if ent and not force:
            fresh = now - ent["t"] < ttl
            if fresh:
                return ent["snap"], ent["pool"], ent["memo"]
            if ent["snap"] is not None and not ent["building"]:
                ent["building"] = True
                threading.Thread(
                    target=_refresh, args=(scope, loader, clock), daemon=True, name="market-snapshot"
                ).start()
                return {**ent["snap"], "stale": True}, ent["pool"], ent["memo"]
            if ent["snap"] is not None:
                return {**ent["snap"], "stale": True}, ent["pool"], ent["memo"]
        else:
            ent = _cache.setdefault(scope, {"t": 0.0, "snap": None, "pool": [], "memo": {}, "building": False})
        # no usable entry → build synchronously (first request / force)
    snap, pool = _build_entry(scope, loader)
    memo: dict = {}
    with _cache_lock:
        _cache[scope] = {"t": clock(), "snap": snap, "pool": pool, "memo": memo, "building": False}
    return snap, pool, memo


def cached_snapshot(
    scope: str,
    loader: Callable[[], dict[str, Any]],
    *,
    ttl: float = CACHE_TTL_S,
    force: bool = False,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    return cached_entry(scope, loader, ttl=ttl, force=force, clock=clock)[0]


def _refresh(scope: str, loader: Callable[[], dict[str, Any]], clock: Callable[[], float]) -> None:
    try:
        snap, pool = _build_entry(scope, loader)
        with _cache_lock:
            _cache[scope] = {"t": clock(), "snap": snap, "pool": pool, "memo": {}, "building": False}
    except Exception:
        with _cache_lock:
            ent = _cache.get(scope)
            if ent:
                ent["building"] = False
                ent["t"] = clock() - CACHE_TTL_S + 30  # retry in ~30s, keep serving stale