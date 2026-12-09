"""Applicant Kit: checklist, salary notes, concentration, presets, keyword gap, interview bank,
cover-letter outline, saved searches. All local, LLM-free."""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import applicant_bank as ab  # noqa: E402
import applicant_kit as ak  # noqa: E402
import market_stats  # noqa: E402

NOW = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)


def _job(i, **kw):
    base = {
        "id": f"j{i}",
        "company": "Acme",
        "title": "Machine Learning Engineer",
        "status": "discovered",
        "location": "Boston, MA",
        "source": "greenhouse",
        "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        "created_at": "2026-10-29T10:00:00+00:00",
        "job_description": "Build ML models in Python and AWS. Partner with cross-functional stakeholders. "
        * 4,
    }
    base.update(kw)
    return base


def _prep(jobs):
    return market_stats.prepare_jobs(jobs, now=NOW)


# ------------------------------------------------------------------ helpers
def test_company_key_normalises_suffixes_and_punctuation():
    assert ak.company_key("Acme, Inc.") == ak.company_key("ACME") == "acme"
    assert ak.company_key("Foo & Bar LLC") == "foo and bar"
    assert ak.company_key(None) == ""
    assert ak.company_key("   ") == ""


def test_search_jobs_all_tokens_and_limit():
    pool = _prep([_job(1, title="Data Engineer"), _job(2, title="ML Engineer", company="Zed")])
    assert [r["id"] for r in ak.search_jobs(pool, "zed ml")] == ["j2"]
    assert ak.search_jobs(pool, "") == []
    assert len(ak.search_jobs(pool, "engineer", limit=1)) == 1


# ---------------------------------------------------------------- checklist
def test_checklist_base_items_and_never_submit_wording():
    cl = ak.build_checklist(_prep([_job(1)])[0])
    ids = [i["id"] for i in cl["items"]]
    assert "submit_human" in ids and "work_auth" in ids and "eeo_review" in ids
    sub = next(i for i in cl["items"] if i["id"] == "submit_human")
    assert "never" in sub["label"].lower()
    assert cl["total"] == len(ids) and cl["done"] == 0 and cl["pct"] == 0.0


def test_checklist_conditional_items():
    wd = _prep([_job(1, apply_url="https://acme.myworkdayjobs.com/en-US/x/job/1", location="Boston, MA hybrid")])[0]
    ids = {i["id"] for i in ak.build_checklist(wd)["items"]}
    assert "portal_account" in ids and "confirm_commute" in ids
    gh = _prep([_job(2, job_description="x" * 400, location="Remote")])[0]
    gh_ids = {i["id"] for i in ak.build_checklist(gh)["items"]}
    assert "portal_account" not in gh_ids and "confirm_commute" not in gh_ids
    cl = _prep([_job(3, job_description="Requires active Top Secret clearance. " * 8)])[0]
    assert "confirm_clearance" in {i["id"] for i in ak.build_checklist(cl)["items"]}
    inc = _prep([_job(4, job_description="", jd_incomplete=True, staffing_agency=True, c2c="true")])[0]
    inc_ids = {i["id"] for i in ak.build_checklist(inc)["items"]}
    assert {"open_full_posting", "verify_end_client", "confirm_engagement"} <= inc_ids


def test_checklist_progress():
    job = _prep([_job(1)])[0]
    cl = ak.build_checklist(job, ["read_jd", "referral", "bogus"])
    assert cl["done"] == 2
    assert next(i for i in cl["items"] if i["id"] == "read_jd")["done"] is True
    assert cl["pct"] == round(100 * 2 / cl["total"], 1)


# ------------------------------------------------------------------- salary
def test_parse_pay_annual_hourly_single_implausible():
    assert ak.parse_pay({"salary_min": 120000, "salary_max": 160000})["mid"] == 140000
    h = ak.parse_pay({"salary_min": 50, "salary_max": 70})
    assert h["basis"] == "hourly_annualized" and h["lo"] == 50 * 2080
    one = ak.parse_pay({"salary_min": 150000})
    assert one["mid"] == 150000 and "single_figure" in one["flags"]
    assert ak.parse_pay({"salary_min": 5_000_000, "salary_max": 6_000_000})["basis"] == "implausible"
    assert ak.parse_pay({"salary_min": 3000, "salary_max": 4000})["basis"] == "implausible"  # monthly-ish junk
    assert ak.parse_pay({})["basis"] == "none"
    fb = ak.parse_pay({"salary_min_fallback": 100000, "salary_max_fallback": 120000})
    assert fb["basis"] == "fallback" and fb["mid"] == 110000
    wide = ak.parse_pay({"salary_min": 60000, "salary_max": 200000})
    assert "very_wide_band" in wide["flags"]


def _peers(n, base=130000):
    return [
        _job(100 + i, salary_min=base + i * 1000, salary_max=base + 20000 + i * 1000, title="Machine Learning Engineer")
        for i in range(n)
    ]


def test_salary_notes_with_band_and_peers():
    target = _job(1, salary_min=140000, salary_max=180000)
    pool = _prep([target] + _peers(12))
    notes = ak.salary_notes(pool[0], pool)
    a = notes["anchor"]
    assert a["open_with"] == 180000 and a["floor_midpoint"] == 160000
    assert 140000 < a["target"] < 180000
    assert notes["market"]["n"] == 12 and notes["market"]["directional_only"] is False
    assert "percentile_vs_peers" in notes and "delta_vs_median_pct" in notes
    assert any("posting lists" in s["text"].lower() for s in notes["scripts"])
    assert notes["levers"] and "not legal" in notes["disclaimer"].lower()
    # script text keeps placeholders — never invents experience
    assert "[your strongest relevant skills]" in notes["scripts"][0]["text"]


def test_salary_notes_peer_directional_when_few():
    pool = _prep([_job(1, salary_min=100000, salary_max=120000)] + _peers(3))
    notes = ak.salary_notes(pool[0], pool)
    assert notes["market"]["directional_only"] is True
    assert "percentile_vs_peers" not in notes
    assert any("directional" in n for n in notes["notes"])


def test_salary_notes_no_pay_uses_peers_and_recruiter_script():
    pool = _prep([_job(1)] + _peers(10))
    notes = ak.salary_notes(pool[0], pool)
    assert notes["anchor"] is None and notes["pay"]["basis"] == "none"
    assert any("No pay disclosed" in n for n in notes["notes"])
    assert any("median" in n for n in notes["notes"])
    assert any("range" in s["text"].lower() for s in notes["scripts"])
    empty = ak.salary_notes(_prep([_job(1)])[0], [])
    assert empty["market"]["n"] == 0 and any("No comparable" in n for n in empty["notes"])


def test_salary_notes_single_figure_and_hourly():
    j = _prep([_job(1, salary_min=150000)])[0]
    n = ak.salary_notes(j, [j])
    assert n["anchor"]["open_with"] > 150000 and any("Only one figure" in x for x in n["notes"])
    hj = _prep([_job(2, title="Data Science Intern", salary_min=40, salary_max=50)])[0]
    hn = ak.salary_notes(hj, [hj])
    assert any("hourly" in x.lower() for x in hn["notes"])


# ------------------------------------------------------------ concentration
def test_concentration_dominance_inflight_and_duplicates():
    jobs = [_job(i, company="Megacorp Inc.", title=f"Role {i}") for i in range(30)]
    jobs += [_job(100 + i, company=f"Co{i}") for i in range(40)]
    jobs += [_job(200 + i, company="Dupe LLC", title="Data Analyst") for i in range(5)]
    jobs += [_job(300 + i, company="Flight Corp", status="ready_for_review", title=f"R{i}") for i in range(3)]
    jobs += [_job(400, company="Gone", status="deleted")]
    res = ak.concentration_alerts(_prep(jobs))
    kinds = {(a["kind"], a["company"]) for a in res["alerts"]}
    assert ("queue_dominance", "Megacorp Inc.") in kinds
    assert ("inflight_cluster", "Flight Corp") in kinds
    assert ("duplicate_title", "Dupe LLC") in kinds
    assert res["n_open"] == 75 and res["n_inflight"] == 3
    assert res["top"][0]["company"] == "Megacorp Inc." and res["top"][0]["open"] == 30
    assert res["alerts"][0]["level"] == "warn"
    assert res["hhi"] > 0 and res["top5_share_pct"] is not None
    # same-company key variants merge
    merged = ak.concentration_alerts(_prep([_job(i, company="Acme" if i % 2 else "ACME, Inc.") for i in range(20)]))
    assert merged["n_companies_open"] == 1


def test_concentration_unknown_company_counted_not_ranked():
    jobs = [_job(i, company="") for i in range(5)] + [_job(10 + i, company="A") for i in range(3)]
    res = ak.concentration_alerts(_prep(jobs))
    assert res["n_open_unknown_company"] == 5 and res["n_open_with_company"] == 3
    assert all(t["company"] != "" for t in res["top"])


def test_concentration_empty():
    res = ak.concentration_alerts([])
    assert res["n_open"] == 0 and res["alerts"] == [] and res["hhi"] == 0.0 and res["top5_share_pct"] is None


# ----------------------------------------------------------------- presets
def test_presets_catalogue_shape():
    ids = [p["id"] for p in ak.PRESETS]
    assert len(ids) == len(set(ids)) >= 5
    assert {"remote_only", "hybrid_nearby", "short_commute"} <= set(ids)


def test_haversine_boston_nyc():
    d = ak.haversine_mi(42.36, -71.06, 40.71, -74.01)
    assert 185 < d < 195
    assert ak.haversine_mi(1, 2, 1, 2) == 0


def test_remote_preset_needs_no_home():
    pool = _prep([_job(1, location="Remote - US"), _job(2, location="Boston, MA"), _job(3, location="Remote")])
    res = ak.apply_preset(pool, "remote_only")
    assert res["ok"] and res["n_matched"] == 2 and all(r["mode"] == "remote" for r in res["rows"])


def test_commute_preset_distance_radius_and_unresolved():
    pool = _prep(
        [
            _job(1, location="Boston, MA", work_mode="hybrid"),
            _job(2, location="Cambridge, MA", work_mode="hybrid"),
            _job(3, location="Seattle, WA", work_mode="hybrid"),
            _job(4, location="Atlantis", work_mode="hybrid"),
        ]
    )
    res = ak.apply_preset(pool, "hybrid_nearby", home="Boston, MA", radius_mi=30)
    ids = [r["id"] for r in res["rows"]]
    assert "j1" in ids and "j3" not in ids and "j4" not in ids
    assert res["rows"][0]["distance_mi"] <= res["rows"][-1]["distance_mi"]
    assert res["n_unresolved_location"] == 1 and res["home"]["label"].startswith("Boston")
    assert res["rows"][0]["est_drive_min"] is not None
    wide = ak.apply_preset(pool, "hybrid_nearby", home="Boston, MA", radius_mi=3000)
    assert {r["id"] for r in wide["rows"]} >= {"j1", "j3"}


def test_commute_preset_errors():
    pool = _prep([_job(1)])
    assert ak.apply_preset(pool, "nope")["ok"] is False
    miss = ak.apply_preset(pool, "short_commute")
    assert miss["ok"] is False and miss["needs_home"] is True
    assert ak.apply_preset(pool, "short_commute", home="zzzz nowhere")["ok"] is False


def test_short_commute_includes_remote_and_near():
    pool = _prep(
        [
            _job(1, location="Remote", work_mode="remote"),
            _job(2, location="Boston, MA", work_mode="onsite"),
            _job(3, location="Denver, CO", work_mode="onsite"),
        ]
    )
    res = ak.apply_preset(pool, "short_commute", home="Boston, MA")
    got = {r["id"] for r in res["rows"]}
    assert got == {"j1", "j2"}


def test_preset_excludes_non_open_by_default():
    pool = _prep([_job(1, location="Remote", status="applied"), _job(2, location="Remote")])
    assert ak.apply_preset(pool, "remote_only")["n_matched"] == 1
    assert ak.apply_preset(pool, "remote_only", scope_open_only=False)["n_matched"] == 2


# ------------------------------------------------------------- keyword gap
RESUME = (
    "Senior engineer. Built machine learning models with Python and PySpark on AWS. "
    "Designed ETL data pipelines, SQL warehouses, and deployed NLP services with Docker. " * 2
)


def test_keyword_gap_present_missing_and_coverage():
    jobs = [_job(i, title=t) for i, t in enumerate(
        ["Machine Learning Engineer", "Machine Learning Engineer", "Machine Learning Scientist",
         "Computer Vision Engineer", "Computer Vision Engineer", "Data Engineer"]
    )]
    res = ak.keyword_gap(RESUME, _prep(jobs))
    assert res["ok"] and res["n_peers"] == 6
    tt = res["title_terms"]
    present = {r["term"] for r in tt["present"]}
    missing = {r["term"] for r in tt["missing"]}
    assert "machine" in present and "learning" in present
    assert "vision" in missing
    assert tt["coverage_pct"] is not None and 0 < tt["coverage_pct"] < 100
    assert "Senior engineer" not in json.dumps(res)  # resume text never echoed


def test_keyword_gap_alias_ml_matches_machine_learning():
    jobs = [_job(i, title="ML Engineer") for i in range(3)]
    res = ak.keyword_gap("I work on machine learning systems in Python every day, many years of it here.", _prep(jobs))
    present = {r["term"] for r in res["title_terms"]["present"]}
    assert "ml" in present


def test_keyword_gap_role_query_and_family_filters():
    jobs = [_job(1, title="Data Engineer"), _job(2, title="Machine Learning Engineer"), _job(3, title="Data Engineer II")]
    pool = _prep(jobs)
    assert ak.keyword_gap(RESUME, pool, role_query="data engineer")["n_peers"] == 2
    assert ak.keyword_gap(RESUME, pool, family="Data Engineering")["n_peers"] == 2
    assert ak.keyword_gap(RESUME, pool, role_query="nonexistentrole")["title_terms"]["present"] == []


def test_keyword_gap_skills_and_job_specific():
    job = _prep([_job(1, job_description="We use Python, Kubernetes, Terraform and Airflow daily. " * 5)])[0]
    res = ak.keyword_gap(RESUME, [job], job=job)
    js = res["job_skills"]
    assert "Python" in js["matched"] and "Kubernetes" in js["missing"]
    assert js["coverage_pct"] is not None
    skills = {r["skill"]: r["in_resume"] for r in res["peer_skills"]["rows"]}
    assert skills["Python"] is True and skills["Terraform"] is False


def test_keyword_gap_rejects_tiny_resume_and_caps():
    assert ak.keyword_gap("short", _prep([_job(1)]))["ok"] is False
    big = ak.keyword_gap("python " * 100_000, _prep([_job(1)]))
    assert big["resume_truncated"] is True and big["ok"]


def test_keyword_gap_directional_flag_few_peers():
    res = ak.keyword_gap(RESUME, _prep([_job(1)]))
    assert res["title_terms"]["directional_only"] is True


# --------------------------------------------------------- interview bank
def test_bank_shape_and_size():
    assert len(ab.BANK) >= 15
    total = sum(len(v[1]) for v in ab.BANK.values())
    assert total >= 100
    for topic, (label, qs) in ab.BANK.items():
        assert label and qs
        for q, hint in qs:
            assert q.endswith("?") or q.endswith("."), (topic, q)
            assert hint


@pytest.mark.parametrize(
    "title,expect",
    [
        ("Senior LLM Engineer", {"llm_genai", "ml_system_design", "leadership"}),
        ("Analytics Engineer", {"sql", "data_modeling"}),
        ("MLOps Engineer", {"mlops", "cloud_infra"}),
        ("Data Scientist, Experimentation", {"stats_experimentation", "ml_fundamentals"}),
        ("Computer Vision Research Scientist", {"computer_vision", "research"}),
        ("Engineering Manager, Data Platform", {"management", "pipelines"}),
        ("Junior Data Analyst", {"sql", "analytics_product"}),
        ("Streaming Data Engineer (Kafka)", {"streaming", "pipelines"}),
    ],
)
def test_topics_for_title_patterns(title, expect):
    got = {t["topic"] for t in ab.topics_for(title)}
    assert expect <= got, (title, got)
    assert "behavioral" in got


def test_build_prep_deterministic_offset_and_limits():
    a = ab.build_prep("Senior Machine Learning Engineer", company="Acme")
    b = ab.build_prep("Senior Machine Learning Engineer", company="Acme")
    assert a == b
    assert a["family"] == "ML / AI Engineering" and a["seniority"] == "Senior"
    assert any(t["topic"] == "behavioral" for t in a["topics"])
    assert all(r["shown"] <= 4 for r in a["topics"])
    c = ab.build_prep("Senior Machine Learning Engineer", offset=2)
    assert [q["question"] for q in a["questions"]] != [q["question"] for q in c["questions"]]
    many = ab.build_prep("Data Scientist", per_topic=99)
    assert all(r["shown"] <= 12 for r in many["topics"])
    capped = ab.build_prep("Senior LLM Engineer", max_topics=2)
    assert len(capped["topics"]) <= 2 and capped["topics"][-1]["topic"] == "behavioral"
    assert "Acme" in " ".join(a["plan"])
    assert a["bank_total"] >= 100 and "no LLM" in a["source"]


def test_build_prep_unknown_title_falls_back():
    r = ab.build_prep("Wizard of Things")
    assert r["ok"] and r["questions"] and any(q["topic"] == "behavioral" for q in r["questions"])


# ------------------------------------------------------------ cover letter
def test_cover_letter_outline_from_jd_keywords():
    jd = (
        "You will build Python and Spark pipelines on AWS and Kubernetes. Partner with cross-functional stakeholders "
        "and mentor junior engineers. Experience with production systems at scale. " * 3
    )
    job = _prep([_job(1, title="Data Engineer", company="Initech", job_description=jd)])[0]
    out = ak.cover_letter_outline(job, max_points=4)
    assert out["ok"] and len(out["points"]) == 4
    kws = {p["keyword"] for p in out["points"]}
    assert "Python" in kws or "Spark" in kws or "AWS" in kws
    sections = [s["section"] for s in out["sections"]]
    assert sections[0] == "Greeting" and sections[-1] == "Closing"
    md = out["markdown"]
    assert "Initech" in md and "Data Engineer" in md and "[" in md
    # No fabricated experience: every body point is a bracketed evidence prompt
    assert all(p["prompt"].startswith("[Evidence:") for p in out["points"])
    assert out["keywords"] and out["word_target"] == [250, 350]
    assert "no LLM" in out["source"]


def test_cover_letter_outline_incomplete_jd_flagged_and_ad_hoc():
    out = ak.cover_letter_outline({"title": "Analyst", "company": "", "job_description": ""})
    assert out["jd_incomplete"] is True and "your company" in out["markdown"]
    assert out["points"] == []
    assert ak.cover_letter_outline({"title": "X", "job_description": "y" * 300}, max_points=1)["jd_incomplete"] is False


def test_jd_keywords_filters_stopwords_and_singletons():
    kws = ak.jd_keywords("pipeline pipeline pipelines warehouse warehouse the the the team team once")
    terms = [k["term"] for k in kws]
    assert "pipeline" in terms and "warehouse" in terms and "once" not in terms and "the" not in terms


# ----------------------------------------------------------- saved searches
def test_sanitize_and_match_job():
    f = ak.sanitize_filters({"q": "  machine   learning ", "mode": "REMOTE", "min_salary": "120000", "evil": "x", "city": "Boston"})
    assert f == {"q": "machine learning", "family": "", "seniority": "", "city": "Boston", "ats": "", "mode": "remote", "min_salary": 120000}
    assert ak.sanitize_filters({"mode": "teleport"})["mode"] == ""
    assert ak.sanitize_filters("garbage")["q"] == ""
    pool = _prep([_job(1, work_mode="remote", salary_min=130000, salary_max=170000), _job(2, title="Data Engineer", location="Denver, CO")])
    assert ak.match_job(pool[0], f) is True
    assert ak.match_job(pool[1], f) is False
    assert ak.match_job(pool[0], {"min_salary": 200000}) is False
    assert ak.match_job(pool[1], {"min_salary": 100000}) is False  # no disclosed pay → no match
    assert ak.match_job(pool[0], {"family": "ML / AI Engineering"}) is True
    assert ak.match_job(pool[1], {"seniority": "Senior"}) is False
    assert ak.match_job(pool[0], {"ats": "Greenhouse"}) is True


def test_prefs_store_checklist_roundtrip(tmp_path):
    s = ak.PrefsStore(tmp_path / "p.json")
    valid = ["a", "b"]
    assert s.set_checklist_item("j1", "a", True, valid, now=NOW) == ["a"]
    assert s.set_checklist_item("j1", "b", True, valid) == ["a", "b"]
    assert s.set_checklist_item("j1", "a", False, valid) == ["b"]
    assert s.checklist_done("j1") == ["b"] and s.checklist_done("nope") == []
    with pytest.raises(ValueError):
        s.set_checklist_item("j1", "zzz", True, valid)
    with pytest.raises(ValueError):
        s.set_checklist_item("", "a", True, valid)
    data = json.loads((tmp_path / "p.json").read_text())
    assert data["checklists"]["j1"]["done"] == ["b"]
    assert not list(tmp_path.glob(".applicant_prefs.*"))  # no temp leftovers


def test_prefs_store_corrupt_file_recovers(tmp_path):
    p = tmp_path / "p.json"
    p.write_text("{not json", encoding="utf-8")
    s = ak.PrefsStore(p)
    assert s.list_searches() == []
    s.add_search("x", {"q": "ml"})
    assert len(s.list_searches()) == 1


def test_saved_search_crud_and_limits(tmp_path):
    s = ak.PrefsStore(tmp_path / "p.json")
    row = s.add_search("  Remote   ML ", {"q": "machine learning", "mode": "remote"}, now=NOW)
    assert row["id"].startswith("ss_") and row["name"] == "Remote ML" and "stub" in row["delivery"]
    with pytest.raises(ValueError):
        s.add_search("", {"q": "x"})
    with pytest.raises(ValueError):
        s.add_search("empty", {})
    for i in range(ak.MAX_SAVED_SEARCHES - 1):
        s.add_search(f"s{i}", {"q": f"q{i}"})
    with pytest.raises(ValueError):
        s.add_search("overflow", {"q": "z"})
    assert s.delete_search(row["id"]) is True and s.delete_search(row["id"]) is False
    assert s.ack_search("missing") is None


def test_saved_search_check_new_since_ack(tmp_path):
    s = ak.PrefsStore(tmp_path / "p.json")
    t0 = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)
    row = s.add_search("ML", {"q": "machine learning"}, now=t0)
    old = _job(1, created_at="2026-10-28T10:00:00+00:00")
    new = _job(2, created_at="2026-10-30T09:00:00+00:00")
    other = _job(3, title="Accountant", created_at="2026-10-30T09:00:00+00:00")
    applied = _job(4, status="applied", created_at="2026-10-30T09:00:00+00:00")
    pool = _prep([old, new, other, applied])
    res = ak.check_saved_searches(s.list_searches(), pool)[0]
    assert res["n_matches"] == 2 and res["n_new"] == 1 and res["new_sample"][0]["id"] == "j2"
    assert res["n_open_scanned"] == 3
    s.ack_search(row["id"], now=datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc))
    res2 = ak.check_saved_searches(s.list_searches(), pool)[0]
    assert res2["n_new"] == 0 and res2["n_matches"] == 2


def test_prefs_store_thread_safety(tmp_path):
    s = ak.PrefsStore(tmp_path / "p.json")
    valid = [f"i{i}" for i in range(20)]

    def work(k):
        s.set_checklist_item("j", f"i{k}", True, valid)

    ts = [threading.Thread(target=work, args=(k,)) for k in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert s.checklist_done("j") == sorted(valid)


# ------------------------------------------------------ honesty / contracts
def _imports_and_literals(path):
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)):
            d = ast.get_docstring(node, clean=False)
            if d:
                docstrings.add(d)
    mods, lits = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value not in docstrings:
            lits.add(node.value)
    return mods, lits


def test_no_network_model_or_pii_file_access_in_sources():
    banned_mods = {"requests", "httpx", "urllib3", "socket", "openai", "anthropic", "aiohttp", "subprocess"}
    for name in ("applicant_kit.py", "applicant_bank.py", "http_kit.py"):
        mods, lits = _imports_and_literals(HERE / name)
        assert not (mods & banned_mods), (name, mods & banned_mods)
        for lit in lits:
            low = lit.lower()
            for needle in ("profile.json", "credentials.json", "web_keys", "listings/", "resumes/", "/logs"):
                assert needle not in low, (name, lit)


def test_kit_never_writes_job_store():
    for name in ("applicant_kit.py", "http_kit.py"):
        mods, lits = _imports_and_literals(HERE / name)
        assert not ({"jobs_lock", "jobs_db", "write_discovered_jobs", "update_job"} & mods), (name, mods)