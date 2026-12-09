"""Applicant signals — three LLM-free, read-only analyses over the local job pool.

1. **Ghost-job radar** (``build_ghost_jobs``): transparent 0-100 risk score per
   listing built from repost age (same company + title re-posted after a gap),
   listing age, evergreen / talent-pool wording, staffing-agency flags, mass
   cloning and thin descriptions.  Every point is traceable to a named signal.
2. **Skills demand heatmap calendar** (``build_skill_calendar``): GitHub-style
   day grid per skill (posting volume per day) plus a skill x week *share*
   heatmap (volume-normalised, so a busy week does not look like rising demand).
3. **Duplicate listing detector** (``build_duplicates``): clusters the same
   posting seen via several sources / locations (canonical apply URL, same
   title + location, near-identical title + JD text) and flags **open listings
   that duplicate a job you already applied to / are working** (apply-twice
   guard).

Honesty contract (enforced in ``test_applicant_signals.py``):
  * pure Python over job dicts; no network, no LLM, no writes, no profile /
    credentials / resume reads;
  * every block carries denominators + coverage (``n_with_posted_date`` ...);
  * scores are heuristics, never proof: each result lists its reasons and the
    thresholds used, and unknown dates are skipped rather than guessed.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlparse
from zoneinfo import ZoneInfo

try:  # dashboard modules are imported with dashboard/ on sys.path
    from stats_aggregate import queue_bucket
except Exception:  # pragma: no cover - defensive for odd import orders
    def queue_bucket(status: Any) -> str:  # type: ignore[misc]
        return "applied" if status == "applied" else ("deleted" if status == "deleted" else "open")

STATS_TZ = ZoneInfo("America/New_York")
SCOPES = ("open", "active", "all")

# --------------------------------------------------------------- small helpers
_TRUTHY = {"1", "true", "yes", "y", "t"}


def _truthy(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return isinstance(v, str) and v.strip().lower() in _TRUTHY


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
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
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _day(dt: datetime | None) -> date | None:
    return dt.astimezone(STATS_TZ).date() if dt is not None else None


_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _calendar_day(value: Any) -> date | None:
    """Calendar date of ``value``. Date-only strings are *literal* days (never shifted
    by a timezone conversion); full timestamps are converted to America/New_York."""
    if isinstance(value, str) and _DATE_ONLY.match(value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return _day(_parse_dt(value))


def _posted_day(job: dict) -> date | None:
    return _calendar_day(job.get("date_posted")) or _calendar_day(job.get("date_posted_fallback"))


def _ingest_day(job: dict) -> date | None:
    dt = job.get("_created") if isinstance(job.get("_created"), datetime) else None
    dt = dt or _parse_dt(job.get("created_at")) or _parse_dt(job.get("first_seen"))
    return _day(dt)


def _bucket(job: dict) -> str:
    b = job.get("_bucket")
    return b if isinstance(b, str) and b else queue_bucket(job.get("status"))


def _pct(part: int | float, whole: int | float, nd: int = 1) -> float | None:
    return round(100.0 * part / whole, nd) if whole else None


def in_scope(job: dict, scope: str) -> bool:
    """``open`` = queue bucket open; ``active``/``all`` = every non-deleted row."""
    b = _bucket(job)
    if b == "deleted":
        return False
    return b == "open" if scope == "open" else True


# ------------------------------------------------------------ normalisation
_COMPANY_SUFFIX = frozenset(
    "inc incorporated llc llp lp ltd limited corp corporation co company plc gmbh holdings".split()
)
_TITLE_ABBR = {
    "sr": "senior", "snr": "senior", "jr": "junior", "mgr": "manager", "eng": "engineer",
    "engr": "engineer", "engineering": "engineer", "engineers": "engineer", "dev": "developer",
    "ii": "2", "iii": "3", "iv": "4", "v": "5", "ml": "ml", "ai": "ai",
}
_TITLE_NOISE = frozenset("remote hybrid onsite on-site usa us u.s. the a an of and for in".split())
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.]*")
_PAREN = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_LOC_TAIL = re.compile(r"\s[-–—|]\s(?:remote|hybrid|on-?site|[a-z .]+,\s*[a-z]{2}|location open).*$", re.I)


def company_key(name: Any) -> str:
    text = re.sub(r"&", " and ", str(name or "").lower())
    toks = [t for t in re.findall(r"[a-z0-9]+", text) if t not in _COMPANY_SUFFIX]
    return " ".join(toks)


def title_tokens(title: Any) -> tuple[str, ...]:
    """Ordered, level-preserving tokens (levels like ``2``/``senior`` are kept)."""
    text = _PAREN.sub(" ", str(title or "").lower())
    text = _LOC_TAIL.sub("", text)
    out: list[str] = []
    for raw in _TOKEN.findall(text):
        tok = raw.strip(".")
        tok = _TITLE_ABBR.get(tok, tok)
        if not tok or tok in _TITLE_NOISE:
            continue
        out.append(tok)
    return tuple(out)


def _jaccard(a: Iterable[Any], b: Iterable[Any]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


_AGGREGATORS = (
    "adzuna.", "linkedin.com", "indeed.com", "builtin.com", "ziprecruiter.com", "glassdoor.com",
    "simplyhired.com", "jooble.", "talent.com", "monster.com", "careerbuilder.com", "dice.com",
    "lensa.com", "jobrapido.", "learn4good.", "whatjobs.", "recruit.net", "jobs.lever.co.invalid",
)
_TRACKING_PARAMS = frozenset(
    "utm_source utm_medium utm_campaign utm_term utm_content src source ref referrer referral se "
    "gclid fbclid lever-source lever-origin trk tracking campaign mkt_tok sourcetype codes "
    "gh_src s_src sid rx_source rx_medium rx_campaign vs urlhash trackingid refid".split()
)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def is_aggregator_url(url: Any) -> bool:
    host = urlparse(str(url or "")).netloc.lower()
    return bool(host) and any(a in host for a in _AGGREGATORS)


def canonical_url(url: Any) -> str | None:
    """Tracking-free URL key, or ``None`` when it cannot identify one posting.

    A key is only issued when the URL carries a posting identifier (UUID, a run
    of >=4 digits, or ``gh_jid``-style param); bare career-site landing pages
    would otherwise merge unrelated listings.
    """
    text = str(url or "").strip()
    if not text or "://" not in text:
        return None
    p = urlparse(text)
    host = p.netloc.lower().removeprefix("www.")
    if not host:
        return None
    path = re.sub(r"/+$", "", p.path or "")
    if is_aggregator_url(text):
        key = f"{host}{path}"
    else:
        params = sorted(
            (k.lower(), v) for k, v in parse_qsl(p.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith("utm_")
        )
        key = f"{host}{path}" + (("?" + "&".join(f"{k}={v}" for k, v in params)) if params else "")
    ident = _UUID.search(key) or re.search(r"\d{4,}", key)
    return key.lower() if ident else None


def _loc_labels(raw: Any) -> tuple[frozenset[str], bool]:
    """(specific place labels, is_wildcard) for a raw location string."""
    try:
        import market_geo

        places = market_geo.resolve_location(raw)
    except Exception:  # pragma: no cover - geo gazetteer unavailable
        places = []
    labels: set[str] = set()
    wildcard = False
    for pl in places:
        kind = pl.get("kind")
        label = str(pl.get("label") or "").strip().lower()
        if kind in ("unknown", "remote", "country") or not label:
            wildcard = True
            continue
        labels.add(label)
    if not labels:
        wildcard = True
    return frozenset(labels), wildcard


def _jd_text(job: dict) -> str:
    return str(job.get("job_description") or "")


_WORD = re.compile(r"[a-z0-9]+")


def jd_shingles(text: str, *, k: int = 5, limit_chars: int = 1500) -> frozenset[int]:
    words = _WORD.findall(text[:limit_chars].lower())
    if len(words) < k:
        return frozenset()
    return frozenset(hash(" ".join(words[i:i + k])) for i in range(len(words) - k + 1))


# ===================================================================== GHOST
GHOST_TIERS = (("high", 45), ("medium", 25), ("low", 0))
REPOST_GAP_DAYS = 14
MASS_CLONE_MIN = 8

_EVERGREEN = re.compile(
    r"talent (?:pool|community|network|pipeline)|candidate pipeline|pipeline of (?:candidates|talent)|"
    r"future (?:opportunit|opening|role|position)|always hiring|continuous(?:ly)? (?:hiring|recruit)|"
    r"evergreen|general (?:application|interest)|expressions? of interest|"
    r"no (?:current|immediate) openings?|multiple (?:openings|positions)",
    re.I,
)

SIGNAL_LABELS = {
    "age_30": "Posted 30+ days ago",
    "age_60": "Posted 60+ days ago",
    "age_90": "Posted 90+ days ago",
    "age_180": "Posted 180+ days ago",
    "reposted": "Same role re-posted after a gap",
    "evergreen": "Evergreen / talent-pool wording",
    "staffing": "Staffing-agency listing",
    "mass_clone": "Cloned across many locations",
    "thin_jd": "Very thin description",
    "opaque_location": "Location not stated",
}


def _age_points(age: int | None) -> tuple[str, int] | None:
    if age is None:
        return None
    if age >= 180:
        return "age_180", 35
    if age >= 90:
        return "age_90", 28
    if age >= 60:
        return "age_60", 18
    if age >= 30:
        return "age_30", 8
    return None


def ghost_tier(score: int) -> str:
    for name, floor in GHOST_TIERS:
        if score >= floor:
            return name
    return "low"


def _generations(days: list[date]) -> int:
    uniq = sorted(set(days))
    if not uniq:
        return 0
    return 1 + sum(1 for a, b in zip(uniq, uniq[1:]) if (b - a).days >= REPOST_GAP_DAYS)


def build_ghost_jobs(
    jobs: list[dict[str, Any]],
    *,
    scope: str = "open",
    now: datetime | None = None,
    limit: int = 50,
    min_score: int = 0,
) -> dict[str, Any]:
    """Ghost-job risk for ``scope`` listings; repost evidence uses every job passed in."""
    scope = scope if scope in SCOPES else "open"
    now = now or datetime.now(timezone.utc)
    today = _day(now)
    assert today is not None

    # -- repost evidence across the whole (non-deleted) pool
    clusters: dict[tuple[str, tuple[str, ...]], list[dict]] = defaultdict(list)
    for j in jobs:
        if _bucket(j) == "deleted":
            continue
        ck, tk = company_key(j.get("company")), title_tokens(j.get("title"))
        if ck and tk:
            clusters[(ck, tk)].append(j)

    cluster_info: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
    repost_rows: list[dict[str, Any]] = []
    for key, members in clusters.items():
        days = [d for d in (_posted_day(m) for m in members) if d is not None and d <= today]
        gens = _generations(days)
        first = min(days) if days else None
        last = max(days) if days else None
        locs = {str(m.get("location") or "").strip().lower() for m in members}
        info = {
            "generations": gens,
            "first_posted": first.isoformat() if first else None,
            "last_posted": last.isoformat() if last else None,
            "span_days": (last - first).days if first and last else None,
            "n_listings": len(members),
            "n_locations": len({loc for loc in locs if loc}),
        }
        cluster_info[key] = info
        if gens >= 2:
            srcs = Counter(str(m.get("source") or "unknown") for m in members)
            repost_rows.append({
                "company": str(members[0].get("company") or ""),
                "title": str(members[0].get("title") or ""),
                **info,
                "sources": dict(srcs.most_common(4)),
                "open_listings": sum(1 for m in members if _bucket(m) == "open"),
            })
    repost_rows.sort(key=lambda r: (-r["generations"], -(r["span_days"] or 0), r["company"].lower(), r["title"].lower()))

    # -- score the scoped listings
    scored: list[dict[str, Any]] = []
    signal_counts: Counter[str] = Counter()
    n_dated = 0
    n_scope = 0
    for j in jobs:
        if not in_scope(j, scope):
            continue
        n_scope += 1
        ck, tk = company_key(j.get("company")), title_tokens(j.get("title"))
        info = cluster_info.get((ck, tk)) if ck and tk else None
        reasons: list[dict[str, Any]] = []

        pd = _posted_day(j)
        age = max(0, (today - pd).days) if pd is not None else None
        if age is not None:
            n_dated += 1
        ap = _age_points(age)
        if ap:
            reasons.append({"code": ap[0], "label": SIGNAL_LABELS[ap[0]], "points": ap[1],
                            "detail": f"{age} days since posting date"})
        if info and info["generations"] >= 2:
            pts = min(35, 20 + 8 * (info["generations"] - 2))
            reasons.append({
                "code": "reposted", "label": SIGNAL_LABELS["reposted"], "points": pts,
                "detail": f"{info['generations']} posting waves over {info['span_days']} days "
                          f"(first {info['first_posted']})",
            })
        text = f"{j.get('title') or ''} {_jd_text(j)[:1200]}"
        m = _EVERGREEN.search(text)
        if m:
            reasons.append({"code": "evergreen", "label": SIGNAL_LABELS["evergreen"], "points": 22,
                            "detail": f"matched “{m.group(0).lower()}”"})
        if _truthy(j.get("staffing_agency")):
            reasons.append({"code": "staffing", "label": SIGNAL_LABELS["staffing"], "points": 10,
                            "detail": "flagged as staffing / recruiting agency"})
        if info and info["n_locations"] >= MASS_CLONE_MIN:
            reasons.append({"code": "mass_clone", "label": SIGNAL_LABELS["mass_clone"], "points": 8,
                            "detail": f"{info['n_locations']} locations for the same title"})
        jd = _jd_text(j).strip()
        if _truthy(j.get("jd_incomplete")) or (jd and len(jd) < 250):
            reasons.append({"code": "thin_jd", "label": SIGNAL_LABELS["thin_jd"], "points": 5,
                            "detail": "stored description is very short or flagged incomplete"})
        loc = str(j.get("location") or "").strip()
        if not loc or "location open" in str(j.get("title") or "").lower():
            reasons.append({"code": "opaque_location", "label": SIGNAL_LABELS["opaque_location"], "points": 4,
                            "detail": "no usable location"})

        score = min(100, sum(r["points"] for r in reasons))
        for r in reasons:
            signal_counts[r["code"]] += 1
        scored.append({
            "id": str(j.get("id") or ""),
            "company": str(j.get("company") or ""),
            "title": str(j.get("title") or ""),
            "source": str(j.get("source") or "unknown"),
            "status": _bucket(j),
            "score": score,
            "tier": ghost_tier(score),
            "age_days": age,
            "posted": pd.isoformat() if pd else None,
            "generations": info["generations"] if info else None,
            "url": str(j.get("apply_url") or j.get("job_url") or ""),
            "reasons": sorted(reasons, key=lambda r: -r["points"]),
        })

    tiers = Counter(s["tier"] for s in scored)
    ranked = sorted((s for s in scored if s["score"] >= min_score and s["score"] > 0),
                    key=lambda s: (-s["score"], -(s["age_days"] or 0), s["company"].lower(), s["id"]))

    by_company: dict[str, list[int]] = defaultdict(list)
    for s in scored:
        by_company[s["company"] or "Unknown"].append(s["score"])
    company_rows = [
        {"company": c, "n": len(v), "avg_score": round(sum(v) / len(v), 1),
         "high": sum(1 for x in v if x >= GHOST_TIERS[0][1])}
        for c, v in by_company.items() if len(v) >= 3
    ]
    company_rows.sort(key=lambda r: (-r["avg_score"], -r["n"], r["company"].lower()))

    return {
        "scope": scope,
        "n_scored": len(scored),
        "n_with_posted_date": n_dated,
        "posted_coverage_pct": _pct(n_dated, n_scope),
        "tiers": [{"tier": t, "count": tiers.get(t, 0), "pct": _pct(tiers.get(t, 0), len(scored))}
                  for t, _ in GHOST_TIERS],
        "signal_counts": [
            {"code": c, "label": SIGNAL_LABELS[c], "count": n, "pct": _pct(n, len(scored))}
            for c, n in sorted(signal_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "top_jobs": ranked[: max(0, limit)],
        "n_matching": len(ranked),
        "repost_clusters": repost_rows[:25],
        "n_repost_clusters": len(repost_rows),
        "worst_companies": company_rows[:15],
        "thresholds": {"tiers": {t: f for t, f in GHOST_TIERS}, "repost_gap_days": REPOST_GAP_DAYS,
                       "mass_clone_locations": MASS_CLONE_MIN},
        "basis": "posting date (date_posted → fallback), company + normalised title clusters, JD preview text",
        "note": ("Heuristic risk score, not proof a job is fake. Aggregator feeds can refresh posting dates, "
                 "so a repost wave may be a re-crawl; undated listings are never penalised for age."),
    }


# ============================================================ SKILL CALENDAR
def _week_start(d: date) -> date:
    """Sunday on or before ``d`` (GitHub calendar columns)."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _skills_of(job: dict) -> Iterable[str]:
    sk = job.get("_skills")
    if sk is not None:
        return sk
    try:
        import market_stats

        return market_stats.extract_skills(market_stats._job_text(job))
    except Exception:  # pragma: no cover
        return ()


def build_skill_calendar(
    jobs: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    weeks: int = 26,
    top: int = 12,
    basis: str = "posted",
    skill: str | None = None,
    scope: str = "active",
) -> dict[str, Any]:
    """Daily posting volume per skill + volume-normalised weekly share heatmap."""
    now = now or datetime.now(timezone.utc)
    today = _day(now)
    assert today is not None
    weeks = max(4, min(int(weeks), 52))
    top = max(1, min(int(top), 40))
    basis = basis if basis in ("posted", "ingested") else "posted"
    start = _week_start(today) - timedelta(days=7 * (weeks - 1))
    n_days = (today - start).days + 1
    day_of = _posted_day if basis == "posted" else _ingest_day

    overall = [0] * n_days
    per_skill: dict[str, list[int]] = {}
    totals: Counter[str] = Counter()
    n_scope = n_dated = outside = future = 0
    for j in jobs:
        if not in_scope(j, scope):
            continue
        n_scope += 1
        d = day_of(j)
        if d is None:
            continue
        n_dated += 1
        if d > today:
            future += 1
            continue
        idx = (d - start).days
        if idx < 0:
            outside += 1
            continue
        overall[idx] += 1
        for s in _skills_of(j):
            series = per_skill.get(s)
            if series is None:
                series = per_skill[s] = [0] * n_days
            series[idx] += 1
            totals[s] += 1

    n_window = sum(overall)
    ranked = [s for s, _ in totals.most_common(top)]
    if skill and skill in per_skill and skill not in ranked:
        ranked.append(skill)
    options = [{"name": s, "count": c} for s, c in totals.most_common(60)]

    n_weeks_total = (n_days + 6) // 7

    def weekly(series: list[int]) -> list[int]:
        out = [0] * n_weeks_total
        for i, v in enumerate(series):
            out[i // 7] += v
        return out

    wk_all = weekly(overall)
    min_week = 10  # floor under which a weekly share would be noise

    def weekday_counts(series: list[int]) -> list[int]:
        out = [0] * 7
        for i, v in enumerate(series):
            out[(start + timedelta(days=i)).weekday()] += v
        return out

    def share_row(series: list[int]) -> list[float | None]:
        wk = weekly(series)
        return [round(100.0 * a / b, 1) if b >= min_week else None for a, b in zip(wk, wk_all)]

    def momentum(series: list[int]) -> dict[str, Any]:
        last, prev = series[-28:], series[-56:-28]
        a, b = sum(last), sum(prev)
        la, pa = sum(overall[-28:]), sum(overall[-56:-28])
        out: dict[str, Any] = {"last_28d": a, "prev_28d": b, "share_last_pct": _pct(a, la),
                               "share_prev_pct": _pct(b, pa), "delta_pts": None, "directional": False}
        if la >= 30 and pa >= 30 and a + b >= 20:
            out["delta_pts"] = round(_pct(a, la) - _pct(b, pa), 1)  # type: ignore[operator]
            out["directional"] = True
        return out

    rows = []
    for s in ranked:
        series = per_skill[s]
        peak_i = max(range(n_days), key=lambda i: (series[i], -i))
        wd = weekday_counts(series)
        rows.append({
            "name": s,
            "total": totals[s],
            "share_pct": _pct(totals[s], n_window),
            "series": series,
            "weekly_share": share_row(series),
            "weekday": wd,
            "best_weekday": WEEKDAYS[max(range(7), key=lambda i: (wd[i], -i))] if totals[s] else None,
            "peak": {"date": (start + timedelta(days=peak_i)).isoformat(), "count": series[peak_i]},
            "momentum": momentum(series),
        })

    wd_all = weekday_counts(overall)
    return {
        "scope": scope,
        "basis": basis,
        "start": start.isoformat(),
        "end": today.isoformat(),
        "n_days": n_days,
        "n_weeks": n_weeks_total,
        "week_labels": [(start + timedelta(days=7 * i)).isoformat() for i in range(n_weeks_total)],
        "n_in_scope": n_scope,
        "n_dated": n_dated,
        "n_in_window": n_window,
        "dated_coverage_pct": _pct(n_dated, n_scope),
        "outside_window": outside,
        "future_dated": future,
        "overall": {"series": overall, "weekly": wk_all, "weekday": wd_all,
                    "busiest_weekday": WEEKDAYS[max(range(7), key=lambda i: (wd_all[i], -i))] if n_window else None},
        "skills": rows,
        "skill_options": options,
        "min_week_for_share": min_week,
        "weekdays": list(WEEKDAYS),
        "note": ("Counts postings per calendar day (America/New_York) by "
                 + ("posting date" if basis == "posted" else "discovery date")
                 + "; skills come from title + stored JD preview. Weekly share = skill postings ÷ all dated "
                   "postings that week (blank when the week has < "
                 + str(min_week) + " postings). Momentum is directional only."),
    }


# ============================================================== DUPLICATES
NEAR_TITLE_JACCARD = 0.85
JD_SIM_MIN = 0.70
MAX_TITLE_KEYS_PER_COMPANY = 300
GENERIC_URL_MAX_TITLES = 3
_STATUS_RANK = {"applied": 0, "ready": 1, "progress": 2, "open": 3, "stuck": 4}


class _UF:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _member_row(j: dict) -> dict[str, Any]:
    apply_url = str(j.get("apply_url") or "")
    return {
        "id": str(j.get("id") or ""),
        "title": str(j.get("title") or ""),
        "source": str(j.get("source") or "unknown"),
        "status": _bucket(j),
        "location": str(j.get("location") or ""),
        "posted": (lambda d: d.isoformat() if d else None)(_posted_day(j)),
        "url": apply_url or str(j.get("job_url") or ""),
        "direct": bool(apply_url) and not is_aggregator_url(apply_url),
    }


def _keep_key(m: dict[str, Any]) -> tuple:
    """Best listing first: already-committed status, direct employer link, newest posting."""
    newest = -date.fromisoformat(m["posted"]).toordinal() if m["posted"] else 0
    return (_STATUS_RANK.get(m["status"], 5), 0 if m["direct"] else 1, newest, m["id"])


def build_duplicates(
    jobs: list[dict[str, Any]],
    *,
    focus: str = "open",
    limit: int = 150,
) -> dict[str, Any]:
    """Cluster duplicate listings. ``focus='open'`` keeps clusters with an open member."""
    pool = [j for j in jobs if _bucket(j) != "deleted"]
    n = len(pool)
    uf_strong = _UF(n)  # same posting seen again
    uf_any = _UF(n)     # same role (incl. other locations)
    reasons_at: dict[int, set[str]] = defaultdict(set)

    ckeys = [company_key(j.get("company")) for j in pool]
    tkeys = [title_tokens(j.get("title")) for j in pool]
    locs = [_loc_labels(j.get("location")) for j in pool]
    shingles: dict[int, frozenset[int]] = {}

    def sh(i: int) -> frozenset[int]:
        s = shingles.get(i)
        if s is None:
            s = shingles[i] = jd_shingles(_jd_text(pool[i]))
        return s

    def link(a: int, b: int, reason: str, *, strong: bool) -> None:
        uf_any.union(a, b)
        reasons_at[a].add(reason)
        reasons_at[b].add(reason)
        if strong:
            uf_strong.union(a, b)

    # ---- 1. same canonical URL (global; ignore generic URLs reused by many titles)
    by_url: dict[str, list[int]] = defaultdict(list)
    for i, j in enumerate(pool):
        keys = {canonical_url(j.get("apply_url")), canonical_url(j.get("job_url"))} - {None}
        for k in keys:
            by_url[k].append(i)  # type: ignore[index]
    generic_urls = 0
    for _k, idxs in by_url.items():
        if len(idxs) < 2:
            continue
        distinct_titles = {tkeys[i] for i in idxs if tkeys[i]}
        if len(distinct_titles) > GENERIC_URL_MAX_TITLES:
            generic_urls += 1
            continue
        for x in idxs[1:]:
            link(idxs[0], x, "same_url", strong=True)

    # ---- 2. company blocks: same title (+/- location) and near-identical titles
    blocks: dict[str, list[int]] = defaultdict(list)
    for i, ck in enumerate(ckeys):
        if ck and tkeys[i]:
            blocks[ck].append(i)
    capped_blocks = 0
    for _ck, idxs in blocks.items():
        by_title: dict[tuple[str, ...], list[int]] = defaultdict(list)
        for i in idxs:
            by_title[tkeys[i]].append(i)
        for tk, members in by_title.items():
            if len(members) < 2:
                continue
            by_label: dict[str, list[int]] = defaultdict(list)
            wild = [i for i in members if locs[i][1]]
            for i in members:
                for lab in locs[i][0]:
                    by_label[lab].append(i)
            for lab_members in by_label.values():
                for x in lab_members[1:]:
                    link(lab_members[0], x, "same_title_location", strong=True)
            for x in wild[1:]:  # wildcard locations only pair with each other
                link(wild[0], x, "same_title_location", strong=True)
            for x in members[1:]:  # everything else is at best a location variant
                link(members[0], x, "same_title_other_location", strong=False)
        if len(by_title) > MAX_TITLE_KEYS_PER_COMPANY:
            capped_blocks += 1
            continue
        keys = list(by_title.items())
        for a in range(len(keys)):
            ta, ma = keys[a]
            sa = set(ta)
            digits_a = {t for t in ta if t.isdigit()}
            for b in range(a + 1, len(keys)):
                tb, mb = keys[b]
                if abs(len(ta) - len(tb)) > 3:
                    continue
                if digits_a != {t for t in tb if t.isdigit()}:
                    continue  # different level number => different job
                if ("senior" in sa) != ("senior" in tb) or ("junior" in sa) != ("junior" in tb):
                    continue
                if _jaccard(sa, tb) < NEAR_TITLE_JACCARD:
                    continue
                ia, ib = ma[0], mb[0]
                overlap = bool(locs[ia][0] & locs[ib][0]) or (locs[ia][1] and locs[ib][1])
                sim = _jaccard(sh(ia), sh(ib)) if sh(ia) and sh(ib) else 0.0
                if overlap or sim >= JD_SIM_MIN:
                    link(ia, ib, "near_title" + ("+same_text" if sim >= JD_SIM_MIN else ""), strong=True)
                else:
                    link(ia, ib, "near_title_other_location", strong=False)

    # ---- assemble clusters from the broad union-find
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[uf_any.find(i)].append(i)
    clusters: list[dict[str, Any]] = []
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        rs: set[str] = set()
        for i in idxs:
            rs |= reasons_at.get(i, set())
        strong_roots = Counter(uf_strong.find(i) for i in idxs)
        has_strong = any(c >= 2 for c in strong_roots.values())
        rows_i = sorted(((_member_row(pool[i]), i) for i in idxs), key=lambda t: _keep_key(t[0]))
        members = [r for r, _ in rows_i]
        labels = sorted({lab for i in idxs for lab in locs[i][0]})
        title_counter = Counter(m["title"] for m in members)
        company = Counter(str(pool[i].get("company") or "") for i in idxs).most_common(1)[0][0]
        committed_roots = {uf_strong.find(i) for r, i in rows_i if r["status"] in ("applied", "ready", "progress")}
        guard_ids = [r["id"] for r, i in rows_i
                     if r["status"] == "open" and uf_strong.find(i) in committed_roots]
        variant_ids = [r["id"] for r, i in rows_i
                       if r["status"] == "open" and committed_roots and uf_strong.find(i) not in committed_roots]
        cid = hashlib.sha1("|".join(sorted(m["id"] for m in members)).encode()).hexdigest()[:10]
        clusters.append({
            "cluster_id": cid,
            "kind": "duplicate" if has_strong else "location_variants",
            "size": len(members),
            "extra_listings": len(members) - 1,
            "company": company,
            "title": title_counter.most_common(1)[0][0],
            "reasons": sorted(rs),
            "sources": dict(Counter(m["source"] for m in members).most_common()),
            "n_locations": len(labels),
            "locations": labels[:8],
            "keep_id": members[0]["id"],
            "apply_guard": bool(guard_ids),
            "apply_guard_ids": guard_ids[:20],
            "variant_guard_ids": variant_ids[:20],
            "has_open": any(m["status"] == "open" for m in members),
            "members": members[:25],
            "members_truncated": max(0, len(members) - 25),
        })

    scoped = [c for c in clusters if (c["has_open"] or c["apply_guard"])] if focus == "open" else clusters
    scoped.sort(key=lambda c: (not c["apply_guard"], c["kind"] != "duplicate", -c["size"], c["company"].lower(), c["cluster_id"]))
    dup_clusters = [c for c in scoped if c["kind"] == "duplicate"]
    var_clusters = [c for c in scoped if c["kind"] == "location_variants"]

    pair_counts: Counter[str] = Counter()
    for c in dup_clusters:
        srcs = sorted(c["sources"])
        for a in range(len(srcs)):
            for b in range(a + 1, len(srcs)):
                pair_counts[f"{srcs[a]} × {srcs[b]}"] += 1
    by_company: Counter[str] = Counter()
    for c in scoped:
        by_company[c["company"]] += c["extra_listings"]

    in_dup = sum(c["size"] for c in dup_clusters)
    return {
        "focus": focus,
        "n_scanned": n,
        "n_clusters": len(scoped),
        "n_duplicate_clusters": len(dup_clusters),
        "n_location_variant_clusters": len(var_clusters),
        "n_listings_in_duplicates": in_dup,
        "duplicate_rate_pct": _pct(in_dup, n),
        "extra_listings": sum(c["extra_listings"] for c in dup_clusters),
        "apply_guard_clusters": sum(1 for c in scoped if c["apply_guard"]),
        "apply_guard_open_listings": sum(len(c["apply_guard_ids"]) for c in scoped if c["apply_guard"]),
        "source_overlap": [{"pair": p, "clusters": v} for p, v in pair_counts.most_common(10)],
        "top_companies": [{"company": c, "extra_listings": v} for c, v in by_company.most_common(12) if v],
        "clusters": scoped[: max(0, limit)],
        "generic_urls_ignored": generic_urls,
        "blocks_capped": capped_blocks,
        "thresholds": {"near_title_jaccard": NEAR_TITLE_JACCARD, "jd_similarity_min": JD_SIM_MIN,
                       "max_title_keys_per_company": MAX_TITLE_KEYS_PER_COMPANY},
        "basis": "canonical apply/job URL, company + normalised title + resolved location, JD-preview shingles",
        "note": ("Clusters are evidence-based hints. “duplicate” = same URL, same title+place, or near-identical "
                 "title with matching place/text. “location_variants” = same role posted for different places — "
                 "usually separate requisitions, so check before skipping."),
    }


# =================================================================== SUMMARY
def build_summary(jobs: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    g = build_ghost_jobs(jobs, scope="open", now=now, limit=0)
    d = build_duplicates(jobs, focus="open", limit=0)
    c = build_skill_calendar(jobs, now=now, top=1, scope="active")
    high = next((t["count"] for t in g["tiers"] if t["tier"] == "high"), 0)
    return {
        "ghost": {"n_scored": g["n_scored"], "high_risk": high, "repost_clusters": g["n_repost_clusters"],
                  "posted_coverage_pct": g["posted_coverage_pct"]},
        "duplicates": {"clusters": d["n_duplicate_clusters"], "extra_listings": d["extra_listings"],
                       "apply_guard_open_listings": d["apply_guard_open_listings"],
                       "duplicate_rate_pct": d["duplicate_rate_pct"]},
        "calendar": {"n_in_window": c["n_in_window"], "dated_coverage_pct": c["dated_coverage_pct"],
                     "busiest_weekday": c["overall"]["busiest_weekday"]},
    }
