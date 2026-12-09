"""Per-job resume and JD files. Dummy bytes only. No jobs.db and no mail."""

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

import http_user_extras  # noqa: E402
import user_job_files as files  # noqa: E402
import user_portal_db  # noqa: E402
from portal_resume import ResumeRejected  # noqa: E402

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
DOCX = b"PK\x03\x04" + b"dummy-docx"
TXT = b"Requirements\n- Python\n"
COOKIE = user_portal_db.PORTAL_COOKIE_NAME


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    monkeypatch.setenv("JOBHUNTER_USER_RESUMES_DIR", str(tmp_path / "user_resumes"))
    monkeypatch.setenv("JOBHUNTER_PORTAL_DB", str(tmp_path / "user_portal.db"))
    user_portal_db.get_rate_limiter().reset()
    path = tmp_path / "user_portal.db"
    user_portal_db.init_portal_db(path)
    yield path
    user_portal_db.get_rate_limiter().reset()


def _user(db, email):
    created = user_portal_db.register_user(email, "DummyPass!123", path=db, send_email=False)
    return created["user"].id, created["session_token"]


def _multipart(fields, filename, content_type, data):
    boundary = "----jhbound"
    chunks = []
    for key, value in fields:
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode()
        )
    chunks.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    body = b"".join(chunks)
    return body, f"multipart/form-data; boundary={boundary}"


class _Handler:
    def __init__(self, headers=None):
        self.headers = headers or {}
        self.wfile = io.BytesIO()
        self.client_address = ("100.64.2.10", 9)
        self._status = None

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        return None

    def end_headers(self):
        return None

    def json_body(self):
        raw = self.wfile.getvalue()
        return json.loads(raw.decode()) if raw else {}


def test_job_file_is_user_scoped_and_rejects_bad_bytes(db):
    owner, token = _user(db, "files-owner@example.test")
    other, _other_token = _user(db, "files-other@example.test")
    saved = files.save_file(owner, "job-1", "resume", "tailored.pdf", "application/pdf", PDF, path=db)
    assert saved["file"]["filename"].endswith(".pdf")
    listed = files.list_files(owner, path=db)
    assert listed["job-1"]["resume"]["filename"].endswith(".pdf")
    assert files.list_files(other, path=db) == {}
    loaded = files.read_file(owner, "job-1", "resume", path=db)
    assert loaded is not None and loaded[1].startswith(b"%PDF")
    assert files.read_file(other, "job-1", "resume", path=db) is None
    jd = files.save_file(owner, "job-1", "jd", "posting.txt", "text/plain", TXT, path=db)
    assert jd["file"]["content_type"] == "text/plain"
    assert files.read_file(owner, "job-1", "jd", path=db)[1] == TXT
    with pytest.raises(ResumeRejected):
        files.save_file(owner, "job-1", "resume", "notes.txt", "text/plain", TXT, path=db)
    with pytest.raises(ResumeRejected):
        files.save_file(owner, "job-2", "jd", "bad.pdf", "application/pdf", b"not-a-pdf", path=db)
    with pytest.raises(Exception):
        files.save_file(owner, "../secret", "jd", "posting.txt", "text/plain", TXT, path=db)
    with pytest.raises(Exception):
        files.save_file(owner, "..", "resume", "tailored.pdf", "application/pdf", PDF, path=db)
    removed = files.delete_file(owner, "job-1", "resume", path=db)
    assert removed["removed"] is True
    assert "resume" not in files.list_files(owner, path=db).get("job-1", {})
    assert files.read_file(owner, "job-1", "jd", path=db) is not None
    root = Path(files.portal_resume.resumes_root())
    assert not (root / str(other)).exists() or files.list_files(other, path=db) == {}
    body, ctype = _multipart(
        [("job_id", "job-9"), ("kind", "jd")],
        "role.txt",
        "text/plain",
        b"Plain posting\n",
    )
    anon = _Handler()
    assert http_user_extras.try_handle_job_file_post(anon, ["api", "u", "extras", "files"], body, ctype, db_path=db)
    assert anon._status == 401
    authed = _Handler({"Cookie": f"{COOKIE}={token}"})
    assert http_user_extras.try_handle_job_file_post(
        authed, ["api", "u", "extras", "files"], body, ctype, db_path=db
    )
    assert authed._status == 201
    assert authed.json_body()["kind"] == "jd"
    server = (HERE / "server.py").read_text(encoding="utf-8")
    gate = server.split('if parts[:2] == ["api", "u"] and length > 65536:', 1)[0]
    assert 'parts == ["api", "u", "extras", "files"]' in gate
    assert "smtplib" not in (HERE / "user_job_files.py").read_text(encoding="utf-8")
    docx = files.save_file(owner, "job-3", "resume", "cv.docx", files.portal_resume.DOCX_TYPE, DOCX, path=db)
    assert docx["file"]["content_type"] == files.portal_resume.DOCX_TYPE
