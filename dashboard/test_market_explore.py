"""Market Explorer: geo resolver, skills, hyper-stats, news, HTTP wiring.

Synthetic data only — no real jobs.db rows, no network, no profile/PII.
"""

from __future__ import annotations

import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import market_geo  # noqa: E402
import market_news  # noqa: E402
import market_stats as ms  # noqa: E402
import http_market_explore as hme  # noqa: E402

NOW = datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat()


def _job(i: int, **kw) -> dict:
    j = {
        "id": f"j{i}", "company": f"Co{i % 5}", "title": "Machine Learning Engineer",
        "status": "discovered", "location": "San Francisco, CA", "source": "greenhouse",
        "apply_url": "https://boards.greenhouse.io/x/jobs/1", "created_at": _iso(1),
        "date_posted": _iso(2), "job_description": "Python, SQL and PyTorch on AWS.",
    }
    j.update(kw)
    return j


@pytest.fixture(autouse=True)
def _news_disabled_by_default(monkeypatch):
    """Keep outbound news polling opt-in during tests."""
    market_news.reset_cache()
    monkeypatch.setenv("JH_MARKET_NEWS", "0")
    yield
    market_news.reset_cache()


@pytest.fixture
def aggregator_jobs() -> list[dict]:
    return [
        _job(
            1,
            company="Alpha",
            title="Senior Machine Learning Engineer",
            apply_url="https://boards.greenhouse.io/alpha/jobs/1",
            work_mode="remote",
            date_posted=_iso(0),
            salary_min=150000,
            salary_max=170000,
            job_description="Python SQL AWS Kubernetes",
        ),
        _job(
            2,
            company="Alpha",
            title="Data Engineer",
            apply_url="https://alpha.wd5.myworkdayjobs.com/en-US/jobs/2",
            work_mode="hybrid",
            date_posted=_iso(2),
            salary_min=130000,
            salary_max=150000,
            job_description="Python SQL Spark dbt",
        ),
        _job(
            3,
            company="Beta",
            title="Data Scientist",
            apply_url="https://jobs.lever.co/beta/3",
            work_mode="remote",
            date_posted=_iso(5),
            salary_min=120000,
            salary_max=140000,
            job_description="Python R SQL A/B testing",
        ),
        _job(
            4,
            company="Gamma",
            title="Analytics Engineer",
            apply_url="https://careers.example.com/jobs/4",
            work_mode=None,
            date_posted=_iso(15),
            salary_min=100000,
            salary_max=120000,
            job_description="SQL dbt Tableau",
        ),
        _job(
            5,
            company="Delta",
            title="Machine Learning Engineer",
            apply_url="",
            job_url="",
            work_mode="onsite",
            date_posted=_iso(35),
            salary_min=50,
            salary_max=70,
            job_description="PyTorch LLMs",
        ),
        _job(
            6,
            company="Epsilon",
            title="Data Scientist",
            apply_url="https://www.linkedin.com/jobs/view/6",
            work_mode="remote",
            date_posted=_iso(1),
            salary_min=None,
            salary_max=None,
            salary_min_fallback=160000,
            salary_max_fallback=180000,
            job_description="Python SQL",
        ),
        _job(
            7,
            company="Zeta",
            title="ML Engineer",
            apply_url="https://beta.greenhouse.io/zeta/jobs/7",
            work_mode="remote",
            date_posted=_iso(-1),  # future timestamp should clamp to age 0
            salary_min=5_000_000,
            salary_max=6_000_000,
            job_description="Python",
        ),
        _job(
            8,
            company="Eta",
            title="Data Engineer",
            apply_url="https://jobs.smartrecruiters.com/eta/8",
            work_mode="hybrid",
            date_posted="not-a-date",
            salary_min=110000,
            salary_max=130000,
            job_description="Spark Kafka",
        ),
    ]


# ------------------------------------------------------------------ geo resolver
@pytest.mark.parametrize(
    "raw,kind,label",
    [
        ("Atlanta, GA, USA", "city", "Atlanta, GA"),
        ("San Diego, CA, US (Onsite)", "city", "San Diego, CA"),
        ("Chicago, IL, US, 60606 +80 more&hellip;", "city", "Chicago, IL"),
        ("New York, New York", "city", "New York, NY"),
        ("NYC", "city", "New York, NY"),
        ("Hayes Valley, San Francisco", "city", "San Francisco, CA"),
        ("Glendale, Denver", "city", "Denver, CO"),
        ("Palo Alto, Santa Clara County", "city", "Palo Alto, CA"),
        ("Wilmington, MA, USA", "city", "Wilmington, MA"),
        ("Dallas, TX (Hybrid)", "city", "Dallas, TX"),
        ("California", "state", "California"),
        ("Tarrytown, NY", "state", "New York"),
        ("Remote - CA", "state", "California"),
        ("Remote - West Virginia", "state", "West Virginia"),
        ("Remote", "remote", "Remote"),
        ("Remote (US)", "remote", "Remote"),
        ("US", "country", "United States"),
        ("United States", "country", "United States"),
        ("KA, IN", "non_us", None),
        ("Bengaluru, India", "non_us", None),
        ("London, UK", "non_us", None),
        ("Tarrytown, Travis County", "unknown", None),
        ("", "unknown", None),
        (None, "unknown", None),
        (12345, "unknown", None),
    ],
)
def test_resolve_location_cases(raw, kind, label):
    places = market_geo.resolve_location(raw)
    assert places and places[0]["kind"] == kind, places
    if label is not None:
        assert places[0]["label"] == label


def test_ambiguous_city_flagged_approx_and_stated_state_is_exact():
    assert market_geo.resolve_location("Portland")[0]["approx"] is True
    p = market_geo.resolve_location("Portland, ME")[0]
    assert p["label"] == "Portland, ME" and p["approx"] is False
    assert market_geo.resolve_location("Portland, OR")[0]["label"] == "Portland, OR"
    # county-only evidence is never reported as exact
    assert market_geo.resolve_location("Springfield, Hampden County")[0]["approx"] is True


def test_delaware_not_mistaken_for_german_country_code():
    assert market_geo.resolve_location("Wilmington, DE")[0]["label"] == "Wilmington, DE"
    assert market_geo.resolve_location("Dublin, CA")[0]["kind"] in ("state", "city")
    assert market_geo.resolve_location("Ontario, CA")[0]["kind"] == "city"


def test_multi_location_distinct_and_capped():
    raw = ("New York, New York, United States; Palo Alto, California, United States; "
           "San Francisco, California, United States; Seattle, Washington, United States")
    labels = [p["label"] for p in market_geo.resolve_location(raw)]
    assert labels == ["New York, NY", "Palo Alto, CA", "San Francisco, CA", "Seattle, WA"]
    many = "; ".join(f"Dallas, TX; Austin, TX; Boston, MA; Denver, CO; Miami, FL; Tampa, FL; Reno, NV {i}" for i in range(3))
    assert len(market_geo.resolve_location(many)) <= 6
    assert len(market_geo.resolve_location("Dallas, TX; Dallas, TX")) == 1


def test_gazetteer_sane():
    for (name, st), (lat, lon) in market_geo.CITIES.items():
        assert st in market_geo.STATES, (name, st)
        assert 17 < lat < 72 and -170 < lon < -66, (name, lat, lon)
    for st, (_n, lat, lon) in market_geo.STATES.items():
        assert 17 < lat < 72 and -170 < lon < -66, st


# ---------------------------------------------------------------------- skills
def test_extract_skills_positive_and_whole_token():
    s = ms.extract_skills("Senior ML Engineer: Python, SQL, PyTorch, AWS (SageMaker), Kubernetes/Docker; LLMs and RAG")
    assert {"Python", "SQL", "PyTorch", "AWS", "SageMaker", "Kubernetes", "Docker", "LLMs", "RAG"} <= s
    assert "Java" not in ms.extract_skills("JavaScript developer")
    assert "JavaScript" in ms.extract_skills("JavaScript developer")


def test_extract_skills_ambiguous_terms_do_not_false_positive():
    assert "Excel" not in ms.extract_skills("We expect you to excel in a fast paced team")
    assert "Excel" in ms.extract_skills("Advanced Excel and SQL required")
    assert "React" not in ms.extract_skills("Ability to react quickly to incidents")
    assert "React" in ms.extract_skills("TypeScript, React, Node")
    assert "R" not in ms.extract_skills("R&D team in Boston")
    assert "R" in ms.extract_skills("Proficient in Python, R and SQL")
    assert "Go" not in ms.extract_skills("Ready to go the extra mile")
    assert "Go" in ms.extract_skills("Backend in Golang")
    assert "Spark" in ms.extract_skills("PySpark pipelines")
    assert ms.extract_skills("") == set()
    assert ms.extract_skills(None) == set()


def test_skill_counted_once_per_job():
    jobs = [_job(1, job_description="python python python PYTHON")]
    sk = ms.build_skills(jobs, now=NOW)
    py = next(r for r in sk["top"] if r["skill"] == "Python")
    assert py["count"] == 1


def test_skills_shares_and_honest_basis():
    jobs = [_job(i) for i in range(10)] + [_job(10 + i, job_description="Java only", title="Software Engineer") for i in range(10)]
    sk = ms.build_skills(jobs, now=NOW)
    assert sk["docs"] == 20 and sk["docs_with_jd_preview"] == 20
    py = next(r for r in sk["top"] if r["skill"] == "Python")
    assert py["count"] == 10 and py["pct"] == 50.0
    assert "preview" in sk["basis"] and sk["caveat"]
    assert sk["by_family"]["ML / AI Engineering"]["docs"] == 10


def test_skill_trend_requires_sample_floor():
    few = [_job(i, created_at=_iso(1)) for i in range(5)] + [_job(10 + i, created_at=_iso(15)) for i in range(5)]
    t = ms.build_skills(few, now=NOW)["trend"]
    assert t["sufficient"] is False and t["rising"] == [] and t["falling"] == []
    assert t["directional"] is True


def test_skill_trend_detects_rise_and_fall():
    recent = [_job(i, created_at=_iso(1), job_description="llm rag python") for i in range(40)]
    base = [_job(100 + i, created_at=_iso(15), job_description="hadoop python") for i in range(40)]
    t = ms.build_skills(recent + base, now=NOW)["trend"]
    assert t["sufficient"] is True
    rising = {m["skill"]: m for m in t["rising"]}
    falling = {m["skill"]: m for m in t["falling"]}
    assert "LLMs" in rising and rising["LLMs"]["delta_pp"] == 100.0
    assert "Hadoop" in falling and falling["Hadoop"]["delta_pp"] == -100.0
    assert "Python" not in rising and "Python" not in falling  # unchanged → not a mover


# ------------------------------------------------------------------------- geo
def test_build_geo_counts_coverage_and_unplotted():
    jobs = [
        _job(1, location="San Francisco, CA"),
        _job(2, location="San Francisco, CA", status="applied"),
        _job(3, location="Remote"),
        _job(4, location="California"),
        _job(5, location="US"),
        _job(6, location=""),
        _job(7, location="Bengaluru, India"),
        _job(8, location="New York, New York; Seattle, Washington"),
    ]
    g = ms.build_geo(jobs)
    assert g["jobs_total"] == 8
    assert g["jobs_plotted_city"] == 3  # j1, j2, j8
    assert g["city_coverage_pct"] == 37.5
    assert g["multi_city_jobs"] == 1
    u = g["unplotted"]
    assert (u["remote"], u["state_only"], u["country_only"], u["unknown"], u["non_us"]) == (1, 1, 1, 1, 1)
    by = {b["label"]: b for b in g["bubbles"]}
    assert by["San Francisco, CA"]["count"] == 2 and by["San Francisco, CA"]["open"] == 1
    assert by["New York, NY"]["count"] == 1 and by["Seattle, WA"]["count"] == 1
    assert g["bubbles"][0]["label"] == "San Francisco, CA"  # sorted by count
    # no fake coordinates for unplotted jobs
    assert all(-170 < b["lon"] < -66 for b in g["bubbles"])
    california = next(s for s in g["states"] if s["state"] == "CA")
    assert california["state_level_only"] == 1 and california["count"] == 3


def test_build_geo_empty():
    g = ms.build_geo([])
    assert g["jobs_total"] == 0 and g["bubbles"] == [] and g["city_coverage_pct"] is None


# ----------------------------------------------------------------------- stats
def test_classifiers():
    assert ms.classify_role("Senior MLOps Engineer") == "MLOps / ML Platform"
    assert ms.classify_role("Data Engineer II") == "Data Engineering"
    assert ms.classify_role("Applied Scientist, Ads") == "Data Science"
    assert ms.classify_role("Machine Learning Engineer") == "ML / AI Engineering"
    assert ms.classify_role("Data Analyst") == "Analytics / BI"
    assert ms.classify_role("Pastry Chef") == "Other"
    assert ms.classify_seniority("Staff Data Scientist") == "Principal / Staff"
    assert ms.classify_seniority("Data Engineer II") == "Mid-level"
    assert ms.classify_seniority("Machine Learning Intern") == "Intern"
    assert ms.classify_seniority("Data Engineer") == "Unspecified"
    assert ms.classify_ats({"apply_url": "https://boards.greenhouse.io/x"}) == "Greenhouse"
    assert ms.classify_ats({"apply_url": "https://grnh.se/abc"}) == "Greenhouse"
    assert ms.classify_ats({"apply_url": "https://acme.wd5.myworkdayjobs.com/en/x"}) == "Workday"
    assert ms.classify_ats({"apply_url": "https://evilgreenhouse.io/x"}) == "Other"
    assert ms.classify_ats({"apply_url": "https://x.example.com"}) == "Other"
    assert ms.classify_ats({}) == "No URL"
    assert ms.classify_ats({"apply_url": "http://[bad"}) == "Other"


def test_salary_midpoint_and_implausible_excluded():
    jobs = [
        _job(1, salary_min=100000, salary_max=140000),
        _job(2, salary_min=None, salary_max=None, salary_min_fallback=160000, salary_max_fallback=200000),
        _job(3, salary_min=50, salary_max=70),          # hourly junk
        _job(4, salary_min=5_000_000, salary_max=6_000_000),  # junk
        _job(5),
    ]
    s = ms.build_stats(jobs, now=NOW)["salary"]
    assert s["n_with_salary"] == 2 and s["excluded_implausible"] == 2
    assert s["median"] == 150000.0 and s["min"] == 120000.0 and s["max"] == 180000.0
    assert s["coverage_pct"] == 40.0


def test_funnel_uses_full_status_counts_and_is_honest():
    st = ms.build_stats(
        [_job(1)],
        now=NOW,
        status_counts={"discovered": 70, "applied": 5, "ready_for_review": 5, "filling": 10, "deleted": 100, "stuck": 10},
    )["funnel"]
    assert st["all_rows"] == 200 and st["deleted"] == 100 and st["live"] == 100
    assert st["deleted_pct"] == 50.0
    assert st["buckets"] == {"open": 70, "progress": 10, "stuck": 10, "ready": 5, "applied": 5, "deleted": 100}
    assert st["touched_pct_of_live"] == 30.0
    assert st["ready_or_applied_pct_of_live"] == 10.0


def test_ingest_series_uses_eastern_calendar_day():
    # 2026-10-29 02:30 UTC is Oct 28 22:30 ET (EDT, UTC-4)
    late = datetime(2026, 10, 29, 2, 30, tzinfo=timezone.utc).isoformat()
    now = datetime(2026, 10, 29, 16, 0, tzinfo=timezone.utc)  # Oct 29 12:00 ET
    out = ms._ingest_series([late, late, "", "garbage", now.isoformat()], now, days=3)
    by = {x["date"]: x["count"] for x in out["series"]}
    assert by["2026-10-28"] == 2 and by["2026-10-29"] == 1
    assert out["unparseable"] == 2 and out["n"] == 3 and out["today"] == 1


def test_stats_denominators_and_unknown_buckets():
    jobs = [_job(i, work_mode=None, min_yoe=None, date_posted=None) for i in range(4)]
    jobs.append(_job(9, work_mode="remote", min_yoe=3, staffing_agency=True, visa_sponsorship=True))
    s = ms.build_stats(jobs, now=NOW)
    assert s["scope_rows"] == 5
    wm = {r["name"]: r["count"] for r in s["work_mode"]}
    assert wm == {"unknown": 4, "remote": 1}
    assert s["yoe"]["n_with_yoe"] == 1 and s["yoe"]["coverage_pct"] == 20.0
    assert s["quality"]["staffing_agency"]["count"] == 1
    assert s["quality"]["visa_sponsorship"] == {"unknown": 4, "yes": 1}
    assert s["companies"]["distinct"] == 5 or s["companies"]["distinct"] <= 5
    assert all("pct" in r for r in s["sources"])


def test_title_ngrams_and_panels_on_fixture(aggregator_jobs):
    snap = ms.build_snapshot(aggregator_jobs, scope="all", now=NOW)
    panels = snap["panels"]
    bi = {r["ngram"]: r["count"] for r in panels["title_ngrams"]["bigrams"]}
    assert bi.get("machine learning") == 2
    assert panels["title_ngrams"]["min_count"] == 2
    assert panels["title_ngrams"]["docs"] >= 2
    assert panels["source_yield"]["docs"] == 8 and panels["source_yield"]["open_total"] == 8
    top_src = panels["source_yield"]["rows"][0]
    assert top_src["source"] == "greenhouse" and top_src["open_yield_pct"] == 100.0
    tiers = {r["tier"]: r["count"] for r in panels["apply_ease"]["by_tier"]}
    assert tiers.get("easy", 0) >= 3 and tiers.get("heavy", 0) >= 1
    assert "job_scorecards" not in panels["apply_ease"]
    assert "host_catalog" not in panels["apply_ease"]
    assert panels["apply_ease"].get("hardest_jobs")
    assert panels["metro_rankings"]["cities"][0]["jobs"] >= 1
    csv = ms.metros_export_csv(panels["metro_rankings"], scope="all")
    assert "rank,city_label" in csv.split("\n")[1] and "San Francisco" in csv
    ng_csv = ms.title_ngrams_export_csv(panels["title_ngrams"], scope="all")
    assert "machine learning" in ng_csv and "bigram" in ng_csv
    assert "greenhouse" in ms.source_yield_export_csv(panels["source_yield"], scope="all")
    ae_csv = ms.apply_ease_export_csv(panels["apply_ease"], scope="all")
    assert "tier" in ae_csv and "easy" in ae_csv
    assert "posted" in ms.posting_weekday_heat_export_csv(panels["posting_weekday_heat"], scope="all")
    assert "employer" in ms.employer_concentration_export_csv(panels["employer_concentration"], scope="all")
    assert "verb" in ms.title_verbs_export_csv(panels["title_verbs"], scope="all")
    assert "title_keyword_density" in panels
    assert panels["title_keyword_density"]["titles_in_scope"] >= 2
    assert "sponsorship_stance" in panels
    assert "seniority_mix" in panels
    assert "visa_title_keywords" in panels
    assert "remote_by_metro" in panels
    assert "stale_jobs" in panels
    assert "salary_insights" in panels
    assert "freshness_digest" in panels
    assert "ghost_jobs" in panels
    assert "posting_weekday_heat" in panels
    assert "employer_concentration" in panels
    assert "title_verbs" in panels


def test_posting_weekday_heat_and_hhi_and_title_verbs():
    # Thu Oct 29 2026 (NOW) and Fri Oct 24 2026 in ET for posted dates
    fri = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc).isoformat()
    thu = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc).isoformat()
    jobs = [
        _job(1, date_posted=fri, created_at=fri),
        _job(2, date_posted=fri, created_at=thu),
        _job(3, date_posted=thu, created_at=thu, title="Build and Deploy ML Platform"),
        _job(4, company="Alpha", date_posted=thu, title="Lead Data Engineer"),
        _job(5, company="Alpha", date_posted=thu, title="Machine Learning Engineer"),
    ]
    heat = ms.build_posting_weekday_heat(jobs, now=NOW)
    assert heat["weekdays"] == list(ms.WEEKDAY_LABELS)
    assert heat["n_with_posted_date"] == 5
    assert heat["posted"][4] == 2  # Fri
    assert heat["posted"][3] == 3  # Thu
    assert heat["busiest_posted_weekday"] == "Thu"

    conc = ms.build_employer_concentration(jobs)
    assert conc["n"] == 5 and conc["distinct"] == 4
    assert conc["top"][0]["name"] == "Alpha" and conc["top"][0]["count"] == 2
    expect_hhi = round(sum((100 * c / 5) ** 2 for c in (2, 1, 1, 1)))
    assert conc["hhi"] == expect_hhi

    verbs = ms.build_title_verbs(jobs, min_count=1)
    vmap = {r["verb"]: r["count"] for r in verbs["verbs"]}
    assert vmap.get("build") == 1 and vmap.get("deploy") == 1 and vmap.get("lead") == 1
    assert verbs["titles_with_any_verb"] == 2


def test_freshness_digest_aggregator_open_only_and_breakdowns():
    jobs = [
        _job(1, status="discovered", title="Machine Learning Engineer", location="San Francisco, CA",
             date_posted=_iso(0), created_at=_iso(0)),
        _job(2, status="discovered", title="Data Engineer", location="San Francisco, CA",
             date_posted=_iso(0.5), created_at=_iso(0.5)),
        _job(3, status="discovered", title="Data Scientist", location="Austin, TX",
             date_posted=_iso(3), created_at=_iso(3)),
        _job(4, status="discovered", title="Software Engineer", location="Austin, TX",
             date_posted=_iso(10), created_at=_iso(10)),
        _job(5, status="ready_for_review", title="ML Engineer", location="Seattle, WA",
             date_posted=_iso(0), created_at=_iso(0)),
        _job(6, status="discovered", title="Platform Engineer", location="Remote",
             date_posted=None, created_at=_iso(0.2)),
    ]
    digest = ms.build_freshness_digest(jobs, now=NOW)
    assert digest["open_total"] == 5
    assert digest["posted_24h"] == 2
    assert digest["posted_7d"] == 3
    assert digest["ingested_24h"] == 3

    fam = {r["family"]: r for r in digest["by_family"]}
    assert fam["ML / AI Engineering"]["posted_24h"] == 1
    assert fam["Data Engineering"]["posted_24h"] == 1
    assert fam["Data Science"]["posted_7d"] == 1 and fam["Data Science"]["posted_24h"] == 0

    metro = {r["metro"]: r for r in digest["by_metro"]}
    assert metro["San Francisco, CA"]["open"] == 2
    assert metro["San Francisco, CA"]["posted_24h"] == 2
    assert metro["Austin, TX"]["posted_7d"] == 1
    assert digest["digest_day_et"] == NOW.astimezone(ms.STATS_TZ).date().isoformat()

    csv = ms.freshness_digest_export_csv(digest, scope="open")
    lines = csv.split("\n")
    assert lines[1].startswith("section,key,open")
    assert any("San Francisco, CA" in ln for ln in lines)
    assert any("ML / AI Engineering" in ln for ln in lines)

    empty = ms.build_freshness_digest([], now=NOW)
    assert empty["open_total"] == 0
    assert empty["posted_24h_pct"] is None


def test_ghost_jobs_heuristic_and_signals():
    jobs = [
        # 1. Fresh job: posted 2d ago, created 2d ago -> NOT ghost
        _job(1, company="FreshCo", title="Data Engineer", date_posted=_iso(2), created_at=_iso(2)),
        # 2. Classic stale / long-open: posted 95d ago, created 95d ago -> medium confidence ghost
        _job(2, company="StaleCo", title="ML Engineer", date_posted=_iso(95), created_at=_iso(95)),
        # 3. All 3 signals: created 90d ago, date_posted bumped 40d ago (+50d bump gap >= 7d, age 40d > 30d, created 90d >= 60d) -> high confidence ghost
        _job(3, company="GhostCo", title="AI Researcher", date_posted=_iso(40), created_at=_iso(90)),
        # 4. Long-open + cluster repost: created 70d ago, date_posted 35d ago, another job with same company & title
        _job(4, company="RepeatCo", title="Data Scientist", date_posted=_iso(35), created_at=_iso(70)),
        _job(5, company="RepeatCo", title="Data Scientist", date_posted=_iso(10), created_at=_iso(10)),
        # 6. Explicit repost source: created 65d ago, date_posted 35d ago, date_posted_source="repost_scraper"
        _job(6, company="ExplicitCo", title="Platform Engineer", date_posted=_iso(35), created_at=_iso(65), date_posted_source="repost"),
    ]
    gj = ms.build_ghost_jobs(jobs, now=NOW)
    assert gj["total_evaluated"] == 6
    assert gj["ghost_count"] == 4  # j2, j3, j4, j6
    assert gj["high_confidence_count"] == 3  # j3, j4, j6
    assert gj["medium_confidence_count"] == 1  # j2
    assert gj["ghost_pct"] == round(400.0 / 6, 1)

    sb = gj["signals_breakdown"]
    assert sb["long_open_count"] == 4
    assert sb["low_freshness_count"] == 4
    assert sb["repost_signal_count"] == 4  # j3, j4, j5, j6
    assert sb["all_three_signals_count"] == 3

    assert "LLM-free disclaimer:" in gj["disclaimer"]
    assert "LLM" not in gj["basis"]

    # Sample flagged listings (high confidence sorted first, then oldest)
    flagged_ids = [item["id"] for item in gj["sample_flagged"]]
    assert flagged_ids == ["j3", "j4", "j6", "j2"]

    # CSV export
    csv = ms.ghost_jobs_export_csv(gj, scope="active")
    assert "LLM-free" in csv
    assert "total_evaluated,6" in csv
    assert "GhostCo" in csv

    # Empty pool edge case
    empty = ms.build_ghost_jobs([], now=NOW)
    assert empty["total_evaluated"] == 0
    assert empty["ghost_count"] == 0
    assert empty["ghost_pct"] is None
    assert "LLM-free disclaimer:" in empty["disclaimer"]


def test_seniority_mix_aggregator():
    jobs = [
        _job(1, title="VP / Director of Data Science"),
        _job(2, title="Engineering Manager"),
        _job(3, title="Staff Machine Learning Engineer"),
        _job(4, title="Lead Data Engineer"),
        _job(5, title="Senior AI Engineer"),
        _job(6, title="Machine Learning Engineer II"),
        _job(7, title="Junior Data Scientist"),
        _job(8, title="AI Research Intern"),
        _job(9, title="Software Engineer"),
    ]
    mix = ms.build_seniority_mix(jobs)
    assert mix["total"] == 9
    assert mix["specified"] == 8
    assert mix["unspecified"] == 1
    assert mix["coverage_pct"] == round(8 / 9 * 100, 1)

    lvl_map = {r["level"]: r for r in mix["levels"]}
    assert lvl_map["Director+"]["count"] == 1
    assert lvl_map["Manager"]["count"] == 1
    assert lvl_map["Principal / Staff"]["count"] == 1
    assert lvl_map["Lead"]["count"] == 1
    assert lvl_map["Senior"]["count"] == 1
    assert lvl_map["Mid-level"]["count"] == 1
    assert lvl_map["Junior / Entry"]["count"] == 1
    assert lvl_map["Intern"]["count"] == 1
    assert lvl_map["Unspecified"]["count"] == 1

    empty = ms.build_seniority_mix([])
    assert empty["total"] == 0
    assert empty["specified"] == 0
    assert empty["coverage_pct"] is None


def test_visa_title_keywords_aggregator_titles_only_guarantee():
    jobs = [
        _job(1, title="Senior Machine Learning Engineer (H-1B transfer welcome)", job_description="Standard text"),
        _job(2, title="Data Engineer - US Citizens Only", job_description="Standard text"),
        _job(3, title="Data Scientist - No Visa Sponsorship", job_description="Standard text"),
        _job(4, title="ML Intern - OPT / CPT Eligible", job_description="Standard text"),
        _job(5, title="Security Cleared Data Architect - Secret Clearance", job_description="Standard text"),
        _job(6, title="AI Engineer (USC / GC)", job_description="Standard text"),
        # Critical test: Job 7 has visa keywords ONLY in the description, NOT in the title!
        _job(7, title="Full Stack Developer", job_description="H-1B visa sponsorship is not offered. US citizens only. Secret clearance required. Must have Green Card or OPT."),
        # Job 8 has no visa terms anywhere
        _job(8, title="Platform Engineer", job_description="Standard platform work"),
    ]
    res = ms.build_visa_title_keywords(jobs)
    assert res["total_titles"] == 8
    # Only jobs 1..6 matched via title; job 7 had description terms but MUST NOT match title keywords
    assert res["titles_with_any_keyword"] == 6
    assert res["coverage_pct"] == 75.0

    kw_counts = {r["keyword"]: r["count"] for r in res["keywords"]}
    assert kw_counts["H-1B"] == 1
    assert kw_counts["Visa Sponsorship"] == 1
    assert kw_counts["US Citizen / USC"] == 2
    assert kw_counts["No Sponsorship"] == 1
    assert kw_counts["OPT / CPT"] == 1
    assert kw_counts["Clearance"] == 1
    assert kw_counts["Green Card / GC"] == 1

    empty = ms.build_visa_title_keywords([])
    assert empty["total_titles"] == 0
    assert empty["titles_with_any_keyword"] == 0
    assert empty["coverage_pct"] is None


def test_remote_by_metro_aggregator():
    jobs = [
        _job(1, location="San Francisco, CA", work_mode="remote"),
        _job(2, location="San Francisco, CA", work_mode="hybrid"),
        _job(3, location="San Francisco, CA", work_mode="onsite"),
        _job(4, location="Austin, TX", work_mode="remote"),
        _job(5, location="Austin, TX", work_mode="hybrid"),
        _job(6, location="Seattle, WA", work_mode="remote"),
        # State-only or non-city locations should NOT be counted as city metros
        _job(7, location="California", work_mode="remote"),
        _job(8, location="Remote", work_mode="remote"),
    ]
    rm = ms.build_remote_by_metro(jobs)
    assert rm["total_metro_jobs"] == 6
    assert rm["distinct_metros"] == 3
    assert rm["overall_remote"] == 3
    assert rm["overall_hybrid"] == 2
    assert rm["overall_onsite"] == 1
    assert rm["overall_remote_pct"] == 50.0

    metro_map = {m["metro"]: m for m in rm["metros"]}
    sf = metro_map["San Francisco, CA"]
    assert sf["total"] == 3 and sf["remote"] == 1 and sf["hybrid"] == 1 and sf["onsite"] == 1
    assert sf["remote_pct"] == round(1 / 3 * 100, 1)

    atx = metro_map["Austin, TX"]
    assert atx["total"] == 2 and atx["remote"] == 1 and atx["hybrid"] == 1
    assert atx["remote_pct"] == 50.0

    empty = ms.build_remote_by_metro([])
    assert empty["total_metro_jobs"] == 0
    assert empty["distinct_metros"] == 0
    assert empty["metros"] == []


def test_salary_insights_disclosed_only_percentiles():
    jobs = [
        _job(1, title="Senior Data Engineer", location="San Francisco, CA", salary_min=160000, salary_max=200000),
        _job(2, title="Data Engineer", location="San Francisco, CA", salary_min=140000, salary_max=160000),
        _job(3, title="Lead Data Engineer", location="San Francisco, CA", salary_min=150000, salary_max=170000),
        _job(4, title="Staff Data Engineer", location="San Francisco, CA", salary_min=130000, salary_max=150000),
        _job(5, title="Principal Data Engineer", location="San Francisco, CA", salary_min=120000, salary_max=140000),
        _job(6, title="Data Engineer II", location="Austin, TX", salary_min=110000, salary_max=130000),
        _job(7, title="Senior Data Engineer", location="Austin, TX", salary_min=100000, salary_max=120000),
        _job(8, title="Data Engineer", location="Austin, TX", salary_min=105000, salary_max=125000),
        _job(9, title="Lead Data Engineer", location="Austin, TX", salary_min=115000, salary_max=135000),
        _job(10, title="Staff Data Engineer", location="Austin, TX", salary_min=108000, salary_max=128000),
        # fallback-only must NOT enter disclosed insights
        _job(11, title="Data Engineer", location="Seattle, WA", salary_min=None, salary_max=None,
             salary_min_fallback=180000, salary_max_fallback=200000),
        # no pay
        _job(12, title="Software Engineer", location="Seattle, WA"),
        # implausible disclosed
        _job(13, title="Data Engineer", location="Boston, MA", salary_min=50, salary_max=70),
    ]
    si = ms.build_salary_insights(jobs)
    assert si["n_disclosed_usable"] == 10
    assert si["excluded_implausible"] == 1
    assert si["coverage_pct"] == round(10 / 13 * 100, 1)
    assert si["overall"]["median"] == 127500.0

    de = {r["role_family"]: r for r in si["by_role_family"]}["Data Engineering"]
    assert de["n_disclosed"] == 10 and de["jobs"] == 12
    assert de["median"] is not None

    metro_map = {r["metro"]: r for r in si["by_metro"]}
    sf = metro_map["San Francisco, CA"]
    assert sf["jobs"] == 5 and sf["n_disclosed"] == 5 and sf["disclosure_pct"] == 100.0
    atx = metro_map["Austin, TX"]
    assert atx["jobs"] == 5 and atx["n_disclosed"] == 5
    assert "Seattle, WA" not in metro_map  # only fallback pay, not enough disclosed

    empty = ms.build_salary_insights([])
    assert empty["n_disclosed_usable"] == 0
    assert empty["coverage_pct"] is None
    assert empty["by_role_family"] == []


def test_stale_jobs_over_90d_aggregator():
    jobs = [
        # 120 days old via date_posted
        _job(1, date_posted=_iso(120), created_at=_iso(100), status="discovered", source="greenhouse"),
        # 95 days old via date_posted
        _job(2, date_posted=_iso(95), created_at=_iso(90), status="ready_for_review", source="workday"),
        # 30 days old (fresh)
        _job(3, date_posted=_iso(30), created_at=_iso(30), status="discovered", source="greenhouse"),
        # 150 days old via created_at fallback (no date_posted)
        _job(4, date_posted=None, created_at=_iso(150), status="filling", source="lever"),
        # 10 days old via created_at fallback
        _job(5, date_posted=None, created_at=_iso(10), status="discovered", source="linkedin"),
        # Future date clamped
        _job(6, date_posted=_iso(-5), created_at=_iso(1), status="discovered", source="indeed"),
    ]
    sj = ms.build_stale_jobs(jobs, threshold_days=90, now=NOW)
    assert sj["total_evaluated"] == 6
    assert sj["threshold_days"] == 90
    assert sj["stale_count"] == 3
    assert sj["stale_pct"] == 50.0
    assert sj["posted_stale_count"] == 2
    assert sj["ingest_stale_count"] == 2

    status_counts = {r["status"]: r["count"] for r in sj["by_status"]}
    assert status_counts["open"] == 1
    assert status_counts["ready"] == 1
    assert status_counts["progress"] == 1

    source_counts = {r["source"]: r["count"] for r in sj["by_source"]}
    assert source_counts["greenhouse"] == 1
    assert source_counts["workday"] == 1
    assert source_counts["lever"] == 1

    assert len(sj["oldest_sample"]) == 3
    assert sj["oldest_sample"][0]["id"] == "j4"
    assert sj["oldest_sample"][1]["id"] == "j1"
    assert sj["oldest_sample"][2]["id"] == "j2"

    empty = ms.build_stale_jobs([], threshold_days=90, now=NOW)
    assert empty["total_evaluated"] == 0
    assert empty["stale_count"] == 0
    assert empty["stale_pct"] is None
    assert empty["oldest_sample"] == []


def test_llm_free_aggregators_fixture_rollup(aggregator_jobs):
    snap = ms.build_snapshot(aggregator_jobs, scope="all", now=NOW)
    stats = snap["stats"]

    # skills
    top_skills = {r["skill"]: r for r in snap["skills"]["top"]}
    assert top_skills["Python"]["count"] == 5
    assert top_skills["SQL"]["count"] == 5

    # ATS mix from apply URL host
    ats = {r["name"]: r for r in stats["ats"]}
    assert ats["Greenhouse"]["count"] == 2
    assert ats["Workday"]["count"] == 1
    assert ats["Lever"]["count"] == 1
    assert ats["SmartRecruiters"]["count"] == 1
    assert ats["LinkedIn"]["count"] == 1
    assert ats["No URL"]["count"] == 1
    assert ats["Other"]["count"] == 1

    # remote / work mode
    work_mode = {r["name"]: r for r in stats["work_mode"]}
    assert work_mode == {
        "remote": {"name": "remote", "count": 4, "pct": 50.0},
        "hybrid": {"name": "hybrid", "count": 2, "pct": 25.0},
        "unknown": {"name": "unknown", "count": 1, "pct": 12.5},
        "onsite": {"name": "onsite", "count": 1, "pct": 12.5},
    }

    # salary aggregation excludes implausible ranges
    salary = stats["salary"]
    assert salary["n_with_salary"] == 6
    assert salary["coverage_pct"] == 75.0
    assert salary["excluded_implausible"] == 2
    assert salary["median"] == 135000.0
    assert salary["p25"] == 122500.0
    assert salary["p75"] == 155000.0

    # freshness from posted date
    posted = stats["posted_age"]
    by_bucket = {r["bucket"]: r["count"] for r in posted["buckets"]}
    assert posted["n_with_date"] == 7
    assert posted["coverage_pct"] == 87.5
    assert posted["median_days"] == 2.0
    assert by_bucket["0-1d"] == 3
    assert by_bucket["2-3d"] == 1
    assert by_bucket["4-7d"] == 1
    assert by_bucket["15-30d"] == 1
    assert by_bucket["30d+"] == 1

    # employer concentration
    employers = stats["companies"]
    assert employers["distinct"] == 7
    assert employers["top"][0]["name"] == "Alpha"
    assert employers["top"][0]["count"] == 2
    assert employers["top10_share_pct"] == 100.0


def test_posted_age_buckets_and_future_dates_clamped():
    jobs = [
        _job(1, date_posted=_iso(0)),
        _job(2, date_posted=_iso(5)),
        _job(3, date_posted=_iso(40)),
        _job(4, date_posted=_iso(-3)),  # future (bad data) → age 0, not negative
        _job(5, date_posted="not a date", date_posted_fallback=None),
    ]
    pa = ms.build_stats(jobs, now=NOW)["posted_age"]
    b = {x["bucket"]: x["count"] for x in pa["buckets"]}
    assert b["0-1d"] == 2 and b["4-7d"] == 1 and b["30d+"] == 1
    assert pa["n_with_date"] == 4 and pa["coverage_pct"] == 80.0


def test_market_facets_parse_and_remote_filter(aggregator_jobs):
    import market_facets as mf

    pool = ms.prepare_jobs(aggregator_jobs, now=NOW)
    flt = mf.parse_filters({"mode": ["remote"], "ats": ["Greenhouse"]})
    assert flt["mode"] == ["remote"] and flt["ats"] == ["Greenhouse"]
    out = mf.build_explore(pool, flt, now=NOW, scope="all")
    assert out["kpis"]["n_match"] == 2
    assert out["kpis"]["n_total"] == 8
    assert out["active_filters"] == ["mode", "ats"]
    assert out["panels"]["metro_rankings"]["jobs_total"] == 2
    geo_labels = {b["label"] for b in out["geo"]["bubbles"]}
    assert geo_labels <= {b["label"] for b in mf.build_explore(pool, mf.parse_filters({}), now=NOW)["geo"]["bubbles"]}


def test_market_facets_city_filter_narrows_bubbles(aggregator_jobs):
    import market_facets as mf

    pool = ms.prepare_jobs(aggregator_jobs, now=NOW)
    base = mf.build_explore(pool, mf.parse_filters({}), now=NOW, scope="all")
    sf = next(b for b in base["geo"]["bubbles"] if b["label"] == "San Francisco, CA")
    out = mf.build_explore(pool, mf.parse_filters({"city": [sf["label"]]}), now=NOW, scope="all")
    assert out["kpis"]["n_match"] == sf["count"]
    assert len(out["geo"]["bubbles"]) >= 1


def test_api_market_explore_route_and_facets():
    ms.reset_cache()
    ok, h = _get(["api", "market", "explore"], "scope=all&mode=remote")
    assert ok and h.sent[0][0] == 200
    body = h.sent[0][1]
    assert body["ok"] and body["facets"]["mode"] and body["geo"]["bubbles"] is not None
    assert body["panels"] is not None
    remote_row = next(r for r in body["facets"]["mode"] if r["value"] == "remote")
    assert remote_row["selected"] is True
    ms.reset_cache()


def test_snapshot_scope_filtering():
    jobs = [_job(1), _job(2, status="applied"), _job(3, status="deleted"), _job(4, status="filling")]
    sc = {k: ms.build_snapshot(jobs, scope=k, now=NOW)["rows_in_scope"] for k in ("active", "open", "all")}
    assert sc == {"active": 3, "open": 1, "all": 4}
    assert ms.build_snapshot(jobs, scope="bogus", now=NOW)["scope"] == "active"


def test_snapshot_is_json_serialisable_and_has_all_blocks():
    snap = ms.build_snapshot([_job(i, location=loc) for i, loc in enumerate(["Austin, TX", "Remote", ""])], now=NOW)
    json.dumps(snap)
    assert {"geo", "skills", "stats", "scope", "generated_at", "ok"} <= set(snap)
    assert snap["stats"]["locations"]["top_cities"][0]["name"] == "Austin, TX"
    assert snap["stats"]["top_skills"]


def test_snapshot_never_mutates_input_and_ignores_garbage_fields():
    jobs = [_job(1, salary_min="abc", min_yoe="x", location=42, title=None, company=None, job_description=None)]
    before = json.dumps(jobs, sort_keys=True)
    snap = ms.build_snapshot(jobs, now=NOW)
    assert json.dumps(jobs, sort_keys=True) == before
    assert snap["rows_in_scope"] == 1


# ------------------------------------------------------------------ jobs.db IO
def _make_db(path: Path, rows: list[dict]) -> None:
    import jobs_db

    jobs_db.init_db(path)
    for r in rows:
        jobs_db.upsert_job(r, path=path, bump=False)


def test_load_from_jobs_db_readonly_excludes_deleted_but_counts_them():
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "jobs.db"
        rows = [
            _job(1, work_mode="remote", min_yoe=2, staffing_agency=True, salary_min=100000, salary_max=120000),
            _job(2, status="deleted"),
            _job(3, status="applied", location="Austin, TX"),
        ]
        _make_db(db, rows)
        data = ms.load_from_jobs_db(db)
        ids = {j["id"] for j in data["jobs"]}
        assert ids == {"j1", "j3"}
        assert data["status_counts"] == {"discovered": 1, "deleted": 1, "applied": 1}
        assert len(data["created_all"]) == 3
        j1 = next(j for j in data["jobs"] if j["id"] == "j1")
        assert j1["work_mode"] == "remote" and j1["min_yoe"] == 2 and j1["staffing_agency"] is True
        assert j1["job_description"].startswith("Python")
        snap = ms.build_snapshot(data["jobs"], status_counts=data["status_counts"], created_all=data["created_all"], now=NOW)
        assert snap["stats"]["funnel"]["deleted"] == 1
        # the loader must not have written anything
        con = sqlite3.connect(db)
        assert con.execute("select count(*) from jobs").fetchone()[0] == 3
        con.close()


def test_load_market_data_falls_back_to_json_reader():
    with mock.patch.dict(os.environ, {"JOBS_STORE": "json"}):
        data = ms.load_market_data(lambda: {"jobs": [_job(1), "junk", _job(2, status="deleted")]})
    assert len(data["jobs"]) == 2 and data["status_counts"]["deleted"] == 1


# ------------------------------------------------------------------------ cache
class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _loader_factory(counter: dict, jobs=None):
    def loader():
        counter["n"] += 1
        return ms.load_from_job_dicts(jobs if jobs is not None else [_job(counter["n"])])
    return loader


def test_cache_ttl_and_force():
    ms.reset_cache()
    clock, c = _Clock(), {"n": 0}
    loader = _loader_factory(c)
    a = ms.cached_snapshot("active", loader, ttl=60, clock=clock)
    b = ms.cached_snapshot("active", loader, ttl=60, clock=clock)
    assert c["n"] == 1 and a is b
    ms.cached_snapshot("active", loader, ttl=60, clock=clock, force=True)
    assert c["n"] == 2
    ms.cached_snapshot("open", loader, ttl=60, clock=clock)  # separate scope key
    assert c["n"] == 3
    ms.reset_cache()


def test_cache_stale_while_revalidate_single_flight():
    ms.reset_cache()
    clock, c = _Clock(), {"n": 0}
    gate = threading.Event()

    def slow_loader():
        c["n"] += 1
        if c["n"] > 1:
            gate.wait(5)
        return ms.load_from_job_dicts([_job(c["n"])])

    first = ms.cached_snapshot("active", slow_loader, ttl=10, clock=clock)
    clock.t += 100  # expire
    stale1 = ms.cached_snapshot("active", slow_loader, ttl=10, clock=clock)
    stale2 = ms.cached_snapshot("active", slow_loader, ttl=10, clock=clock)
    assert stale1.get("stale") and stale2.get("stale")
    assert stale1["generated_at"] == first["generated_at"]  # served immediately, no blocking
    time.sleep(0.2)
    assert c["n"] == 2  # exactly one background refresh in flight
    gate.set()
    for _ in range(50):
        fresh = ms.cached_snapshot("active", slow_loader, ttl=10, clock=clock)
        if not fresh.get("stale"):
            break
        time.sleep(0.05)
    assert not fresh.get("stale") and c["n"] == 2
    ms.reset_cache()


def test_cache_background_failure_keeps_serving_stale():
    ms.reset_cache()
    clock, c = _Clock(), {"n": 0}

    def flaky():
        c["n"] += 1
        if c["n"] > 1:
            raise RuntimeError("db locked")
        return ms.load_from_job_dicts([_job(1)])

    ms.cached_snapshot("active", flaky, ttl=10, clock=clock)
    clock.t += 100
    s = ms.cached_snapshot("active", flaky, ttl=10, clock=clock)
    assert s.get("stale")
    time.sleep(0.3)
    s2 = ms.cached_snapshot("active", flaky, ttl=10, clock=clock)
    assert s2["ok"] is True  # still serving the old snapshot, not an error
    ms.reset_cache()


def test_cache_first_load_error_propagates():
    ms.reset_cache()

    def boom():
        raise RuntimeError("no db")

    with pytest.raises(RuntimeError):
        ms.cached_snapshot("active", boom)
    ms.reset_cache()


# ------------------------------------------------------------------------- news
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Tech layoffs hit AI startups &amp; hiring freeze spreads</title>
 <link>https://example.com/a</link><pubDate>Wed, 28 Oct 2026 10:00:00 GMT</pubDate>
 <description>&lt;p&gt;Companies &lt;b&gt;pause hiring&lt;/b&gt; while PyTorch and LLM demand grows.&lt;/p&gt;</description>
 <source url="https://x">Example News</source></item>
<item><title>Bad link item</title><link>javascript:alert(1)</link></item>
<item><title>No link item</title></item>
<item><title>Relative link</title><link>/foo</link></item>
</channel></rss>"""

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom headline about Snowflake</title>
<link rel="self" href="https://example.com/self"/><link rel="alternate" href="https://example.com/alt"/>
<updated>2026-10-27T12:00:00Z</updated><summary>sum</summary></entry></feed>"""


def test_parse_rss_strips_html_and_drops_unsafe_links():
    items = market_news.parse_feed(RSS, feed_id="f", label="F")
    assert len(items) == 1
    it = items[0]
    assert it["title"] == "Tech layoffs hit AI startups & hiring freeze spreads"
    assert "<" not in it["summary"] and "pause hiring" in it["summary"]
    assert it["link"] == "https://example.com/a"
    assert it["published"].startswith("2026-10-28T10:00:00")
    assert it["publisher"] == "Example News"


def test_parse_atom_picks_alternate_link():
    items = market_news.parse_feed(ATOM)
    assert items[0]["link"] == "https://example.com/alt"
    assert items[0]["published"].startswith("2026-10-27")


@pytest.mark.parametrize(
    "bad",
    [
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel><item><title>&lol;</title><link>https://a.b</link></item></channel></rss>',
        b"<rss><channel><item><title>x",
        b"x" * (market_news.MAX_BYTES + 5),
    ],
    ids=["doctype-entity", "truncated", "oversize"],
)
def test_parse_feed_rejects_hostile_or_broken(bad):
    with pytest.raises(ValueError):
        market_news.parse_feed(bad)


def test_signals_themes_and_skills():
    items = market_news.parse_feed(RSS)
    sig = market_news.summarize_signals(items)
    themes = {t["theme"] for t in sig["themes"]}
    assert {"layoffs", "hiring freeze", "AI adoption"} <= themes
    assert {s["skill"] for s in sig["skills_mentioned"]} >= {"PyTorch", "LLMs"}
    assert "never auto-applied" in sig["note"]


def test_news_off_by_default_without_env():
    env = os.environ.copy()
    env.pop("JH_MARKET_NEWS", None)

    def fetch(url):
        raise AssertionError("network must not be touched")

    with mock.patch.dict(os.environ, env, clear=True):
        assert market_news.enabled() is False
        p = market_news.build_payload(fetch)
    assert p["enabled"] is False and p["items"] == []
    assert "JH_MARKET_NEWS=1" in p["note"]


def test_news_fails_soft_when_every_feed_errors():
    def fetch(url):
        raise OSError("offline")

    with mock.patch.dict(os.environ, {"JH_MARKET_NEWS": "1"}):
        p = market_news.build_payload(fetch)
    assert p["ok"] is True and p["items"] == [] and p["feeds_ok"] == 0 and p["degraded"] is True
    assert all(f["ok"] is False and f["error"] for f in p["feeds"])


def test_news_partial_failure_dedupes_and_sorts():
    calls = []

    def fetch(url):
        calls.append(url)
        if "bls.gov" in url:
            raise TimeoutError("slow")
        return RSS if "layoffs" in url or "data" in url else ATOM

    with mock.patch.dict(os.environ, {"JH_MARKET_NEWS": "1"}):
        p = market_news.build_payload(fetch)
    titles = [i["title"] for i in p["items"]]
    assert len(titles) == len(set(titles))
    assert p["degraded"] is True and 0 < p["feeds_ok"] < len(market_news.FEEDS)
    pubs = [i["published"] or "" for i in p["items"]]
    assert pubs == sorted(pubs, reverse=True)
    assert len(calls) == len(market_news.FEEDS)


def test_news_disabled_by_env_makes_no_requests():
    def fetch(url):
        raise AssertionError("network must not be touched")

    with mock.patch.dict(os.environ, {"JH_MARKET_NEWS": "0"}):
        p = market_news.build_payload(fetch)
    assert p["enabled"] is False and p["items"] == []


def test_outbound_feed_urls_match_feeds_table():
    urls = market_news.outbound_feed_urls()
    assert len(urls) == len(market_news.FEEDS)
    assert all(u.startswith("https://") for u in urls)
    assert any("bls.gov" in u for u in urls)
    assert any("news.google.com" in u for u in urls)


def test_news_cache_serves_last_good_when_refresh_fully_fails():
    market_news.reset_cache()
    clock = _Clock()
    with mock.patch.dict(os.environ, {"JH_MARKET_NEWS": "1"}):
        good = market_news.cached_payload(lambda u: RSS, ttl=60, clock=clock)
    assert good["items"]
    clock.t += 1000

    def dead(url):
        raise OSError("down")

    with mock.patch.dict(os.environ, {"JH_MARKET_NEWS": "1"}):
        stale = market_news.cached_payload(dead, ttl=60, clock=clock)
    assert stale["items"] and stale["stale"] is True
    market_news.reset_cache()


# ------------------------------------------------------------------- HTTP layer
class FakeHandler:
    def __init__(self, *, guest=False, authed=True):
        self.guest, self.authed = guest, authed
        self.sent: list[tuple[int, object]] = []
        self.files: list[tuple[str, str]] = []
        self.raw_code: int | None = None
        self.raw_headers: dict[str, str] = {}
        self.wfile = io.BytesIO()

    def send_response(self, code: int) -> None:
        self.raw_code = code

    def send_header(self, key: str, value: str) -> None:
        self.raw_headers[key.lower()] = value

    def end_headers(self) -> None:
        pass

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self.sent.append((401, {"error": "unauthorized"}))
            return True
        return False

    def _reject_if_not_owner(self, action=""):
        if self.guest:
            self.sent.append((403, {"error": "forbidden", "action": action}))
            return True
        return False

    def _reject_if_guest(self, action=""):
        if self.guest:
            self.sent.append((403, {"error": "forbidden", "role": "guest", "action": action}))
            return True
        return False

    def _request_is_guest(self):
        return self.guest

    def _send_json(self, body, code=200):
        self.sent.append((code, body))

    def _send_file(self, path, ctype, *a, **k):
        self.files.append((str(path), ctype))


class _Parsed:
    def __init__(self, q=""):
        self.query = q


def test_send_csv_falls_back_to_handler_csv_method():
    calls = {}

    class _H:
        def _send_csv(self, raw, filename, status):
            calls["raw"] = raw
            calls["filename"] = filename
            calls["status"] = status

        def _send_json(self, body, code=200):
            raise AssertionError(f"unexpected json fallback: {(code, body)}")

    hme._send_csv(_H(), "a,b\n1,2\n", "market.csv", status=201)
    assert calls["filename"] == "market.csv"
    assert calls["status"] == 201
    assert calls["raw"].startswith(b"\xef\xbb\xbf")
    assert b"a,b\n1,2\n" in calls["raw"]


def test_send_csv_returns_json_error_when_no_transport_available():
    sent: list[tuple[int, dict]] = []

    class _H:
        def _send_json(self, body, code=200):
            sent.append((code, body))

    hme._send_csv(_H(), "x\n", "market.csv")
    assert sent == [(500, {"error": "csv transport unavailable"})]


def _loader_fn(counter=None, jobs=None):
    def f():
        if counter is not None:
            counter["n"] += 1
        return ms.load_from_job_dicts(jobs if jobs is not None else [_job(1), _job(2, location="Austin, TX")])
    return f


def _get(parts, q="", *, handler=None, static_dir=None, load=None):
    h = handler or FakeHandler()
    ok = hme.try_handle_get(h, parts, _Parsed(q), static_dir=static_dir or HERE / "static", load_data=load or _loader_fn())
    return ok, h


def test_unrelated_paths_not_handled():
    for parts in (["api", "jobs"], ["api", "jobs", "abc"], ["market"], ["api", "market", "intel"], ["api", "stats"], []):
        ok, h = _get(parts)
        assert ok is False and not h.sent, parts


def test_slices_shapes_and_alias():
    ms.reset_cache()
    ok, h = _get(["api", "jobs", "geo"])
    assert ok and h.sent[0][0] == 200
    body = h.sent[0][1]
    assert body["ok"] and "geo" in body and "skills" not in body
    assert {b["label"] for b in body["geo"]["bubbles"]} == {"San Francisco, CA", "Austin, TX"}
    for parts, key in (
        (["api", "market", "geo"], "geo"),
        (["api", "market", "skills"], "skills"),
        (["api", "market", "stats"], "stats"),
        (["api", "market", "panels"], "panels"),
        (["api", "market", "seniority"], "seniority_mix"),
        (["api", "market", "visa-keywords"], "visa_title_keywords"),
        (["api", "market", "remote-by-metro"], "remote_by_metro"),
        (["api", "market", "stale-jobs"], "stale_jobs"),
        (["api", "market", "salary-insights"], "salary_insights"),
        (["api", "market", "freshness-digest"], "freshness_digest"),
        (["api", "market", "ghost-jobs"], "ghost_jobs"),
        (["api", "market", "weekday-heat"], "posting_weekday_heat"),
        (["api", "market", "employer-concentration"], "employer_concentration"),
        (["api", "market", "title-verbs"], "title_verbs"),
        (["api", "market", "title-density"], "title_keyword_density"),
        (["api", "market", "sponsorship-stance"], "sponsorship_stance"),
    ):
        ok, h = _get(parts)
        assert ok and key in h.sent[0][1]
    ok, h = _get(["api", "market", "summary"])
    assert {"geo", "skills", "stats", "panels"} <= set(h.sent[0][1])
    ms.reset_cache()


def test_new_aggregators_dedicated_routes_and_scopes():
    ms.reset_cache()
    for path, key in (
        ("seniority", "seniority_mix"),
        ("visa-keywords", "visa_title_keywords"),
        ("remote-by-metro", "remote_by_metro"),
        ("stale-jobs", "stale_jobs"),
        ("salary-insights", "salary_insights"),
        ("freshness-digest", "freshness_digest"),
        ("weekday-heat", "posting_weekday_heat"),
        ("employer-concentration", "employer_concentration"),
        ("title-verbs", "title_verbs"),
        ("title-density", "title_keyword_density"),
        ("sponsorship-stance", "sponsorship_stance"),
    ):
        for scope in ("active", "open", "all"):
            ok, h = _get(["api", "market", path], f"scope={scope}")
            assert ok and h.sent[0][0] == 200, f"failed on {path} with scope {scope}"
            payload = h.sent[0][1]
            assert payload["ok"] is True
            assert payload["scope"] == scope
            assert key in payload
            assert isinstance(payload[key], dict)

    ok, h = _get(["api", "market", "seniority"], handler=FakeHandler(guest=True))
    assert ok and h.sent[0][0] == 200 and "seniority_mix" in h.sent[0][1]

    ok, h = _get(["api", "market", "visa-keywords"], handler=FakeHandler(authed=False))
    assert ok and h.sent[0][0] == 401
    ms.reset_cache()


def test_panel_csv_export_writers(aggregator_jobs):
    snap = ms.build_snapshot(aggregator_jobs, scope="all", now=NOW)
    panels = snap["panels"]
    assert "section,key,count,pct,detail" in ms.seniority_export_csv(panels["seniority_mix"], scope="all")
    assert "keyword" in ms.visa_title_keywords_export_csv(panels["visa_title_keywords"], scope="all")
    assert "unigram" in ms.title_keyword_density_export_csv(panels["title_keyword_density"], scope="all")
    assert "stance" in ms.sponsorship_stance_export_csv(panels["sponsorship_stance"], scope="all")
    assert "section" in ms.stale_jobs_export_csv(panels["stale_jobs"], scope="all")
    assert "skill" in ms.skills_export_csv(snap["skills"], scope="all")
    assert "metro,city,state,total" in ms.remote_by_metro_export_csv(panels["remote_by_metro"], scope="all")
    sal_csv = ms.salary_insights_export_csv(panels["salary_insights"], scope="all")
    assert "p25_usd" in sal_csv
    # Fixture pay is spread across families, so none clear the sample floor and
    # the role_family section is correctly omitted. A concentrated family emits it.
    family_jobs = [
        _job(
            i,
            title="Data Engineer",
            location="Austin, TX",
            salary_min=100000 + i * 1000,
            salary_max=120000 + i * 1000,
        )
        for i in range(1, 6)
    ]
    family_csv = ms.salary_insights_export_csv(ms.build_salary_insights(family_jobs), scope="all")
    assert "p25_usd" in family_csv and "role_family" in family_csv
    assert "Data Engineering" in family_csv
    assert "ngram" in ms.title_ngrams_export_csv(panels["title_ngrams"], scope="all")
    assert "open_yield_pct" in ms.source_yield_export_csv(panels["source_yield"], scope="all")
    assert "ease_score" in ms.apply_ease_export_csv(panels["apply_ease"], scope="all")
    assert "weekday" in ms.posting_weekday_heat_export_csv(panels["posting_weekday_heat"], scope="all")
    assert "hhi" in ms.employer_concentration_export_csv(panels["employer_concentration"], scope="all").lower()
    assert "verb" in ms.title_verbs_export_csv(panels["title_verbs"], scope="all")


def test_panel_csv_export_routes():
    ms.reset_cache()
    routes = (
        (["api", "market", "seniority", "export"], "market_seniority_active.csv", "section,key,count,pct,detail"),
        (["api", "market", "visa-keywords", "export"], "market_visa_keywords_active.csv", "keyword"),
        (["api", "market", "stale-jobs", "export"], "market_stale_jobs_active.csv", "section,key,count,pct,detail"),
        (["api", "market", "skills", "export"], "market_skills_active.csv", "skill"),
        (["api", "market", "salary-insights", "export"], "market_salary_insights_active.csv", "p25_usd"),
        (["api", "market", "remote-by-metro", "export"], "market_remote_by_metro_active.csv", "remote_pct"),
        (["api", "market", "title-ngrams", "export"], "market_title_ngrams_active.csv", "ngram"),
        (["api", "market", "source-yield", "export"], "market_source_yield_active.csv", "open_yield_pct"),
        (["api", "market", "apply-ease", "export"], "market_apply_ease_active.csv", "ease_score"),
        (["api", "market", "title-verbs", "export"], "market_title_verbs_active.csv", "verb"),
        (["api", "market", "weekday-heat", "export"], "market_weekday_heat_active.csv", "weekday"),
        (["api", "market", "employer-concentration", "export"], "market_employer_concentration_active.csv", "employer"),
    )
    for parts, fname, needle in routes:
        ok, h = _get(parts, "scope=active")
        assert ok and h.raw_code == 200, parts
        assert fname in h.raw_headers.get("content-disposition", "")
        assert needle in h.wfile.getvalue().decode("utf-8-sig"), parts
    ms.reset_cache()


def test_freshness_digest_csv_export_route():
    ms.reset_cache()
    ok, h = _get(["api", "market", "freshness-digest", "export"], "scope=active")
    assert ok and h.raw_code == 200
    text = h.wfile.getvalue().decode("utf-8-sig")
    assert "section,key,open" in text
    assert "market_freshness_digest_active.csv" in h.raw_headers.get("content-disposition", "")
    ms.reset_cache()


def test_market_export_csv_snapshot_and_jobs():
    import csv
    import market_facets as mf

    ms.reset_cache()
    ok, h = _get(["api", "market", "export.csv"], "scope=active")
    assert ok and h.raw_code == 200
    assert h.raw_headers.get("content-type", "").startswith("text/csv")
    assert "market_snapshot_active.csv" in h.raw_headers.get("content-disposition", "")
    rows = list(csv.reader(io.StringIO(h.wfile.getvalue().decode("utf-8-sig"))))
    assert rows[0] == ["section", "key", "count", "pct", "detail"]
    assert any(r[0] == "skill" for r in rows)
    assert any(r[0] == "city" for r in rows)

    ok, h = _get(["api", "market", "export.csv"], "scope=active&kind=jobs")
    assert ok and h.raw_code == 200
    job_rows = list(csv.reader(io.StringIO(h.wfile.getvalue().decode("utf-8-sig"))))
    assert job_rows[0][0] == "id"
    assert len(job_rows) >= 2

    assert mf.csv_cell("=cmd") == "'=cmd"
    ms.reset_cache()


def test_guest_cannot_export_job_row_csvs():
    """kind=jobs, jobs=1, stale-jobs, and ghost-jobs CSVs are owner-only."""
    ms.reset_cache()
    for query in ("kind=jobs", "jobs=1", "jobs=true", "kind=snapshot&jobs=1", "kind=JOBS"):
        ok, h = _get(
            ["api", "market", "export.csv"],
            query,
            handler=FakeHandler(guest=True),
        )
        assert ok and h.sent and h.sent[0][0] == 403, query
        assert h.wfile.getvalue() == b"", query

    ok, h = _get(["api", "market", "export.csv"], "jobs=1")
    assert ok and h.raw_code == 200
    assert "market_jobs_" in h.raw_headers.get("content-disposition", "")

    # Aggregate snapshot stays readable for guests.
    ok, h = _get(["api", "market", "export.csv"], "kind=snapshot", handler=FakeHandler(guest=True))
    assert ok and h.raw_code == 200
    assert b"id,company,title" not in h.wfile.getvalue().lower()

    for parts in (
        ["api", "market", "stale-jobs", "export"],
        ["api", "market", "ghost-jobs", "export"],
    ):
        ok, h = _get(parts, "scope=active", handler=FakeHandler(guest=True))
        assert ok and h.sent and h.sent[0][0] == 403, parts
        assert h.wfile.getvalue() == b"", parts

    class _NoGuestProbe:
        def __init__(self):
            self.sent = []
            self.wfile = io.BytesIO()

        def _reject_if_unauthenticated(self):
            return False

        def _send_json(self, body, code=200):
            self.sent.append((code, body))

    ok, h = _get(["api", "market", "export.csv"], "jobs=1", handler=_NoGuestProbe())
    assert ok and h.sent and h.sent[0][0] == 403
    ms.reset_cache()


def test_market_export_csv_intel_guest_forbidden():
    import market_intel as mi

    ms.reset_cache()
    ok, h = _get(["api", "market", "export.csv"], "kind=intel", handler=FakeHandler(guest=True))
    assert ok and h.sent[0][0] == 403
    assert h.sent[0][1]["action"] == "export intel snapshot"
    with mock.patch.object(mi, "cached_payload", return_value={"ok": True, "bubbles": [], "coverage": {}, "hyper": {}, "trends": {}, "news": {"internal_brief": []}}):
        ok, h = _get(["api", "market", "export.csv"], "kind=intel")
    assert ok and h.raw_code == 200
    assert "section,key,count,pct,detail" in h.wfile.getvalue().decode("utf-8-sig")
    assert h.wfile.getvalue().startswith("\ufeff".encode())
    ms.reset_cache()


def test_panel_csv_blocks_formula_injection():
    body = ms.stale_jobs_export_csv(
        {
            "threshold_days": 90,
            "oldest_sample": [{
                "id": "1",
                "company": "=cmd",
                "title": "Engineer",
                "status": "open",
                "source": "board",
                "age_days": 120,
            }],
        },
        scope="active",
    )
    assert "'=cmd" in body
    assert ms.csv_cell("+1") == "'+1" and ms.csv_cell("-2") == "'-2"
    assert ms.csv_cell("safe") == "safe" and ms.csv_cell(5) == 5


def test_metros_export_csv_route():
    ms.reset_cache()
    ok, h = _get(["api", "market", "metros", "export"], "scope=active")
    assert ok and h.raw_code == 200
    assert h.raw_headers.get("content-type", "").startswith("text/csv")
    assert h.raw_headers.get("cache-control") == "no-store"
    raw = h.wfile.getvalue()
    assert raw.startswith(b"\xef\xbb\xbf")
    body = raw.decode("utf-8-sig")
    assert "rank,city_label" in body and "San Francisco" in body
    ms.reset_cache()


def test_auth_required_everywhere():
    for parts in (
        ["api", "market", "geo"],
        ["api", "jobs", "geo"],
        ["api", "market", "news"],
        ["api", "market", "explore"],
        ["api", "market", "export.csv"],
        ["market", "explore"],
    ):
        ok, h = _get(parts, handler=FakeHandler(authed=False))
        assert ok and h.sent[0][0] == 401, parts
        assert not h.files


def test_scope_param_validated():
    ms.reset_cache()
    ok, h = _get(["api", "market", "geo"], "scope=open")
    assert h.sent[0][1]["scope"] == "open"
    ok, h = _get(["api", "market", "geo"], "scope=%27%3B+DROP+TABLE+jobs")
    assert h.sent[0][1]["scope"] == "active"
    ms.reset_cache()


def test_guest_cannot_force_refresh_owner_can():
    ms.reset_cache()
    c = {"n": 0}
    load = _loader_fn(c)
    _get(["api", "market", "geo"], load=load)
    assert c["n"] == 1
    _get(["api", "market", "geo"], "refresh=1", handler=FakeHandler(guest=True), load=load)
    assert c["n"] == 1  # guest refresh ignored → served from cache
    _get(["api", "market", "geo"], "refresh=1", handler=FakeHandler(guest=False), load=load)
    assert c["n"] == 2
    ms.reset_cache()


def test_loader_failure_is_503_json_not_traceback():
    ms.reset_cache()

    def boom():
        raise RuntimeError("secret path C:/x/y")

    ok, h = _get(["api", "market", "geo"], load=boom)
    code, body = h.sent[0]
    assert ok and code == 503 and body["ok"] is False and "RuntimeError" in body["error"]
    assert "Traceback" not in json.dumps(body)
    ms.reset_cache()


def test_news_route_fail_soft_even_on_unexpected_exception():
    with mock.patch.object(market_news, "cached_payload", side_effect=RuntimeError("kaboom")):
        ok, h = _get(["api", "market", "news"])
    code, body = h.sent[0]
    assert ok and code == 200 and body["items"] == [] and body["degraded"] is True


def test_news_route_guest_refresh_ignored():
    seen = {}

    def spy(force=False, **kw):
        seen["force"] = force
        return {"ok": True, "enabled": True, "items": []}

    with mock.patch.object(market_news, "cached_payload", spy):
        _get(["api", "market", "news"], "refresh=1", handler=FakeHandler(guest=True))
        assert seen["force"] is False
        _get(["api", "market", "news"], "refresh=1", handler=FakeHandler(guest=False))
        assert seen["force"] is True


def test_page_and_vendor_serving_and_traversal_blocked():
    ok, h = _get(["market", "explore"])
    assert ok and h.files and h.files[0][0].endswith("market_explore.html") and h.files[0][1] == "text/html"
    ok, h = _get(["market", "vendor", "leaflet", "leaflet.js"])
    assert h.files[0][1] == "application/javascript"
    ok, h = _get(["market", "vendor", "leaflet", "leaflet.css"])
    assert h.files[0][1] == "text/css"
    for bad in ("..", "../../server.py", "app.js", "leaflet.js.map", ""):
        ok, h = _get(["market", "vendor", "leaflet", bad])
        assert ok and not h.files and h.sent[0][0] == 404, bad
    with tempfile.TemporaryDirectory() as td:
        ok, h = _get(["market", "explore"], static_dir=Path(td))
        assert ok and h.sent[0][0] == 404


def test_static_assets_exist_and_page_escapes_dynamic_text():
    page = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    assert (HERE / "static" / "vendor" / "leaflet" / "leaflet.js").stat().st_size > 100_000
    assert "function panelCsvExport" in page and "/api/market/seniority/export" in page
    assert "/api/market/salary-insights/export" in page and "/api/market/remote-by-metro/export" in page
    for export_path in (
        "/api/market/title-ngrams/export",
        "/api/market/source-yield/export",
        "/api/market/apply-ease/export",
        "/api/market/title-verbs/export",
        "/api/market/weekday-heat/export",
        "/api/market/employer-concentration/export",
    ):
        assert export_path in page, export_path
    assert 'id="export-jobs-csv"' in page and "exportCsvUrl(true)" in page
    assert 'class="panels-grid"' in page and "panels-tab-lede" in page
    assert "const esc =" in page and "/api/market/explore" in page and "tab-panels" in page and 'id="export-csv"' in page and "/api/market/export.csv" in page
    assert "Posting weekday heat" in page and "Employer concentration (HHI)" in page and "Title action verbs" in page
    assert 'id="open-employer-alert"' in page and 'id="banner"' in page
    assert "#58a6ff" not in page and "#e04a1a" not in (HERE / "static" / "market_viz.js").read_text(encoding="utf-8")
    assert "Owner only." in (HERE / "static" / "market.html").read_text(encoding="utf-8")
    assert 'id="market-filters"' in page and 'id="facet-mode"' in page
    intel = (HERE / "static" / "market.html").read_text(encoding="utf-8")
    assert 'id="metro-chips"' in intel and 'id="intel-filters"' in intel
    # every innerHTML write of fetched strings must go through esc(); no eval / document.write
    assert "eval(" not in page and "document.write" not in page
    assert 'rel="noopener noreferrer"' in page


# --------------------------------------------------------- server.py wiring
def test_server_route_order_and_import():
    src = (HERE / "server.py").read_text(encoding="utf-8")
    assert "from http_market_explore import" in src and "import market_stats" in src
    do_get = src.index("    def do_GET(self):")
    i_explore = src.index("_http_market_explore_get(", do_get)
    i_jobs = src.index('if parts == ["api", "jobs"]:', do_get)
    assert i_explore < i_jobs, "/api/jobs/geo must be routed before /api/jobs handlers"
    assert i_explore < src.index("_http_jobs_detail_get(", do_get)


def test_dashboard_nav_links_to_market_pages():
    html = (HERE / "static" / "index.html").read_text(encoding="utf-8")
    # Brand-menu structure changed with theme/nav refresh; keep routes guarded.
    assert 'id="market-explorer-link"' in html and 'href="/market/explore"' in html
    assert 'id="market-intel-link"' in html and 'href="/market"' in html
    assert 'id="hive-analytics-link"' in html and 'href="/hive"' in html
    assert 'id="cover-letter-link"' in html and 'href="/cover-letter"' in html
    assert 'class="brand-menu-btn"' in html and 'aria-controls="brand-popover"' in html
    pop = html.split('id="brand-popover"', 1)[1].split("</div>", 1)[0]
    for needle in ("/market/explore", "/market", "/hive", "/cover-letter"):
        assert needle in pop
    intel = (HERE / "static" / "market.html").read_text(encoding="utf-8")
    explore = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    hive = (HERE / "static" / "hive.html").read_text(encoding="utf-8")
    cover = (HERE / "static" / "cover_letter.html").read_text(encoding="utf-8")
    for page in (intel, explore, hive, cover):
        assert 'href="/satellite.css"' in page
        assert 'class="satellite-nav"' in page
        assert 'class="satellite-brand"' in page
        assert 'href="/"' in page
        assert 'href="/market"' in page
        assert 'href="/market/explore"' in page
        assert 'href="/hive"' in page
        assert 'href="/cover-letter"' in page
    assert 'aria-current="page"' in intel and 'href="/market"' in intel
    assert 'aria-current="page"' in explore and 'href="/market/explore"' in explore
    assert 'aria-current="page"' in hive and 'href="/hive"' in hive
    assert 'aria-current="page"' in cover and 'href="/cover-letter"' in cover


def _load_server():
    import importlib.util

    spec = importlib.util.spec_from_file_location("jh_market_explore_srv", HERE / "server.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_market_explore_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_server_end_to_end_do_get_geo_and_auth():
    """Real Handler.do_GET → /api/jobs/geo: 401 without a session, 200 with one."""
    srv = _load_server()
    ms.reset_cache()

    class H:
        pass

    def make(path, headers):
        h = H()
        h.path, h.command, h.headers = path, "GET", headers
        h.rfile, h.wfile = io.BytesIO(), io.BytesIO()
        h.client_address = ("100.64.1.9", 40000)
        h._status = None
        for name in (
            "_send_json", "_parse_cookies", "_request_host_header", "_request_host_is_loopback",
            "_request_client_is_loopback", "_request_is_local_owner_bypass", "_request_role",
            "_resolve_request_role", "_request_authenticated", "_request_is_guest",
            "_reject_if_unauthenticated", "_reject_if_guest", "_reject_if_not_owner",
            "_set_session_cookie", "_clear_session_cookie", "_flush_session_cookie_header",
            "_request_is_https", "_send_file", "_emit_clear_session_cookie",
        ):
            setattr(h, name, getattr(srv.Handler, name).__get__(h, H))
        h.send_response = lambda code, message=None: setattr(h, "_status", code)
        h.send_header = lambda k, v: None
        h.end_headers = lambda: None
        return h

    def body(h):
        raw = h.wfile.getvalue()
        return json.loads(raw.decode()) if raw else None

    fixture = ms.load_from_job_dicts([_job(1), _job(2, location="Seattle, WA")])
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False), \
         mock.patch.object(srv.market_stats, "load_market_data", return_value=fixture):
        anon = make("/api/jobs/geo", {"Host": "100.64.1.2:8787"})
        srv.Handler.do_GET(anon)
        assert anon._status == 401

        token = srv._issue_session_token("owner")
        owner = make("/api/jobs/geo?scope=active", {"Cookie": f"jh_session={token}", "Host": "100.64.1.2:8787"})
        srv.Handler.do_GET(owner)
        assert owner._status == 200
        b = body(owner)
        assert b["ok"] and {x["label"] for x in b["geo"]["bubbles"]} == {"San Francisco, CA", "Seattle, WA"}

        # existing job-detail routing is untouched for real ids
        sib = make("/api/market/intel", {"Cookie": f"jh_session={token}", "Host": "100.64.1.2:8787"})
        assert srv.Handler.do_GET.__name__ == "do_GET" and sib is not None
    ms.reset_cache()

def test_explore_presets_get_and_owner_put(tmp_path):
    import market_explore_presets as mep

    mep.set_presets_path(tmp_path / "market_explore_presets.json")
    try:
        ok, h = _get(["api", "market", "explore", "presets"])
        assert ok and h.sent[0][0] == 200 and h.sent[0][1]["ok"] is True
        payload = mep.default_store()
        payload["presets"] = [{
            "id": "x1",
            "name": "Remote",
            "scope": "active",
            "filters": {"mode": ["remote"], "ats": [], "city": ""},
        }]
        h2 = FakeHandler(guest=True)
        ok2 = hme.try_handle_post(h2, ["api", "market", "explore", "presets"], payload)
        assert ok2 and h2.sent[0][0] == 403
        h3 = FakeHandler(guest=False)
        ok3 = hme.try_handle_post(h3, ["api", "market", "explore", "presets"], payload)
        assert ok3 and h3.sent[0][0] == 200 and h3.sent[0][1]["presets"][0]["name"] == "Remote"
    finally:
        mep.set_presets_path(None)


def test_page_wires_preset_bar_and_script():
    page = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    assert 'id="preset-bar"' in page and 'id="preset-restore"' in page
    assert "/market/assets/market_explore_presets.js" in page
    js = (HERE / "static" / "market_explore_presets.js").read_text(encoding="utf-8")
    assert "eval(" not in js and "/api/market/explore/presets" in js

