"""Opened ("seen") jobs: batch store, POST /api/u/extras/seen, /api/u/auth/me payload + ETag. Dummy users only."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import user_job_notes  # noqa: E402
import user_portal_db  # noqa: E402
from test_portal_ui_filters import _etag, _get, _json, _post, _status  # noqa: E402

PW = "DummyPass!Seen47"


@pytest.fixture(autouse=True)
def _reset_limiter():
    user_portal_db.get_rate_limiter().reset()
    yield
    user_portal_db.get_rate_limiter().reset()


def _user(db, email):
    return user_portal_db.register_user(email, PW, path=db, send_email=False)


def test_mark_seen_batches_dedupes_and_opens_leftover_dismissals(tmp_path):
    db = tmp_path / "portal.db"
    uid = _user(db, "store-seen@example.test")["user"].id
    assert user_job_notes.seen_ids(uid, path=db) == []
    assert user_job_notes.mark_seen(uid, [], path=db) == {"ok": True, "added": 0}
    out = user_job_notes.mark_seen(uid, ["job-1", "job-2", "job-1"], path=db)
    assert out["added"] == 2
    assert sorted(user_job_notes.seen_ids(uid, path=db)) == ["job-1", "job-2"]
    assert user_job_notes.mark_seen(uid, ["job-2"], path=db)["added"] == 0
    # Hiding is gone. A dismissal row left from before is not an eye until the job is opened,
    # and opening it turns that row into an opened mark.
    conn = user_portal_db.connect_portal_db(db)
    try:
        conn.execute(
            "INSERT INTO user_hidden_jobs (user_id, job_id, kind, created_at) VALUES (?, 'job-3', 'dismissed', 1)",
            (uid,),
        )
        conn.commit()
    finally:
        conn.close()
    assert "job-3" not in user_job_notes.seen_ids(uid, path=db)
    assert user_job_notes.mark_seen(uid, ["job-3"], path=db)["added"] == 1
    assert "job-3" in user_job_notes.seen_ids(uid, path=db)
    bundle = user_job_notes.get_bundle(uid, path=db)
    assert "hidden" not in bundle and "show_hidden" not in bundle and "hide_seen" not in bundle
    assert sorted(bundle["seen"]) == ["job-1", "job-2", "job-3"]
    with pytest.raises(user_job_notes.ExtrasError):
        user_job_notes.mark_seen(uid, "job-1", path=db)
    with pytest.raises(user_job_notes.ExtrasError):
        user_job_notes.mark_seen(uid, ["bad id/with slash"], path=db)
    with pytest.raises(user_job_notes.ExtrasError):
        user_job_notes.mark_seen(uid, [f"job-{i}" for i in range(user_job_notes.MAX_SEEN_BATCH + 1)], path=db)
    assert user_job_notes.seen_digest(["a"]) != user_job_notes.seen_digest(["b"])


def test_seen_endpoint_is_authenticated_and_per_user(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    db = tmp_path / "portal.db"
    tok_a = _user(db, "seen-a@example.test")["session_token"]
    tok_b = _user(db, "seen-b@example.test")["session_token"]

    assert _status(_post("/api/u/extras/seen", {"ids": ["job-1"]}, db_path=db)) == 401
    assert _status(_post("/api/u/extras/seen", {"ids": "job-1"}, db_path=db, cookie=tok_a)) == 400

    first = _get("/api/u/auth/me", db_path=db, cookie=tok_a)
    assert _json(first)["user"]["seen"] == []
    etag0 = _etag(first)

    ok = _post("/api/u/extras/seen", {"ids": ["job-1", "job-2"]}, db_path=db, cookie=tok_a)
    assert _status(ok) == 200 and _json(ok)["added"] == 2

    # The me ETag moves with the seen set, so a revalidating client never keeps a stale copy.
    fresh = _get("/api/u/auth/me", db_path=db, cookie=tok_a, headers={"If-None-Match": etag0})
    assert _status(fresh) == 200
    assert sorted(_json(fresh)["user"]["seen"]) == ["job-1", "job-2"]
    assert _status(_get("/api/u/auth/me", db_path=db, cookie=tok_a, headers={"If-None-Match": _etag(fresh)})) == 304

    # Another account sees none of it.
    assert _json(_get("/api/u/auth/me", db_path=db, cookie=tok_b))["user"]["seen"] == []

    # Survives sign-out: the login payload carries the set.
    assert _status(_post("/api/u/auth/logout", {}, db_path=db, cookie=tok_a)) == 200
    login = _post("/api/u/auth/login", {"email": "seen-a@example.test", "password": PW}, db_path=db)
    assert _status(login) == 200
    assert sorted(_json(login)["user"]["seen"]) == ["job-1", "job-2"]


def test_portal_js_seeds_before_first_paint_and_batches():
    src = (HERE / "static" / "portal.js").read_text(encoding="utf-8")
    boot = src.split("function boot()", 1)[1].split("// Event bindings", 1)[0]
    assert boot.index("restoreSeen(") < boot.index("firstPaintAfterAuth(")
    assert "SEEN_DWELL_MS = 1000" in src and "SEEN_FLUSH_MS = 2000" in src
    assert '"/api/u/extras/seen"' in src
    signout = src.split('$("portal-signout").addEventListener', 1)[1].split("function uploadPortalResume", 1)[0]
    assert "flushSeen(false)" in signout and "clearSeenState()" in signout
    extras = (HERE / "static" / "portal_extras.js").read_text(encoding="utf-8")
    assert "/api/u/extras/hidden" not in extras and "/api/u/extras/prefs" not in extras
