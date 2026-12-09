"""Extra LLM-free market aggregators (weekday / HHI / title family).

Complements ``market_stats`` panels that already ship weekday heat, employer
HHI, and title verbs. Pure counters and quantiles over local job metadata —
no LLM, no outbound, no profile/resume reads, no job-store writes.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import market_stats as ms

HOUR_LABELS = tuple(f"{h:02d}" for h in range(24))
_WEEKEND = frozenset({5, 6})  # Sat, Sun — datetime.weekday()
_HHI_NOTE = (
    "Label by top-10 share (<25% diffuse, <50% moderate, else concentrated). "
    "HHI = sum of squared percentage shares (0–10000)."
)
_TITLE_ROLE_NOUNS = frozenset(
    "analyst architect associate consultant developer economist engineer fellow "
    "intern researcher scientist specialist statistician technician".split()
)
_SENIORITY_ORDER = (
    "Director+",
    "Manager",
    "Principal / Staff",
    "Lead",
    "Senior",
    "Mid-level",
    "Junior / Entry",
    "Intern",
    "Unspecified",
)
REMOTE_WOW_MIN_WINDOW = 30
REMOTE_WOW_MIN_KNOWN = 10
PAY_SENIORITY_MIN_GROUP = 5
FAMILY_HHI_MIN_N = 5
VERBS_FAMILY_TOP = 8
VERBS_FAMILY_MIN = 2


def _hhi(counts: list[int], n: int) -> int | None:
    if not n:
        return None
    return round(sum((100.0 * c / n) ** 2 for c in counts))


def _label_top10(top10: float | None) -> str | None:
    if top10 is None:
        return None
    if top10 < 25:
        return "diffuse"
    if top10 < 50:
        return "moderate"
    return "concentrated"


def _company(job: dict) -> str:
    return str(job.get("company") or "Unknown").strip() or "Unknown"


def _source(job: dict) -> str:
    if "_source" in job:
        return str(job["_source"])
    return str(job.get("source") or job.get("site") or "unknown").lower() or "unknown"


def _concentration(counter: Counter[str], n: int, *, key: str, top_n: int = 15) -> dict[str, Any]:
    ranked = counter.most_common(top_n)
    cum = 0
    top: list[dict[str, Any]] = []
    for name, c in ranked:
        cum += c
        top.append({"name": name, "count": c, "pct": ms._pct(c, n), "cum_pct": ms._pct(cum, n)})
    top10 = ms._pct(sum(c for _, c in counter.most_common(10)), n)
    top5 = ms._pct(sum(c for _, c in counter.most_common(5)), n)
    top1 = ms._pct(ranked[0][1], n) if ranked else None
    return {
        "n": n,
        "distinct": len(counter),
        "top": top,
        "top1_pct": top1,
        "top5_pct": top5,
        "top10_pct": top10,
        "hhi": _hhi(list(counter.values()), n),
        "label": _label_top10(top10),
        "single_count": sum(1 for c in counter.values() if c == 1),
        "key": key,
        "note": _HHI_NOTE,
    }


def _title_verb_hits(title: str) -> set[str]:
    matched: set[str] = set()
    for tok in ms._TERM_TOKEN_RE.findall(title.lower()):
        tok = tok.strip(".")
        if tok in ms._TITLE_ACTION_VERBS:
            matched.add(tok)
    return matched


def _title_noun_hits(title: str) -> set[str]:
    matched: set[str] = set()
    for tok in ms._TERM_TOKEN_RE.findall(title.lower()):
        tok = tok.strip(".")
        if tok in _TITLE_ROLE_NOUNS:
            matched.add(tok)
    return matched


def build_posting_hour_heat(jobs: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    """Ingest volume by hour-of-day (America/New_York). Posted dates are day-only."""
    del now  # signature matches sibling builders; hour heat is clock-independent
    n = len(jobs)
    hours = [0] * 24
    n_ingested = 0
    for job in jobs:
        cd = ms._created_of(job)
        if cd is None:
            continue
        hours[cd.astimezone(ms.STATS_TZ).hour] += 1
        n_ingested += 1

    busiest = None
    if n_ingested:
        i = max(range(24), key=lambda j: (hours[j], -j))
        busiest = HOUR_LABELS[i]
    return {
        "total": n,
        "n_with_ingest_timestamp": n_ingested,
        "coverage_pct": ms._pct(n_ingested, n),
        "hours": list(HOUR_LABELS),
        "ingested": hours,
        "ingested_pct": [ms._pct(c, n_ingested) for c in hours],
        "busiest_ingest_hour": busiest,
        "basis": "created_at / first_seen ingest timestamps, ET clock hour (posted dates are day-only)",
        "note": (
            "Hour heat uses ingest timestamps only. date_posted is date-granular and "
            "is not assigned an hour."
        ),
    }


def build_weekend_share(jobs: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    """Sat+Sun vs Mon–Fri share for posted dates and ingest timestamps (ET)."""
    del now
    n = len(jobs)
    posted = {"weekday": 0, "weekend": 0}
    ingested = {"weekday": 0, "weekend": 0}
    for job in jobs:
        pd = ms._posted_dt(job)
        if pd is not None:
            bucket = "weekend" if pd.astimezone(ms.STATS_TZ).weekday() in _WEEKEND else "weekday"
            posted[bucket] += 1
        cd = ms._created_of(job)
        if cd is not None:
            bucket = "weekend" if cd.astimezone(ms.STATS_TZ).weekday() in _WEEKEND else "weekday"
            ingested[bucket] += 1
    n_posted = posted["weekday"] + posted["weekend"]
    n_ingested = ingested["weekday"] + ingested["weekend"]
    return {
        "total": n,
        "n_with_posted_date": n_posted,
        "posted_coverage_pct": ms._pct(n_posted, n),
        "posted_weekday": posted["weekday"],
        "posted_weekend": posted["weekend"],
        "posted_weekend_pct": ms._pct(posted["weekend"], n_posted),
        "n_with_ingest_timestamp": n_ingested,
        "ingest_coverage_pct": ms._pct(n_ingested, n),
        "ingested_weekday": ingested["weekday"],
        "ingested_weekend": ingested["weekend"],
        "ingested_weekend_pct": ms._pct(ingested["weekend"], n_ingested),
        "basis": "date_posted (date-granular) and created_at/first_seen, ET calendar weekday",
        "note": "Weekend = Saturday + Sunday in America/New_York. Unknown dates stay out of both buckets.",
    }


def build_source_concentration(jobs: list[dict], *, top_n: int = 15) -> dict[str, Any]:
    """Herfindahl on ingest source / site (complements employer HHI)."""
    n = len(jobs)
    counter: Counter[str] = Counter(_source(j) for j in jobs)
    block = _concentration(counter, n, key="source", top_n=top_n)
    block["basis"] = "job.source (else site), lower-cased; unknown stays unknown"
    return block


def build_ats_concentration(jobs: list[dict], *, top_n: int = 15) -> dict[str, Any]:
    """Herfindahl on apply-URL ATS / board host classifier."""
    n = len(jobs)
    counter: Counter[str] = Counter(ms._ats_of(j) for j in jobs)
    block = _concentration(counter, n, key="ats", top_n=top_n)
    block["basis"] = "apply-URL host classifier (classify_ats); No URL / Other are explicit buckets"
    return block


def build_employer_hhi_by_family(jobs: list[dict], *, min_n: int = FAMILY_HHI_MIN_N) -> dict[str, Any]:
    """Employer HHI computed separately per role family (title heuristic)."""
    n = len(jobs)
    by_fam: dict[str, Counter[str]] = defaultdict(Counter)
    for job in jobs:
        by_fam[ms._fam(job)][_company(job)] += 1
    families: list[dict[str, Any]] = []
    for fam, counter in sorted(by_fam.items(), key=lambda kv: (-sum(kv[1].values()), kv[0])):
        fam_n = sum(counter.values())
        if fam_n < min_n:
            continue
        top10 = ms._pct(sum(c for _, c in counter.most_common(10)), fam_n)
        top1 = ms._pct(counter.most_common(1)[0][1], fam_n) if counter else None
        families.append(
            {
                "family": fam,
                "n": fam_n,
                "distinct": len(counter),
                "hhi": _hhi(list(counter.values()), fam_n),
                "top1_pct": top1,
                "top10_pct": top10,
                "label": _label_top10(top10),
            }
        )
    return {
        "n": n,
        "min_n": min_n,
        "families": families,
        "basis": "company string × classify_role(title); families below min_n omitted",
        "note": _HHI_NOTE + f" Per-family rows require n≥{min_n}.",
    }


def build_pay_by_seniority(
    jobs: list[dict],
    *,
    min_group_n: int = PAY_SENIORITY_MIN_GROUP,
) -> dict[str, Any]:
    """Disclosed primary-pay percentiles by title seniority (no fallback stamps)."""
    n = len(jobs)
    by_level: dict[str, list[float]] = defaultdict(list)
    level_jobs: Counter[str] = Counter()
    implausible = 0
    had_field = 0
    for job in jobs:
        level = ms._sen(job)
        level_jobs[level] += 1
        lo = ms._num(job.get("salary_min"))
        hi = ms._num(job.get("salary_max"))
        if lo is not None or hi is not None:
            had_field += 1
        mid, bad = ms._salary_mid_disclosed(job)
        if bad:
            implausible += 1
        if mid is not None:
            by_level[level].append(mid)
    usable = [v for vals in by_level.values() for v in vals]
    overall = ms._pay_percentiles(usable)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for level in list(_SENIORITY_ORDER) + sorted(level_jobs):
        if level in seen or level not in level_jobs:
            continue
        seen.add(level)
        pays = by_level.get(level) or []
        if len(pays) < min_group_n:
            continue
        pcts = ms._pay_percentiles(pays)
        rows.append(
            {
                "level": level,
                "jobs": level_jobs[level],
                "n_disclosed": pcts["n"],
                "disclosure_pct": ms._pct(pcts["n"], level_jobs[level]),
                "p25": pcts["p25"],
                "median": pcts["median"],
                "p75": pcts["p75"],
            }
        )
    return {
        "n": n,
        "n_with_disclosed_field": had_field,
        "n_disclosed_usable": overall["n"],
        "coverage_pct": ms._pct(overall["n"], n),
        "excluded_implausible": implausible,
        "min_group_n": min_group_n,
        "overall": overall,
        "levels": rows,
        "basis": "primary salary_min/salary_max only; title seniority via classify_seniority",
        "note": (
            "Aggregator fallback pay stamps are excluded. Groups need "
            f"≥{min_group_n} usable disclosed midpoints. Unspecified stays a row when it clears the floor."
        ),
    }


def build_remote_share_wow(jobs: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    """Remote share of known work-mode, last 7d vs previous 7d (ingest timestamps)."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    current = current.astimezone(timezone.utc)
    recent_start = current - timedelta(days=7)
    prev_start = current - timedelta(days=14)

    def _window(lo: datetime, hi: datetime) -> dict[str, Any]:
        mode_c: Counter[str] = Counter()
        for job in jobs:
            cd = ms._created_of(job)
            if cd is None or cd < lo or cd >= hi:
                continue
            mode_c[ms._mode_of(job)] += 1
        total = sum(mode_c.values())
        known = total - mode_c.get("unknown", 0)
        remote = mode_c.get("remote", 0)
        return {
            "n": total,
            "n_known_mode": known,
            "remote": remote,
            "hybrid": mode_c.get("hybrid", 0),
            "onsite": mode_c.get("onsite", 0),
            "unknown": mode_c.get("unknown", 0),
            "remote_share_of_known_pct": ms._pct(remote, known),
            "known_coverage_pct": ms._pct(known, total),
        }

    recent = _window(recent_start, current)
    previous = _window(prev_start, recent_start)
    sufficient = (
        recent["n"] >= REMOTE_WOW_MIN_WINDOW
        and previous["n"] >= REMOTE_WOW_MIN_WINDOW
        and recent["n_known_mode"] >= REMOTE_WOW_MIN_KNOWN
        and previous["n_known_mode"] >= REMOTE_WOW_MIN_KNOWN
    )
    delta = None
    if sufficient and recent["remote_share_of_known_pct"] is not None and previous["remote_share_of_known_pct"] is not None:
        delta = round(recent["remote_share_of_known_pct"] - previous["remote_share_of_known_pct"], 1)
    return {
        "recent_7d": recent,
        "previous_7d": previous,
        "delta_pp": delta,
        "sufficient": sufficient,
        "min_window_jobs": REMOTE_WOW_MIN_WINDOW,
        "min_known_mode": REMOTE_WOW_MIN_KNOWN,
        "direction": (
            "up" if (delta or 0) > 0 else "down" if (delta or 0) < 0 else "flat"
        )
        if sufficient
        else None,
        "basis": "created_at / first_seen ingest windows; work mode from stored field then conservative regex",
        "note": (
            "Directional only: needs ≥30 ingested jobs and ≥10 known-mode rows in each 7-day window. "
            "Share is remote / known (unknown stays out of the numerator and denominator)."
        ),
    }


def build_title_nouns(jobs: list[dict], *, top_n: int = 20, min_count: int = 2) -> dict[str, Any]:
    """Role-noun hits in titles (lexicon match, at most once per title per noun)."""
    n = len(jobs)
    counts: Counter[str] = Counter()
    titles_with_any = 0
    for job in jobs:
        title = str(job.get("title") or "")
        if not title:
            continue
        matched = _title_noun_hits(title)
        if matched:
            titles_with_any += 1
        for noun in matched:
            counts[noun] += 1
    rows = [
        {"noun": noun, "count": c, "pct": ms._pct(c, n)}
        for noun, c in counts.most_common(top_n * 3)
        if c >= min_count
    ][:top_n]
    return {
        "total_titles": n,
        "titles_with_any_noun": titles_with_any,
        "coverage_pct": ms._pct(titles_with_any, n),
        "min_count": min_count,
        "nouns": rows,
        "basis": "job title tokens matched against a fixed role-noun lexicon (no LLM)",
        "note": "Each noun counted at most once per title. Action verbs live in title_verbs.",
    }


def build_title_verbs_by_family(
    jobs: list[dict],
    *,
    top_n: int = VERBS_FAMILY_TOP,
    min_count: int = VERBS_FAMILY_MIN,
) -> dict[str, Any]:
    """Title action-verb hits rolled up per role family."""
    n = len(jobs)
    fam_verbs: dict[str, Counter[str]] = defaultdict(Counter)
    fam_n: Counter[str] = Counter()
    fam_with: Counter[str] = Counter()
    titles_with_any = 0
    for job in jobs:
        fam = ms._fam(job)
        fam_n[fam] += 1
        title = str(job.get("title") or "")
        matched = _title_verb_hits(title) if title else set()
        if matched:
            titles_with_any += 1
            fam_with[fam] += 1
        for verb in matched:
            fam_verbs[fam][verb] += 1
    families: list[dict[str, Any]] = []
    for fam, total in sorted(fam_n.items(), key=lambda kv: (-kv[1], kv[0])):
        verbs = [
            {"verb": v, "count": c, "pct": ms._pct(c, total)}
            for v, c in fam_verbs[fam].most_common(top_n * 2)
            if c >= min_count
        ][:top_n]
        families.append(
            {
                "family": fam,
                "n": total,
                "titles_with_any_verb": fam_with[fam],
                "coverage_pct": ms._pct(fam_with[fam], total),
                "verbs": verbs,
            }
        )
    return {
        "total_titles": n,
        "titles_with_any_verb": titles_with_any,
        "coverage_pct": ms._pct(titles_with_any, n),
        "min_count": min_count,
        "families": families,
        "basis": "title tokens × classify_role; same action-verb lexicon as title_verbs",
        "note": "Each verb counted at most once per title. Families with no verb above min_count still appear.",
    }


def build_more_panels(jobs: list[dict], *, now: datetime | None = None) -> dict[str, Any]:
    """All complementary blocks for ``build_panels``."""
    return {
        "posting_hour_heat": build_posting_hour_heat(jobs, now=now),
        "weekend_share": build_weekend_share(jobs, now=now),
        "source_concentration": build_source_concentration(jobs),
        "ats_concentration": build_ats_concentration(jobs),
        "employer_hhi_by_family": build_employer_hhi_by_family(jobs),
        "pay_by_seniority": build_pay_by_seniority(jobs),
        "remote_share_wow": build_remote_share_wow(jobs, now=now),
        "title_nouns": build_title_nouns(jobs),
        "title_verbs_by_family": build_title_verbs_by_family(jobs),
    }


# ------------------------------------------------------------------- CSV
def posting_hour_heat_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market ingest hour heat (ET)", f"scope={scope}"])
    w.writerow(["hour", "count", "pct", "detail"])
    labels = data.get("hours") or list(HOUR_LABELS)
    counts = data.get("ingested") or []
    pcts = data.get("ingested_pct") or []
    for i, hour in enumerate(labels):
        w.writerow([hour, counts[i] if i < len(counts) else 0, pcts[i] if i < len(pcts) else "", ""])
    w.writerow(["kpi", data.get("busiest_ingest_hour"), data.get("coverage_pct"), data.get("basis", "")])
    return buf.getvalue()


def weekend_share_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market weekend share (ET)", f"scope={scope}"])
    w.writerow(["series", "bucket", "count", "pct", "detail"])
    w.writerow(["posted", "weekday", data.get("posted_weekday"), "", ""])
    w.writerow(["posted", "weekend", data.get("posted_weekend"), data.get("posted_weekend_pct"), ""])
    w.writerow(["ingested", "weekday", data.get("ingested_weekday"), "", ""])
    w.writerow(["ingested", "weekend", data.get("ingested_weekend"), data.get("ingested_weekend_pct"), ""])
    w.writerow(["kpi", "posted_coverage_pct", data.get("posted_coverage_pct"), data.get("n_with_posted_date"), data.get("basis", "")])
    return buf.getvalue()


def _concentration_export_csv(data: dict[str, Any], *, scope: str, title: str) -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow([title, f"scope={scope}"])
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
    for r in data.get("top") or []:
        w.writerow(["row", r.get("name"), r.get("count"), r.get("pct"), r.get("cum_pct"), ""])
    return buf.getvalue()


def source_concentration_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    return _concentration_export_csv(data, scope=scope, title="# job-hunter market source concentration")


def ats_concentration_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    return _concentration_export_csv(data, scope=scope, title="# job-hunter market ATS concentration")


def employer_hhi_by_family_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market employer HHI by role family", f"scope={scope}"])
    w.writerow(["family", "n", "distinct", "hhi", "top1_pct", "top10_pct", "label"])
    for r in data.get("families") or []:
        w.writerow(
            [
                r.get("family"),
                r.get("n"),
                r.get("distinct"),
                r.get("hhi"),
                r.get("top1_pct"),
                r.get("top10_pct"),
                r.get("label"),
            ]
        )
    return buf.getvalue()


def pay_by_seniority_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market pay by seniority (disclosed only)", f"scope={scope}"])
    w.writerow(["section", "level", "jobs", "n_disclosed", "p25_usd", "median_usd", "p75_usd", "detail"])
    ov = data.get("overall") or {}
    w.writerow(
        [
            "overall",
            "",
            data.get("n"),
            ov.get("n"),
            ov.get("p25"),
            ov.get("median"),
            ov.get("p75"),
            data.get("basis", ""),
        ]
    )
    for r in data.get("levels") or []:
        w.writerow(
            [
                "level",
                r.get("level"),
                r.get("jobs"),
                r.get("n_disclosed"),
                r.get("p25"),
                r.get("median"),
                r.get("p75"),
                "",
            ]
        )
    return buf.getvalue()


def remote_share_wow_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market remote share week-over-week", f"scope={scope}"])
    w.writerow(["window", "n", "n_known", "remote", "hybrid", "onsite", "unknown", "remote_share_of_known_pct"])
    for key in ("recent_7d", "previous_7d"):
        wdw = data.get(key) or {}
        w.writerow(
            [
                key,
                wdw.get("n"),
                wdw.get("n_known_mode"),
                wdw.get("remote"),
                wdw.get("hybrid"),
                wdw.get("onsite"),
                wdw.get("unknown"),
                wdw.get("remote_share_of_known_pct"),
            ]
        )
    w.writerow(["kpi", "delta_pp", data.get("delta_pp"), data.get("sufficient"), data.get("direction"), "", "", ""])
    return buf.getvalue()


def title_nouns_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market title role nouns", f"scope={scope}"])
    w.writerow(["noun", "count", "pct", "detail"])
    w.writerow(
        [
            "kpi",
            data.get("titles_with_any_noun"),
            data.get("coverage_pct"),
            f"total_titles={data.get('total_titles')}; min_count={data.get('min_count')}",
        ]
    )
    for r in data.get("nouns") or []:
        w.writerow([r.get("noun"), r.get("count"), r.get("pct"), ""])
    return buf.getvalue()


def title_verbs_by_family_export_csv(data: dict[str, Any], *, scope: str = "active") -> str:
    import io

    buf = io.StringIO()
    w = ms._csv_writer(buf)
    w.writerow(["# job-hunter market title verbs by role family", f"scope={scope}"])
    w.writerow(["family", "verb", "count", "pct", "detail"])
    for fam in data.get("families") or []:
        if not fam.get("verbs"):
            w.writerow([fam.get("family"), "", fam.get("n"), fam.get("coverage_pct"), "no verbs above min_count"])
            continue
        for r in fam.get("verbs") or []:
            w.writerow([fam.get("family"), r.get("verb"), r.get("count"), r.get("pct"), ""])
    return buf.getvalue()
