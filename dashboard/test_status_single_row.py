"""Status handlers read/write one jobs.db row (temp DB, dummy fixture jobs only)."""
from __future__ import annotations

import json
import sqlite3
import sys
import types
from unittest import mock

import pytest

import server as srv

jobs_db = srv._jobs_db_mod


def _fixture_jobs() -> list[dict]:
    return [
        {
            "id": "fixture-ready",
            "status": "ready_for_review",
            "title": "Fixture ML Engineer",
            "company": "Fixture Co",
            "apply_url": "https://example.test/apply/ready",
            "session_key": "agent:job-hunter:job-fixture-ready",
            "fill_gen": 2,
            "timeline": [],
            "created_at": "2026-11-01T00:00:00Z",
        },
        {
            "id": "fixture-open",
            "status": "discovered",
            "title": "Fixture Data Scientist",
            "company": "Other Fixture",
            "apply_url": "https://example.test/apply/open",
            "timeline": [],
            "created_at": "2026-11-02T00:00:00Z",
        },
        {
            "id": "fixture-deleted",
            "status": "deleted",
            "deleted_reason": "user",
            "deleted_at": "2026-11-03T00:00:00Z",
            "title": "Fixture Data Engineer",
            "company": "Third Fixture",
            "apply_url": "https://example.test/apply/deleted",
            "timeline": [],
            "created_at": "2026-11-03T00:00:00Z",
        },
    ]


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "jobs.db"
    prev = jobs_db.get_db_path()
    monkeypatch.setenv("JOBS_STORE", "sqlite")
    jobs_db.set_db_path(db_path)
    jobs_db.init_db(db_path)
    jobs_db.upsert_jobs_batch(_fixture_jobs(), path=db_path)
    try:
        yield db_path
    finally:
        jobs_db.set_db_path(prev)


@pytest.fixture()
def no_full_load(monkeypatch):
    def _boom(*_a, **_k):
        raise AssertionError("status write path must not hydrate the full store")

    monkeypatch.setattr(jobs_db, "load_all_as_dict", _boom)
    monkeypatch.setattr(srv, "locked_jobs_for_write", _boom)
    monkeypatch.setattr(srv, "_jl_locked_jobs_for_write", _boom)


def _raw_rows(db_path) -> dict[str, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        return dict(conn.execute("SELECT id, payload_json FROM jobs").fetchall())
    finally:
        conn.close()


def _handler():
    responses: list[tuple[dict, int]] = []
    handler = object.__new__(srv.Handler)
    handler._send_json = lambda body, status=200: responses.append((body, status))
    return handler, responses


def _fake_fastfill_modules():
    fill_pause = types.ModuleType("fill_pause")
    fill_pause.stop_native_hud = mock.Mock()
    browser_launch = types.ModuleType("browser_launch")
    browser_launch.wipe_fill_profiles_for_job = mock.Mock(return_value={})
    return {"fill_pause": fill_pause, "browser_launch": browser_launch}


def test_mark_submitted_single_row(temp_db, no_full_load):
    handler, responses = _handler()
    rev0 = jobs_db.get_revision(temp_db)
    raw0 = _raw_rows(temp_db)
    with (
        mock.patch.object(srv, "resolve_applied_address_for_job", return_value=None),
        mock.patch.object(srv, "resolve_applied_email_for_job", return_value=None),
        mock.patch.object(srv, "_graceful_stop_fill_session") as stop_fill,
        mock.patch.object(srv, "abort_gateway_session") as abort_gw,
        mock.patch.object(srv, "_release_fill_job") as release_fill,
        mock.patch.object(srv, "clear_fill_activity") as clear_act,
        mock.patch.object(srv, "close_job_partyrock_tab", return_value={}) as pr_close,
        mock.patch.object(srv.subprocess, "run") as run,
        mock.patch.dict(sys.modules, _fake_fastfill_modules()),
    ):
        handler._handle_mark_submitted("fixture-ready")

    assert responses == [({"ok": True, "status": "applied"}, 200)]
    job = jobs_db.get_job("fixture-ready", path=temp_db)
    assert job["status"] == "applied"
    assert job["status_detail"] == "Marked as applied by user from dashboard."
    assert job["applied_at"] == job["updated_at"]
    assert job["fill_gen"] == 3
    assert job["timeline"][-1]["event"] == "applied"

    assert jobs_db.get_revision(temp_db) == rev0 + 1
    events = jobs_db.fetch_slim_rev_events(rev0 + 1, rev0 + 1, path=temp_db)
    assert [r["id"] for r in events[0]["replaced"]] == ["fixture-ready"]
    assert events[0]["added"] == [] and events[0]["deleted"] == []

    raw1 = _raw_rows(temp_db)
    assert set(raw1) == set(raw0)
    for jid in ("fixture-open", "fixture-deleted"):
        assert raw1[jid] == raw0[jid]

    stop_fill.assert_called_once_with(
        "agent:job-hunter:job-fixture-ready", job_id="fixture-ready"
    )
    abort_gw.assert_called_once_with("agent:job-hunter:job-fixture-ready")
    release_fill.assert_called_once_with("fixture-ready")
    clear_act.assert_called_once_with("fixture-ready")
    pr_close.assert_called_once()
    cmd = run.call_args[0][0]
    assert cmd[2:] == [
        "update-status",
        "--company",
        "Fixture Co",
        "--status",
        "Submitted",
        "--role",
        "Fixture ML Engineer",
    ]


def test_missing_job_404_no_revision_bump(temp_db, no_full_load):
    handler, responses = _handler()
    rev0 = jobs_db.get_revision(temp_db)
    with mock.patch.object(srv.subprocess, "run") as run:
        handler._handle_mark_submitted("no-such-fixture")
    assert responses == [({"error": "not found"}, 404)]
    assert jobs_db.get_revision(temp_db) == rev0
    run.assert_not_called()


def test_restore_single_row_unblocks(temp_db, no_full_load):
    handler, responses = _handler()
    rev0 = jobs_db.get_revision(temp_db)
    raw0 = _raw_rows(temp_db)
    with mock.patch.object(srv, "unblock_job") as unblock:
        handler._handle_restore("fixture-deleted")
    assert responses == [({"ok": True, "status": "discovered"}, 200)]
    job = jobs_db.get_job("fixture-deleted", path=temp_db)
    assert job["status"] == "discovered"
    assert "deleted_at" not in job and "deleted_reason" not in job
    assert job["timeline"][-1]["event"] == "restored"
    assert jobs_db.get_revision(temp_db) == rev0 + 1
    unblock.assert_called_once()
    assert unblock.call_args[0][0]["id"] == "fixture-deleted"
    raw1 = _raw_rows(temp_db)
    for jid in ("fixture-ready", "fixture-open"):
        assert raw1[jid] == raw0[jid]


def test_cart_and_applied_edit_single_row(temp_db, no_full_load):
    handler, responses = _handler()
    rev0 = jobs_db.get_revision(temp_db)
    import http_jobs

    cart = getattr(handler, "_handle_cart", None) or types.MethodType(
        srv._adopt_fn(http_jobs._handle_cart), handler
    )
    cart("fixture-open")
    assert responses[-1] == ({"ok": True, "status": "resume_ready"}, 200)
    assert jobs_db.get_job("fixture-open", path=temp_db)["status"] == "resume_ready"
    assert jobs_db.get_revision(temp_db) == rev0 + 1

    jobs_db.update_job_fields("fixture-ready", {"status": "applied"}, path=temp_db)
    rev1 = jobs_db.get_revision(temp_db)
    handler._handle_edit_applied("fixture-ready", {"applied_notes": "Fixture note"})
    assert responses[-1][1] == 200
    assert jobs_db.get_job("fixture-ready", path=temp_db)["applied_notes"] == "Fixture note"
    assert jobs_db.get_revision(temp_db) == rev1 + 1


def test_row_rmw_does_not_hold_lock_and_detects_concurrent_writer(temp_db, no_full_load):
    handler, _ = _handler()
    with handler._locked_job_row("fixture-open") as job:
        assert not srv._lock.locked()
        job["status"] = "resume_ready"
    assert jobs_db.get_job("fixture-open", path=temp_db)["status"] == "resume_ready"

    rev = jobs_db.get_revision(temp_db)
    with pytest.raises(RuntimeError, match="RMW conflict"):
        with handler._locked_job_row("fixture-open") as job:
            other = json.loads(_raw_rows(temp_db)["fixture-open"])
            other["status_detail"] = "concurrent fixture write"
            jobs_db.upsert_job(other, path=temp_db)
            job["status"] = "discovered"
    stored = jobs_db.get_job("fixture-open", path=temp_db)
    assert stored["status_detail"] == "concurrent fixture write"
    assert stored["status"] == "resume_ready"
    assert jobs_db.get_revision(temp_db) == rev + 1


def test_unchanged_row_no_revision_bump(temp_db, no_full_load):
    handler, _ = _handler()
    rev0 = jobs_db.get_revision(temp_db)
    with handler._locked_job_row("fixture-open") as job:
        assert job["id"] == "fixture-open"
    assert jobs_db.get_revision(temp_db) == rev0
