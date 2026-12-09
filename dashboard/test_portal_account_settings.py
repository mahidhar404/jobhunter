"""Portal account settings page and account APIs. Dummy users only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_portal  # noqa: E402
import user_portal_db  # noqa: E402
from test_portal_unified import COOKIE, _FakeHandler  # noqa: E402

PW = "DummyPass!123"
PW2 = "DummyPass!456"


def _send(method, parts, payload, *, db_path, cookie=None):
    headers = {}
    if cookie:
        headers["Cookie"] = f"{COOKIE}={cookie}"
    h = _FakeHandler(method, "/" + "/".join(parts), headers=headers)
    http_portal.try_handle_post(h, parts, payload, db_path=db_path)
    return h


def test_settings_page_markers_and_no_fake_notifications():
    html = (HERE / "static" / "portal.html").read_text(encoding="utf-8")
    js = (HERE / "static" / "portal.js").read_text(encoding="utf-8")
    for marker in (
        "portal-account-settings",
        'id="portal-settings"',
        "portal-settings-profile",
        "portal-settings-preferences",
        "portal-settings-resume",
        "portal-settings-session",
        "portal-settings-about",
        "portal-settings-1",
        "#settings",
        "portal-theme-toggle",
        'id="portal-signout"',
        "/api/u/resume",
    ):
        assert marker in html or marker in js, marker
    assert "portal-settings-notifications" not in html
    assert 'value="stuck"' not in html
    assert "logout-all" in js
    assert "/api/u/auth/password" in js
    assert 'method: "PATCH"' in js


def test_display_name_patch_password_and_logout_all(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    user_portal_db.get_rate_limiter().reset()
    db = tmp_path / "portal.db"
    created = user_portal_db.register_user(
        "settings@example.test", PW, display_name="Alex", path=db, send_email=False
    )
    token = created["session_token"]
    other, _exp = user_portal_db.create_session(created["user"].id, path=db)

    anon = _send("PATCH", ["api", "u", "auth", "me"], {"display_name": "Nope"}, db_path=db)
    assert anon._status == 401

    posted = _send(
        "POST",
        ["api", "u", "auth", "me"],
        {"display_name": "Nope"},
        db_path=db,
        cookie=token,
    )
    assert posted._status == 405

    renamed = _send(
        "PATCH",
        ["api", "u", "auth", "me"],
        {"display_name": "Alex Chen", "email": "other@example.test"},
        db_path=db,
        cookie=token,
    )
    assert renamed._status == 200
    body = renamed.json_body()["user"]
    assert body["display_name"] == "Alex Chen"
    assert body["email"] == "settings@example.test"
    assert "password" not in renamed.json_body()

    bad = _send(
        "POST",
        ["api", "u", "auth", "password"],
        {"current_password": "wrong-pass-1", "new_password": PW2},
        db_path=db,
        cookie=token,
    )
    assert bad._status == 401
    assert user_portal_db.verify_password(PW, _hash(db))

    changed = _send(
        "POST",
        ["api", "u", "auth", "password"],
        {"current_password": PW, "new_password": PW2},
        db_path=db,
        cookie=token,
    )
    assert changed._status == 200
    assert changed.json_body()["sessions_revoked"] == 1
    stored = _hash(db)
    assert stored.startswith("scrypt$")
    assert PW2 not in stored
    assert PW2 not in json.dumps(changed.json_body())
    assert user_portal_db.resolve_session(token, path=db) is not None
    assert user_portal_db.resolve_session(other, path=db) is None
    assert user_portal_db.authenticate_user("settings@example.test", PW2, path=db)[0].email == (
        "settings@example.test"
    )

    denied = _FakeHandler("GET", "/api/profile", headers={"Cookie": f"{COOKIE}={token}"})
    assert http_portal.reject_if_portal_user_on_admin(
        denied,
        ["api", "profile"],
        has_explicit_owner_auth=False,
        db_path=db,
        method="GET",
    )
    assert denied._status == 403

    gone = _send("POST", ["api", "u", "auth", "logout-all"], {}, db_path=db, cookie=token)
    assert gone._status == 200
    assert "Max-Age=0" in gone.header_map().get("set-cookie", "")
    assert user_portal_db.resolve_session(token, path=db) is None


def _hash(db: Path) -> str:
    import sqlite3

    raw = sqlite3.connect(str(db))
    try:
        return raw.execute("SELECT password_hash FROM users").fetchone()[0]
    finally:
        raw.close()
