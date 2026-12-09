"""LLM-free faceted market aggregates (``market_facets``) + explore/export routes.

Synthetic jobs only: no jobs.db, no network, no profile/PII, no fill code.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import http_market_explore as hme  # noqa: E402
import market_facets as mf  # noqa: E402
import market_stats as ms  # noqa: E402

NOW = datetime(2026, 10, 29, 20, 0, tzinfo=timezone.utc)


def iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat()


def job(i: int, **kw) -> dict:
    j = {
        "id": f"f{i}", "company": f"Co{i % 4}", "title": "Machine Learning Engineer",
        "status": "discovered", "location": "Austin, TX", "source": "linkedin",
        "apply_url": "https://boards.greenhouse.io/x/jobs/1", "created_at": iso(1),
        "date_posted": iso(0), "job_description": "Python and SQL on AWS.",
    }
    j.update(kw)
    return j


@pytest.fixture
def pool() -> list[dict]:
    return ms.prepare_jobs([
        job(1, company="Alpha", title="Senior Data Engineer", work_mode="remote", date_posted=iso(0),
            salary_min=150000, salary_max=170000, job_description="Spark Airflow Python SQL", location="Austin, TX"),
        job(2, company="Alpha", title="Data Engineer", work_mode="hybrid", date_posted=iso(6),
            salary_min=110000, salary_max=130000, job_description="Spark dbt SQL", location="Seattle, WA",
            apply_url="https://alpha.wd5.myworkdayjobs.com/x/2"),
        job(3, company="Beta", title="Data Scientist", work_mode="onsite", date_posted=iso(20),
            salary_min=90000, salary_max=100000, job_description="Python R statistics", location="Boston, MA",
            apply_url="https://jobs.lever.co/beta/3", status="applied"),
        job(4, company="Gamma", title="ML Engineer", work_mode=None, location="Remote",
            job_description="PyTorch LLMs", date_posted=iso(50), apply_url="https://www.linkedin.com/jobs/view/4"),
        job(5, company="Delta", title="Analytics Engineer", work_mode=None, location="Denver, CO",
            job_description="This is a fully remote position. SQL dbt Tableau", date_posted=None,
            date_posted_fallback=None, apply_url=""),
        job(6, company="Eps, Inc.", title="=HYPERLINK(\"http://x\") Staff ML Engineer", work_mode="remote",
            date_posted=iso(1), salary_min=5_000_000, salary_max=6_000_000, location="Austin, TX",
            job_description="Python", status="ready_for_review"),
    ], now=NOW)


# ----------------------------------------------------------------- parse filters
def test_parse_filters_sanitises_and_caps():
    f = mf.parse_filters({
        "family": ["Data Engineering|ML / AI Engineering", "Data Engineering"],
        "sal": ["100-125k", "bogus", "undisclosed"],
        "fresh": ["999d"], "q": ["  Hello   WORLD \x00 "], "skill_mode": ["nope"],
        "city": ["Austin, TX"], "mode": ["|".join(str(i) for i in range(50))],
        "ignored": ["x"],
    })
    assert f["family"] == ["Data Engineering", "ML / AI Engineering"]
    assert f["sal"] == ["100-125k", "undisclosed"]
    assert f["fresh"] == "" and f["skill_mode"] == "all"
    assert f["q"] == "hello world"
    assert f["city"] == "Austin, TX"  # commas inside a single value survive
    assert len(f["mode"]) == mf.MAX_VALUES
    assert "ignored" not in f
    assert mf.active_dims(mf.parse_filters({})) == []
    assert mf.filters_key(f) == mf.filters_key(dict(f))


def test_parse_filters_long_values_truncated():
    f = mf.parse_filters({"q": ["x" * 500], "company": ["y" * 500]})
    assert len(f["q"]) <= mf.MAX_Q and len(f["company"][0]) <= mf.MAX_LEN


# ----------------------------------------------------------------- work mode
def test_work_mode_inference_is_conservative(pool):
    by_id = {j["id"]: j for j in pool}
    assert (by_id["f1"]["_mode"], by_id["f1"]["_mode_basis"]) == ("remote", "field")
    assert (by_id["f4"]["_mode"], by_id["f4"]["_mode_basis"]) == ("remote", "location/title")
    assert (by_id["f5"]["_mode"], by_id["f5"]["_mode_basis"]) == ("remote", "jd")
    assert ms.infer_work_mode({"job_description": "Work with remote sensing satellites", "location": "Denver, CO"})[0] == "unknown"
    assert ms.infer_work_mode({"job_description": "hybrid: 3 days on-site", "location": "NYC"})[0] == "hybrid"
    assert ms.infer_work_mode({"job_description": "You will work on-site daily", "location": "NYC"})[0] == "onsite"
    assert ms.infer_work_mode({"work_mode": "On-Site"})[0] == "onsite"


def test_work_mode_block_denominators(pool):
    out = mf.build_explore(pool, mf.parse_filters({}), now=NOW, scope="all")
    wm = out["work_mode"]
    counts = {r["name"]: r["count"] for r in wm["rows"]}
    assert sum(counts.values()) == len(pool) == wm["n"]
    assert counts == {"remote": 4, "hybrid": 1, "onsite": 1, "unknown": 0}
    assert wm["inferred"] == {"field": 4, "location_title": 1, "jd_preview": 1}
    assert wm["remote_share_of_known_pct"] == 66.7


# ------------------------------------------------------------------ partition
def test_facets_ignore_own_dimension_but_respect_others(pool):
    f = mf.parse_filters({"mode": ["remote"], "family": ["Data Engineering"]})
    out = mf.build_explore(pool, f, now=NOW, scope="all")
    # matches: remote AND Data Engineering -> f1 and f5 (Analytics Engineer, remote via JD regex)
    assert out["kpis"]["n_match"] == 2
    mode = {r["value"]: r["count"] for r in out["facets"]["mode"]}
    # mode facet ignores its own selection: Data Engineering jobs by mode = f1+f5 remote, f2 hybrid
    assert mode["remote"] == 2 and mode["hybrid"] == 1 and mode["onsite"] == 0
    fam = {r["value"]: r["count"] for r in out["facets"]["family"]}
    # family facet ignores family selection but keeps mode=remote: f1+f5 (DE), f4+f6 (ML)
    assert fam["Data Engineering"] == 2 and fam["ML / AI Engineering"] == 2
    assert next(r for r in out["facets"]["mode"] if r["value"] == "remote")["selected"] is True


def test_skill_all_vs_any(pool):
    both = mf.build_explore(pool, mf.parse_filters({"skill": ["Spark|Python"]}), now=NOW)["kpis"]["n_match"]
    either = mf.build_explore(pool, mf.parse_filters({"skill": ["Spark|Python"], "skill_mode": ["any"]}), now=NOW)["kpis"]["n_match"]
    assert both == 1 and either == 4  # f1 has both; f2 Spark, f3 Python, f6 Python


def test_freshness_filter_and_blocks(pool):
    out = mf.build_explore(pool, mf.parse_filters({"fresh": ["7d"]}), now=NOW)
    assert out["kpis"]["n_match"] == 3  # f1 (0d), f2 (6d), f6 (1d)
    fr = mf.build_explore(pool, mf.parse_filters({}), now=NOW)["freshness"]
    posted = {r["window"]: r["count"] for r in fr["posted"]}
    assert posted == {"24h": 2, "7d": 3, "30d": 4, "older": 1}  # 24h = today/yesterday ET, date-level
    assert fr["n_with_posted_date"] == 5 and fr["posted_coverage_pct"] == 83.3
    assert {r["window"]: r["count"] for r in fr["ingested"]}["24h"] >= 5
    assert "date-granular" in fr["note"]


def test_salary_hist_bands_and_implausible_excluded(pool):
    out = mf.build_explore(pool, mf.parse_filters({}), now=NOW)
    sal = out["salary"]
    hist = {r["band"]: r["count"] for r in sal["hist"]}
    assert hist["150-175k"] == 1 and hist["100-125k"] == 1 and hist["75-100k"] == 1 and hist["125-150k"] == 0
    assert sum(hist.values()) == 3
    assert sal["n_with_salary"] == 3 and sal["excluded_implausible"] == 1
    assert sal["median"] == 120000.0
    only_undisclosed = mf.build_explore(pool, mf.parse_filters({"sal": ["undisclosed"]}), now=NOW)
    assert only_undisclosed["kpis"]["n_match"] == 3  # f4, f5, f6 (implausible counts as undisclosed)
    band = mf.build_explore(pool, mf.parse_filters({"sal": ["150-175k"]}), now=NOW)
    assert band["kpis"]["n_match"] == 1
    assert mf.sal_band(None) == "undisclosed" and mf.sal_band(49_999) == "<50k" and mf.sal_band(300_000) == "300k+"


def test_company_concentration_and_hhi(pool):
    co = mf.build_explore(pool, mf.parse_filters({}), now=NOW)["companies"]
    assert co["distinct"] == 5 and co["top"][0] == {"name": "Alpha", "count": 2, "pct": 33.3, "cum_pct": 33.3}
    assert co["top10_pct"] == 100.0 and co["label"] == "concentrated"
    expect = round(sum((100 * c / 6) ** 2 for c in (2, 1, 1, 1, 1)))
    assert co["hhi"] == expect
    big = ms.prepare_jobs([job(i, company=f"C{i}") for i in range(200)], now=NOW)
    assert mf.build_explore(big, mf.parse_filters({}), now=NOW)["companies"]["label"] == "diffuse"


def test_role_family_funnel_stages(pool):
    fu = mf.build_explore(pool, mf.parse_filters({}), now=NOW)["funnel"]
    rows = {r["family"]: r for r in fu["rows"]}
    de = rows["Data Engineering"]
    assert de["total"] == 3 and de["open"] == 3  # Data Engineer x2 + Analytics Engineer
    ds = rows["Data Science"]
    assert ds["applied"] == 1 and ds["touched_pct"] == 100.0 and ds["ready_or_applied_pct"] == 100.0
    stages = {s["stage"]: s["count"] for s in fu["stages"]}
    assert stages["Matching jobs"] == 6 and stages["Applied"] == 1 and stages["Ready or applied"] == 2


def test_title_terms_floors_and_exclusions(pool):
    t = mf.build_explore(pool, mf.parse_filters({}), now=NOW)["terms"]
    words = {r["term"] for r in t["unigrams"]}
    assert "engineer" not in words and "senior" not in words and "data" in words
    assert t["trend"]["sufficient"] is False and t["rising"] == []  # <30 docs per window


def test_title_terms_rise_when_sample_is_big_enough():
    jobs = [job(i, title="Data Analyst", created_at=iso(20 + (i % 5))) for i in range(60)]
    jobs += [job(100 + i, title="Agentic AI Data Analyst" if i % 2 else "Data Analyst", created_at=iso(1 + (i % 5))) for i in range(60)]
    out = mf.build_explore(ms.prepare_jobs(jobs, now=NOW), mf.parse_filters({}), now=NOW)
    assert out["terms"]["trend"]["sufficient"] is True
    assert out["terms"]["rising"][0]["term"] in ("agentic", "ai")


def test_week_over_week_skill_trend_needs_floor_then_detects_rise():
    few = mf.build_explore(ms.prepare_jobs([job(i) for i in range(10)], now=NOW), mf.parse_filters({}), now=NOW)
    assert few["skills_wow"]["sufficient"] is False and few["skills_wow"]["rising"] == []
    jobs = [job(i, created_at=iso(9 + (i % 4)), job_description="Python SQL") for i in range(40)]
    jobs += [job(100 + i, created_at=iso(1 + (i % 4)), job_description="Python SQL RAG LangChain" if i % 2 else "Python SQL") for i in range(40)]
    wow = mf.build_explore(ms.prepare_jobs(jobs, now=NOW), mf.parse_filters({}), now=NOW)["skills_wow"]
    assert wow["sufficient"] is True and wow["directional"] is True
    assert {m["skill"] for m in wow["rising"]} >= {"RAG", "LangChain"}
    assert wow["label"] == "last 7d vs previous 7d"


def test_ats_mix_and_city_filter_keeps_map_context(pool):
    ats = {r["name"]: r["count"] for r in mf.build_explore(pool, mf.parse_filters({}), now=NOW)["ats"]["rows"]}
    assert ats["Greenhouse"] == 2 and ats["Workday"] == 1 and ats["Lever"] == 1 and ats["LinkedIn"] == 1 and ats["No URL"] == 1
    out = mf.build_explore(pool, mf.parse_filters({"city": ["Austin, TX"]}), now=NOW)
    assert out["kpis"]["n_match"] == 2
    labels = {b["label"] for b in out["geo"]["bubbles"]}
    assert {"Austin, TX", "Seattle, WA", "Boston, MA"} <= labels  # map ignores city/state selection
    st = mf.build_explore(pool, mf.parse_filters({"state": ["WA"]}), now=NOW)
    assert st["kpis"]["n_match"] == 1


def test_text_query_matches_title_company_location(pool):
    assert mf.build_explore(pool, mf.parse_filters({"q": ["seattle alpha"]}), now=NOW)["kpis"]["n_match"] == 1
    assert mf.build_explore(pool, mf.parse_filters({"q": ["zzzz"]}), now=NOW)["kpis"]["n_match"] == 0


def test_empty_pool_and_zero_matches_are_safe():
    out = mf.build_explore([], mf.parse_filters({}), now=NOW)
    json.dumps(out)
    assert out["kpis"]["n_match"] == 0 and out["companies"]["label"] is None
    assert out["salary"]["median"] is None and out["funnel"]["rows"] == []


def test_explore_result_is_json_and_never_mutates_pool(pool):
    before = json.dumps([{k: v for k, v in j.items() if not k.startswith("_")} for j in pool], sort_keys=True, default=str)
    out = mf.build_explore(pool, mf.parse_filters({"family": ["Data Engineering"]}), now=NOW)
    json.dumps(out)
    after = json.dumps([{k: v for k, v in j.items() if not k.startswith("_")} for j in pool], sort_keys=True, default=str)
    assert before == after


def test_unprepared_pool_is_prepared_on_the_fly():
    raw = [job(1), job(2, title="Data Engineer")]
    out = mf.build_explore(raw, mf.parse_filters({"family": ["Data Engineering"]}), now=NOW)
    assert out["kpis"]["n_match"] == 1 and "_family" not in raw[0]


def test_cached_explore_memoises_per_filter_and_is_bounded(pool):
    memo: dict = {}
    f = mf.parse_filters({"mode": ["remote"]})
    a = mf.cached_explore(pool, memo, f, now=NOW)
    assert mf.cached_explore(pool, memo, f, now=NOW) is a
    for i in range(mf.MEMO_MAX + 5):
        mf.cached_explore(pool, memo, mf.parse_filters({"q": [f"term{i}"]}), now=NOW)
    assert len(memo["explore"]) == mf.MEMO_MAX


# ------------------------------------------------------------------------ CSV
def test_csv_cell_blocks_formula_injection():
    for bad in ("=1+1", "+cmd", "-2", "@SUM(A1)", "\tx"):
        assert mf.csv_cell(bad).startswith("'")
    assert mf.csv_cell("safe") == "safe" and mf.csv_cell(5) == 5 and mf.csv_cell(None) is None


def test_snapshot_csv_sections_and_filters(pool):
    out = mf.build_explore(pool, mf.parse_filters({"mode": ["remote"]}), now=NOW, scope="all")
    text = mf.snapshot_csv(out)
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["section", "key", "count", "pct", "detail"]
    sections = {r[0] for r in rows[1:]}
    assert {"meta", "kpi", "skill", "ats", "work_mode", "freshness_posted", "salary_band", "company", "role_funnel", "city"} <= sections
    assert any(r[0] == "meta" and r[1] == "filters" and "mode=['remote']" in r[4] for r in rows)
    assert all(len(r) == 5 for r in rows)


def test_jobs_csv_columns_filtered_and_sanitised(pool):
    text = mf.jobs_csv(pool, mf.parse_filters({}), now=NOW)
    rows = list(csv.reader(io.StringIO(text)))
    assert tuple(rows[0]) == mf.JOB_COLUMNS and len(rows) == 1 + len(pool)
    title_idx = rows[0].index("title")
    evil = next(r for r in rows[1:] if "HYPERLINK" in r[title_idx])
    assert evil[title_idx].startswith("'=")
    only = list(csv.reader(io.StringIO(mf.jobs_csv(pool, mf.parse_filters({"company": ["Eps, Inc."]}), now=NOW))))
    assert len(only) == 2 and only[1][rows[0].index("company")] == "Eps, Inc."
    # no JD text or profile data leaks into the export
    assert "Spark Airflow" not in text and "description" not in text.splitlines()[0]


# ----------------------------------------------------------------------- HTTP
class H:
    def __init__(self, *, guest=False, authed=True):
        self.guest, self.authed = guest, authed
        self.sent: list[tuple[int, object]] = []
        self.files: list[tuple[str, str]] = []
        self.status = None
        self.headers_out: dict[str, str] = {}
        self.wfile = io.BytesIO()

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self.sent.append((401, {"error": "authentication required"}))
            return True
        return False

    def _reject_if_guest(self, action="x"):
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

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, k, v):
        self.headers_out[k] = v

    def end_headers(self):
        pass


class Q:
    def __init__(self, q=""):
        self.query = q


def loader():
    return ms.load_from_job_dicts([
        job(1, work_mode="remote", title="Data Engineer"), job(2, location="Seattle, WA", title="Data Scientist"),
        job(3, title="=cmd|' /C calc'!A0"),
    ])


def get(parts, q="", h=None):
    h = h or H()
    ok = hme.try_handle_get(h, parts, Q(q), static_dir=HERE / "static", load_data=loader)
    return ok, h


@pytest.fixture(autouse=True)
def _fresh_cache():
    ms.reset_cache()
    yield
    ms.reset_cache()


def test_explore_route_filters_and_requires_auth():
    ok, h = get(["api", "market", "explore"], "scope=all&mode=remote&family=Data%20Engineering")
    code, body = h.sent[0]
    assert ok and code == 200 and body["ok"] and body["kpis"]["n_match"] == 1
    assert body["filters"]["mode"] == ["remote"] and body["rows_in_scope"] == 3
    ok, h = get(["api", "market", "explore"], h=H(authed=False))
    assert ok and h.sent[0][0] == 401 and not h.files
    ok, h = get(["api", "market", "export.csv"], h=H(authed=False))
    assert ok and h.sent[0][0] == 401


def test_explore_route_garbage_filters_are_harmless():
    ok, h = get(["api", "market", "explore"], "family=%27%3B+DROP+TABLE&fresh=zz&sal=nope&scope=zz&q=" + "a" * 900)
    code, body = h.sent[0]
    assert code == 200 and body["scope"] == "active" and body["kpis"]["n_match"] == 0
    assert body["filters"]["fresh"] == "" and body["filters"]["sal"] == []


def test_export_snapshot_csv_headers_and_bom():
    ok, h = get(["api", "market", "export.csv"], "scope=all&mode=remote")
    assert ok and h.status == 200
    assert h.headers_out["Content-Type"].startswith("text/csv")
    assert h.headers_out["Content-Disposition"] == 'attachment; filename="market_snapshot_all.csv"'
    raw = h.wfile.getvalue()
    assert raw.startswith("\ufeff".encode()) and int(h.headers_out["Content-Length"]) == len(raw)
    assert b"section,key,count,pct,detail" in raw


def test_export_jobs_csv_owner_only_and_sanitised():
    ok, h = get(["api", "market", "export.csv"], "kind=jobs&scope=all", h=H(guest=True))
    assert ok and h.sent[0][0] == 403 and h.wfile.getvalue() == b""
    ok, h = get(["api", "market", "export.csv"], "kind=jobs&scope=all")
    text = h.wfile.getvalue().decode("utf-8-sig")
    assert h.status == 200 and "market_jobs_all.csv" in h.headers_out["Content-Disposition"]
    assert "'=cmd" in text and ",=cmd" not in text
    ok, h = get(["api", "market", "export.csv"], "kind=nope")
    assert h.sent[0][0] == 400


def test_assets_whitelist_and_traversal():
    for name in ("market_viz.js",):
        ok, h = get(["market", "assets", name])
        assert ok and h.files and h.files[0][1] == "application/javascript"
    for bad in ("..", "../server.py", "app.js", "market_viz.js.map", "index.html"):
        ok, h = get(["market", "assets", bad])
        assert ok and not h.files and h.sent[0][0] == 404, bad


def test_explore_route_loader_failure_is_503_without_traceback():
    def boom():
        raise RuntimeError("C:/secret/path")

    h = H()
    hme.try_handle_get(h, ["api", "market", "explore"], Q(), static_dir=HERE / "static", load_data=boom)
    code, body = h.sent[0]
    assert code == 503 and body["ok"] is False and "Traceback" not in json.dumps(body)


# ------------------------------------------------------------------ UI contract
def test_ui_assets_use_theme_escape_and_no_external_calls():
    viz = (HERE / "static" / "market_viz.js").read_text(encoding="utf-8")
    page = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    assert "const esc =" in viz and "eval(" not in viz and "document.write" not in viz
    assert "fetch(" not in viz and "XMLHttpRequest" not in viz and "http://" not in viz and "https://" not in viz
    assert "/market/assets/market_viz.js" in page and 'id="tab-mix"' in page and 'id="mv-filters"' in page
    assert "/api/market/explore" in page


def test_viz_renders_real_payload_in_quickjs(pool):
    quickjs = pytest.importorskip("quickjs")
    out = mf.build_explore(pool * 12, mf.parse_filters({}), now=NOW)
    ctx = quickjs.Context()
    ctx.eval("var window=this; function mkEl(){return {innerHTML:'', querySelectorAll:function(){return []}, querySelector:function(){return null}};}")
    ctx.eval((HERE / "static" / "market_viz.js").read_text(encoding="utf-8"))
    ctx.eval("var D=" + json.dumps(out) + ";")
    ctx.eval("var FILT={mode:[],ats:[],city:'',family:[],seniority:[],sal:['150-175k'],skill:[],company:[],fresh:'',q:'',skill_mode:'all'};"
             "var el=mkEl(), el2=mkEl(); MarketViz.render(D, el, FILT, function(){}); MarketViz.renderFilters(D, el2, FILT, function(){});")
    html, filt = ctx.eval("el.innerHTML"), ctx.eval("el2.innerHTML")
    for needle in ("Remote vs hybrid", "ATS / platform mix", "Freshness", "Salary bands", "Role-family funnel",
                   "Employer concentration", "Rising skills - week over week", "Title terms"):
        assert needle in html, needle
    assert "undefined" not in html and "NaN" not in html
    assert "<script" not in html.lower()  # dynamic text is escaped
    assert 'aria-pressed="true"' in filt


def test_svg_map_projection_insets_and_bounds():
    quickjs = pytest.importorskip("quickjs")
    ctx = quickjs.Context()
    ctx.eval("var window=this;")
    ctx.eval((HERE / "static" / "market_map.js").read_text(encoding="utf-8"))

    def proj(lat, lon):
        return json.loads(ctx.eval(f"JSON.stringify(MarketMap.project({lat},{lon}))"))

    for lat, lon in ((30.27, -97.74), (47.6, -122.33), (40.71, -74.0), (25.76, -80.19), (44.98, -93.27)):
        x, y = proj(lat, lon)
        assert 0 <= x <= 960 and 0 <= y <= 560, (lat, lon, x, y)
    ak, hi = proj(61.2, -149.9), proj(21.3, -157.8)  # Anchorage, Honolulu -> insets (bottom-left)
    assert ak[0] < 200 and ak[1] > 440 and hi[0] < 300 and hi[1] > 480
    assert proj(51.5, 0.1) is None and proj(19.4, -99.1) is None  # London / Mexico City never drawn
    assert proj(30.27, -97.74)[0] < proj(40.71, -74.0)[0]  # west of east
    assert proj(47.6, -122.33)[1] < proj(25.76, -80.19)[1]  # north above south


def test_page_wires_svg_map_and_defaults_to_no_outbound_tiles():
    page = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    assert "/market/assets/market_map.js" in page and 'id="svgmap"' in page
    assert '<option value="svg">' in page and 'id="tiles" checked' not in page
    js = (HERE / "static" / "market_map.js").read_text(encoding="utf-8")
    assert "fetch(" not in js and "tile.openstreetmap" not in js and "eval(" not in js


def test_satellite_theme_css_is_routable():
    import http_static

    path, ctype = http_static.resolve_static(["satellite.css"], HERE / "static")
    assert ctype == "text/css" and path.is_file() and path.stat().st_size > 500
    import satellite_nav as sn

    for page in sn.SATELLITE_PAGE_FILES.values():
        assert 'href="/satellite.css"' in (HERE / "static" / page).read_text(encoding="utf-8")
