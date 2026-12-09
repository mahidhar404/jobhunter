"""Interactive, LLM-free market aggregates over the prepared jobs pool.

Powers ``GET /api/market/explore`` (filter chips → map bubbles + every panel)
and the CSV exports. Pure functions: no network, no LLM, no profile / resume /
listing reads, no writes. Every number is a count, share, median or regex hit
over ``jobs.db`` metadata that ``market_stats.prepare_jobs`` already derived.

Faceted-search semantics (like a shop sidebar): a facet's chip counts ignore
that facet's *own* selection but respect every other filter, so a chip count is
"how many jobs you would have if you also picked this".

Honesty contract (same as ``market_stats``): each block carries its denominator;
unknown stays an explicit bucket; trends are labelled directional and need
sample floors; salary is annual-USD midpoint only with implausible values
excluded *and counted*; freshness is date-granular (``date_posted`` is a date).
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

import market_stats as ms
from market_stats import _pct, _quantile

MAX_VALUES = 12
MAX_LEN = 80
MAX_Q = 80
MULTI = ("family", "seniority", "mode", "ats", "source", "sal", "skill", "company")
SINGLE = ("city", "state", "fresh", "q")
FACET_DIMS = ("family", "seniority", "mode", "ats", "source", "sal", "fresh", "skill")
ALL_DIMS = MULTI + SINGLE
SAL_NONE = "undisclosed"
SAL_BANDS: tuple[tuple[str, float, float], ...] = (
    ("<50k", 0, 50_000),
    ("50-75k", 50_000, 75_000),
    ("75-100k", 75_000, 100_000),
    ("100-125k", 100_000, 125_000),
    ("125-150k", 125_000, 150_000),
    ("150-175k", 150_000, 175_000),
    ("175-200k", 175_000, 200_000),
    ("200-250k", 200_000, 250_000),
    ("250-300k", 250_000, 300_000),
    ("300k+", 300_000, float("inf")),
)
SAL_LABELS = tuple(b[0] for b in SAL_BANDS)
FRESH = (("24h", 1), ("7d", 7), ("30d", 30))
FRESH_LABELS = tuple(f[0] for f in FRESH)
MODE_ORDER = ("remote", "hybrid", "onsite", "unknown")
FACET_LIMITS = {"family": 12, "seniority": 12, "mode": 4, "ats": 14, "source": 12, "sal": 11, "fresh": 3, "skill": 24}
MEMO_MAX = 32
EXPORT_JOBS_MAX = 20_000


# ----------------------------------------------------------------- filter parse
def _clean(value: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", value or "").strip()[:MAX_LEN]


def _multi(raw: list[str]) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        for part in str(item).split("|"):
            part = _clean(part)
            if part and part not in out:
                out.append(part)
            if len(out) >= MAX_VALUES:
                return out
    return out


def parse_filters(qs: dict[str, list[str]] | None) -> dict[str, Any]:
    """Sanitised filter dict from a parsed query string (unknown keys ignored)."""
    qs = qs or {}
    f: dict[str, Any] = {k: _multi(qs.get(k, [])) for k in MULTI}
    f["sal"] = [v for v in f["sal"] if v in SAL_LABELS or v == SAL_NONE]
    for k in ("city", "state"):
        f[k] = _clean((qs.get(k) or [""])[0])
    fresh = _clean((qs.get("fresh") or [""])[0])
    f["fresh"] = fresh if fresh in FRESH_LABELS else ""
    f["q"] = re.sub(r"\s+", " ", _clean((qs.get("q") or [""])[0]))[:MAX_Q].lower()
    mode = _clean((qs.get("skill_mode") or ["all"])[0]).lower()
    f["skill_mode"] = mode if mode in ("all", "any") else "all"
    return f


def active_dims(f: dict[str, Any]) -> list[str]:
    return [d for d in ALL_DIMS if f.get(d)]


def filters_key(f: dict[str, Any]) -> tuple:
    return tuple((d, tuple(f[d]) if isinstance(f[d], list) else f[d]) for d in ALL_DIMS) + (("skill_mode", f.get("skill_mode", "all")),)


# ------------------------------------------------------------------- predicates
def sal_band(mid: float | None) -> str:
    if mid is None:
        return SAL_NONE
    for label, lo, hi in SAL_BANDS:
        if lo <= mid < hi:
            return label
    return SAL_LABELS[-1]


def fresh_labels(job: dict) -> tuple[str, ...]:
    age = job.get("_age")
    if age is None:
        return ()
    return tuple(lab for lab, days in FRESH if age <= days)


def _company(job: dict) -> str:
    return str(job.get("company") or "Unknown").strip() or "Unknown"


def _vals(job: dict, dim: str) -> Iterable[str]:
    if dim == "family":
        return (job["_family"],)
    if dim == "seniority":
        return (job["_seniority"],)
    if dim == "mode":
        return (job["_mode"],)
    if dim == "ats":
        return (job["_ats"],)
    if dim == "source":
        return (job["_source"],)
    if dim == "sal":
        return (sal_band(job["_sal"]),)
    if dim == "fresh":
        return fresh_labels(job)
    if dim == "skill":
        return job["_skills"]
    if dim == "company":
        return (_company(job),)
    return ()


def _ok(job: dict, dim: str, f: dict[str, Any]) -> bool:
    sel = f[dim]
    if dim == "skill":
        have = job["_skills"]
        return all(s in have for s in sel) if f.get("skill_mode") == "all" else any(s in have for s in sel)
    if dim == "fresh":
        return sel in fresh_labels(job)
    if dim == "q":
        hay = f"{job.get('title') or ''} {_company(job)} {job.get('location') or ''}".lower()
        return all(tok in hay for tok in sel.split(" "))
    if dim == "city":
        return any(p["kind"] == "city" and p["label"] == sel for p in ms._places(job))
    if dim == "state":
        return any(p["kind"] in ("city", "state") and p.get("state") == sel for p in ms._places(job))
    return any(v in sel for v in _vals(job, dim))


def _ensure_prepared(pool: list[dict], now: datetime) -> list[dict]:
    if pool and "_family" not in pool[0]:
        return ms.prepare_jobs(pool, now=now)
    return pool


def partition(pool: list[dict], f: dict[str, Any]) -> tuple[list[dict], list[dict], dict[str, Counter]]:
    """(matches, geo_jobs, facet_counters).

    ``geo_jobs`` ignores the city/state selection so the map keeps showing
    context while one place is selected. Facet counters ignore their own dim.
    """
    active = active_dims(f)
    facets: dict[str, Counter] = {d: Counter() for d in FACET_DIMS}
    matches: list[dict] = []
    geo_jobs: list[dict] = []
    place_dims = {"city", "state"}
    for job in pool:
        fails = [d for d in active if not _ok(job, d, f)]
        if not fails:
            matches.append(job)
            geo_jobs.append(job)
        elif all(d in place_dims for d in fails):
            geo_jobs.append(job)
        if len(fails) <= 1:
            only = fails[0] if fails else None
            for d in FACET_DIMS:
                if only is None or only == d:
                    for v in _vals(job, d):
                        facets[d][v] += 1
    return matches, geo_jobs, facets


def _facet_rows(dim: str, counter: Counter, selected: list[str] | str) -> list[dict[str, Any]]:
    sel = [selected] if isinstance(selected, str) and selected else list(selected or [])
    if dim == "sal":
        order = list(SAL_LABELS) + [SAL_NONE]
        rows = [{"value": v, "count": counter.get(v, 0)} for v in order]
    elif dim == "fresh":
        rows = [{"value": v, "count": counter.get(v, 0)} for v in FRESH_LABELS]
    elif dim == "mode":
        rows = [{"value": v, "count": counter.get(v, 0)} for v in MODE_ORDER]
    else:
        limit = FACET_LIMITS.get(dim, 12)
        top = [v for v, _ in counter.most_common(limit)]
        for s in sel:
            if s not in top:
                top.append(s)
        rows = [{"value": v, "count": counter.get(v, 0)} for v in top]
    for r in rows:
        r["selected"] = r["value"] in sel
    return rows


# ------------------------------------------------------------------ aggregates
def _salary_block(M: list[dict]) -> dict[str, Any]:
    n = len(M)
    mids = [j["_sal"] for j in M if j["_sal"] is not None]
    bad = sum(1 for j in M if j["_sal_bad"])
    counts = Counter(sal_band(m) for m in mids)
    by_role: dict[str, list[float]] = defaultdict(list)
    for j in M:
        if j["_sal"] is not None:
            by_role[j["_family"]].append(j["_sal"])
    return {
        "n": n,
        "n_with_salary": len(mids),
        "coverage_pct": _pct(len(mids), n),
        "excluded_implausible": bad,
        "p25": _quantile(mids, 0.25),
        "median": _quantile(mids, 0.5),
        "p75": _quantile(mids, 0.75),
        "hist": [{"band": b, "lo": lo, "hi": None if hi == float("inf") else hi, "count": counts.get(b, 0)} for b, lo, hi in SAL_BANDS],
        "by_role": [
            {"role": r, "n": len(v), "median": round(_quantile(v, 0.5) or 0), "p25": round(_quantile(v, 0.25) or 0), "p75": round(_quantile(v, 0.75) or 0)}
            for r, v in sorted(by_role.items(), key=lambda kv: -len(kv[1]))
            if len(v) >= 5
        ],
        "note": "Annual USD midpoint of posted ranges; hourly / junk rates (<$25k, >$1M) excluded and counted.",
    }


def _mode_block(M: list[dict]) -> dict[str, Any]:
    n = len(M)
    c = Counter(j["_mode"] for j in M)
    basis = Counter(j["_mode_basis"] for j in M if j["_mode"] != "unknown")
    known = n - c.get("unknown", 0)
    return {
        "n": n,
        "rows": [{"name": m, "count": c.get(m, 0), "pct": _pct(c.get(m, 0), n)} for m in MODE_ORDER],
        "known_pct": _pct(known, n),
        "inferred": {"field": basis.get("field", 0), "location_title": basis.get("location/title", 0), "jd_preview": basis.get("jd", 0)},
        "remote_share_of_known_pct": _pct(c.get("remote", 0), known),
        "note": "Field value when stored; otherwise conservative regex over location, title, then JD preview. Unknown stays unknown.",
    }


def _freshness_block(M: list[dict], now: datetime) -> dict[str, Any]:
    n = len(M)
    ages = [j["_age"] for j in M if j["_age"] is not None]
    posted = {lab: sum(1 for a in ages if a <= days) for lab, days in FRESH}
    ing = {"24h": 0, "7d": 0, "30d": 0}
    for j in M:
        dt = j.get("_created")
        if dt is None:
            continue
        hours = (now - dt).total_seconds() / 3600
        if hours <= 24:
            ing["24h"] += 1
        if hours <= 24 * 7:
            ing["7d"] += 1
        if hours <= 24 * 30:
            ing["30d"] += 1
    return {
        "n": n,
        "n_with_posted_date": len(ages),
        "posted_coverage_pct": _pct(len(ages), n),
        "posted": [{"window": lab, "count": posted[lab], "pct": _pct(posted[lab], len(ages))} for lab, _ in FRESH]
        + [{"window": "older", "count": sum(1 for a in ages if a > 30), "pct": _pct(sum(1 for a in ages if a > 30), len(ages))}],
        "ingested": [{"window": lab, "count": ing[lab], "pct": _pct(ing[lab], n)} for lab in FRESH_LABELS],
        "median_posted_age_days": _quantile([float(a) for a in ages], 0.5),
        "note": "date_posted is date-granular, so 24h means posted today or yesterday (ET). 'ingested' uses created_at timestamps.",
    }


def _company_block(M: list[dict], top_n: int = 15) -> dict[str, Any]:
    n = len(M)
    cos = Counter(_company(j) for j in M)
    ranked = cos.most_common(top_n)
    cum = 0
    top = []
    for name, c in ranked:
        cum += c
        top.append({"name": name, "count": c, "pct": _pct(c, n), "cum_pct": _pct(cum, n)})
    top10 = _pct(sum(c for _, c in cos.most_common(10)), n)
    top5 = _pct(sum(c for _, c in cos.most_common(5)), n)
    hhi = round(sum((100.0 * c / n) ** 2 for c in cos.values())) if n else None
    label = None
    if top10 is not None:
        label = "diffuse" if top10 < 25 else "moderate" if top10 < 50 else "concentrated"
    staffing = sum(1 for j in M if j.get("staffing_agency") is True)
    return {
        "n": n,
        "distinct": len(cos),
        "top": top,
        "top1_pct": _pct(ranked[0][1], n) if ranked else None,
        "top5_pct": top5,
        "top10_pct": top10,
        "hhi": hhi,
        "label": label,
        "single_job_companies": sum(1 for c in cos.values() if c == 1),
        "staffing_agency_pct": _pct(staffing, n),
        "note": "Label by top-10 share (<25% diffuse, <50% moderate, else concentrated). HHI = sum of squared % shares (0-10000).",
    }


def _funnel_block(M: list[dict]) -> dict[str, Any]:
    fam: dict[str, Counter] = defaultdict(Counter)
    overall: Counter = Counter()
    for j in M:
        fam[j["_family"]][j["_bucket"]] += 1
        overall[j["_bucket"]] += 1
    n = len(M)
    touched = lambda c: c.get("progress", 0) + c.get("stuck", 0) + c.get("ready", 0) + c.get("applied", 0)  # noqa: E731
    rows = []
    for name, c in sorted(fam.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(c.values())
        rows.append(
            {
                "family": name,
                "total": total,
                "open": c.get("open", 0),
                "progress": c.get("progress", 0),
                "stuck": c.get("stuck", 0),
                "ready": c.get("ready", 0),
                "applied": c.get("applied", 0),
                "touched_pct": _pct(touched(c), total),
                "ready_or_applied_pct": _pct(c.get("ready", 0) + c.get("applied", 0), total),
            }
        )
    return {
        "n": n,
        "rows": rows,
        "stages": [
            {"stage": "Matching jobs", "count": n},
            {"stage": "Touched (progress/stuck/ready/applied)", "count": touched(overall)},
            {"stage": "Ready or applied", "count": overall.get("ready", 0) + overall.get("applied", 0)},
            {"stage": "Applied", "count": overall.get("applied", 0)},
        ],
        "note": "Role family = first-match title regex; stage = dashboard queue bucket (never submits anything).",
    }


def _terms_block(M: list[dict], now: datetime, *, top_n: int = 20, recent_days: int = 7, baseline_days: int = 28,
                 min_docs: int = 30, min_hits: int = 5) -> dict[str, Any]:
    n = len(M)
    uni: Counter = Counter()
    bi: Counter = Counter()
    recent: Counter = Counter()
    base: Counter = Counter()
    r_docs = b_docs = 0
    r_cut = now - timedelta(days=recent_days)
    b_cut = now - timedelta(days=recent_days + baseline_days)
    for j in M:
        toks = j["_terms"]
        u = set(toks)
        uni.update(u)
        bi.update({f"{a} {b}" for a, b in zip(toks, toks[1:])})
        dt = j.get("_created")
        if dt is not None:
            if dt >= r_cut:
                r_docs += 1
                recent.update(u)
            elif dt >= b_cut:
                b_docs += 1
                base.update(u)
    rising: list[dict[str, Any]] = []
    sufficient = r_docs >= min_docs and b_docs >= min_docs
    if sufficient:
        movers = []
        for t in set(recent) | set(base):
            r, b = recent.get(t, 0), base.get(t, 0)
            if r + b < min_hits:
                continue
            delta = r / r_docs - b / b_docs
            movers.append({"term": t, "delta_pp": round(100 * delta, 1), "recent_pct": round(100 * r / r_docs, 1),
                           "baseline_pct": round(100 * b / b_docs, 1), "recent_count": r, "baseline_count": b})
        movers.sort(key=lambda m: -m["delta_pp"])
        rising = [m for m in movers if m["delta_pp"] > 0][:10]
    return {
        "n": n,
        "unigrams": [{"term": t, "count": c, "pct": _pct(c, n)} for t, c in uni.most_common(top_n)],
        "bigrams": [{"term": t, "count": c, "pct": _pct(c, n)} for t, c in bi.most_common(top_n) if c >= 3],
        "rising": rising,
        "trend": {"recent_docs": r_docs, "baseline_docs": b_docs, "min_docs": min_docs, "sufficient": sufficient,
                  "directional": True, "recent_days": recent_days, "baseline_days": baseline_days},
        "note": "Title tokens with level/generic words removed (regex, no model). Rising = share among newly ingested titles, directional only.",
    }


def _ats_block(M: list[dict]) -> dict[str, Any]:
    n = len(M)
    c = Counter(j["_ats"] for j in M)
    return {"n": n, "rows": [{"name": k, "count": v, "pct": _pct(v, n)} for k, v in c.most_common(20)],
            "note": "Classified from the apply-URL host; 'Other' = unrecognised host, 'No URL' = none stored."}


def _kpis(M: list[dict], pool_n: int, geo: dict, salary: dict, mode: dict, fresh: dict, companies: dict) -> dict[str, Any]:
    return {
        "n_match": len(M),
        "n_total": pool_n,
        "match_pct": _pct(len(M), pool_n),
        "median_salary": salary["median"],
        "salary_n": salary["n_with_salary"],
        "remote_share_of_known_pct": mode["remote_share_of_known_pct"],
        "fresh_24h": next((r["count"] for r in fresh["posted"] if r["window"] == "24h"), 0),
        "fresh_7d": next((r["count"] for r in fresh["posted"] if r["window"] == "7d"), 0),
        "fresh_30d": next((r["count"] for r in fresh["posted"] if r["window"] == "30d"), 0),
        "ingested_24h": next((r["count"] for r in fresh["ingested"] if r["window"] == "24h"), 0),
        "distinct_companies": companies["distinct"],
        "top10_company_pct": companies["top10_pct"],
        "city_coverage_pct": geo["city_coverage_pct"],
    }


def build_explore(
    pool: list[dict],
    f: dict[str, Any] | None = None,
    *,
    now: datetime | None = None,
    scope: str = "active",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """All Explorer panels for the jobs matching filters ``f`` (None = no filter)."""
    now = now or datetime.now(timezone.utc)
    f = f if f is not None else parse_filters({})
    pool = _ensure_prepared(pool, now)
    matches, geo_jobs, facet_counts = partition(pool, f)
    geo = ms.build_geo(geo_jobs)
    skills = ms.build_skills(matches, now=now, top_n=30)
    wow = ms.build_skills(matches, now=now, top_n=1, baseline_days=7)["trend"]
    wow["label"] = "last 7d vs previous 7d"
    stats = ms.build_stats(
        matches, now=now, created_all=[str(j.get("created_at") or "") for j in matches], geo=geo, skills=skills
    )
    panels = ms.build_panels(matches, geo, now=now)
    salary = _salary_block(matches)
    mode = _mode_block(matches)
    fresh = _freshness_block(matches, now)
    companies = _company_block(matches)
    return {
        "ok": True,
        "scope": scope,
        "generated_at": generated_at or now.astimezone(ms.STATS_TZ).isoformat(timespec="seconds"),
        "source": "local jobs store (no external APIs, no LLM)",
        "filters": {k: f[k] for k in ALL_DIMS} | {"skill_mode": f.get("skill_mode", "all")},
        "active_filters": active_dims(f),
        "kpis": _kpis(matches, len(pool), geo, salary, mode, fresh, companies),
        "facets": {d: _facet_rows(d, facet_counts[d], f[d]) for d in FACET_DIMS},
        "geo": geo,
        "skills": skills,
        "skills_wow": wow,
        "terms": _terms_block(matches, now),
        "work_mode": mode,
        "freshness": fresh,
        "salary": salary,
        "ats": _ats_block(matches),
        "companies": companies,
        "funnel": _funnel_block(matches),
        "stats": stats,
        "panels": panels,
    }


def cached_explore(
    pool: list[dict],
    memo: dict,
    f: dict[str, Any],
    *,
    now: datetime | None = None,
    scope: str = "active",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """LRU-memoised ``build_explore`` (memo lives on the snapshot cache entry)."""
    lru: OrderedDict = memo.setdefault("explore", OrderedDict())
    key = filters_key(f)
    hit = lru.get(key)
    if hit is not None:
        lru.move_to_end(key)
        return hit
    out = build_explore(pool, f, now=now, scope=scope, generated_at=generated_at)
    lru[key] = out
    while len(lru) > MEMO_MAX:
        lru.popitem(last=False)
    return out


# ------------------------------------------------------------------------ CSV
_CSV_DANGER = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(value, str) and value.startswith(_CSV_DANGER):
        return "'" + value
    return value


def _csv(rows: Iterable[Iterable[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        w.writerow([csv_cell(c) for c in r])
    return buf.getvalue()


def snapshot_csv(result: dict[str, Any]) -> str:
    """Long-format CSV (section,key,count,pct,detail) of an ``explore`` result."""
    rows: list[list[Any]] = [["section", "key", "count", "pct", "detail"]]
    k = result["kpis"]
    rows += [
        ["meta", "scope", result.get("scope"), "", ""],
        ["meta", "generated_at", result.get("generated_at"), "", ""],
        ["meta", "filters", "", "", "; ".join(f"{d}={result['filters'][d]}" for d in result["active_filters"]) or "none"],
        ["kpi", "jobs_matching", k["n_match"], k["match_pct"], f"of {k['n_total']}"],
        ["kpi", "median_salary_usd", k["median_salary"], "", f"n={k['salary_n']}"],
        ["kpi", "posted_24h", k["fresh_24h"], "", ""],
        ["kpi", "posted_7d", k["fresh_7d"], "", ""],
        ["kpi", "posted_30d", k["fresh_30d"], "", ""],
        ["kpi", "ingested_24h", k["ingested_24h"], "", ""],
        ["kpi", "distinct_companies", k["distinct_companies"], k["top10_company_pct"], "pct = top-10 share"],
    ]
    for r in result["skills"]["top"]:
        rows.append(["skill", r["skill"], r["count"], r["pct"], r["category"]])
    for r in result["skills"]["trend"].get("rising", []):
        rows.append(["skill_rising_7v28", r["skill"], r["recent_count"], r["delta_pp"], f"baseline {r['baseline_pct']}% -> recent {r['recent_pct']}%"])
    for r in result["skills_wow"].get("rising", []):
        rows.append(["skill_rising_wow", r["skill"], r["recent_count"], r["delta_pp"], f"prev7d {r['baseline_pct']}% -> last7d {r['recent_pct']}%"])
    for r in result["terms"]["unigrams"]:
        rows.append(["title_term", r["term"], r["count"], r["pct"], ""])
    for r in result["terms"]["bigrams"]:
        rows.append(["title_bigram", r["term"], r["count"], r["pct"], ""])
    for r in result["ats"]["rows"]:
        rows.append(["ats", r["name"], r["count"], r["pct"], ""])
    for r in result["work_mode"]["rows"]:
        rows.append(["work_mode", r["name"], r["count"], r["pct"], ""])
    for r in result["freshness"]["posted"]:
        rows.append(["freshness_posted", r["window"], r["count"], r["pct"], ""])
    for r in result["freshness"]["ingested"]:
        rows.append(["freshness_ingested", r["window"], r["count"], r["pct"], ""])
    for r in result["salary"]["hist"]:
        rows.append(["salary_band", r["band"], r["count"], _pct(r["count"], result["salary"]["n_with_salary"]), "usd annual midpoint"])
    for r in result["companies"]["top"]:
        rows.append(["company", r["name"], r["count"], r["pct"], f"cum {r['cum_pct']}%"])
    for r in result["funnel"]["rows"]:
        rows.append(["role_funnel", r["family"], r["total"], r["touched_pct"],
                     f"open={r['open']} progress={r['progress']} stuck={r['stuck']} ready={r['ready']} applied={r['applied']}"])
    for r in result["geo"]["bubbles"]:
        rows.append(["city", r["label"], r["count"], r["pct"], f"open={r['open']} approx={r['approx_count']} lat={r['lat']} lon={r['lon']}"])
    for r in result["geo"]["states"]:
        rows.append(["state", r["name"], r["count"], "", f"state_level_only={r['state_level_only']}"])
    gj = (result.get("panels") or {}).get("ghost_jobs") or {}
    if gj:
        rows.append(["ghost_jobs", "flagged_total", gj.get("ghost_count"), gj.get("ghost_pct"), f"evaluated={gj.get('total_evaluated')}"])
        rows.append(["ghost_jobs", "high_confidence", gj.get("high_confidence_count"), gj.get("high_confidence_pct"), ""])
        rows.append(["ghost_jobs", "medium_confidence", gj.get("medium_confidence_count"), gj.get("medium_confidence_pct"), ""])
        sb = gj.get("signals_breakdown") or {}
        for sig, cnt in sb.items():
            if sig.endswith("_count"):
                rows.append(["ghost_signal", sig[:-6], cnt, sb.get(sig[:-6] + "_pct"), ""])
    return _csv(rows)


def intel_snapshot_csv(payload: dict[str, Any]) -> str:
    """Long-format CSV of a ``/api/market/intel`` payload (metadata only)."""
    rows: list[list[Any]] = [["section", "key", "count", "pct", "detail"]]
    rows += [
        ["meta", "generated_at", "", "", payload.get("generated_at")],
        ["meta", "scan_ms", payload.get("scan_ms"), "", payload.get("db")],
    ]
    cov = payload.get("coverage") or {}
    rows += [
        ["coverage", "open_total", cov.get("open_total"), "", ""],
        ["coverage", "mapped_pct", cov.get("mapped_pct"), "", f"remote={cov.get('remote')} us_wide={cov.get('us_wide')}"],
        ["coverage", "unknown", cov.get("unknown"), "", f"international={cov.get('international')}"],
    ]
    hy = payload.get("hyper") or {}
    sal = hy.get("salary") or {}
    rows += [
        ["hyper", "remote_share_pct", hy.get("remote_share_pct"), "", ""],
        ["hyper", "median_pay_mid", sal.get("median_mid"), sal.get("coverage_pct"), f"n={sal.get('open_with_salary')}"],
    ]
    for b in payload.get("bubbles") or []:
        rows.append([
            "metro",
            b.get("name"),
            b.get("open"),
            b.get("delta_7d_pct"),
            f"new_7d={b.get('new_7d')} top_family={b.get('top_family')} burst={b.get('burst')}",
        ])
    for fam in payload.get("families") or []:
        rows.append([
            "family",
            fam.get("family"),
            fam.get("open"),
            fam.get("delta_7d_pct"),
            f"new_7d={fam.get('new_7d')} delete_rate={fam.get('delete_rate_pct')}% pay_mid={fam.get('median_salary_mid')}",
        ])
    tr = payload.get("trends") or {}
    for t in tr.get("rising_terms") or []:
        rows.append(["rising_term", t.get("term"), t.get("recent_7d"), t.get("lift"), f"baseline_21d={t.get('baseline_21d')}"])
    for c in tr.get("newly_active_companies") or []:
        rows.append(["newly_active", c.get("company"), c.get("new_7d"), "", ""])
    for c in tr.get("top_hiring") or []:
        rows.append(["top_hiring", c.get("company"), c.get("new_7d"), c.get("delta_7d_pct"), ""])
    for d in tr.get("daily") or []:
        rows.append(["daily_surfaced", d.get("day"), d.get("surfaced"), "", ""])
    for s in hy.get("sources") or []:
        rows.append(["source", s.get("source"), s.get("open"), s.get("open_yield_pct"), f"ingested={s.get('total')}"])
    for s in hy.get("seniority") or []:
        rows.append(["seniority", s.get("level"), s.get("open"), s.get("pct"), ""])
    for line in (payload.get("news") or {}).get("internal_brief") or []:
        rows.append(["brief", line.get("tag"), "", "", line.get("text")])
    for a in payload.get("adjust") or []:
        rows.append(["adjust", a.get("title"), "", a.get("confidence"), a.get("evidence")])
    return _csv(rows)


JOB_COLUMNS = ("id", "company", "title", "location", "family", "seniority", "work_mode", "ats", "source",
               "status", "posted_age_days", "created_at", "salary_mid_usd", "skills", "apply_url")


def jobs_csv(pool: list[dict], f: dict[str, Any], *, now: datetime | None = None) -> str:
    """Matching job rows (metadata only; no JD text, no profile data). Capped."""
    now = now or datetime.now(timezone.utc)
    pool = _ensure_prepared(pool, now)
    matches, _geo, _facets = partition(pool, f)
    rows: list[list[Any]] = [list(JOB_COLUMNS)]
    for j in matches[:EXPORT_JOBS_MAX]:
        rows.append([
            j.get("id"), j.get("company"), j.get("title"), j.get("location"), j["_family"], j["_seniority"],
            j["_mode"], j["_ats"], j["_source"], j.get("status"), j["_age"], j.get("created_at"),
            round(j["_sal"]) if j["_sal"] is not None else "", "; ".join(sorted(j["_skills"])),
            j.get("apply_url") or j.get("job_url") or "",
        ])
    return _csv(rows)
