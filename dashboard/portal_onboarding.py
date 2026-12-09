"""Portal setup wizard: preferences stored as the user's default filter favorite.

Region labels match ``dashboard/static/catalog_tags.js`` (the open tags/regions
claim). This module does not edit that file. Live catalog counts are merged in
at request time when the caller passes jobs.

The Open catalog stamp has no full job-description body. Keyword and industry
checks use title, company, location, and skill tags. Posted-day and salary
checks are approximate.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from filter_presets import list_store, replace_store
from user_portal_db import connect_portal_db

ONBOARD_ID = "onboard-default"
DEFAULT_NAME = "My default"
MAX_NAME = 64

# Shared with catalog_tags.js LABELS. US and India stay first in the UI.
REGION_LABELS: dict[str, str] = {
    "us": "US",
    "india": "India",
    "ae": "UAE",
    "ar": "Argentina",
    "at": "Austria",
    "au": "Australia",
    "bd": "Bangladesh",
    "be": "Belgium",
    "bg": "Bulgaria",
    "bh": "Bahrain",
    "br": "Brazil",
    "by": "Belarus",
    "ca": "Canada",
    "ch": "Switzerland",
    "cl": "Chile",
    "cn": "China",
    "co": "Colombia",
    "cr": "Costa Rica",
    "cz": "Czechia",
    "de": "Germany",
    "dk": "Denmark",
    "do": "Dominican Republic",
    "eg": "Egypt",
    "es": "Spain",
    "fi": "Finland",
    "fr": "France",
    "gb": "UK",
    "gr": "Greece",
    "gt": "Guatemala",
    "hk": "Hong Kong",
    "hr": "Croatia",
    "hu": "Hungary",
    "id": "Indonesia",
    "ie": "Ireland",
    "il": "Israel",
    "it": "Italy",
    "jo": "Jordan",
    "jp": "Japan",
    "ke": "Kenya",
    "kr": "South Korea",
    "kw": "Kuwait",
    "kz": "Kazakhstan",
    "lk": "Sri Lanka",
    "lt": "Lithuania",
    "lu": "Luxembourg",
    "lv": "Latvia",
    "ma": "Morocco",
    "mg": "Madagascar",
    "mx": "Mexico",
    "my": "Malaysia",
    "ng": "Nigeria",
    "nl": "Netherlands",
    "no": "Norway",
    "nz": "New Zealand",
    "pa": "Panama",
    "pe": "Peru",
    "ph": "Philippines",
    "pk": "Pakistan",
    "pl": "Poland",
    "pt": "Portugal",
    "qa": "Qatar",
    "ro": "Romania",
    "rs": "Serbia",
    "ru": "Russia",
    "sa": "Saudi Arabia",
    "se": "Sweden",
    "sg": "Singapore",
    "si": "Slovenia",
    "sk": "Slovakia",
    "sv": "El Salvador",
    "th": "Thailand",
    "tr": "Turkey",
    "tw": "Taiwan",
    "ua": "Ukraine",
    "uy": "Uruguay",
    "ve": "Venezuela",
    "vn": "Vietnam",
    "za": "South Africa",
}

MODES = (
    ("remote", "Remote"),
    ("hybrid", "Hybrid"),
    ("onsite", "Onsite"),
)
FAMILIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "ml": ("Machine learning", ("machine learning", "ml engineer", "ml scientist")),
    "ds": ("Data science", ("data scientist", "data science")),
    "de": ("Data engineering", ("data engineer", "data engineering")),
    "analytics": ("Analytics", ("data analyst", "analytics", "business intelligence")),
    "research": ("Research", ("research scientist", "research engineer")),
    "mlops": ("MLOps", ("mlops", "ml ops", "ml platform")),
    "applied": ("Applied science", ("applied scientist", "applied science")),
    "swe": ("Software engineering", ("software engineer", "backend engineer", "full stack", "fullstack")),
}
SENIORITY = (
    ("intern", "Intern"),
    ("junior", "Junior"),
    ("mid", "Mid"),
    ("senior", "Senior"),
    ("staff", "Staff and above"),
)
_BANDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("intern", re.compile(r"\b(intern|internship|new grad)\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|entry[- ]level)\b", re.I)),
    ("mid", re.compile(r"\b(mid[- ]level|intermediate)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?)\b", re.I)),
    ("staff", re.compile(r"\b(staff|principal|director|head of|manager)\b", re.I)),
)
SKILL_GROUPS = (
    ("languages", "Languages", ("Python", "SQL", "R", "Java", "Scala", "Go", "JavaScript", "TypeScript")),
    ("frameworks", "Frameworks", ("PyTorch", "TensorFlow", "scikit-learn", "pandas", "LangChain", "Hugging Face", "Spark", "FastAPI")),
    ("cloud", "Cloud and data tools", ("AWS", "GCP", "Azure", "Docker", "Kubernetes", "Airflow", "dbt", "Snowflake", "Kafka")),
)
JOB_TYPES = (
    ("fulltime", "Full-time"),
    ("contract", "Contract"),
    ("c2c", "C2C"),
    ("intern", "Intern"),
)
SOURCES = (
    ("greenhouse", "Greenhouse"),
    ("lever", "Lever"),
    ("ashby", "Ashby"),
    ("workday", "Workday"),
    ("linkedin", "LinkedIn"),
    ("indeed", "Indeed"),
    ("workable", "Workable"),
    ("rippling", "Rippling"),
    ("smartrecruiters", "SmartRecruiters"),
    ("builtin", "Built In"),
    ("remoteok", "RemoteOK"),
)
INDUSTRIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "healthcare": ("Healthcare", ("health", "hospital", "pharma", "clinic")),
    "finance": ("Finance", ("bank", "fintech", "capital markets", "hedge")),
    "defense": ("Defense", ("defense", "defence", "aerospace")),
    "retail": ("Retail", ("retail", "e-commerce", "ecommerce")),
    "tech": ("Software", ("software", "semiconductor")),
    "education": ("Education", ("university", "education")),
    "energy": ("Energy", ("energy", "solar", "utility")),
    "government": ("Government", ("government", "federal", "public sector")),
    "telecom": ("Telecom", ("telecom", "wireless")),
    "automotive": ("Automotive", ("automotive", "vehicle")),
    "biotech": ("Biotech", ("biotech", "biopharm")),
    "media": ("Media", ("media", "streaming")),
}
LANGUAGES = (
    ("", "Any language"),
    ("en", "English"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("hi", "Hindi"),
    ("pt", "Portuguese"),
)
CURRENCIES = ("USD", "EUR", "GBP", "INR", "CAD")
# Approximate units of USD per 1 unit of currency. Catalog pay numbers are USD.
FX_TO_USD = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012, "CAD": 0.74}
METROS: dict[str, tuple[str, tuple[str, ...]]] = {
    "nyc": ("New York", ("new york", "nyc", "brooklyn")),
    "sf": ("SF Bay", ("san francisco", "bay area", "oakland", "san jose")),
    "sea": ("Seattle", ("seattle", "bellevue")),
    "aus": ("Austin", ("austin",)),
    "bos": ("Boston", ("boston",)),
    "chi": ("Chicago", ("chicago",)),
    "den": ("Denver", ("denver",)),
    "atl": ("Atlanta", ("atlanta",)),
    "dal": ("Dallas", ("dallas",)),
    "dc": ("Washington DC", ("washington", "district of columbia")),
    "blr": ("Bengaluru", ("bengaluru", "bangalore")),
    "hyd": ("Hyderabad", ("hyderabad",)),
}
POSTED_CHOICES = (1, 3, 7, 14)
_AGGREGATORS = (
    "linkedin.com",
    "indeed.",
    "ziprecruiter.",
    "glassdoor.",
    "dice.com",
    "builtin.com",
    "simplyhired.",
    "monster.com",
)
_LIST_CAPS = {
    "regions": 48,
    "modes": 3,
    "role_families": 8,
    "titles": 12,
    "seniority": 5,
    "skills_must": 24,
    "skills_nice": 24,
    "skills_hide": 24,
    "job_types": 4,
    "sources": 16,
    "industries": 12,
    "jd_include": 12,
    "jd_exclude": 12,
    "metros": 16,
}
_TRI = frozenset({"include", "either", "exclude"})
_SHOW = frozenset({"show", "hide"})


def inject_onboarding_assets(html: bytes) -> bytes:
    """Insert the wizard stylesheet and script immediately before portal.js."""
    if b"/portal_onboarding.js" in html:
        return html
    needle = b'<script src="/portal.js'
    idx = html.find(needle)
    if idx < 0:
        return html
    snippet = (
        b'<link rel="stylesheet" href="/portal_onboarding.css">\n'
        b'<script src="/portal_onboarding.js"></script>\n'
    )
    return html[:idx] + snippet + html[idx:]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_onboarding (
          user_id INTEGER PRIMARY KEY,
          status TEXT NOT NULL DEFAULT 'pending',
          prefs_json TEXT NOT NULL DEFAULT '{}',
          preset_name TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
        )
        """
    )


def _scope(user_id: int) -> str:
    return f"user:{int(user_id)}"


def _load_row(user_id: int, path: Path | None) -> dict[str, Any] | None:
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        row = conn.execute(
            "SELECT status, prefs_json, preset_name FROM user_onboarding WHERE user_id = ?",
            (int(user_id),),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    try:
        prefs = json.loads(row["prefs_json"] or "{}")
    except (TypeError, ValueError):
        prefs = {}
    if not isinstance(prefs, dict):
        prefs = {}
    return {
        "status": str(row["status"] or ""),
        "prefs": prefs,
        "preset_name": str(row["preset_name"] or ""),
    }


def _save_row(user_id: int, status: str, prefs: dict, name: str, path: Path | None) -> None:
    raw = json.dumps(prefs, separators=(",", ":"), ensure_ascii=False)
    conn = connect_portal_db(path)
    try:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO user_onboarding (user_id, status, prefs_json, preset_name, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
              status = excluded.status,
              prefs_json = excluded.prefs_json,
              preset_name = excluded.preset_name,
              updated_at = excluded.updated_at
            """,
            (int(user_id), status, raw, name[:MAX_NAME], _now()),
        )
    finally:
        conn.close()


def _as_list(value: Any, cap: int, *, lower: bool = False) -> list[str]:
    if isinstance(value, str):
        parts = re.split(r"[,;\n]", value)
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        text = str(part or "").strip()
        if not text:
            continue
        text = re.sub(r"\s+", " ", text)[:48]
        key = text.lower()
        if lower:
            text = key
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= cap:
            break
    return out


def _opt_int(value: Any, lo: int, hi: int) -> int | None:
    if value is None or value is False or value == "":
        return None
    try:
        num = int(float(value))
    except (TypeError, ValueError):
        return None
    if num < lo or num > hi:
        return None
    return num


def _choice(value: Any, allowed: frozenset[str], default: str) -> str:
    text = str(value or "").strip().lower()
    return text if text in allowed else default


def clean_prefs(raw: Any) -> dict[str, Any]:
    """Drop unknown fields and cap list sizes so the preset stays small."""
    src = raw if isinstance(raw, dict) else {}
    regions = [r for r in _as_list(src.get("regions"), _LIST_CAPS["regions"], lower=True) if r in REGION_LABELS or re.fullmatch(r"[a-z]{2,12}", r)]
    modes = [m for m in _as_list(src.get("modes"), _LIST_CAPS["modes"], lower=True) if m in {m_id for m_id, _ in MODES}]
    families = [f for f in _as_list(src.get("role_families"), _LIST_CAPS["role_families"], lower=True) if f in FAMILIES]
    seniority = [s for s in _as_list(src.get("seniority"), _LIST_CAPS["seniority"], lower=True) if s in {s_id for s_id, _ in SENIORITY}]
    job_types = [j for j in _as_list(src.get("job_types"), _LIST_CAPS["job_types"], lower=True) if j in {j_id for j_id, _ in JOB_TYPES}]
    sources = [s for s in _as_list(src.get("sources"), _LIST_CAPS["sources"], lower=True) if s in {s_id for s_id, _ in SOURCES} or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", s)]
    industries = [i for i in _as_list(src.get("industries"), _LIST_CAPS["industries"], lower=True) if i in INDUSTRIES]
    currency = str(src.get("salary_currency") or "USD").strip().upper()
    if currency not in CURRENCIES:
        currency = "USD"
    language = _choice(src.get("language"), frozenset(code for code, _ in LANGUAGES), "")
    posted = _opt_int(src.get("posted_days"), 1, 30)
    if posted not in POSTED_CHOICES and posted is not None:
        # Keep a custom day count inside 1..30; the UI offers the common set.
        pass
    return {
        "regions": regions,
        "modes": modes,
        "role_families": families,
        "titles": _as_list(src.get("titles"), _LIST_CAPS["titles"]),
        "seniority": seniority,
        "yoe_min": _opt_int(src.get("yoe_min"), 0, 40),
        "yoe_max": _opt_int(src.get("yoe_max"), 0, 40),
        "salary_floor": _opt_int(src.get("salary_floor"), 1, 2_000_000),
        "salary_currency": currency,
        "hide_unknown_salary": bool(src.get("hide_unknown_salary")),
        "skills_must": _as_list(src.get("skills_must"), _LIST_CAPS["skills_must"]),
        "skills_nice": _as_list(src.get("skills_nice"), _LIST_CAPS["skills_nice"]),
        "skills_hide": _as_list(src.get("skills_hide"), _LIST_CAPS["skills_hide"]),
        "clearance": _choice(src.get("clearance"), frozenset({"require", "ok", "exclude"}), "ok"),
        "citizenship": _choice(src.get("citizenship"), _TRI, "either"),
        "itar": _choice(src.get("itar"), _TRI, "either"),
        "visa": _choice(src.get("visa"), _TRI, "either"),
        "job_types": job_types,
        "exclude_staffing": bool(src.get("exclude_staffing")),
        "easy_apply": _choice(src.get("easy_apply"), _SHOW, "show"),
        "aggregator": _choice(src.get("aggregator"), _SHOW, "show"),
        "sources": sources,
        "industries": industries,
        "jd_include": _as_list(src.get("jd_include"), _LIST_CAPS["jd_include"]),
        "jd_exclude": _as_list(src.get("jd_exclude"), _LIST_CAPS["jd_exclude"]),
        "posted_days": posted,
        "language": language,
        "metros": _as_list(src.get("metros"), _LIST_CAPS["metros"], lower=True),
    }


def is_usable(prefs: dict[str, Any]) -> bool:
    """Step 1 has to leave a real default: a place, a mode, or a role."""
    return bool(prefs.get("regions") or prefs.get("modes") or prefs.get("role_families") or prefs.get("titles"))


def prefs_to_filters(prefs: dict[str, Any]) -> dict[str, Any]:
    """Preset blob. Nested prefs are the source of truth for the wizard mask.

    Hide checkboxes are set only when they remove the same jobs the mask
    removes, so the Filters popup shows those choices.
    """
    filters: dict[str, Any] = {"onboard": "1", "prefs": prefs}
    if prefs.get("clearance") == "exclude":
        filters["hide_clearance"] = "1"
    if prefs.get("citizenship") == "exclude":
        filters["hide_citizenship"] = "1"
    return filters


def _flag(job: dict, key: str) -> bool:
    value = job.get(key)
    return value in (True, 1, "1", "true", "True", "yes", "on")


def region_stamp(job: dict) -> str:
    raw = str(job.get("region") or "").strip().lower()
    if raw in {"usa", "united states", "u.s.", "u.s"}:
        return "us"
    if raw in {"in", "ind"}:
        return "india"
    if raw in {"uk", "great britain"}:
        return "gb"
    if raw in {"", "unknown", "remote", "worldwide", "global"}:
        return ""
    return raw


def _label_in(hay: str, label: str) -> bool:
    if len(label) < 4:
        return re.search(rf"\b{re.escape(label)}\b", hay, re.I) is not None
    return label.lower() in hay.lower()


def _regions_ok(job: dict, wanted: list[str]) -> bool:
    if not wanted:
        return True
    stamp = region_stamp(job)
    if stamp:
        return stamp in wanted
    loc = str(job.get("location") or "")
    for slug in wanted:
        label = REGION_LABELS.get(slug, slug)
        if _label_in(loc, label):
            return True
    return False


def _mode_of(job: dict) -> str:
    raw = str(job.get("work_mode") or job.get("work_mode_fallback") or "").strip().lower()
    raw = raw.replace("_", " ").replace("-", " ")
    if raw in {"in person", "in office", "on site", "onsite"}:
        return "onsite"
    if "hybrid" in raw:
        return "hybrid"
    if "remote" in raw:
        return "remote"
    if raw in {"remote", "hybrid", "onsite"}:
        return raw
    return "unknown"


def _modes_ok(job: dict, modes: list[str]) -> bool:
    if not modes or set(modes) >= {"remote", "hybrid", "onsite"}:
        return True
    return _mode_of(job) in modes


def _title(job: dict) -> str:
    return str(job.get("title") or "")


def _roles_ok(job: dict, prefs: dict) -> bool:
    families = prefs.get("role_families") or []
    titles = prefs.get("titles") or []
    if not families and not titles:
        return True
    title = _title(job).lower()
    for fam in families:
        for phrase in FAMILIES.get(fam, ("", ()))[1]:
            if phrase in title:
                return True
    for phrase in titles:
        if phrase.lower() in title:
            return True
    return False


def _seniority_ok(job: dict, selected: list[str]) -> bool:
    if not selected:
        return True
    title = _title(job)
    found = [band for band, pat in _BANDS if pat.search(title)]
    if not found:
        return True
    return any(band in selected for band in found)


def _yoe(job: dict) -> float | None:
    for key in ("min_yoe", "min_yoe_fallback"):
        raw = job.get(key)
        if raw is None or raw == "":
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def _yoe_ok(job: dict, prefs: dict) -> bool:
    lo = prefs.get("yoe_min")
    hi = prefs.get("yoe_max")
    if lo is None and hi is None:
        return True
    years = _yoe(job)
    if years is None:
        return True
    if lo is not None and years < lo:
        return False
    if hi is not None and years > hi:
        return False
    return True


def _salary(job: dict) -> float | None:
    for key in ("salary_min", "salary_min_fallback"):
        raw = job.get(key)
        if raw is None or raw == "":
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def _salary_ok(job: dict, prefs: dict) -> bool:
    floor = prefs.get("salary_floor")
    pay = _salary(job)
    if pay is None:
        return not prefs.get("hide_unknown_salary")
    if floor is None:
        return True
    rate = FX_TO_USD.get(str(prefs.get("salary_currency") or "USD"), 1.0)
    need = int(round(float(floor) * rate))
    return pay >= need


def _skill_blob(job: dict) -> str:
    tags = job.get("skill_tags") or []
    if not isinstance(tags, (list, tuple)):
        tags = []
    return (_title(job) + " " + " ".join(str(t) for t in tags)).lower()


def _skills_ok(job: dict, prefs: dict) -> bool:
    blob = _skill_blob(job)
    for term in prefs.get("skills_hide") or []:
        if term.lower() in blob:
            return False
    for term in prefs.get("skills_must") or []:
        if term.lower() not in blob:
            return False
    return True


def _text_blob(job: dict) -> str:
    tags = job.get("skill_tags") or []
    if not isinstance(tags, (list, tuple)):
        tags = []
    return " ".join(
        [
            _title(job),
            str(job.get("company") or ""),
            str(job.get("location") or ""),
            " ".join(str(t) for t in tags),
        ]
    ).lower()


def _terms_hit(blob: str, terms: list[str]) -> bool:
    return any(term.lower() in blob for term in terms if term)


def _clearance_ok(job: dict, mode: str) -> bool:
    has = _flag(job, "clearance")
    if mode == "require":
        return has
    if mode == "exclude":
        return not has
    return True


def _yes_no_ok(present: bool, mode: str) -> bool:
    if mode == "include":
        return present
    if mode == "exclude":
        return not present
    return True


def _visa_value(job: dict) -> str:
    return str(job.get("visa_sponsorship") or "").strip().lower()


def _kinds(job: dict) -> set[str]:
    title = _title(job)
    jt = re.sub(r"[^a-z]", "", str(job.get("job_type") or "").lower())
    kinds: set[str] = set()
    if _flag(job, "c2c") or re.search(r"\bc2c\b|corp[- ]to[- ]corp", title, re.I):
        kinds.add("c2c")
    if "intern" in jt or re.search(r"\bintern(ship)?\b", title, re.I):
        kinds.add("intern")
    if jt in {"contract", "contractor", "temporary", "temp", "freelance"} or re.search(
        r"\b(contract|contractor)\b", title, re.I
    ):
        kinds.add("contract")
    if jt in {"fulltime", "full", "permanent", "employee"}:
        kinds.add("fulltime")
    if not kinds:
        kinds.add("fulltime")
    return kinds


def _apply_url(job: dict) -> str:
    return str(job.get("apply_url") or job.get("job_url") or "").lower()


def _aggregator(job: dict) -> bool:
    url = _apply_url(job)
    return any(mark in url for mark in _AGGREGATORS)


def _sources_of(job: dict) -> list[str]:
    names: list[str] = []
    if job.get("source"):
        names.append(str(job.get("source")).lower())
    raw = job.get("source_names") or []
    if isinstance(raw, (list, tuple)):
        names.extend(str(item).lower() for item in raw if item)
    return names


def _posted_day(job: dict) -> date | None:
    for key in ("date_posted", "date_posted_fallback"):
        raw = str(job.get(key) or "")[:10]
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            continue
    return None


def _language_of(job: dict) -> str:
    return str(job.get("language") or job.get("posting_language") or "").strip().lower()[:8]


def _metros_apply(prefs: dict) -> bool:
    modes = prefs.get("modes") or []
    if not modes:
        return True
    return "onsite" in modes or "hybrid" in modes


def _metros_ok(job: dict, prefs: dict) -> bool:
    metros = prefs.get("metros") or []
    if not metros or not _metros_apply(prefs):
        return True
    loc = str(job.get("location") or "").lower()
    for metro in metros:
        aliases = METROS.get(metro, ("", (metro,)))[1]
        if any(alias in loc for alias in aliases):
            return True
    return False


def job_matches(job: dict, prefs: dict[str, Any], *, today: date | None = None) -> bool:
    """True when one catalog job passes a cleaned preference dict."""
    if not isinstance(job, dict):
        return False
    if not _regions_ok(job, prefs.get("regions") or []):
        return False
    if not _modes_ok(job, prefs.get("modes") or []):
        return False
    if not _roles_ok(job, prefs):
        return False
    if not _seniority_ok(job, prefs.get("seniority") or []):
        return False
    if not _yoe_ok(job, prefs):
        return False
    if not _salary_ok(job, prefs):
        return False
    if not _skills_ok(job, prefs):
        return False
    if not _clearance_ok(job, str(prefs.get("clearance") or "ok")):
        return False
    if not _yes_no_ok(_flag(job, "us_person"), str(prefs.get("citizenship") or "either")):
        return False
    itar = bool(re.search(r"\bitar\b", _title(job), re.I))
    if not _yes_no_ok(itar, str(prefs.get("itar") or "either")):
        return False
    visa = _visa_value(job)
    visa_mode = str(prefs.get("visa") or "either")
    if visa_mode == "include" and visa != "yes":
        return False
    if visa_mode == "exclude" and visa == "yes":
        return False
    kinds = prefs.get("job_types") or []
    if kinds and not (_kinds(job) & set(kinds)):
        return False
    if prefs.get("exclude_staffing") and _flag(job, "staffing_agency"):
        return False
    if prefs.get("easy_apply") == "hide" and _flag(job, "easy_apply"):
        return False
    if prefs.get("aggregator") == "hide" and _aggregator(job):
        return False
    sources = prefs.get("sources") or []
    if sources and not set(sources).intersection(_sources_of(job)):
        return False
    blob = _text_blob(job)
    industries = prefs.get("industries") or []
    if industries:
        phrases: list[str] = []
        for ind in industries:
            phrases.extend(INDUSTRIES.get(ind, ("", ()))[1])
        if not _terms_hit(blob, phrases):
            return False
    include = prefs.get("jd_include") or []
    if include and not _terms_hit(blob, include):
        return False
    exclude = prefs.get("jd_exclude") or []
    if exclude and _terms_hit(blob, exclude):
        return False
    days = prefs.get("posted_days")
    if days:
        posted = _posted_day(job)
        if posted is not None:
            day = today or datetime.now(timezone.utc).date()
            if (day - posted).days > int(days):
                return False
    lang = str(prefs.get("language") or "")
    job_lang = _language_of(job)
    if lang and job_lang and job_lang != lang:
        return False
    if not _metros_ok(job, prefs):
        return False
    return True


def count_matches(jobs: list[dict] | tuple, prefs: Any, *, today: date | None = None) -> dict[str, int]:
    cleaned = clean_prefs(prefs)
    day = today or datetime.now(timezone.utc).date()
    matched = sum(1 for job in jobs if job_matches(job, cleaned, today=day))
    return {"matched": matched, "total": len(list(jobs))}


def region_options(jobs: list[dict] | None = None) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    if jobs:
        for job in jobs:
            slug = region_stamp(job)
            if not slug:
                continue
            counts[slug] = counts.get(slug, 0) + 1
    ordered = ["us", "india"] + sorted(
        (key for key in REGION_LABELS if key not in {"us", "india"}),
        key=lambda key: REGION_LABELS[key],
    )
    for slug in counts:
        if slug not in REGION_LABELS and slug not in ordered:
            ordered.append(slug)
    out = []
    seen: set[str] = set()
    for slug in ordered:
        if slug in seen:
            continue
        seen.add(slug)
        out.append(
            {
                "id": slug,
                "label": REGION_LABELS.get(slug, slug.upper()),
                "count": int(counts.get(slug, 0)),
            }
        )
    return out


def options_payload(jobs: list[dict] | None = None) -> dict[str, Any]:
    return {
        "ok": True,
        "regions": region_options(jobs),
        "modes": [{"id": i, "label": label} for i, label in MODES],
        "families": [{"id": i, "label": label} for i, (label, _) in FAMILIES.items()],
        "seniority": [{"id": i, "label": label} for i, label in SENIORITY],
        "skills": [
            {"id": gid, "label": label, "items": list(items)}
            for gid, label, items in SKILL_GROUPS
        ],
        "job_types": [{"id": i, "label": label} for i, label in JOB_TYPES],
        "sources": [{"id": i, "label": label} for i, label in SOURCES],
        "industries": [{"id": i, "label": label} for i, (label, _) in INDUSTRIES.items()],
        "currencies": list(CURRENCIES),
        "languages": [{"id": i, "label": label} for i, label in LANGUAGES],
        "metros": [{"id": i, "label": label} for i, (label, _) in METROS.items()],
        "posted_days": list(POSTED_CHOICES),
        "fx_note": "Salary floors in EUR, GBP, INR, and CAD use a rough USD conversion.",
        "keyword_note": "Keyword and industry checks use the title, company, location, and skill tags.",
    }


def _state(user_id: int, path: Path | None) -> dict[str, Any]:
    row = _load_row(user_id, path)
    store = list_store(_scope(user_id), path)
    status = row["status"] if row else ""
    prefs = clean_prefs(row["prefs"]) if row else clean_prefs({})
    name = row["preset_name"] if row else ""
    default_id = str(store.get("default_id") or "")
    has_presets = bool(store.get("presets"))
    needs = status not in {"complete", "skipped"} and not has_presets
    apply_mask = status == "complete" and default_id == ONBOARD_ID
    return {
        "ok": True,
        "needs_setup": needs,
        "status": status,
        "prefs": prefs if row else clean_prefs({}),
        "preset_name": name,
        "apply_mask": apply_mask,
        "default_id": default_id,
        "preset_id": ONBOARD_ID,
    }


def get_state(user_id: int, *, path: Path | None = None) -> dict[str, Any]:
    return _state(user_id, path)


def skip_onboarding(user_id: int, *, path: Path | None = None) -> dict[str, Any]:
    """Leave every saved favorite, and make No filter the default."""
    scope = _scope(user_id)
    current = list_store(scope, path)
    replace_store(scope, {"presets": current.get("presets") or [], "default_id": ""}, path)
    _save_row(user_id, "skipped", {}, "", path)
    return _state(user_id, path)


def save_onboarding(user_id: int, payload: Any, *, path: Path | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("expected an object")
    if payload.get("skip"):
        return skip_onboarding(user_id, path=path)
    prefs = clean_prefs(payload.get("prefs"))
    as_default = True if "as_default" not in payload else bool(payload.get("as_default"))
    if as_default and not is_usable(prefs):
        raise ValueError("Choose a place, a work mode, or a role so the default is usable.")
    name = str(payload.get("name") or DEFAULT_NAME).strip()
    name = re.sub(r"[\r\n\t]+", " ", name)[:MAX_NAME].strip() or DEFAULT_NAME
    filters = prefs_to_filters(prefs)
    scope = _scope(user_id)
    current = list_store(scope, path)
    kept = []
    for item in current.get("presets") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("id") or "") == ONBOARD_ID:
            continue
        if str(item.get("name") or "").strip().lower() == name.lower():
            continue
        kept.append(item)
    kept.append({"id": ONBOARD_ID, "name": name, "family": "open", "filters": filters})
    default_id = ONBOARD_ID if as_default else ""
    replace_store(scope, {"presets": kept, "default_id": default_id}, path)
    _save_row(user_id, "complete", prefs, name, path)
    return _state(user_id, path)
