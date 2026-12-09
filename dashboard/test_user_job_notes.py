"""Persistence and filter math for portal user-centric extras.

Dummy accounts only. Does not open jobs.db, send mail, or submit.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import http_portal  # noqa: E402
import portal_extras_logic as logic  # noqa: E402
import user_job_notes as notes  # noqa: E402
import user_portal_db  # noqa: E402

COOKIE = user_portal_db.PORTAL_COOKIE_NAME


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

    def json_body(self):
        raw = self.wfile.getvalue()
        return json.loads(raw.decode()) if raw else {}


def _parts(path):
    return [p for p in path.split("?")[0].split("/") if p]


def _get(path, *, db, cookie=None):
    headers = {}
    if cookie:
        headers["Cookie"] = f"{COOKIE}={cookie}"
    handler = _Handler("GET", path, headers)
    http_portal.try_handle_get(handler, _parts(path), None, db_path=db)
    return handler


def _post(path, payload, *, db, cookie=None):
    headers = {}
    if cookie:
        headers["Cookie"] = f"{COOKIE}={cookie}"
    handler = _Handler("POST", path, headers)
    http_portal.try_handle_post(handler, _parts(path), payload, db_path=db)
    return handler


def _user(db, email):
    created = user_portal_db.register_user(email, "DummyPass!123", path=db, send_email=False)
    return created["user"].id, created["session_token"]


def test_filter_math_edges():
    assert logic.hidden_by_filters(10, 3) == 7
    assert logic.hidden_by_filters(1, 4) == 0
    assert logic.hidden_by_filters("nope", 0) == 0
    assert logic.match_reasons({"region": "us", "min_yoe": 3, "salary_min": 160000, "skill_tags": ["Python"]}, {}) == []
    reasons = logic.match_reasons(
        {"region": "us", "min_yoe": 3, "salary_min": 160000, "skill_tags": ["Python"]},
        {"region": "us", "yoe": "le5", "salary": "ge150", "query": "python company:Acme"},
    )
    assert reasons[0] == "US"
    assert "3 YOE" in reasons[1]
    assert "≥$150k" in reasons[2]
    assert reasons[3] == "python"
    assert "98" not in " ".join(reasons)
    assert logic.skill_overlap({"skill_tags": []}, "python") == []
    assert logic.duplicate_label({"source": "LinkedIn", "apply_url": "https://indeed.com/view"}) == ""
    assert logic.duplicate_label({"source_names": ["LinkedIn", "Indeed"]}) == "Also on Indeed"
    wall = "word " * 200
    assert logic.jd_quality(wall)["quality"] == "wall"
    structured = "Requirements\n- Python\n- SQL\n- Spark\n- Airflow\nBenefits\n- Health\n"
    assert logic.jd_quality(structured, has_note=True)["labels"] == ["Has note", "Structured"]
    assert logic.jd_quality("", has_description=False)["labels"] == ["No JD"]
    catalog = [{"id": str(i), "company": "Acme" if i < 3 else "Other", "skill_tags": ["python"] if i >= 3 else [], "title": f"Role {i}"} for i in range(8)]
    similar = logic.similar_jobs({"id": "0", "company": "Acme", "skill_tags": ["python"], "title": "Role 0"}, catalog)
    assert len(similar) <= logic.SIMILAR_CAP
    assert similar
    assert logic.similar_jobs({"id": "z", "company": "", "skill_tags": [], "title": "x"}, catalog) == []
    widen = logic.adjustment_plan(shown=0, pool=12, active=["salary"], drops={"salary": 9}, tightens={})
    assert widen == {"mode": "widen", "key": "salary", "would": 9}
    clear = logic.adjustment_plan(shown=0, pool=4, active=["salary", "yoe"], drops={"salary": 0, "yoe": 0}, tightens={})
    assert clear["mode"] == "clear"
    none = logic.adjustment_plan(shown=0, pool=0, active=[], drops={}, tightens={})
    assert none["mode"] == "none"
    tight = logic.adjustment_plan(shown=300, pool=300, active=[], drops={}, tightens={"date": 40, "yoe": 10})
    assert tight["mode"] == "tighten" and tight["key"] == "yoe"
    quiet = logic.adjustment_plan(shown=40, pool=40, active=["yoe"], drops={}, tightens={"date": 10})
    assert quiet["mode"] == "none"
    assert logic.follow_badge("Acme", True, 0) == ""
    assert logic.follow_badge("Acme", True, 2) == "2 open"
    assert logic.follow_badge("", True, 3) == ""
    assert not hasattr(logic, "job_listed")
    day = 86400000
    assert logic.is_stale(0, 7 * day) is False
    assert logic.is_stale(0, 8 * day) is True
    assert logic.is_stale(None, 8 * day) is False
    assert logic.is_new(2_000, 1_000) is True
    assert logic.is_new(1_000, None) is False
    assert logic.is_new(1_000, 0) is False
    shared = logic.sanitize_share_filters(
        {"salary": "ge150", "query": "ml engineer", "email": "a@b.c", "password": "nope", "query_ignored": "x"}
    )
    assert shared == {"salary": "ge150", "query": "ml engineer"}
    assert logic.sanitize_share_filters({"query": "pat@example.test python"}) == {}
    assert logic.sanitize_share_filters({}) == {}
    csv_text = logic.jobs_csv([{"id": "1", "title": "=cmd", "company": "Acme", "apply_url": ""}])
    assert csv_text.splitlines()[0].startswith("id,title")
    assert "'=cmd" in csv_text
    assert "email" not in csv_text


def test_notes_follow_seen_visit_and_share_roundtrip(db):
    user_id, token = _user(db, "extras-one@example.test")
    other_id, other = _user(db, "extras-two@example.test")
    assert not hasattr(notes, "set_hidden") and not hasattr(notes, "set_prefs")
    notes.mark_seen(user_id, ["job-2"], path=db)
    bundle = notes.get_bundle(user_id, path=db)
    assert bundle["seen"] == ["job-2"]
    assert not {"hidden", "show_hidden", "hide_seen"} & set(bundle)
    again = notes.get_bundle(user_id, path=db)
    assert again["rev"] == bundle["rev"]
    saved = notes.save_note(
        user_id,
        "job-1",
        note="Call recruiter",
        checklist=[{"id": "c1", "text": "Read JD", "done": False}],
        reminder_date="2026-12-15",
        path=db,
    )
    assert saved["cleared"] is False
    reloaded = notes.get_bundle(user_id, path=db)["notes"]["job-1"]
    assert reloaded["note"] == "Call recruiter"
    assert reloaded["checklist"][0]["text"] == "Read JD"
    assert reloaded["reminder_date"] == "2026-12-15"
    with pytest.raises(notes.ExtrasError):
        notes.save_note(user_id, "job-1", reminder_date="2026-02-31", path=db)
    with pytest.raises(notes.ExtrasError):
        notes.save_note(user_id, "", note="x", path=db)
    with pytest.raises(notes.ExtrasError):
        notes.save_note(
            user_id,
            "job-1",
            checklist=[{"id": f"c{i}", "text": "item", "done": False} for i in range(21)],
            path=db,
        )
    empty = notes.save_note(user_id, "job-1", note="  ", checklist=[], reminder_date="", path=db)
    assert empty["cleared"] is True
    assert "job-1" not in notes.get_bundle(user_id, path=db)["notes"]
    follow = notes.set_follow(user_id, "  Acme   Robotics ", follow=True, path=db)
    assert follow["key"] == "acme robotics"
    assert notes.get_bundle(user_id, path=db)["follows"][0]["label"] == "Acme Robotics"
    notes.set_follow(user_id, "Acme Robotics", follow=False, path=db)
    assert notes.get_bundle(user_id, path=db)["follows"] == []
    first = notes.mark_visit(user_id, path=db, now=1_700_000_000)
    assert first["previous_visit_at"] is None
    second = notes.mark_visit(user_id, path=db, now=1_700_000_100)
    assert second["previous_visit_at"] == 1_700_000_000
    assert second["last_visit_at"] == 1_700_000_100
    share = notes.create_share(
        user_id,
        {"salary": "ge150", "email": "person@example.test", "query": "reach me at a@b.c"},
        path=db,
    )
    assert "email" not in share["filters"]
    assert "query" not in share["filters"]
    assert share["filters"]["salary"] == "ge150"
    read = notes.read_share(share["code"], path=db)
    assert set(read.keys()) == {"ok", "code", "filters"}
    assert read["filters"] == {"salary": "ge150"}
    empty_share = notes.create_share(user_id, {}, path=db)
    assert empty_share["filters"] == {}
    conn = user_portal_db.connect_portal_db(db)
    try:
        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert "idx_user_job_notes_user" in indexes
    assert "idx_user_hidden_user" in indexes
    assert "idx_user_follows_user" in indexes
    assert notes.get_bundle(other_id, path=db)["seen"] == []
    # The hide / show-hidden endpoints are gone: 404 when signed in, 401 when not.
    for route, body in (
        ("/api/u/extras/hidden", {"job_id": "job-1", "hidden": True, "kind": "dismissed"}),
        ("/api/u/extras/prefs", {"show_hidden": True, "hide_seen": True}),
    ):
        assert _post(route, body, db=db)._status == 401
        assert _post(route, body, db=db, cookie=token)._status == 404
    assert notes.get_bundle(user_id, path=db)["seen"] == ["job-2"]
    anon = _get("/api/u/extras", db=db)
    assert anon._status == 401
    denied = _post("/api/u/extras/notes", {"job_id": "job-9", "note": "nope"}, db=db)
    assert denied._status == 401
    assert notes.get_bundle(user_id, path=db)["notes"] == {}
    ok = _post(
        "/api/u/extras/notes",
        {"job_id": "job-9", "note": "kept", "checklist": [], "reminder_date": ""},
        db=db,
        cookie=token,
    )
    assert ok._status == 200
    assert ok.json_body()["note"] == "kept"
    listed = _get("/api/u/extras", db=db, cookie=token)
    assert listed._status == 200
    assert "job-9" in listed.json_body()["notes"]
    missing = _get("/api/u/extras/share/not-a-code", db=db, cookie=other)
    assert missing._status == 400
    found = _get(f"/api/u/extras/share/{share['code']}", db=db, cookie=other)
    assert found._status == 200
    assert found.json_body()["filters"] == {"salary": "ge150"}
    assert "example.test" not in json.dumps(found.json_body())
