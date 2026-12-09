"""Portal Super original raw route and JD anchor close. Dummy text only."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import portal_raw_jd  # noqa: E402
import user_portal_db  # noqa: E402

RAW_HTML = "<p>S</p>\nalary <script>alert(1)</script> keep"


class _Snap:
    job_ids = frozenset({"job-raw"})


class _Cache:
    def get_snapshot(self, region="all"):
        return _Snap(), True


class _Handler:
    def __init__(self, cookie: str = ""):
        self.headers = {"Cookie": cookie} if cookie else {}
        self.wfile = io.BytesIO()
        self._status = None

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        pass

    def end_headers(self):
        pass

    def json_body(self):
        return json.loads(self.wfile.getvalue().decode("utf-8"))


def _session(tmp_path, monkeypatch) -> str:
    monkeypatch.setattr(user_portal_db, "require_email_verification", lambda: False)
    db = tmp_path / "user_portal.db"
    created = user_portal_db.register_user(
        "rawjd@example.test",
        "DummyPass!123",
        path=db,
        send_email=False,
    )
    token = created.get("session_token") or ""
    assert token
    return db, f"{user_portal_db.PORTAL_COOKIE_NAME}={token}"


def _get(parts, *, db, cookie, fetch):
    handler = _Handler(cookie)
    handled = portal_raw_jd.try_handle_raw_description(
        handler,
        parts,
        db_path=db,
        fetch_description=fetch,
        catalog_cache=_Cache(),
    )
    return handled, handler


def test_raw_route_returns_unsanitized_text(tmp_path, monkeypatch):
    db, cookie = _session(tmp_path, monkeypatch)

    def fetch(job_id):
        assert job_id == "job-raw"
        return RAW_HTML, "jobs.json"

    handled, handler = _get(
        ["api", "u", "jobs", "job-raw", "description", "raw"],
        db=db,
        cookie=cookie,
        fetch=fetch,
    )
    assert handled is True
    assert handler._status == 200
    body = handler.json_body()
    assert body["raw"] == RAW_HTML
    assert "<script>" in body["raw"]
    assert "<p>" in body["raw"]


def test_raw_route_rejects_missing_session_and_unknown_job(tmp_path, monkeypatch):
    db, cookie = _session(tmp_path, monkeypatch)

    def fetch(_job_id):
        return RAW_HTML, "jobs.json"

    anon, anon_h = _get(
        ["api", "u", "jobs", "job-raw", "description", "raw"],
        db=db,
        cookie="",
        fetch=fetch,
    )
    assert anon is True and anon_h._status == 401

    missing, missing_h = _get(
        ["api", "u", "jobs", "other", "description", "raw"],
        db=db,
        cookie=cookie,
        fetch=fetch,
    )
    assert missing is True and missing_h._status == 404

    assert portal_raw_jd.try_handle_raw_description(
        _Handler(cookie),
        ["api", "u", "jobs", "job-raw", "description"],
        db_path=db,
        fetch_description=fetch,
        catalog_cache=_Cache(),
    ) is False


def test_shells_call_raw_route_before_portal_404():
    server = (HERE / "server.py").read_text(encoding="utf-8")
    standalone = (HERE / "portal_standalone.py").read_text(encoding="utf-8")
    assert server.index("_portal_raw_jd_get(") < server.index("if _b_portal_get(")
    assert standalone.index("try_handle_raw_description(") < standalone.index("http_portal.try_handle_get(")
    assert "description/raw" not in (HERE / "http_portal.py").read_text(encoding="utf-8")


def test_jd_anchor_closes_and_raw_note_settles():
    script = r"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync(process.argv[1], "utf8");
const ctx = {};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const html = ctx.sanitizeJdHtml(
  '<p>See <a href="https://example.com/j">role</a> and <a href="javascript:alert(1)">bad</a></p>'
);
if (!html.includes('href="https://example.com/j"')) process.exit(2);
if (!html.includes("</a>")) process.exit(3);
if (/javascript:/i.test(html)) process.exit(4);
if (html.includes(">role and bad")) process.exit(5);
if (!src.includes("no stored text for this job.")) process.exit(6);
if (!src.includes("settled: true")) process.exit(7);
process.stdout.write("ok");
"""
    proc = subprocess.run(
        ["node", "-e", script, str(HERE / "static" / "jd_format.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert proc.stdout.strip() == "ok"
