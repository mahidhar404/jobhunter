"""Portal account safety: canonical email, password floor, DB lockout, session expiry.

Dummy addresses and passwords only. No real profile, no network.
"""

from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import user_portal_db  # noqa: E402
from user_portal_db import AuthError  # noqa: E402

PW = "DummyPass!123"


@pytest.fixture(autouse=True)
def _verification_off(monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")


def test_same_email_cannot_register_twice_with_different_case(tmp_path):
    db = tmp_path / "portal.db"
    created = user_portal_db.register_user(
        "  TeSt@Example.COM ", PW, path=db, send_email=False
    )
    assert created["user"].email == "test@example.com"
    with pytest.raises(AuthError) as exc:
        user_portal_db.register_user("TEST@example.com", PW, path=db, send_email=False)
    assert exc.value.status == 409
    assert exc.value.code == "email_exists"
    user, _token, _exp = user_portal_db.authenticate_user(
        "  TEST@Example.com ", PW, path=db
    )
    assert user.email == "test@example.com"
    raw = sqlite3.connect(str(db))
    try:
        emails = [row[0] for row in raw.execute("SELECT email FROM users")]
    finally:
        raw.close()
    assert emails == ["test@example.com"]


def test_password_shorter_than_10_rejected_and_scrypt_stored(tmp_path):
    db = tmp_path / "portal.db"
    with pytest.raises(AuthError) as exc:
        user_portal_db.register_user("short@example.test", "123456789", path=db)
    assert exc.value.code == "validation_error"
    assert "10" in exc.value.message
    user_portal_db.register_user("ok@example.test", "1234567890", path=db)
    raw = sqlite3.connect(str(db))
    try:
        row = raw.execute("SELECT * FROM users").fetchone()
        stored = row["password_hash"] if hasattr(row, "keys") else row[3]
        blob = " ".join("" if col is None else str(col) for col in row)
    finally:
        raw.close()
    assert stored.startswith("scrypt$")
    assert "1234567890" not in stored
    assert "1234567890" not in blob
    signed_in, _token, _exp = user_portal_db.authenticate_user(
        "ok@example.test", "1234567890", path=db
    )
    assert signed_in.email == "ok@example.test"


def test_eight_failures_lock_email_until_window_passes(tmp_path):
    db = tmp_path / "portal.db"
    user_portal_db.register_user("lock@example.test", PW, path=db)
    user_portal_db.get_rate_limiter().reset()
    for _ in range(7):
        with pytest.raises(AuthError) as exc:
            user_portal_db.authenticate_user(
                "Lock@Example.test", "wrong-pass-1", path=db
            )
        assert exc.value.status == 401
        assert exc.value.code == "invalid_credentials"
    with pytest.raises(AuthError) as exc:
        user_portal_db.authenticate_user("lock@example.test", "wrong-pass-1", path=db)
    assert exc.value.status == 401
    assert exc.value.code == "invalid_credentials"

    raw = sqlite3.connect(str(db))
    try:
        assert raw.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 8
        emails = [row[0] for row in raw.execute("SELECT DISTINCT email FROM login_failures")]
    finally:
        raw.close()
    assert emails == ["lock@example.test"]

    # A new connection and a cleared in-memory limiter still see the lockout.
    user_portal_db.get_rate_limiter().reset()
    with pytest.raises(AuthError) as exc:
        user_portal_db.authenticate_user("lock@example.test", PW, path=db)
    assert exc.value.status == 429
    assert exc.value.code == "login_locked"
    raw = sqlite3.connect(str(db))
    try:
        assert raw.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 8
        stale = int(time.time()) - user_portal_db.LOGIN_FAIL_WINDOW_S - 5
        raw.execute("UPDATE login_failures SET failed_at = ?", (stale,))
        raw.commit()
    finally:
        raw.close()

    user, _token, _exp = user_portal_db.authenticate_user("lock@example.test", PW, path=db)
    assert user.email == "lock@example.test"
    raw = sqlite3.connect(str(db))
    try:
        assert raw.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 0
    finally:
        raw.close()

    for _ in range(7):
        with pytest.raises(AuthError) as exc:
            user_portal_db.authenticate_user("lock@example.test", "wrong-pass-1", path=db)
        assert exc.value.code == "invalid_credentials"
    user_portal_db.authenticate_user("lock@example.test", PW, path=db)
    raw = sqlite3.connect(str(db))
    try:
        assert raw.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0] == 0
    finally:
        raw.close()


def test_keepalive_handler_does_not_poison_portal_user_across_cookies(tmp_path):
    """HTTP/1.1 keep-alive reuses the handler; auth memo must follow Cookie."""
    import http_portal

    db = tmp_path / "portal.db"
    created = user_portal_db.register_user("keepalive@example.test", PW, path=db)
    token = created["session_token"]
    user_id = created["user"].id

    class _ReuseHandler:
        def __init__(self):
            self.headers: dict[str, str] = {}

    h = _ReuseHandler()
    h.headers = {"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={token}"}
    u1 = http_portal.get_portal_user(h, db_path=db)
    assert u1 is not None and u1.id == user_id

    h.headers = {}
    assert http_portal.get_portal_user(h, db_path=db) is None

    h.headers = {"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}=bogus-token"}
    assert http_portal.get_portal_user(h, db_path=db) is None

    http_portal.clear_portal_user_request_cache(h)
    h.headers = {"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={token}"}
    u2 = http_portal.get_portal_user(h, db_path=db)
    assert u2 is not None and u2.id == user_id


def test_sessions_expire_after_14_days_and_rows_are_deleted(tmp_path):
    db = tmp_path / "portal.db"
    created = user_portal_db.register_user("sess@example.test", PW, path=db)
    token = created["session_token"]
    expires_at = created["expires_at"]
    now = int(time.time())
    assert user_portal_db.SESSION_TTL_S == 14 * 24 * 3600
    assert abs((expires_at - now) - user_portal_db.SESSION_TTL_S) <= 2

    raw = sqlite3.connect(str(db))
    try:
        stored_hash, stored_exp = raw.execute(
            "SELECT token_hash, expires_at FROM user_sessions"
        ).fetchone()
        assert stored_hash != token
        assert stored_exp == expires_at
        raw.execute(
            """
            INSERT INTO user_sessions (
              token_hash, user_id, created_at, expires_at, last_seen_at, ip, user_agent
            ) VALUES ('expired-token-hash', ?, ?, ?, ?, '', '')
            """,
            (created["user"].id, now - 100, now - 1, now - 100),
        )
        raw.commit()
    finally:
        raw.close()

    assert user_portal_db.resolve_session(token, path=db) is not None
    raw = sqlite3.connect(str(db))
    try:
        hashes = [row[0] for row in raw.execute("SELECT token_hash FROM user_sessions")]
        raw.execute("UPDATE user_sessions SET expires_at = ?", (int(time.time()) - 1,))
        raw.commit()
    finally:
        raw.close()
    assert hashes == [stored_hash]

    assert user_portal_db.resolve_session(token, path=db) is None
    raw = sqlite3.connect(str(db))
    try:
        assert raw.execute("SELECT COUNT(*) FROM user_sessions").fetchone()[0] == 0
    finally:
        raw.close()
