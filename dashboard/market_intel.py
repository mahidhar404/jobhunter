"""Market intel from the local jobs DB (read-only, no network, no JD bodies).

Powers ``GET /api/market/intel`` and the ``/market`` page:

* **Map bubbles** - open roles per US metro (static city/alias table; no
  geocoding service, no outbound calls). Honest ``coverage`` reports how many
  rows could be placed on the map vs remote / US-wide / unknown.
* **Trends** - rolling 7d vs prior 7d "surfaced" volume by role family, rising
  title terms, newly-active companies, source yield, salary medians.
* **Hyper-stats** - freshness, remote share, seniority mix, per-source open
  yield, your own delete-rate by family (preference signal).
* **Adjust** - advisory, evidence-backed suggestions. It never writes config.
* **Brief** - auto-generated "news" lines from our own data. External news is
  deliberately OFF (outbound needs Yogesh's approval); see ``news.external``.

Only reads ``jobs`` columns that are not PII: company/title/location/status/
source/dates/salary. Never opens ``payload_json`` or resumes.
"""

from __future__ import annotations

import os
import re
import sqlite3
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("JOB_HUNTER_JOBS_DB") or REPO_ROOT / "data" / "jobs.db")
ET = ZoneInfo("America/New_York")
CACHE_TTL_S = 300.0
OPEN_STATUSES = ("discovered",)
EXCLUDED_TREND_SOURCES = frozenset({"recovered"})  # backfills distort volume trends

# name, lat, lng, aliases (regex alternation, matched on lower-cased location)
METROS: tuple[tuple[str, float, float, str], ...] = (
    ("New York", 40.71, -74.01, r"new york|nyc|manhattan|brooklyn|queens|bronx|grand central|jersey city|newark|hoboken|stamford|white plains"),
    ("San Francisco", 37.77, -122.42, r"san francisco|south san francisco|oakland|berkeley|bay area|san mateo|emeryville|daly city"),
    ("San Jose / Silicon Valley", 37.34, -121.89, r"san jose|mountain view|sunnyvale|santa clara|palo alto|menlo park|cupertino|redwood city|fremont|milpitas|los gatos|campbell"),
    ("Seattle", 47.61, -122.33, r"seattle|bellevue|redmond|kirkland|king county|renton|tacoma"),
    ("Los Angeles", 34.05, -118.24, r"los angeles|santa monica|culver city|el segundo|pasadena|burbank|irvine|long beach|anaheim|orange county"),
    ("San Diego", 32.72, -117.16, r"san diego|la jolla|carlsbad"),
    ("Sacramento", 38.58, -121.49, r"sacramento|folsom"),
    ("Portland", 45.52, -122.68, r"portland|hillsboro|beaverton"),
    ("Las Vegas", 36.17, -115.14, r"las vegas|henderson"),
    ("Phoenix", 33.45, -112.07, r"phoenix|scottsdale|tempe|chandler|mesa|gilbert"),
    ("Salt Lake City", 40.76, -111.89, r"salt lake|lehi|draper|provo|orem"),
    ("Denver", 39.74, -104.99, r"denver|boulder|aurora, co|broomfield|littleton"),
    ("Austin", 30.27, -97.74, r"austin|round rock|travis county"),
    ("Dallas", 32.78, -96.80, r"dallas|plano|irving|frisco|fort worth|richardson|addison|collin county"),
    ("Houston", 29.76, -95.37, r"houston|the woodlands|sugar land|harris county"),
    ("Kansas City", 39.10, -94.58, r"kansas city|overland park"),
    ("St. Louis", 38.63, -90.20, r"st\.? louis"),
    ("Minneapolis", 44.98, -93.27, r"minneapolis|st\.? paul|bloomington, mn|eden prairie|minnetonka"),
    ("Chicago", 41.88, -87.63, r"chicago|cook county|naperville|schaumburg|oak brook|evanston"),
    ("Milwaukee", 43.04, -87.91, r"milwaukee"),
    ("Detroit", 42.33, -83.05, r"detroit|ann arbor|dearborn|troy, mi|southfield|auburn hills"),
    ("Indianapolis", 39.77, -86.16, r"indianapolis"),
    ("Columbus", 39.96, -83.00, r"columbus"),
    ("Cleveland", 41.50, -81.69, r"cleveland"),
    ("Cincinnati", 39.10, -84.51, r"cincinnati"),
    ("Pittsburgh", 40.44, -79.99, r"pittsburgh"),
    ("Nashville", 36.16, -86.78, r"nashville|franklin, tn|brentwood, tn"),
    ("Atlanta", 33.75, -84.39, r"atlanta|alpharetta|fulton county|marietta|dunwoody"),
    ("Charlotte", 35.23, -80.84, r"charlotte|mecklenburg"),
    ("Raleigh-Durham", 35.78, -78.64, r"raleigh|durham|cary|research triangle|morrisville|chapel hill"),
    ("Washington DC", 38.91, -77.04, r"washington, dc|washington dc|arlington|reston|mclean|tysons|bethesda|chantilly|herndon|alexandria|fairfax|mclean|rockville|ashburn"),
    ("Baltimore", 39.29, -76.61, r"baltimore|columbia, md"),
    ("Richmond", 37.54, -77.44, r"richmond"),
    ("Philadelphia", 39.95, -75.17, r"philadelphia|king of prussia|conshohocken|wilmington, de"),
    ("Boston", 42.36, -71.06, r"boston|cambridge|waltham|somerville|burlington, ma|lexington, ma|middlesex|suffolk county|worcester"),
    ("Miami", 25.76, -80.19, r"miami|fort lauderdale|boca raton|west palm"),
    ("Tampa", 27.95, -82.46, r"tampa|st\.? petersburg|clearwater"),
    ("Orlando", 28.54, -81.38, r"orlando"),
    ("Jacksonville", 30.33, -81.66, r"jacksonville"),
)
_METRO_RES = [(n, la, lo, re.compile(r"\b(?:" + a + r")\b")) for n, la, lo, a in METROS]

STATES: dict[str, tuple[str, float, float]] = {
    "AL": ("Alabama", 32.8, -86.8), "AK": ("Alaska", 64.2, -149.5), "AZ": ("Arizona", 34.2, -111.6),
    "AR": ("Arkansas", 34.9, -92.4), "CA": ("California", 37.2, -119.7), "CO": ("Colorado", 39.0, -105.5),
    "CT": ("Connecticut", 41.6, -72.7), "DE": ("Delaware", 39.0, -75.5), "FL": ("Florida", 28.6, -82.4),
    "GA": ("Georgia", 32.7, -83.4), "HI": ("Hawaii", 20.8, -156.3), "ID": ("Idaho", 44.4, -114.6),
    "IL": ("Illinois", 40.0, -89.2), "IN": ("Indiana", 39.9, -86.3), "IA": ("Iowa", 42.1, -93.5),
    "KS": ("Kansas", 38.5, -98.4), "KY": ("Kentucky", 37.5, -85.3), "LA": ("Louisiana", 31.1, -92.0),
    "ME": ("Maine", 45.3, -69.2), "MD": ("Maryland", 39.0, -76.8), "MA": ("Massachusetts", 42.3, -71.8),
    "MI": ("Michigan", 44.3, -85.4), "MN": ("Minnesota", 46.3, -94.3), "MS": ("Mississippi", 32.7, -89.7),
    "MO": ("Missouri", 38.4, -92.5), "MT": ("Montana", 47.0, -109.6), "NE": ("Nebraska", 41.5, -99.8),
    "NV": ("Nevada", 39.3, -116.6), "NH": ("New Hampshire", 43.7, -71.6), "NJ": ("New Jersey", 40.1, -74.7),
    "NM": ("New Mexico", 34.4, -106.1), "NY": ("New York", 42.9, -75.5), "NC": ("North Carolina", 35.6, -79.4),
    "ND": ("North Dakota", 47.5, -100.5), "OH": ("Ohio", 40.3, -82.8), "OK": ("Oklahoma", 35.6, -97.5),
    "OR": ("Oregon", 43.9, -120.6), "PA": ("Pennsylvania", 40.9, -77.8), "RI": ("Rhode Island", 41.7, -71.5),
    "SC": ("South Carolina", 33.9, -80.9), "SD": ("South Dakota", 44.4, -100.2), "TN": ("Tennessee", 35.8, -86.3),
    "TX": ("Texas", 31.5, -99.3), "UT": ("Utah", 39.3, -111.7), "VT": ("Vermont", 44.0, -72.7),
    "VA": ("Virginia", 37.5, -78.8), "WA": ("Washington", 47.4, -120.5), "WV": ("West Virginia", 38.6, -80.6),
    "WI": ("Wisconsin", 44.6, -89.9), "WY": ("Wyoming", 43.0, -107.5), "DC": ("District of Columbia", 38.9, -77.0),
}
_STATE_NAME_TO_CODE = {v[0].lower(): k for k, v in STATES.items()}
_STATE_CODE_RE = re.compile(r",\s*([A-Z]{2})\b(?!\w)")
_STATE_NAME_RE = re.compile(
    r"\b(" + "|".join(sorted((re.escape(n) for n in _STATE_NAME_TO_CODE), key=len, reverse=True)) + r")\b"
)
# "KA, IN" is Karnataka, India - NOT Indiana. Region code + country code => non-US.
_NON_US_REGION_RE = re.compile(
    r"(?:^|,\s*)(?:KA|MH|TS|TN|HR|DL|UP|GJ|WB|RJ|KL|PB|AP|MP|OD|ON|BC|QC|AB|MB|NS|NSW|VIC|QLD)\s*,\s*"
    r"(?:IN|CA|GB|UK|AU|DE)\s*$",
    re.IGNORECASE,
)
_NON_US_COUNTRY_RE = re.compile(
    r"\b(india|canada|united kingdom|england|scotland|germany|bundesweit|france|ireland|australia|singapore|"
    r"netherlands|poland|brazil|(?<!new )mexico|china|japan|israel|spain|philippines|romania|ukraine|luxembourg|cyprus|"
    r"switzerland|sweden|portugal|italy)\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(r"remote|work from home|anywhere|hybrid remote", re.I)
_USWIDE_RE = re.compile(r"^\s*(us|usa|u\.s\.a?\.?|united states(?: of america)?|america|nationwide)\s*$", re.I)

FAMILIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Research / Applied Science", re.compile(r"research (scientist|engineer)|applied scien|research scien", re.I)),
    ("Data Scientist", re.compile(r"data scien", re.I)),
    ("ML Engineer", re.compile(r"machine learning|\bml\b|mlops|ml engineer", re.I)),
    ("AI / LLM Engineer", re.compile(r"\bai\b|\bllm|generative|genai|artificial intel|\bnlp\b|deep learning|computer vision|prompt", re.I)),
    ("Data Engineer", re.compile(r"data engineer|\betl\b|analytics engineer|data platform|data pipeline|big data|dataops", re.I)),
    ("Data / BI Analyst", re.compile(r"analyst|analytics|business intelligence|\bbi\b", re.I)),
)
SENIORITY: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Intern / New grad", re.compile(r"intern\b|internship|new grad|graduate|entry[- ]level|junior|\bjr\b|apprentice", re.I)),
    ("Director+", re.compile(r"director|\bvp\b|vice president|head of|chief", re.I)),
    ("Manager", re.compile(r"manager|\bmgr\b", re.I)),
    ("Principal / Staff", re.compile(r"principal|staff|distinguished|fellow", re.I)),
    ("Senior / Lead", re.compile(r"senior|\bsr\b|\blead\b", re.I)),
)
_STOP = frozenset(
    "and the for with our you your all new job full time part remote hybrid onsite site team group inc llc corp "
    "ltd company senior sr junior jr lead staff principal level ii iii iv usa united states north america "
    "engineer engineering scientist science data analyst analytics developer manager specialist associate "
    "intern internship contract temporary position role opportunity location experiences experience "
    "consulting open opportunities program technical solutions services systems based work home office "
    "city area region process physical generation".split()
)
_TOKEN_RE = re.compile(r"[a-z][a-z+#\.]{2,}")

_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None


# --------------------------------------------------------------------------- pure helpers


def place_location(raw: str | None) -> dict[str, Any]:
    """Classify a free-text location. Returns {kind, key, name, lat, lng}.

    kind: metro | state | remote | us | unknown
    """
    text = (raw or "").strip()
    if not text:
        return {"kind": "unknown", "key": "unknown", "name": "Unknown"}
    if _USWIDE_RE.match(text):
        return {"kind": "us", "key": "us", "name": "US-wide"}
    low = text.lower()
    if _NON_US_REGION_RE.search(text) or (
        _NON_US_COUNTRY_RE.search(low) and "united states" not in low and "usa" not in low
    ):
        return {"kind": "international", "key": "international", "name": "Non-US"}
    if _REMOTE_RE.search(low):
        return {"kind": "remote", "key": "remote", "name": "Remote"}
    for name, lat, lng, rx in _METRO_RES:
        if rx.search(low):
            return {"kind": "metro", "key": f"metro:{name}", "name": name, "lat": lat, "lng": lng}
    code = None
    m = _STATE_CODE_RE.search(text)
    if m and m.group(1) in STATES:
        code = m.group(1)
    else:
        m2 = _STATE_NAME_RE.search(low)
        if m2:
            code = _STATE_NAME_TO_CODE.get(m2.group(1))
    if code:
        name, lat, lng = STATES[code]
        return {"kind": "state", "key": f"state:{code}", "name": name, "lat": lat, "lng": lng, "state": code}
    if "united states" in low or low.endswith(", us") or low.endswith(", usa"):
        return {"kind": "us", "key": "us", "name": "US-wide"}
    return {"kind": "unknown", "key": "unknown", "name": "Unknown"}


def title_family(title: str | None) -> str:
    t = title or ""
    for name, rx in FAMILIES:
        if rx.search(t):
            return name
    return "Other"


def title_seniority(title: str | None) -> str:
    t = title or ""
    for name, rx in SENIORITY:
        if rx.search(t):
            return name
    return "Mid / unspecified"


def title_tokens(title: str | None) -> list[str]:
    return [w for w in _TOKEN_RE.findall((title or "").lower()) if w not in _STOP]


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_day(value: Any) -> datetime | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return datetime.fromisoformat(value[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values)) if values else None


def _delta_pct(cur: int, prev: int) -> float | None:
    if prev <= 0:
        return None
    return round(100.0 * (cur - prev) / prev, 1)


def _confidence(n: int) -> str:
    return "high" if n >= 100 else "medium" if n >= 30 else "low"


# --------------------------------------------------------------------------- data load


def _connect_ro(path: Path) -> sqlite3.Connection:
    uri = "file:" + str(path).replace("\\", "/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=8)
    conn.row_factory = sqlite3.Row
    return conn


_COLUMNS = (
    "id, company, title, status, location, source, date_posted, created_at, "
    "salary_min, salary_max, salary_min_fallback, salary_max_fallback"
)


def load_rows(path: Path | None = None) -> list[dict[str, Any]]:
    p = path or DB_PATH
    if not p.is_file():
        return []
    conn = _connect_ro(p)
    try:
        cur = conn.execute(f"SELECT {_COLUMNS} FROM jobs")
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# --------------------------------------------------------------------------- compute


def compute(rows: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    w7, w14, w28 = now - timedelta(days=7), now - timedelta(days=14), now - timedelta(days=28)

    total = len(rows)
    open_rows = [r for r in rows if r.get("status") in OPEN_STATUSES]
    status_counts = Counter(str(r.get("status") or "") for r in rows)

    # ---- bubbles (open roles) -------------------------------------------------
    placed: dict[str, dict[str, Any]] = {}
    loc_kind = Counter()
    for r in rows:
        r["_loc"] = place_location(r.get("location"))
        r["_fam"] = title_family(r.get("title"))
        r["_ts"] = _parse_ts(r.get("created_at"))
    for r in open_rows:
        loc = r["_loc"]
        loc_kind[loc["kind"]] += 1
        if loc["kind"] not in ("metro", "state"):
            continue
        b = placed.setdefault(
            loc["key"],
            {"key": loc["key"], "name": loc["name"], "kind": loc["kind"], "lat": loc["lat"], "lng": loc["lng"],
             "open": 0, "new_7d": 0, "new_prev_7d": 0, "fams": Counter(), "salary": [], "companies": Counter(), "new_companies": Counter()},
        )
        b["open"] += 1
        b["fams"][r["_fam"]] += 1
        b["companies"][str(r.get("company") or "")] += 1
        ts = r["_ts"]
        if ts and ts >= w7:
            b["new_7d"] += 1
            b["new_companies"][str(r.get("company") or "")] += 1
        elif ts and ts >= w14:
            b["new_prev_7d"] += 1
        lo, hi = r.get("salary_min"), r.get("salary_max")
        if isinstance(lo, (int, float)) and lo > 0:
            b["salary"].append((lo + (hi if isinstance(hi, (int, float)) and hi > 0 else lo)) / 2)
    bubbles = []
    for b in placed.values():
        top_fam = b["fams"].most_common(1)[0] if b["fams"] else ("-", 0)
        top_new = b["new_companies"].most_common(1)[0][1] if b["new_companies"] else 0
        # Burst = one employer (or a one-off ingest) explains most of the week's new roles.
        burst = b["new_7d"] >= 20 and (top_new / b["new_7d"] >= 0.5 or (b["new_7d"] / max(1, b["open"]) > 0.85 and b["new_prev_7d"] < 0.25 * b["new_7d"]))
        bubbles.append(
            {
                "key": b["key"], "name": b["name"], "kind": b["kind"], "lat": b["lat"], "lng": b["lng"],
                "open": b["open"], "new_7d": b["new_7d"], "new_prev_7d": b["new_prev_7d"],
                "delta_7d_pct": _delta_pct(b["new_7d"], b["new_prev_7d"]),
                "top_family": top_fam[0], "top_family_n": top_fam[1],
                "top_companies": [c for c, _ in b["companies"].most_common(3) if c],
                "median_salary_mid": _median(b["salary"]), "salary_n": len(b["salary"]),
                "confidence": _confidence(b["open"]),
                "burst": bool(burst),
            }
        )
    bubbles.sort(key=lambda x: -x["open"])
    n_open = len(open_rows)
    coverage = {
        "open_total": n_open,
        "mapped_metro": sum(1 for r in open_rows if r["_loc"]["kind"] == "metro"),
        "mapped_state": sum(1 for r in open_rows if r["_loc"]["kind"] == "state"),
        "remote": loc_kind["remote"],
        "us_wide": loc_kind["us"],
        "international": loc_kind["international"],
        "unknown": loc_kind["unknown"],
    }
    coverage["mapped_pct"] = round(100.0 * (coverage["mapped_metro"] + coverage["mapped_state"]) / n_open, 1) if n_open else None

    # ---- trends (surfaced volume; backfill sources excluded) ------------------
    trend_rows = [r for r in rows if r.get("source") not in EXCLUDED_TREND_SOURCES and r["_ts"]]
    fam_cur, fam_prev = Counter(), Counter()
    comp_cur, comp_prev = Counter(), Counter()
    tok_recent, tok_base = Counter(), Counter()
    tok_comp: dict[str, set[str]] = defaultdict(set)
    daily: Counter[str] = Counter()
    for r in trend_rows:
        ts = r["_ts"]
        day = ts.astimezone(ET).strftime("%Y-%m-%d")
        if ts >= now - timedelta(days=30):
            daily[day] += 1
        if ts >= w7:
            fam_cur[r["_fam"]] += 1
            comp_cur[str(r.get("company") or "")] += 1
            for _t in set(title_tokens(r.get("title"))):
                tok_recent[_t] += 1
                tok_comp[_t].add(str(r.get("company") or ""))
        elif ts >= w14:
            fam_prev[r["_fam"]] += 1
            comp_prev[str(r.get("company") or "")] += 1
        if w28 <= ts < w7:
            tok_base.update(set(title_tokens(r.get("title"))))
    fam_open = Counter(r["_fam"] for r in open_rows)
    fam_deleted = Counter(r["_fam"] for r in rows if r.get("status") == "deleted")
    fam_all = Counter(r["_fam"] for r in rows)
    families = []
    for fam in sorted(set(fam_cur) | set(fam_prev) | set(fam_open) | set(fam_all)):
        d = _delta_pct(fam_cur[fam], fam_prev[fam])
        fam_sal = [
            (r["salary_min"] + (r["salary_max"] if (r.get("salary_max") or 0) > 0 else r["salary_min"])) / 2
            for r in open_rows if r["_fam"] == fam and isinstance(r.get("salary_min"), (int, float)) and r["salary_min"] > 0
        ]
        families.append(
            {
                "family": fam, "open": fam_open[fam], "new_7d": fam_cur[fam], "new_prev_7d": fam_prev[fam],
                "delta_7d_pct": d, "median_salary_mid": _median(fam_sal), "salary_n": len(fam_sal),
                "deleted": fam_deleted[fam], "total_seen": fam_all[fam],
                "delete_rate_pct": _delta_free_pct(fam_deleted[fam], fam_all[fam]),
                "confidence": _confidence(max(fam_cur[fam], fam_prev[fam])),
            }
        )
    families.sort(key=lambda f: -f["open"])

    rising = []
    n_recent = sum(1 for r in trend_rows if r["_ts"] >= w7) or 1
    n_base = sum(1 for r in trend_rows if w28 <= r["_ts"] < w7) or 1
    for tok, c in tok_recent.items():
        if c < 15 or len(tok_comp[tok]) < 4:  # >=4 distinct employers, not one company spamming
            continue
        base_rate = (tok_base[tok] + 1) / n_base
        lift = (c / n_recent) / base_rate
        rising.append({"term": tok, "recent_7d": c, "baseline_21d": tok_base[tok], "lift": round(lift, 2)})
    rising.sort(key=lambda x: -x["lift"])
    rising = [x for x in rising if x["lift"] >= 1.4][:12]

    newly_active = sorted(
        (
            {"company": c, "new_7d": n, "prev_7d": comp_prev[c]}
            for c, n in comp_cur.items()
            if c and n >= 5 and comp_prev[c] == 0
        ),
        key=lambda x: -x["new_7d"],
    )[:10]
    top_hiring = [
        {"company": c, "new_7d": n, "prev_7d": comp_prev[c], "delta_7d_pct": _delta_pct(n, comp_prev[c])}
        for c, n in comp_cur.most_common(10) if c
    ]
    days_sorted = sorted(daily)[-30:]
    series = [{"day": d, "surfaced": daily[d]} for d in days_sorted]

    # ---- hyper-stats ----------------------------------------------------------
    src_total, src_open = Counter(), Counter()
    for r in rows:
        s = str(r.get("source") or "unknown")
        src_total[s] += 1
        if r.get("status") in OPEN_STATUSES:
            src_open[s] += 1
    sources = [
        {"source": s, "total": n, "open": src_open[s], "open_yield_pct": _delta_free_pct(src_open[s], n),
         "confidence": _confidence(n)}
        for s, n in src_total.most_common(14)
    ]
    posted_ages = []
    for r in open_rows:
        d = _parse_day(r.get("date_posted"))
        if d:
            posted_ages.append(max(0, (now - d).days))
    fresh = {
        "open_with_posted_date": len(posted_ages),
        "median_age_days": _median([float(x) for x in posted_ages]),
        "pct_posted_7d": _delta_free_pct(sum(1 for a in posted_ages if a <= 7), len(posted_ages)),
        "pct_older_30d": _delta_free_pct(sum(1 for a in posted_ages if a > 30), len(posted_ages)),
    }
    seniority = Counter(title_seniority(r.get("title")) for r in open_rows)
    sal_open = [
        (r["salary_min"] + (r["salary_max"] if (r.get("salary_max") or 0) > 0 else r["salary_min"])) / 2
        for r in open_rows if isinstance(r.get("salary_min"), (int, float)) and r["salary_min"] > 0
    ]
    hyper = {
        "totals": {"rows": total, "open": n_open, "applied": status_counts.get("applied", 0),
                   "deleted": status_counts.get("deleted", 0)},
        "remote_share_pct": _delta_free_pct(loc_kind["remote"], n_open),
        "salary": {"open_with_salary": len(sal_open), "coverage_pct": _delta_free_pct(len(sal_open), n_open),
                   "median_mid": _median(sal_open),
                   "p25_mid": round(statistics.quantiles(sal_open, n=4)[0]) if len(sal_open) >= 8 else None,
                   "p75_mid": round(statistics.quantiles(sal_open, n=4)[2]) if len(sal_open) >= 8 else None},
        "freshness": fresh,
        "seniority": [{"level": k, "open": v, "pct": _delta_free_pct(v, n_open)} for k, v in seniority.most_common()],
        "sources": sources,
    }

    # ---- adjust (advisory) ----------------------------------------------------
    adjust: list[dict[str, Any]] = []
    for f in families:
        n7 = f["new_7d"]
        if f["family"] != "Other" and f["delta_7d_pct"] is not None and max(n7, f["new_prev_7d"]) >= 30:
            if f["delta_7d_pct"] >= 25:
                adjust.append({"kind": "boost_family", "severity": "info", "confidence": f["confidence"],
                               "title": f"{f['family']} surfacing +{f['delta_7d_pct']}% WoW",
                               "evidence": f"{n7} new this 7d vs {f['new_prev_7d']} prior; {f['open']} open now.",
                               "action": "Prioritise this family in tailoring/fill queue; keep discovery filters as-is."})
            elif f["delta_7d_pct"] <= -25:
                adjust.append({"kind": "cooling_family", "severity": "info", "confidence": f["confidence"],
                               "title": f"{f['family']} cooling {f['delta_7d_pct']}% WoW",
                               "evidence": f"{n7} new this 7d vs {f['new_prev_7d']} prior.",
                               "action": "Check source health before assuming market cooling (ingest drop vs real)."})
        if f["total_seen"] >= 200 and (f["delete_rate_pct"] or 0) >= 90 and f["family"] != "Other":
            adjust.append({"kind": "tighten_filter", "severity": "warn", "confidence": _confidence(f["total_seen"]),
                           "title": f"You delete {f['delete_rate_pct']}% of '{f['family']}' rows",
                           "evidence": f"{f['deleted']}/{f['total_seen']} deleted (bulk prunes may inflate).",
                           "action": "Review negative keywords / scoring for this family; do not auto-change."})
    calm = [b for b in bubbles if not b["burst"]]
    if calm:
        top = calm[0]
        adjust.append({"kind": "focus_metro", "severity": "info", "confidence": top["confidence"],
                       "title": f"Densest metro: {top['name']} ({top['open']} open, {top['new_7d']} new 7d)",
                       "evidence": f"Top family {top['top_family']} ({top['top_family_n']}).",
                       "action": "Use as default location prior for tailoring; verify against your relocation limits."})
    for s in sources:
        if s["total"] >= 300 and (s["open_yield_pct"] or 0) < 15:
            adjust.append({"kind": "low_yield_source", "severity": "warn", "confidence": s["confidence"],
                           "title": f"Source '{s['source']}' open-yield {s['open_yield_pct']}%",
                           "evidence": f"{s['open']} open of {s['total']} ingested.",
                           "action": "Consider tighter pre-filter or lower poll cadence for this source."})
    sal_cov = hyper["salary"]["coverage_pct"]
    if sal_cov is not None and sal_cov < 60:
        adjust.append({"kind": "data_quality", "severity": "info", "confidence": "high",
                       "title": f"Only {sal_cov}% of open roles carry salary",
                       "evidence": f"{len(sal_open)}/{n_open}. Salary medians are biased to disclosing employers.",
                       "action": "Treat pay stats as directional; do not filter on salary alone."})
    last24 = sum(1 for r in trend_rows if r["_ts"] >= now - timedelta(hours=24))
    avg7 = sum(1 for r in trend_rows if r["_ts"] >= w7) / 7.0
    if avg7 and last24 < 0.5 * avg7:
        adjust.append({"kind": "pipeline_health", "severity": "warn", "confidence": "high",
                       "title": "Ingest last 24h is under half the 7d average",
                       "evidence": f"{last24} vs {avg7:.0f}/day avg.",
                       "action": "Check poll status before reading trends; a dip may be discovery, not market."})

    # ---- brief (internal "news") ---------------------------------------------
    brief: list[dict[str, str]] = []
    movers = [f for f in families if f["delta_7d_pct"] is not None and f["family"] != "Other" and max(f["new_7d"], f["new_prev_7d"]) >= 30]
    if movers:
        up = max(movers, key=lambda f: f["delta_7d_pct"])
        brief.append({"tag": "TREND", "text": f"{up['family']} is the biggest surfaced mover: {up['new_7d']} new in 7d ({up['delta_7d_pct']:+.0f}% WoW)."})
    if newly_active:
        na = newly_active[0]
        brief.append({"tag": "COMPANY", "text": f"{na['company']} newly active: {na['new_7d']} postings this week, none the week before."})
    if top_hiring:
        brief.append({"tag": "HIRING", "text": f"Most active employer this week: {top_hiring[0]['company']} ({top_hiring[0]['new_7d']} postings)."})
    if bubbles and any(not b["burst"] for b in bubbles):
        hot = max((b for b in bubbles if not b["burst"]), key=lambda b: b["new_7d"], default=None)
        brief.append({"tag": "MAP", "text": f"Hottest metro by new roles: {hot['name']} ({hot['new_7d']} new in 7d, {hot['open']} open)."})
    if rising:
        brief.append({"tag": "TERMS", "text": "Rising title terms: " + ", ".join(f"{x['term']} (x{x['lift']})" for x in rising[:5]) + "."})
    if hyper["salary"]["median_mid"]:
        brief.append({"tag": "PAY", "text": f"Median disclosed pay midpoint ${hyper['salary']['median_mid']:,} across {hyper['salary']['open_with_salary']} open roles ({sal_cov}% disclose)."})

    return {
        "ok": True,
        "generated_at": now.astimezone(ET).isoformat(timespec="seconds"),
        "db": DB_PATH.name,
        "windows": {"recent": "last 7d", "prior": "7d before that", "basis": "created_at (surfaced by our pipeline), excl. backfill sources"},
        "coverage": coverage,
        "bubbles": bubbles,
        "families": families,
        "trends": {"daily": series, "rising_terms": rising, "newly_active_companies": newly_active, "top_hiring": top_hiring},
        "hyper": hyper,
        "adjust": adjust,
        "news": {"internal_brief": brief, "external": {"enabled": False,
                 "reason": "Outbound fetch needs Yogesh approval; no external news is pulled."}},
        "caveats": [
            "Volume trends measure what OUR discovery surfaced, not the whole market.",
            "Locations are placed via a static metro/state table (no geocoder); see coverage.",
            "Titles only - no JD text is read. Family/seniority are regex heuristics.",
            "Delete-rate mixes real rejection with bulk prunes.",
        ],
    }


def _delta_free_pct(num: int, den: int) -> float | None:
    return round(100.0 * num / den, 1) if den else None


def build_payload(path: Path | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    t0 = time.time()
    try:
        rows = load_rows(path)
    except sqlite3.Error as exc:
        return {"ok": False, "error": f"db_unavailable:{type(exc).__name__}"}
    if not rows:
        return {"ok": False, "error": "no_rows"}
    out = compute(rows, now=now)
    out["scan_ms"] = int((time.time() - t0) * 1000)
    return out


def cached_payload(*, force: bool = False) -> dict[str, Any]:
    global _cache
    now = time.time()
    with _lock:
        if _cache and not force and now - _cache[0] < CACHE_TTL_S:
            return _cache[1]
    payload = build_payload()
    if payload.get("ok"):
        with _lock:
            _cache = (now, payload)
    return payload


if __name__ == "__main__":
    import json

    print(json.dumps(build_payload(), indent=2, default=str)[:12000])
