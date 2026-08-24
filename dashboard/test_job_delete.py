"""DELETE /api/jobs/<id> soft-delete — SQLite list cache + handler."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "scripts"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import jobs_db  # noqa: E402
import jobs_list as jl  # noqa: E402


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_dashboard_delete_srv", HERE / "server.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_dashboard_delete_srv"] = mod
    spec.loader.exec_module(mod)
    return mod


def _patch_store(srv, db_path: Path, jobs_json: Path) -> None:
    srv.JOBS_DB_FILE = db_path
    srv.JOBS_FILE = jobs_json
    srv.JOBS_LOCK_FILE = jobs_json.with_suffix(".json.lock")
    srv._jobs_lock_mod.JOBS_FILE = jobs_json
    srv._jobs_lock_mod.LOCK_FILE = srv.JOBS_LOCK_FILE
    srv._jobs_db_mod.set_db_path(db_path)


class FakeDeleteHandler:
    def __init__(self, srv, job_id: str, *, origin: str = "http://127.0.0.1:8787"):
        self.srv = srv
        self.headers = {"Origin": origin}
        self.path = f"/api/jobs/{job_id}"
        self.wfile = io.BytesIO()
        self.response_code = None
        self.response_headers: dict[str, str] = {}

    def send_response(self, code: int) -> None:
        self.response_code = code

    def send_header(self, key: str, value: str) -> None:
        self.response_headers[key] = value

    def end_headers(self) -> None:
        pass

    def _reject_if_origin_blocked(self) -> bool:
        return self.srv.Handler._reject_if_origin_blocked.__get__(self, self.srv.Handler)()

    def _send_json(self, *args, **kwargs):
        return self.srv.Handler._send_json.__get__(self, self.srv.Handler)(*args, **kwargs)

    def run(self) -> dict:
        handler = self.srv.Handler.__new__(self.srv.Handler)
        handler.headers = self.headers
        handler.path = self.path
        handler.wfile = self.wfile
        handler.response_code = None
        handler.response_headers = {}
        handler.send_response = self.send_response
        handler.send_header = self.send_header
        handler.end_headers = self.end_headers
        with mock.patch.object(self.srv, "block_deleted_job", return_value=[]), mock.patch.object(
            self.srv, "_kill_process_tree"
        ), mock.patch.object(self.srv, "abort_gateway_session"), mock.patch.object(
            self.srv, "close_job_partyrock_tab"
        ):
            handler.do_DELETE()
        return json.loads(self.wfile.getvalue().decode() or "{}")


def test_jobs_list_cache_refreshes_on_revision_when_mtime_unchanged():
    """SQLite WAL updates bump revision without changing jobs.db mtime."""
    reads = {"n": 0}

    def _read():
        reads["n"] += 1
        rev = 2 if reads["n"] > 1 else 1
        status = "deleted" if rev == 2 else "discovered"
        return {
            "revision": rev,
            "jobs": [{"id": "optum-dba", "status": status, "title": "Senior Data Engineer (DBA)"}],
        }

    cache: dict = {
        "mtime": None,
        "revision": None,
        "body_bytes": None,
        "etag": None,
        "fill_hold": None,
    }
    jobs_file = Path(tempfile.mkdtemp()) / "jobs.db"
    jobs_file.write_bytes(b"sqlite-placeholder")
    fixed_mtime = jobs_file.stat().st_mtime_ns

    body1, _ = jl.cached_jobs_list_response(
        jobs_file=jobs_file,
        read_jobs=_read,
        fill_hold_active=lambda: False,
        build_response=lambda data, fh: {
            "jobs": data.get("jobs") or [],
            "fill_hold_active": fh,
        },
        cache=cache,
    )
    assert json.loads(body1.decode())["jobs"][0]["status"] == "discovered"
    assert cache.get("revision") == 1

    body2, _ = jl.cached_jobs_list_response(
        jobs_file=jobs_file,
        read_jobs=_read,
        fill_hold_active=lambda: False,
        build_response=lambda data, fh: {
            "jobs": data.get("jobs") or [],
            "fill_hold_active": fh,
        },
        cache=cache,
    )
    assert reads["n"] == 2
    assert json.loads(body2.decode())["jobs"][0]["status"] == "deleted"
    assert cache.get("revision") == 2
    assert jobs_file.stat().st_mtime_ns == fixed_mtime


def test_do_delete_soft_deletes_sqlite_and_list_reflects_deleted():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        db_path = td_path / "jobs.db"
        jobs_json = td_path / "jobs.json"
        os.environ["JOBS_STORE"] = "sqlite"
        jobs_db.set_db_path(db_path)
        jobs_db.init_db()
        now = datetime.now(timezone.utc).isoformat()
        jobs_db.upsert_job(
            {
                "id": "optum-dba",
                "company": "Optum",
                "title": "Senior Data Engineer (DBA)",
                "status": "discovered",
                "created_at": now,
                "updated_at": now,
                "timeline": [],
            },
            path=db_path,
        )
        _patch_store(srv, db_path, jobs_json)
        srv._invalidate_jobs_list_cache()

        payload = FakeDeleteHandler(srv, "optum-dba").run()
        assert payload.get("deleted") is True
        assert jobs_db.get_job("optum-dba", path=db_path)["status"] == "deleted"

        body, _etag = srv._cached_jobs_list_response()
        listed = json.loads(body.decode())
        row = next(j for j in listed["jobs"] if j["id"] == "optum-dba")
        assert row["status"] == "deleted"


def test_origin_allowed_uses_bound_port():
    srv = _load_server()
    srv._remember_bound_port(8799)
    assert "http://127.0.0.1:8799" in srv._dashboard_loopback_origins()
    assert srv._origin_allowed("http://127.0.0.1:8799")
    assert not srv._origin_allowed("http://evil.test:8799")


if __name__ == "__main__":
    test_jobs_list_cache_refreshes_on_revision_when_mtime_unchanged()
    test_do_delete_soft_deletes_sqlite_and_list_reflects_deleted()
    test_origin_allowed_uses_bound_port()
    print("ok")
