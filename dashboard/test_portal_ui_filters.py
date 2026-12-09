"""Per-user last-used list filters: store, /api/u/auth/me payload + ETag, POST route. Dummy users only."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_portal  # noqa: E402
import user_portal_db  # noqa: E402
import user_ui_filters  # noqa: E402
from test_portal_unified import COOKIE, _FakeHandler  # noqa: E402

PW = "DummyPass!Filters47"
BLOB = {"p": {"region": "india", "mode": "remote"}, "q": 'company:"Fixture AI 3" Engineer', "d": {"skills": ["Python"]}}


@pytest.fixture(autouse=True)
def _reset_limiter():
    user_portal_db.get_rate_limiter().reset()
    yield
    user_portal_db.get_rate_limiter().reset()


def _get(path, *, db_path, cookie=None, headers=None):
    hdrs = dict(headers or {})
    if cookie:
        hdrs["Cookie"] = f"{COOKIE}={cookie}"
    h = _FakeHandler("GET", path, headers=hdrs)
    parsed = urlparse(path)
    parts = [p for p in parsed.path.split("/") if p]
    assert http_portal.try_handle_get(h, parts, parsed, db_path=db_path)
    return h


def _post(path, payload, *, db_path, cookie=None):
    headers = {"Cookie": f"{COOKIE}={cookie}"} if cookie else {}
    h = _FakeHandler("POST", path, headers=headers)
    http_portal.try_handle_post(h, [p for p in path.split("/") if p], payload, db_path=db_path)
    return h


def _json(h):
    return h.json_body()


def _status(h):
    return h._status


def _etag(h):
    return h.header_map().get("etag")


def test_store_round_trip_size_cap_and_digest(tmp_path):
    db = tmp_path / "portal.db"
    uid = user_portal_db.register_user("store@example.test", PW, path=db, send_email=False)["user"].id
    assert user_ui_filters.get_ui_filters(uid, path=db) is None
    assert user_ui_filters.filters_digest(None) == "0"
    saved = user_ui_filters.set_ui_filters(uid, BLOB, path=db)
    assert saved == BLOB and user_ui_filters.get_ui_filters(uid, path=db) == BLOB
    assert user_ui_filters.set_ui_filters(uid, {}, path=db) == {}
    assert user_ui_filters.get_ui_filters(uid, path=db) == {}
    with pytest.raises(ValueError):
        user_ui_filters.set_ui_filters(uid, ["not", "an", "object"], path=db)
    with pytest.raises(ValueError):
        user_ui_filters.set_ui_filters(uid, {"q": "x" * 5000}, path=db)
    assert user_ui_filters.filters_digest(BLOB) != user_ui_filters.filters_digest({"q": "other"})


def test_me_ships_filters_and_post_saves_them(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    db = tmp_path / "portal.db"
    token = user_portal_db.register_user("me-filters@example.test", PW, path=db, send_email=False)["session_token"]

    assert _status(_get("/api/u/auth/me", db_path=db)) == 401
    assert _status(_post("/api/u/ui-filters", {"filters": BLOB}, db_path=db)) == 401

    first = _get("/api/u/auth/me", db_path=db, cookie=token)
    assert _status(first) == 200
    assert _json(first)["user"]["ui_filters"] is None
    etag0 = _etag(first)
    assert etag0 and etag0.endswith('-f0"')

    bad = _post("/api/u/ui-filters", {"filters": "nope"}, db_path=db, cookie=token)
    assert _status(bad) == 400

    ok = _post("/api/u/ui-filters", {"filters": BLOB}, db_path=db, cookie=token)
    assert _status(ok) == 200 and _json(ok)["ui_filters"] == BLOB

    # The ETag moves with the saved filters, so a revalidating client never keeps a stale copy.
    stale = _get("/api/u/auth/me", db_path=db, cookie=token, headers={"If-None-Match": etag0})
    assert _status(stale) == 200
    assert _json(stale)["user"]["ui_filters"] == BLOB
    etag1 = _etag(stale)
    assert etag1 != etag0
    same = _get("/api/u/auth/me", db_path=db, cookie=token, headers={"If-None-Match": etag1})
    assert _status(same) == 304

    # Sign-out keeps the saved filters; the next sign-in returns them.
    out = _post("/api/u/auth/logout", {}, db_path=db, cookie=token)
    assert _status(out) == 200
    login = _post("/api/u/auth/login", {"email": "me-filters@example.test", "password": PW}, db_path=db)
    assert _status(login) == 200
    assert _json(login)["user"]["ui_filters"] == BLOB

    # Clear all saves an empty object (not null): the default preset must not come back.
    token2 = user_portal_db.authenticate_user("me-filters@example.test", PW, path=db)[1]
    cleared = _post("/api/u/ui-filters", {"filters": {}}, db_path=db, cookie=token2)
    assert _status(cleared) == 200
    assert _json(_get("/api/u/auth/me", db_path=db, cookie=token2))["user"]["ui_filters"] == {}


def test_portal_js_restores_before_first_render_and_debounces():
    src = (HERE / "static" / "portal.js").read_text(encoding="utf-8")
    boot = src.split("function boot()", 1)[1].split("// Event bindings", 1)[0]
    assert boot.index("restoreSavedFilters(") < boot.index("firstPaintAfterAuth(")
    assert "FILTERS_SAVE_MS = 2500" in src
    assert '"/api/u/ui-filters"' in src
    signout = src.split('$("portal-signout").addEventListener', 1)[1].split("function uploadPortalResume", 1)[0]
    assert "flushFiltersSave()" in signout
    assert "localStorage.removeItem" not in signout
    drawer = (HERE / "static" / "filter_drawer.js").read_text(encoding="utf-8")
    assert "Jobs you hid" not in drawer and "hidden" not in drawer.split("CLEAR_ALL_TIP", 2)[1].split(";", 1)[0]
