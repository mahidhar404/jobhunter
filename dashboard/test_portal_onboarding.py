"""Portal setup wizard: default filter favorite, matcher, and shell hook."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import portal_onboarding as ob  # noqa: E402
import user_portal_db  # noqa: E402
from filter_presets import list_store  # noqa: E402

COOKIE = user_portal_db.PORTAL_COOKIE_NAME
TODAY = date(2026, 12, 3)
STATIC = HERE / "static"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    user_portal_db.get_rate_limiter().reset()
    path = tmp_path / "user_portal.db"
    user_portal_db.init_portal_db(path)
    yield path
    user_portal_db.get_rate_limiter().reset()


class _Handler:
    def __init__(self, method, path, headers=None):
        self.command = method
        self.path = path
        self.headers = dict(headers or {})
        self.wfile = io.BytesIO()
        self.client_address = ("100.64.2.10", 9)
        self._status = None
        self._headers = []

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        self._headers.append((key, value))

    def end_headers(self):
        pass

    def header_map(self):
        return {k.lower(): v for k, v in self._headers}

    def json_body(self):
        raw = self.wfile.getvalue()
        return json.loads(raw.decode()) if raw else {}


def _parts(path):
    return [p for p in path.split("/") if p]


def _get(path, *, db, cookie=None, cache=None):
    headers = {}
    if cookie:
        headers["Cookie"] = f"{COOKIE}={cookie}"
    h = _Handler("GET", path, headers)
    http_portal.try_handle_get(h, _parts(path), None, db_path=db, catalog_cache=cache)
    return h


def _post(path, payload, *, db, cookie=None, cache=None):
    headers = {}
    if cookie:
        headers["Cookie"] = f"{COOKIE}={cookie}"
    h = _Handler("POST", path, headers)
    http_portal.try_handle_post(h, _parts(path), payload, db_path=db, catalog_cache=cache)
    return h


def _register(db, email):
    created = user_portal_db.register_user(email, "DummyPass!123", path=db, send_email=False)
    return created["session_token"]


def _match(job, prefs):
    return ob.job_matches(job, ob.clean_prefs(prefs), today=TODAY)


def test_shell_hook_lands_before_portal_js():
    html = (STATIC / "portal.html").read_bytes()
    out = ob.inject_onboarding_assets(html)
    assert out.index(b"/portal_onboarding.js") < out.index(b'src="/portal.js')
    assert b'href="/portal_onboarding.css"' in out
    assert ob.inject_onboarding_assets(out) == out


def test_region_menu_keeps_us_india_and_live_slugs():
    opts = ob.region_options([{"region": "id", "title": "ML"}, {"region": "us", "title": "DS"}])
    ids = [row["id"] for row in opts]
    assert ids[:2] == ["us", "india"]
    assert "fr" in ids and "id" in ids
    id_row = next(row for row in opts if row["id"] == "id")
    assert id_row["label"] == "Indonesia"
    assert id_row["count"] == 1


def test_step_one_is_required_for_a_default():
    assert ob.is_usable(ob.clean_prefs({})) is False
    assert ob.is_usable(ob.clean_prefs({"regions": ["us"]})) is True
    assert ob.is_usable(ob.clean_prefs({"modes": ["remote"]})) is True
    assert ob.is_usable(ob.clean_prefs({"titles": ["Applied scientist"]})) is True


def test_matcher_covers_each_preference():
    base = {
        "id": "j",
        "title": "ML Engineer",
        "company": "Fixture AI",
        "location": "Remote, US",
        "region": "us",
        "work_mode": "remote",
        "min_yoe": 3,
        "salary_min": 160000,
        "skill_tags": ["Python"],
        "source": "greenhouse",
        "date_posted": "2026-12-01",
        "job_type": "fulltime",
    }
    assert _match(base, {}) is True
    assert _match(base, {"regions": ["india"]}) is False
    assert _match({"title": "ML", "location": "Paris, France"}, {"regions": ["fr"]}) is True
    assert _match(base, {"modes": ["onsite"]}) is False
    assert _match({**base, "work_mode": "unknown"}, {"modes": ["remote", "hybrid", "onsite"]}) is True
    assert _match(base, {"role_families": ["ml"]}) is True
    assert _match({**base, "title": "Recruiter"}, {"role_families": ["ml"]}) is False
    assert _match({**base, "title": "Applied Scientist"}, {"titles": ["Applied Scientist"]}) is True
    assert _match({**base, "title": "Staff Engineer"}, {"seniority": ["senior"]}) is False
    assert _match({**base, "title": "Engineer"}, {"seniority": ["senior"]}) is True
    assert _match({**base, "min_yoe": 8}, {"yoe_max": 5}) is False
    assert _match({**base, "min_yoe": None}, {"yoe_max": 5}) is True
    assert _match({**base, "salary_min": 90000}, {"salary_floor": 150000}) is False
    assert _match({**base, "salary_min": None}, {"salary_floor": 150000}) is True
    assert _match({**base, "salary_min": None}, {"salary_floor": 150000, "hide_unknown_salary": True}) is False
    assert _match({**base, "salary_min": 105000}, {"salary_floor": 100000, "salary_currency": "EUR"}) is False
    assert _match({**base, "salary_min": 110000}, {"salary_floor": 100000, "salary_currency": "EUR"}) is True
    assert _match({**base, "skill_tags": ["Java"]}, {"skills_must": ["Python"]}) is False
    assert _match(base, {"skills_nice": ["Rust"]}) is True
    assert _match({**base, "skill_tags": ["Python", "PHP"]}, {"skills_hide": ["PHP"]}) is False
    assert _match(base, {"clearance": "require"}) is False
    assert _match({**base, "clearance": True}, {"clearance": "exclude"}) is False
    assert _match({**base, "us_person": True}, {"citizenship": "exclude"}) is False
    assert _match(base, {"itar": "include"}) is False
    assert _match({**base, "title": "ITAR Engineer"}, {"itar": "include"}) is True
    assert _match(base, {"visa": "include"}) is False
    assert _match({**base, "visa_sponsorship": "yes"}, {"visa": "include"}) is True
    assert _match({**base, "visa_sponsorship": "yes"}, {"visa": "exclude"}) is False
    assert _match({**base, "title": "ML Intern", "job_type": "intern"}, {"job_types": ["fulltime"]}) is False
    assert _match({**base, "staffing_agency": True}, {"exclude_staffing": True}) is False
    assert _match({**base, "easy_apply": True}, {"easy_apply": "hide"}) is False
    assert _match({**base, "apply_url": "https://www.linkedin.com/jobs/1"}, {"aggregator": "hide"}) is False
    assert _match(base, {"sources": ["lever"]}) is False
    assert _match(base, {"sources": ["greenhouse"]}) is True
    assert _match({**base, "company": "Fintech Lab"}, {"industries": ["finance"]}) is True
    assert _match(base, {"industries": ["finance"]}) is False
    assert _match({**base, "title": "LLM Engineer"}, {"jd_include": ["llm"]}) is True
    assert _match({**base, "title": "Crypto Analyst"}, {"jd_exclude": ["crypto"]}) is False
    assert _match({**base, "date_posted": "2026-11-01"}, {"posted_days": 14}) is False
    assert _match({**base, "date_posted": ""}, {"posted_days": 14}) is True
    assert _match({**base, "language": "es"}, {"language": "en"}) is False
    assert _match(base, {"language": "en"}) is True
    assert _match({**base, "work_mode": "onsite", "location": "New York, NY"}, {"modes": ["onsite"], "metros": ["nyc"]}) is True
    assert _match({**base, "location": "Seattle, WA"}, {"modes": ["remote"], "metros": ["nyc"]}) is True


def test_js_matcher_matches_python(tmp_path):
    node = subprocess.run(["node", "--version"], capture_output=True, text=True)
    if node.returncode != 0:
        pytest.fail("node is required for matcher parity")
    pairs = [
        ({"title": "ML Engineer", "region": "us", "work_mode": "remote", "skill_tags": ["Python"], "source": "greenhouse", "date_posted": "2026-12-01", "salary_min": 160000, "min_yoe": 3, "company": "Fixture AI", "location": "Remote, US"}, {}),
        ({"title": "ML Engineer", "region": "india"}, {"regions": ["us"]}),
        ({"title": "Staff Engineer"}, {"seniority": ["senior"]}),
        ({"title": "ML Engineer", "salary_min": 110000}, {"salary_floor": 100000, "salary_currency": "EUR"}),
        ({"title": "ML Intern", "job_type": "intern"}, {"job_types": ["fulltime"]}),
        ({"title": "ITAR Engineer"}, {"itar": "include"}),
        ({"title": "LLM Engineer", "company": "Fintech Lab", "date_posted": "2026-11-01"}, {"jd_include": ["llm"], "posted_days": 14, "industries": ["finance"]}),
    ]
    expect = []
    payload = []
    for job, prefs in pairs:
        cleaned = ob.clean_prefs(prefs)
        expect.append(ob.job_matches(job, cleaned, today=TODAY))
        payload.append({"job": job, "prefs": cleaned, "today": TODAY.isoformat()})
    script = tmp_path / "parity.js"
    script.write_text(
        """
const vm = require("vm");
const fs = require("fs");
const sandbox = {};
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), sandbox);
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const match = sandbox.PortalOnboardMatch.jobMatches;
const out = cases.map((c) => match(c.job, c.prefs, c.today));
process.stdout.write(JSON.stringify(out));
""",
        encoding="utf-8",
    )
    blob = tmp_path / "cases.json"
    blob.write_text(json.dumps(payload), encoding="utf-8")
    run = subprocess.run(
        ["node", str(script), str(STATIC / "portal_onboarding.js"), str(blob)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) == expect


class _Snap:
    def __init__(self, jobs):
        self.jobs = tuple(jobs)


class _Cache:
    def __init__(self, jobs):
        self._jobs = jobs

    def get_snapshot(self, region="all"):
        return _Snap(self._jobs), True


def test_http_save_sets_named_default_and_no_filter(db):
    token = _register(db, "onboard@example.test")
    anon = _get("/api/u/onboarding", db=db)
    assert anon._status == 401

    first = _get("/api/u/onboarding", db=db, cookie=token)
    assert first._status == 200
    assert first.json_body()["needs_setup"] is True

    empty = _post("/api/u/onboarding", {"prefs": {}, "as_default": True}, db=db, cookie=token)
    assert empty._status == 400

    prefs = {
        "regions": ["us", "india"],
        "modes": ["remote"],
        "role_families": ["ml"],
        "clearance": "exclude",
        "citizenship": "exclude",
        "skills_must": ["Python"],
        "yoe_max": 6,
    }
    saved = _post(
        "/api/u/onboarding",
        {"prefs": prefs, "name": "My default", "as_default": True},
        db=db,
        cookie=token,
    )
    assert saved._status == 200
    body = saved.json_body()
    assert body["needs_setup"] is False
    assert body["apply_mask"] is True
    assert body["default_id"] == ob.ONBOARD_ID
    assert body["prefs"]["regions"] == ["us", "india"]
    again = _get("/api/u/onboarding", db=db, cookie=token)
    state = again.json_body()
    assert state["apply_mask"] is True
    assert state["preset_name"] == "My default"
    presets = list_store(f"user:{user_portal_db.resolve_session(token, path=db).id}", db)
    assert presets["default_id"] == ob.ONBOARD_ID
    favorite = presets["presets"][0]
    assert favorite["name"] == "My default"
    assert favorite["filters"]["onboard"] == "1"
    assert favorite["filters"]["hide_clearance"] == "1"
    assert favorite["filters"]["hide_citizenship"] == "1"
    assert favorite["filters"]["prefs"]["modes"] == ["remote"]

    other = _register(db, "other@example.test")
    other_state = _get("/api/u/onboarding", db=db, cookie=other).json_body()
    assert other_state["needs_setup"] is True
    assert other_state["prefs"]["regions"] == []

    none = _post(
        "/api/u/onboarding",
        {"prefs": prefs, "name": "My default", "as_default": False},
        db=db,
        cookie=token,
    )
    assert none._status == 200
    assert none.json_body()["apply_mask"] is False
    assert none.json_body()["default_id"] == ""
    assert none.json_body()["needs_setup"] is False


def test_preview_counts_only_matches(db):
    token = _register(db, "preview@example.test")
    jobs = [
        {"id": "a", "title": "ML Engineer", "region": "us", "work_mode": "remote"},
        {"id": "b", "title": "ML Engineer", "region": "india", "work_mode": "onsite"},
    ]
    res = _post(
        "/api/u/onboarding/preview",
        {"prefs": {"regions": ["us"], "modes": ["remote"]}},
        db=db,
        cookie=token,
        cache=_Cache(jobs),
    )
    assert res._status == 200
    assert res.json_body() == {"ok": True, "matched": 1, "total": 2}


def test_options_and_skip(db):
    token = _register(db, "skip@example.test")
    jobs = [{"region": "id", "title": "Data Engineer"}]
    opts = _get("/api/u/onboarding/options", db=db, cookie=token, cache=_Cache(jobs))
    assert opts._status == 200
    ids = [row["id"] for row in opts.json_body()["regions"]]
    assert "us" in ids and "india" in ids and "id" in ids
    skipped = _post("/api/u/onboarding", {"skip": True}, db=db, cookie=token)
    assert skipped._status == 200
    body = skipped.json_body()
    assert body["needs_setup"] is False
    assert body["status"] == "skipped"
    assert body["apply_mask"] is False
    assert body["default_id"] == ""
