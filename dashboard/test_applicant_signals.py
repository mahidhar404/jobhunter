"""Applicant signals: ghost-job radar, skill demand calendar, duplicate detector.

Pure-function tests (synthetic jobs, injected ``now``), HTTP wiring with a fake
handler, the page/theme contract, the LLM-free / read-only honesty contract and a
real ``Handler.do_GET`` end-to-end.
"""
from __future__ import annotations

import ast
import copy
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import applicant_signals as sig  # noqa: E402
import http_applicant_signals as has  # noqa: E402
import market_stats as ms  # noqa: E402

NOW = datetime(2026, 10, 30, 16, 0, tzinfo=timezone.utc)  # Fri
TODAY = NOW.date()


def iso(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def job(i, *, company="Acme Inc", title="Data Engineer", location="Austin, TX", status="discovered",
        posted=None, created=None, source="greenhouse", apply_url=None, job_url=None, jd=None, **extra):
    d = {
        "id": f"j{i}", "company": company, "title": title, "location": location, "status": status,
        "source": source, "date_posted": posted, "created_at": created or f"{iso(1)}T12:00:00+00:00",
        "apply_url": apply_url, "job_url": job_url,
        "job_description": jd if jd is not None else ("We build data platforms with Python and SQL. " * 12),
    }
    d.update(extra)
    return d


def codes(row):
    return {r["code"] for r in row["reasons"]}


def ghost(jobs, **kw):
    kw.setdefault("now", NOW)
    return sig.build_ghost_jobs(jobs, **kw)


def by_id(g, jid):
    return next(r for r in g["top_jobs"] if r["id"] == jid)


# ====================================================================== helpers
def test_company_key_strips_suffixes_and_punctuation():
    assert sig.company_key("Acme, Inc.") == sig.company_key("ACME LLC") == "acme"
    assert sig.company_key("AT&T Corp") == "at and t"
    assert sig.company_key(None) == ""


def test_title_tokens_normalise_abbrev_levels_and_location_tails():
    assert sig.title_tokens("Sr. Data Engineer (Remote)") == ("senior", "data", "engineer")
    assert sig.title_tokens("Senior Data Engineer - Austin, TX") == ("senior", "data", "engineer")
    assert sig.title_tokens("ML Engineer II") == ("ml", "engineer", "2")
    assert sig.title_tokens("ML Engineer III") != sig.title_tokens("ML Engineer II")
    assert sig.title_tokens("Data Engineering Manager") == ("data", "engineer", "manager")


def test_canonical_url_drops_tracking_keeps_ids():
    a = sig.canonical_url("https://boards.greenhouse.io/acme/jobs/4481234?gh_src=abc&utm_source=li")
    b = sig.canonical_url("https://www.boards.greenhouse.io/acme/jobs/4481234/")
    assert a == b and "4481234" in a
    # job id carried in the query must survive
    assert sig.canonical_url("https://acme.com/careers?gh_jid=778899") != sig.canonical_url("https://acme.com/careers?gh_jid=778800")
    # uuid ATS
    assert sig.canonical_url("https://jobs.lever.co/acme/0a1b2c3d-1111-2222-3333-444455556666?lever-source=x") == \
        "jobs.lever.co/acme/0a1b2c3d-1111-2222-3333-444455556666"
    # aggregators ignore the entire query
    assert sig.canonical_url("https://www.adzuna.com/land/ad/5896322353?se=A&utm_medium=api") == "adzuna.com/land/ad/5896322353"


@pytest.mark.parametrize("url", [None, "", "not a url", "https://acme.com/careers", "https://acme.com/", "https://acme.com/jobs/data-engineer"])
def test_canonical_url_refuses_non_identifying_urls(url):
    assert sig.canonical_url(url) is None


def test_is_aggregator_url():
    assert sig.is_aggregator_url("https://www.linkedin.com/jobs/view/123")
    assert sig.is_aggregator_url("https://www.adzuna.com/land/ad/1")
    assert not sig.is_aggregator_url("https://boards.greenhouse.io/x/jobs/1")
    assert not sig.is_aggregator_url(None)


def test_jd_shingles_similarity_and_short_text():
    a = " ".join(f"word{i}" for i in range(80))
    assert sig.jd_shingles("too short") == frozenset()
    sa, sb = sig.jd_shingles(a), sig.jd_shingles(a + " plus some benefits text")
    assert sig._jaccard(sa, sb) > 0.9
    assert sig._jaccard(sa, sig.jd_shingles("completely different words about retail store management " * 4)) < 0.1


# ===================================================================== ghost jobs
@pytest.mark.parametrize("age,expect", [(5, None), (29, None), (30, "age_30"), (60, "age_60"), (90, "age_90"), (400, "age_180")])
def test_ghost_age_tiers(age, expect):
    g = ghost([job(1, posted=iso(age))], limit=5)
    row = g["top_jobs"][0] if g["top_jobs"] else None
    if expect is None:
        assert row is None
    else:
        assert expect in codes(row) and sum(1 for c in codes(row) if c.startswith("age_")) == 1


def test_ghost_undated_listing_is_not_penalised_for_age_and_coverage_reported():
    g = ghost([job(1, posted=None, created=f"{iso(200)}T00:00:00+00:00"), job(2, posted=iso(3))])
    assert g["n_scored"] == 2 and g["n_with_posted_date"] == 1 and g["posted_coverage_pct"] == 50.0
    assert g["top_jobs"] == []


def test_ghost_future_posting_date_clamps_to_age_zero():
    g = ghost([job(1, posted=(TODAY + timedelta(days=9)).isoformat())])
    assert g["top_jobs"] == [] and g["n_with_posted_date"] == 1


def test_ghost_repost_waves_detected_and_scored():
    jobs = [
        job(1, posted=iso(100), status="discovered", source="linkedin"),
        job(2, posted=iso(55), source="indeed"),
        job(3, posted=iso(3), source="greenhouse"),
    ]
    g = ghost(jobs, scope="active")
    row = by_id(g, "j3")
    assert "reposted" in codes(row) and row["generations"] == 3
    pts = next(r["points"] for r in row["reasons"] if r["code"] == "reposted")
    assert pts == 28  # 20 + 8 per extra wave
    cl = g["repost_clusters"][0]
    assert cl["generations"] == 3 and cl["span_days"] == 97 and cl["n_listings"] == 3
    assert cl["first_posted"] == iso(100) and cl["last_posted"] == iso(3)
    assert g["n_repost_clusters"] == 1


def test_ghost_same_wave_multi_location_is_not_a_repost():
    jobs = [job(i, posted=iso(2 + (i % 3)), location=f"City{i}, TX") for i in range(6)]
    g = ghost(jobs, scope="active")
    assert g["n_repost_clusters"] == 0
    assert all("reposted" not in codes(r) for r in g["top_jobs"])


def test_ghost_repost_gap_boundary():
    near = ghost([job(1, posted=iso(30)), job(2, posted=iso(17))], scope="active")  # 13 d gap
    far = ghost([job(1, posted=iso(30)), job(2, posted=iso(16))], scope="active")   # 14 d gap
    assert near["n_repost_clusters"] == 0 and far["n_repost_clusters"] == 1


def test_ghost_repost_cluster_ignores_company_suffix_and_title_noise():
    g = ghost([job(1, company="Acme Inc", title="Sr. Data Engineer (Remote)", posted=iso(80)),
               job(2, company="ACME, LLC", title="Senior Data Engineering", posted=iso(2))], scope="active")
    assert g["n_repost_clusters"] == 1


def test_ghost_different_levels_are_different_roles():
    g = ghost([job(1, title="ML Engineer II", posted=iso(80)), job(2, title="ML Engineer III", posted=iso(2))], scope="active")
    assert g["n_repost_clusters"] == 0


@pytest.mark.parametrize("phrase", ["Join our talent pool", "We keep a Talent Community", "for future opportunities",
                                    "this is an evergreen requisition", "General Application", "always hiring"])
def test_ghost_evergreen_phrases(phrase):
    g = ghost([job(1, posted=iso(1), jd=f"{phrase}. " + "Python SQL. " * 40)])
    assert "evergreen" in codes(g["top_jobs"][0])


def test_ghost_data_pipeline_is_not_evergreen():
    g = ghost([job(1, posted=iso(1), title="Data Pipeline Engineer", jd="Own our data pipeline. " + "SQL. " * 60)])
    assert g["top_jobs"] == []


def test_ghost_staffing_thin_jd_and_opaque_location():
    g = ghost([job(1, posted=iso(1), staffing_agency=True, jd="short", location="")], min_score=1)
    assert codes(g["top_jobs"][0]) == {"staffing", "thin_jd", "opaque_location"}
    assert g["top_jobs"][0]["score"] == 10 + 5 + 4
    g2 = ghost([job(2, posted=iso(1), jd_incomplete=True)])
    assert "thin_jd" in codes(g2["top_jobs"][0])
    # staffing flag given as a string from the json payload
    g3 = ghost([job(3, posted=iso(1), staffing_agency="true")])
    assert "staffing" in codes(g3["top_jobs"][0])


def test_ghost_mass_clone_threshold():
    many = [job(i, posted=iso(2), location=f"City{i}, TX") for i in range(sig.MASS_CLONE_MIN)]
    few = [job(i, posted=iso(2), location=f"City{i}, TX") for i in range(sig.MASS_CLONE_MIN - 1)]
    assert all("mass_clone" in codes(r) for r in ghost(many)["top_jobs"])
    assert ghost(few)["top_jobs"] == []


def test_ghost_score_caps_at_100_and_tier_thresholds():
    jobs = [job(1, posted=iso(300), staffing_agency=True, jd="talent pool", location=""),
            job(2, posted=iso(2), company="Other", title="Analyst", jd="a" * 300)]
    jobs += [job(10 + i, posted=iso(250 - 30 * i)) for i in range(5)]
    g = ghost(jobs, scope="active", limit=50)
    assert max(r["score"] for r in g["top_jobs"]) <= 100
    assert sig.ghost_tier(45) == "high" and sig.ghost_tier(44) == "medium"
    assert sig.ghost_tier(25) == "medium" and sig.ghost_tier(24) == "low" and sig.ghost_tier(0) == "low"


def test_ghost_reasons_sum_to_score_and_are_sorted():
    g = ghost([job(1, posted=iso(100), staffing_agency=True, jd="talent pool " * 30)], limit=3)
    r = g["top_jobs"][0]
    assert r["score"] == min(100, sum(x["points"] for x in r["reasons"]))
    pts = [x["points"] for x in r["reasons"]]
    assert pts == sorted(pts, reverse=True)
    assert all(x["label"] and x["detail"] for x in r["reasons"])


def test_ghost_scope_open_excludes_applied_and_deleted_but_applied_still_feeds_repost_evidence():
    jobs = [job(1, posted=iso(90), status="applied"), job(2, posted=iso(2)), job(3, posted=iso(2), status="deleted", title="Other")]
    g = ghost(jobs, scope="open")
    assert g["n_scored"] == 1
    assert "reposted" in codes(by_id(g, "j2"))
    assert ghost(jobs, scope="active")["n_scored"] == 2
    assert ghost(jobs, scope="bogus")["scope"] == "open"


def test_ghost_ranking_limit_min_score_and_determinism():
    jobs = [job(i, company=f"Co{i}", posted=iso(40 + i * 9)) for i in range(12)]
    full = ghost(jobs, limit=100)
    scores = [r["score"] for r in full["top_jobs"]]
    assert scores == sorted(scores, reverse=True)
    assert len(ghost(jobs, limit=4)["top_jobs"]) == 4 and ghost(jobs, limit=4)["n_matching"] == full["n_matching"]
    assert all(r["score"] >= 18 for r in ghost(jobs, min_score=18)["top_jobs"])
    assert ghost(jobs) == ghost(copy.deepcopy(jobs))
    assert ghost(jobs, limit=0)["top_jobs"] == []


def test_ghost_does_not_mutate_input_and_handles_garbage_rows():
    jobs = [job(1, posted="not-a-date"), {"id": "x"}, job(2, company=None, title=None, posted=iso(100)), job(3, status=None)]
    snap = copy.deepcopy(jobs)
    g = ghost(jobs)
    assert jobs == snap and g["n_scored"] == 4


def test_ghost_tiers_sum_and_worst_companies_need_three_listings():
    jobs = [job(i, company="Slow Co", title=f"Role {i}", posted=iso(100)) for i in range(3)]
    jobs += [job(9, company="One Off", posted=iso(100))]
    g = ghost(jobs)
    assert sum(t["count"] for t in g["tiers"]) == g["n_scored"] == 4
    assert [c["company"] for c in g["worst_companies"]] == ["Slow Co"]
    assert g["worst_companies"][0]["avg_score"] == 28.0


def test_ghost_empty_pool():
    g = ghost([])
    assert g["n_scored"] == 0 and g["top_jobs"] == [] and g["posted_coverage_pct"] is None
    assert [t["pct"] for t in g["tiers"]] == [None, None, None]


def test_ghost_honest_note_and_thresholds_exposed():
    g = ghost([job(1, posted=iso(1))])
    assert "not proof" in g["note"].lower() and g["thresholds"]["repost_gap_days"] == 14


# ================================================================ skill calendar
def cal(jobs, **kw):
    kw.setdefault("now", NOW)
    return sig.build_skill_calendar(jobs, **kw)


SK = "Python and SQL with Spark pipelines. "


def test_calendar_alignment_sunday_start_and_lengths():
    c = cal([job(1, posted=iso(0), jd=SK)], weeks=8)
    assert c["n_weeks"] == 8 and c["end"] == TODAY.isoformat()
    start = datetime.fromisoformat(c["start"]).date()
    assert start.weekday() == 6  # Sunday
    assert c["n_days"] == (TODAY - start).days + 1 and len(c["overall"]["series"]) == c["n_days"]
    assert len(c["week_labels"]) == 8 and c["week_labels"][0] == c["start"]
    for s in c["skills"]:
        assert len(s["series"]) == c["n_days"] and len(s["weekly_share"]) == 8


def test_calendar_counts_per_day_and_skill():
    jobs = [job(1, posted=iso(0), jd=SK), job(2, posted=iso(0), jd="Pure R and SAS statistics work. " * 5),
            job(3, posted=iso(7), jd=SK)]
    c = cal(jobs, weeks=6, top=40)
    assert c["overall"]["series"][-1] == 2 and c["overall"]["series"][-8] == 1 and c["n_in_window"] == 3
    py = next(s for s in c["skills"] if s["name"] == "Python")
    assert py["total"] == 2 and py["series"][-1] == 1 and py["series"][-8] == 1
    assert py["peak"]["count"] == 1 and py["share_pct"] == round(100 * 2 / 3, 1)
    assert sum(py["weekday"]) == 2


def test_calendar_weekday_buckets():
    fri = iso(0)  # NOW is a Friday
    mon = iso(4)
    c = cal([job(1, posted=fri, jd=SK), job(2, posted=fri, jd=SK), job(3, posted=mon, jd=SK)], weeks=4)
    assert c["overall"]["weekday"][4] == 2 and c["overall"]["weekday"][0] == 1
    assert c["overall"]["busiest_weekday"] == "Fri"
    assert c["weekdays"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def test_calendar_window_future_and_undated_accounting():
    jobs = [job(1, posted=iso(0), jd=SK), job(2, posted=iso(400), jd=SK),
            job(3, posted=(TODAY + timedelta(days=3)).isoformat(), jd=SK),
            job(4, posted=None, created=None, jd=SK, date_posted_fallback=None)]
    jobs[3]["created_at"] = None
    c = cal(jobs, weeks=8)
    assert (c["n_in_scope"], c["n_dated"], c["n_in_window"], c["outside_window"], c["future_dated"]) == (4, 3, 1, 1, 1)
    assert c["dated_coverage_pct"] == 75.0


def test_calendar_basis_posted_vs_ingested():
    j = job(1, posted=iso(30), created=f"{iso(2)}T10:00:00+00:00", jd=SK)
    p = cal([j], weeks=8, basis="posted")["overall"]["series"]
    i = cal([j], weeks=8, basis="ingested")["overall"]["series"]
    assert p[-31] == 1 and i[-3] == 1 and sum(p) == sum(i) == 1
    assert cal([j], basis="nonsense")["basis"] == "posted"


def test_calendar_posted_falls_back_to_fallback_date():
    j = job(1, posted=None, jd=SK, date_posted_fallback=iso(1))
    assert cal([j], weeks=4)["overall"]["series"][-2] == 1


def test_calendar_weekly_share_is_volume_normalised_and_blank_for_thin_weeks():
    jobs = []
    # this week (7d window): 20 postings, 10 mention Python -> 50 %
    for i in range(20):
        jobs.append(job(i, posted=iso(0), jd=SK if i < 10 else "Retail merchandising associate role. " * 5))
    # a week 3 weeks ago: only 3 postings -> below the 10 floor
    for i in range(3):
        jobs.append(job(100 + i, posted=iso(21), jd=SK))
    c = cal(jobs, weeks=6, top=40)
    py = next(s for s in c["skills"] if s["name"] == "Python")
    assert py["weekly_share"][-1] == 50.0
    assert py["weekly_share"][-4] is None
    assert c["min_week_for_share"] == 10


def test_calendar_momentum_directional_only_with_enough_data():
    thin = cal([job(1, posted=iso(1), jd=SK)], weeks=8)
    assert thin["skills"][0]["momentum"]["directional"] is False and thin["skills"][0]["momentum"]["delta_pts"] is None
    jobs = []
    for i in range(40):  # last 28d: 40 postings, 30 Python
        jobs.append(job(i, posted=iso(i % 20), jd=SK if i < 30 else "Retail store role. " * 6))
    for i in range(40):  # prior 28d: 40 postings, 10 Python
        jobs.append(job(100 + i, posted=iso(30 + i % 20), jd=SK if i < 10 else "Retail store role. " * 6))
    c = cal(jobs, weeks=12, top=40)
    m = next(s for s in c["skills"] if s["name"] == "Python")["momentum"]
    assert m["directional"] and m["share_last_pct"] == 75.0 and m["share_prev_pct"] == 25.0 and m["delta_pts"] == 50.0


def test_calendar_top_limit_and_forced_skill_and_options():
    jobs = [job(1, posted=iso(0), jd="Python SQL Spark Docker Kubernetes AWS. " * 3),
            job(2, posted=iso(0), jd="Python SQL only. " * 5), job(3, posted=iso(0), jd="Python. " * 10)]
    c = cal(jobs, weeks=4, top=2)
    assert len(c["skills"]) == 2 and c["skills"][0]["name"] == "Python"
    forced = cal(jobs, weeks=4, top=2, skill="Kubernetes")
    assert "Kubernetes" in [s["name"] for s in forced["skills"]]
    assert {"Python", "Kubernetes"} <= {o["name"] for o in c["skill_options"]}
    assert cal(jobs, weeks=4, top=2, skill="NoSuchSkill")["skills"][-1]["name"] != "NoSuchSkill"


def test_calendar_clamps_weeks_and_scope_open_excludes_applied():
    assert cal([], weeks=1)["n_weeks"] == 4 and cal([], weeks=999)["n_weeks"] == 52
    jobs = [job(1, posted=iso(0), jd=SK), job(2, posted=iso(0), jd=SK, status="applied")]
    assert cal(jobs, scope="open")["n_in_window"] == 1 and cal(jobs, scope="active")["n_in_window"] == 2


def test_calendar_uses_prepared_skills_when_present():
    j = job(1, posted=iso(0), jd="nothing relevant at all")
    j["_skills"] = frozenset({"Rust"})
    assert cal([j], weeks=4)["skills"][0]["name"] == "Rust"


def test_calendar_empty_pool_is_well_formed():
    c = cal([], weeks=4)
    assert c["skills"] == [] and c["overall"]["busiest_weekday"] is None and c["dated_coverage_pct"] is None
    json.dumps(c)


# ==================================================================== duplicates
def dups(jobs, **kw):
    return sig.build_duplicates(jobs, **kw)


def cluster_with(d, jid):
    return next((c for c in d["clusters"] if any(m["id"] == jid for m in c["members"])), None)


def test_dup_same_apply_url_across_sources():
    url = "https://boards.greenhouse.io/acme/jobs/4481234"
    jobs = [job(1, source="adzuna", apply_url=url + "?utm_source=adzuna", location="Austin, TX"),
            job(2, source="linkedin", apply_url=url + "?gh_src=li", location="Dallas, TX", title="Data Engineer, Platform")]
    d = dups(jobs)
    c = cluster_with(d, "j1")
    assert c and c["kind"] == "duplicate" and "same_url" in c["reasons"] and c["size"] == 2
    assert c["sources"] == {"adzuna": 1, "linkedin": 1}
    assert d["source_overlap"] == [{"pair": "adzuna × linkedin", "clusters": 1}]


def test_dup_matches_via_job_url_when_apply_url_missing():
    jobs = [job(1, source="linkedin", job_url="https://www.linkedin.com/jobs/view/4479628218?trk=a"),
            job(2, source="linkedin", job_url="https://linkedin.com/jobs/view/4479628218/", company="Acme")]
    assert dups(jobs)["n_duplicate_clusters"] == 1


def test_dup_generic_landing_urls_never_merge_unrelated_jobs():
    shared = "https://acme.com/careers"
    jobs = [job(i, title=f"Totally Different Role {i}", apply_url=shared + f"?ref={i}") for i in range(5)]
    d = dups(jobs)
    assert d["n_clusters"] == 0
    # identifying URL but shared by > N distinct titles is treated as a generic hub
    hub = "https://acme.com/jobs/search/123456"
    jobs = [job(i, title=f"Role Number {i} Analyst", apply_url=hub, company=f"C{i}") for i in range(6)]
    d2 = dups(jobs)
    assert d2["n_clusters"] == 0 and d2["generic_urls_ignored"] == 1


def test_dup_same_title_same_location_is_duplicate_even_without_urls():
    d = dups([job(1, source="indeed", location="Austin, TX"), job(2, source="linkedin", location="Austin, TX")])
    c = d["clusters"][0]
    assert c["kind"] == "duplicate" and "same_title_location" in c["reasons"]


def test_dup_same_title_different_places_is_location_variants_not_duplicate():
    d = dups([job(1, location="Austin, TX"), job(2, location="Seattle, WA"), job(3, location="Denver, CO")])
    assert d["n_duplicate_clusters"] == 0 and d["n_location_variant_clusters"] == 1
    c = d["clusters"][0]
    assert c["kind"] == "location_variants" and c["size"] == 3 and c["n_locations"] == 3 and d["extra_listings"] == 0


def test_dup_wildcard_locations_only_pair_with_each_other():
    jobs = [job(1, location="Austin, TX"), job(2, location=""), job(3, location="Remote"), job(4, location="Seattle, WA")]
    d = dups(jobs)
    c = d["clusters"][0]
    assert c["size"] == 4
    # the two wildcards form the strong pair; located jobs are only variants of them
    strong = [m["id"] for m in c["members"]]
    assert set(strong) == {"j1", "j2", "j3", "j4"} and c["kind"] == "duplicate"
    only_one_wild = dups([job(1, location="Austin, TX"), job(2, location="")])
    assert only_one_wild["clusters"][0]["kind"] == "location_variants"


def test_dup_multi_location_string_overlap_counts_as_same_place():
    d = dups([job(1, location="Austin, TX; Dallas, TX"), job(2, location="Dallas, TX")])
    assert d["clusters"][0]["kind"] == "duplicate"


def test_dup_near_identical_titles_merge_when_place_matches():
    d = dups([job(1, title="Senior Data Engineer", location="Austin, TX"),
              job(2, title="Sr. Data Engineer (Remote)", location="Austin, TX")])
    assert d["clusters"] and d["clusters"][0]["kind"] == "duplicate"
    # near-title but other place and unrelated JD stays a variant at most
    d2 = dups([job(1, title="Principal Machine Learning Platform Software Engineer", location="Austin, TX", jd="alpha beta " * 80),
               job(2, title="Principal Machine Learning Platform Software Engineer Lead", location="Seattle, WA", jd="gamma delta " * 80)])
    assert d2["n_duplicate_clusters"] == 0


def test_dup_near_title_other_place_merges_when_jd_text_matches():
    text = "Design and operate batch and streaming pipelines using Python Spark and Airflow for finance data. " * 4
    a = job(1, title="Principal Machine Learning Platform Software Engineer", location="Austin, TX", jd=text)
    b = job(2, title="Principal Machine Learning Platform Software Engineer Lead", location="Seattle, WA", jd=text)
    d = dups([a, b])
    assert d["n_duplicate_clusters"] == 1 and any("same_text" in r for r in d["clusters"][0]["reasons"])


@pytest.mark.parametrize("t1,t2", [
    ("ML Engineer II", "ML Engineer III"),
    ("Senior Data Engineer", "Data Engineer"),
    ("Junior Data Analyst", "Data Analyst"),
])
def test_dup_levels_are_never_merged(t1, t2):
    assert dups([job(1, title=t1, location="Austin, TX"), job(2, title=t2, location="Austin, TX")])["n_clusters"] == 0


def test_dup_different_companies_never_merge_without_url():
    assert dups([job(1, company="Acme"), job(2, company="Globex")])["n_clusters"] == 0


def test_dup_company_suffix_variants_are_one_company():
    assert dups([job(1, company="Acme Inc"), job(2, company="ACME, LLC")])["n_duplicate_clusters"] == 1


def test_dup_apply_twice_guard_flags_open_siblings_of_applied_jobs():
    url = "https://boards.greenhouse.io/acme/jobs/777777"
    jobs = [job(1, status="applied", source="greenhouse", apply_url=url),
            job(2, status="discovered", source="linkedin", apply_url=url + "?x=1", location="Austin, TX"),
            job(3, status="discovered", source="indeed", apply_url=url, location="Austin, TX")]
    d = dups(jobs)
    c = d["clusters"][0]
    assert c["apply_guard"] and set(c["apply_guard_ids"]) == {"j2", "j3"} and c["keep_id"] == "j1"
    assert d["apply_guard_clusters"] == 1 and d["apply_guard_open_listings"] == 2
    assert d["clusters"][0] is c  # guard clusters sort first


def test_dup_variant_siblings_of_applied_job_are_weak_not_guard():
    jobs = [job(1, status="applied", location="Austin, TX"), job(2, status="discovered", location="Seattle, WA")]
    c = dups(jobs)["clusters"][0]
    assert c["apply_guard"] is False and c["variant_guard_ids"] == ["j2"]


def test_dup_in_progress_and_ready_statuses_trigger_guard():
    for st in ("applying", "ready_for_review"):
        jobs = [job(1, status=st, location="Austin, TX"), job(2, status="discovered", location="Austin, TX")]
        b = sig._bucket(jobs[0])
        c = dups(jobs)["clusters"][0]
        assert c["apply_guard"] == (b in ("progress", "ready", "applied")), (st, b)


def test_dup_keep_prefers_committed_then_direct_then_newest():
    jobs = [job(1, source="linkedin", apply_url="https://www.linkedin.com/jobs/view/1234567", posted=iso(1)),
            job(2, source="greenhouse", apply_url="https://boards.greenhouse.io/acme/jobs/9999999", posted=iso(10)),
            job(3, source="ashby", apply_url="https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-2222-3333-444455556666", posted=iso(2))]
    c = dups(jobs)["clusters"][0]
    assert c["keep_id"] == "j3" and [m["id"] for m in c["members"]] == ["j3", "j2", "j1"]


def test_dup_focus_open_filters_closed_only_clusters():
    jobs = [job(1, status="applied", company="Closed Co"), job(2, status="applied", company="Closed Co"),
            job(3, company="Open Co"), job(4, company="Open Co")]
    assert [c["company"] for c in dups(jobs, focus="open")["clusters"]] == ["Open Co"]
    assert {c["company"] for c in dups(jobs, focus="all")["clusters"]} == {"Closed Co", "Open Co"}


def test_dup_deleted_rows_are_ignored_entirely():
    d = dups([job(1), job(2, status="deleted")])
    assert d["n_scanned"] == 1 and d["n_clusters"] == 0


def test_dup_counts_rate_extra_listings_and_company_ranking():
    jobs = [job(i, company="Big Co") for i in range(4)] + [job(10 + i, company="Small Co", title="Analyst") for i in range(2)] + [job(99, company="Solo")]
    d = dups(jobs)
    assert d["n_scanned"] == 7 and d["n_duplicate_clusters"] == 2
    assert d["extra_listings"] == 3 + 1 and d["n_listings_in_duplicates"] == 6
    assert d["duplicate_rate_pct"] == round(100 * 6 / 7, 1)
    assert d["top_companies"][0] == {"company": "Big Co", "extra_listings": 3}


def test_dup_limit_deterministic_ids_and_member_truncation():
    jobs = [job(i, company=f"Co{i}") for i in range(3) for _ in (0,)] + [job(100 + i, company=f"Co{i}") for i in range(3)]
    d = dups(jobs, limit=2)
    assert len(d["clusters"]) == 2 and d["n_clusters"] == 3
    assert dups(jobs) == dups(copy.deepcopy(jobs))
    assert len({c["cluster_id"] for c in dups(jobs)["clusters"]}) == 3
    big = [job(i) for i in range(30)]
    c = dups(big)["clusters"][0]
    assert c["size"] == 30 and len(c["members"]) == 25 and c["members_truncated"] == 5


def test_dup_title_key_cap_skips_pairwise_pass_but_still_runs_exact_matching():
    with mock.patch.object(sig, "MAX_TITLE_KEYS_PER_COMPANY", 3):
        jobs = [job(i, title=f"Unique Title {i} Engineer") for i in range(6)] + [job(50), job(51)]
        d = dups(jobs)
    assert d["blocks_capped"] == 1 and d["n_duplicate_clusters"] == 1


def test_dup_handles_missing_company_title_and_urls():
    jobs = [{"id": "a"}, {"id": "b", "company": "X"}, {"id": "c", "title": "T"}, job(1, apply_url=None, job_url=None)]
    d = dups(jobs)
    assert d["n_scanned"] == 4 and d["n_clusters"] == 0


def test_dup_does_not_mutate_input():
    jobs = [job(1), job(2)]
    snap = copy.deepcopy(jobs)
    dups(jobs)
    assert jobs == snap


def test_summary_shape_is_json_serialisable():
    jobs = [job(1, posted=iso(2), jd=SK), job(2, posted=iso(2), jd=SK)]
    s = sig.build_summary(jobs, now=NOW)
    assert set(s) == {"ghost", "duplicates", "calendar"} and s["duplicates"]["clusters"] == 1
    json.dumps(s)


def test_works_on_market_stats_prepared_jobs():
    raw = [job(1, posted=iso(3), jd=SK), job(2, posted=iso(3), jd=SK, status="applied")]
    prepared = ms.prepare_jobs(raw, now=NOW)
    assert sig.build_duplicates(prepared)["apply_guard_open_listings"] == 1
    assert sig.build_skill_calendar(prepared, now=NOW, weeks=4)["n_in_window"] == 2


# ====================================================================== HTTP layer
class FakeHandler:
    def __init__(self, *, guest=False, authed=True):
        self.guest, self.authed = guest, authed
        self.sent: list[tuple[int, object]] = []
        self.files: list[tuple[str, str]] = []

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self.sent.append((401, {"error": "unauthorized"}))
            return True
        return False

    def _reject_if_guest(self):
        if self.guest:
            self.sent.append((403, {"error": "forbidden"}))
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


FIXTURE = [
    job(1, posted=iso(2), jd=SK, source="linkedin", apply_url="https://boards.greenhouse.io/acme/jobs/5550001"),
    job(2, posted=iso(2), jd=SK, source="adzuna", apply_url="https://boards.greenhouse.io/acme/jobs/5550001?se=1"),
    job(3, posted=iso(120), jd=SK, company="Old Co", title="ML Engineer"),
    job(4, posted=iso(2), jd=SK, company="Old Co", title="ML Engineer", status="applied"),
]


def _loader(counter=None, jobs=None):
    def f():
        if counter is not None:
            counter["n"] += 1
        return ms.load_from_job_dicts(copy.deepcopy(jobs if jobs is not None else FIXTURE))
    return f


def _get(parts, q="", *, handler=None, load=None):
    h = handler or FakeHandler()
    ok = has.try_handle_get(h, parts, _Parsed(q), static_dir=HERE / "static", load_data=load or _loader())
    return ok, h


API = ["api", "applicant", "signals"]


@pytest.fixture(autouse=True)
def _fresh_cache():
    ms.reset_cache()
    yield
    ms.reset_cache()


def test_unrelated_paths_not_handled():
    for parts in (["api", "jobs"], ["applicant", "gap"], ["api", "applicant", "gap"], API + ["nope"], API + ["ghost", "x"], []):
        ok, h = _get(parts)
        assert ok is False and not h.sent and not h.files, parts


def test_page_served_and_auth_gated():
    ok, h = _get(["applicant", "signals"])
    assert ok and h.files and h.files[0][0].endswith("applicant_signals.html") and h.files[0][1] == "text/html"
    ok, h = _get(["applicant", "signals"], handler=FakeHandler(authed=False))
    assert ok and h.sent[0][0] == 401 and not h.files


def test_page_missing_returns_404(tmp_path):
    h = FakeHandler()
    assert has.try_handle_get(h, ["applicant", "signals"], _Parsed(), static_dir=tmp_path)
    assert h.sent[0][0] == 404


@pytest.mark.parametrize("route", ["summary", "ghost", "skill-calendar", "duplicates"])
def test_all_routes_require_auth(route):
    ok, h = _get(API + [route], handler=FakeHandler(authed=False))
    assert ok and h.sent[0][0] == 401


def test_summary_route_is_default_and_guest_readable():
    ok, h = _get(API, handler=FakeHandler(guest=True))
    code, body = h.sent[0]
    assert ok and code == 200 and body["ok"] and set(body["summary"]) == {"ghost", "duplicates", "calendar"}
    assert body["rows_in_pool"] == 4


def test_ghost_route_owner_ok_guest_forbidden_and_params_clamped():
    ok, h = _get(API + ["ghost"], "scope=active&limit=99999&min_score=-5")
    code, body = h.sent[0]
    assert code == 200 and body["ghost"]["scope"] == "active"
    assert any(r["id"] == "j4" for r in body["ghost"]["top_jobs"])
    ok, hg = _get(API + ["ghost"], handler=FakeHandler(guest=True))
    assert hg.sent[0][0] == 403
    _, hb = _get(API + ["ghost"], "scope=zzz&limit=abc&min_score=x")
    assert hb.sent[0][0] == 200 and hb.sent[0][1]["ghost"]["scope"] == "open"


def test_calendar_route_guest_ok_and_params():
    ok, h = _get(API + ["skill-calendar"], "weeks=13&basis=ingested&top=3&skill=Python", handler=FakeHandler(guest=True))
    code, body = h.sent[0]
    c = body["skill_calendar"]
    assert code == 200 and c["n_weeks"] == 13 and c["basis"] == "ingested" and len(c["skills"]) >= 1
    _, h2 = _get(API + ["skill-calendar"], "weeks=0&top=0&basis=bad")
    c2 = h2.sent[0][1]["skill_calendar"]
    assert c2["n_weeks"] == 4 and c2["basis"] == "posted"


def test_duplicates_route_returns_guard_and_forbids_guests():
    ok, h = _get(API + ["duplicates"])
    d = h.sent[0][1]["duplicates"]
    assert d["apply_guard_open_listings"] == 1 and d["n_duplicate_clusters"] == 2
    _, hg = _get(API + ["duplicates"], handler=FakeHandler(guest=True))
    assert hg.sent[0][0] == 403
    _, ha = _get(API + ["duplicates"], "focus=all&limit=1")
    assert len(ha.sent[0][1]["duplicates"]["clusters"]) == 1


def test_results_memoised_per_snapshot_and_refresh_owner_only():
    counter = {"n": 0}
    load = _loader(counter)
    _get(API + ["ghost"], load=load)
    _get(API + ["ghost"], load=load)
    _get(API + ["skill-calendar"], load=load)
    assert counter["n"] == 1
    _get(API + ["ghost"], "refresh=1", handler=FakeHandler(guest=True), load=load)
    assert counter["n"] == 1
    _get(API + ["ghost"], "refresh=1", handler=FakeHandler(guest=False), load=load)
    assert counter["n"] == 2


def test_loader_failure_is_503_without_traceback():
    def boom():
        raise RuntimeError("db locked at C:/secret/path")

    for route in ("ghost", "duplicates", "skill-calendar", "summary"):
        ms.reset_cache()
        ok, h = _get(API + [route], load=boom)
        code, body = h.sent[0]
        assert ok and code == 503 and body["ok"] is False and "Traceback" not in body["error"]


def test_memo_growth_is_bounded():
    memo: dict = {}
    for i in range(120):
        has._memoised(memo, ("k", i), lambda: {"v": 1})
    assert len(memo[has._MEMO_KEY]) <= 49


# ===================================================== page / theme / honesty contract
PAGE = (HERE / "static" / "applicant_signals.html").read_text(encoding="utf-8")


def test_page_uses_satellite_theme_and_nav():
    assert 'href="/satellite.css"' in PAGE and 'class="satellite-nav"' in PAGE and 'class="satellite-brand"' in PAGE
    assert 'href="/applicant/signals" aria-current="page"' in PAGE
    for href in ("/", "/market", "/market/explore", "/hive", "/applicant/checklist", "/applicant/prep", "/applicant/gap"):
        assert f'href="{href}"' in PAGE, href
    assert 'name="color-scheme" content="dark"' in PAGE and "#000000" in PAGE
    # only theme variables / the shared blue; no light backgrounds
    for bad in ("background:#fff", "background: #fff", "background:white", "background: white"):
        assert bad not in PAGE


def test_page_wires_all_three_tools_with_accessible_tabs():
    for needle in ('role="tablist"', 'role="tab"', 'role="tabpanel"', "aria-selected", "/ghost", "/skill-calendar", "/duplicates", "/summary"):
        assert needle in PAGE, needle
    for label in ("Ghost-job radar", "Skills demand calendar", "Duplicate listings", "Apply-twice guard"):
        assert label in PAGE


def test_page_escapes_dynamic_text_and_only_links_http():
    assert "const esc =" in PAGE and "const safeUrl =" in PAGE and "^https?:" in PAGE
    assert 'rel="noopener noreferrer"' in PAGE
    assert "eval(" not in PAGE and "document.write" not in PAGE
    # every external href goes through safeUrl
    assert PAGE.count("safeUrl(") >= 4


def test_page_has_no_third_party_scripts():
    import re

    for src in re.findall(r"<script[^>]+src=\"([^\"]+)\"", PAGE):
        assert src.startswith("/"), src


def test_modules_are_llm_free_read_only_and_offline():
    banned_imports = {"openai", "anthropic", "requests", "urllib.request", "httpx", "aiohttp", "socket", "subprocess",
                      "fcntl", "sqlite3", "jobs_lock", "jobs_db"}
    for fname in ("applicant_signals.py", "http_applicant_signals.py"):
        src = (HERE / fname).read_text(encoding="utf-8")
        tree = ast.parse(src)
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        assert not (names & banned_imports), (fname, names & banned_imports)
        low = src.lower()
        for secret in ("profile.json", "credentials.json", "web_keys", ".env", "resumes/", "listings/"):
            assert f'"{secret}' not in low and f"'{secret}" not in low, (fname, secret)
        assert "open(" not in src and "write_text" not in src and "locked_jobs_for_write" not in src


def test_nav_registry_lists_signals_page():
    import satellite_nav as sn

    assert "/applicant/signals" in sn.satellite_nav_hrefs()
    assert sn.SATELLITE_PAGE_FILES["/applicant/signals"] == "applicant_signals.html"
    assert any(link.href == "/applicant/signals" for link in sn.BRAND_POPOVER_APP_LINKS)


# ============================================================ real Handler end-to-end
def _load_server():
    import importlib.util

    spec = importlib.util.spec_from_file_location("jh_applicant_signals_srv", HERE / "server.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_applicant_signals_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_server_end_to_end_do_get_signals_and_auth():
    srv = _load_server()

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

    fixture = ms.load_from_job_dicts(copy.deepcopy(FIXTURE))
    with mock.patch.dict(os.environ, {"JOBHUNTER_DASHBOARD_PASSWORD": "gate"}, clear=False), \
         mock.patch.object(srv.market_stats, "load_market_data", return_value=fixture):
        anon = make("/api/applicant/signals/duplicates", {"Host": "100.64.1.2:8787"})
        srv.Handler.do_GET(anon)
        assert anon._status == 401

        token = srv._issue_session_token("owner")
        hdr = {"Cookie": f"jh_session={token}", "Host": "100.64.1.2:8787"}
        for route, key in (("duplicates", "duplicates"), ("ghost", "ghost"), ("skill-calendar", "skill_calendar")):
            h = make(f"/api/applicant/signals/{route}", hdr)
            srv.Handler.do_GET(h)
            assert h._status == 200, route
            assert body(h)["ok"] and key in body(h)
        dup = make("/api/applicant/signals/duplicates", hdr)
        srv.Handler.do_GET(dup)
        assert body(dup)["duplicates"]["apply_guard_open_listings"] == 1

        page = make("/applicant/signals", hdr)
        srv.Handler.do_GET(page)
        assert page._status == 200 and b"Applicant signals" in page.wfile.getvalue()

        # neighbouring applicant routes are untouched
        gap = make("/api/applicant/gap?title=ML", hdr)
        srv.Handler.do_GET(gap)
        assert gap._status == 200
    ms.reset_cache()
