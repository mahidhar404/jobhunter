"""Portal resume upload: owner-only PDF/DOCX storage. Dummy bytes, temp dirs."""

from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import portal_resume  # noqa: E402
import portal_standalone  # noqa: E402
import user_portal_db  # noqa: E402
from portal_catalog import PortalCatalogCache  # noqa: E402

PW = "DummyPass!123"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
DOCX = b"PK\x03\x04" + b"dummy-docx-bytes"
PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class _Headers(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _Call:
    def __init__(self, handler_cls, method, path, *, headers=None, body=b""):
        self.command = method
        self.path = path
        self.headers = _Headers(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.client_address = ("127.0.0.1", 9)
        self._status = None
        self._resp = []
        for name in ("do_GET", "do_POST", "do_DELETE", "_send_json", "_parts"):
            fn = getattr(handler_cls, name)
            setattr(self, name, fn.__get__(self, _Call))

    def send_response(self, code, message=None):
        self._status = int(code)

    def send_header(self, key, value):
        self._resp.append((str(key), str(value)))

    def end_headers(self):
        pass

    def log_message(self, fmt, *args):
        return None

    def header_map(self):
        return {k.lower(): v for k, v in self._resp}

    def json_body(self):
        raw = self.wfile.getvalue()
        return json.loads(raw.decode("utf-8")) if raw else {}


@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBHUNTER_PORTAL_REQUIRE_VERIFICATION", "0")
    monkeypatch.setenv("JOBHUNTER_USER_RESUMES_DIR", str(tmp_path / "user_resumes"))
    db = tmp_path / "user_portal.db"
    monkeypatch.setenv("JOBHUNTER_PORTAL_DB", str(db))
    cache = PortalCatalogCache(revision_reader=lambda: 1, jobs_reader=lambda: [])
    handler = portal_standalone.make_handler(
        catalog_cache=cache,
        portal_db_path=db,
        jobs_db_path=tmp_path / "missing-jobs.db",
        static_dir=tmp_path,
    )
    return tmp_path, db, handler


def _user(db: Path, email: str):
    created = user_portal_db.register_user(email, PW, path=db, send_email=False)
    token = created["session_token"]
    assert token
    return created["user"], {"Cookie": f"{user_portal_db.PORTAL_COOKIE_NAME}={token}"}


def _multipart(filename: str, content_type: str, data: bytes) -> tuple[str, bytes]:
    boundary = "----JHResumeBoundary"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="resume"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    return f"multipart/form-data; boundary={boundary}", body


def _go(handler, method, path, *, headers=None, body=b"", content_type=None):
    hdrs = dict(headers or {})
    if content_type:
        hdrs["Content-Type"] = content_type
    call = _Call(handler, method, path, headers=hdrs, body=body)
    getattr(call, f"do_{method}")()
    return call


def test_owner_upload_replace_download_delete_and_other_user_forbidden(portal):
    tmp_path, db, handler = portal
    owner, owner_headers = _user(db, "owner@example.test")
    other, other_headers = _user(db, "other@example.test")

    anon = _go(handler, "GET", "/api/u/resume")
    assert anon._status == 401
    assert _go(handler, "POST", "/api/u/resume", body=b"x")._status == 401
    assert _go(handler, "DELETE", "/api/u/resume")._status == 401

    empty = _go(handler, "GET", "/api/u/resume", headers=owner_headers)
    assert empty._status == 200
    assert empty.json_body()["resume"] is None

    ctype, body = _multipart("../../secrets.pdf", PDF_TYPE, PDF)
    uploaded = _go(handler, "POST", "/api/u/resume", headers=owner_headers, body=body, content_type=ctype)
    assert uploaded._status == 201
    meta = uploaded.json_body()["resume"]
    assert meta["filename"] == "secrets.pdf"
    assert "/" not in meta["filename"]
    assert meta["size"] == len(PDF)
    assert meta["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert meta["content_type"] == PDF_TYPE
    assert meta["uploaded_at"]

    stored = tmp_path / "user_resumes" / str(owner.id) / "resume.pdf"
    assert stored.is_file()
    assert stored.read_bytes() == PDF
    assert tmp_path.resolve() in stored.resolve().parents
    assert "resumes" != stored.parent.name

    listed = _go(handler, "GET", "/api/u/resume", headers=owner_headers)
    assert listed.json_body()["resume"]["sha256"] == meta["sha256"]

    downloaded = _go(handler, "GET", "/api/u/resume/file", headers=owner_headers)
    assert downloaded._status == 200
    assert downloaded.wfile.getvalue() == PDF
    disp = downloaded.header_map()["content-disposition"]
    assert disp.startswith("attachment;")
    assert "secrets.pdf" in disp
    assert downloaded.header_map()["x-content-type-options"] == "nosniff"
    assert "private" in downloaded.header_map()["cache-control"]

    hidden = _go(handler, "GET", "/api/u/resume", headers=other_headers)
    assert hidden._status == 200
    assert hidden.json_body()["resume"] is None
    other_file = _go(handler, "GET", "/api/u/resume/file", headers=other_headers)
    assert other_file._status == 404
    assert other_file.wfile.getvalue() != PDF
    stolen = _go(handler, "GET", f"/api/u/resume/{owner.id}", headers=other_headers)
    assert stolen._status == 403
    queried = _go(
        handler,
        "GET",
        f"/api/u/resume?user_id={owner.id}",
        headers=other_headers,
    )
    assert queried._status == 403

    docx_type, docx_body = _multipart("notes.docx", DOCX_TYPE, DOCX)
    replaced = _go(
        handler, "POST", "/api/u/resume", headers=owner_headers, body=docx_body, content_type=docx_type
    )
    assert replaced._status == 201
    assert replaced.json_body()["resume"]["filename"] == "notes.docx"
    assert not stored.exists()
    docx_path = tmp_path / "user_resumes" / str(owner.id) / "resume.docx"
    assert docx_path.read_bytes() == DOCX

    removed = _go(handler, "DELETE", "/api/u/resume", headers=owner_headers)
    assert removed._status == 200
    assert removed.json_body()["removed"] is True
    assert not docx_path.exists()
    gone = _go(handler, "GET", "/api/u/resume", headers=owner_headers)
    assert gone.json_body()["resume"] is None
    again = _go(handler, "DELETE", "/api/u/resume", headers=owner_headers)
    assert again.json_body()["removed"] is False


def test_rejects_type_mismatch_magic_and_oversize(portal):
    _tmp, db, handler = portal
    _owner, headers = _user(db, "types@example.test")

    bad_type, bad_body = _multipart("notes.pdf", "text/html", PDF)
    rejected = _go(handler, "POST", "/api/u/resume", headers=headers, body=bad_body, content_type=bad_type)
    assert rejected._status == 415

    mismatch, mismatch_body = _multipart("notes.docx", PDF_TYPE, PDF)
    crossed = _go(
        handler, "POST", "/api/u/resume", headers=headers, body=mismatch_body, content_type=mismatch
    )
    assert crossed._status == 415

    fake, fake_body = _multipart("virus.pdf", PDF_TYPE, b"MZ-not-a-pdf-file")
    magic = _go(handler, "POST", "/api/u/resume", headers=headers, body=fake_body, content_type=fake)
    assert magic._status == 415

    with pytest.raises(portal_resume.ResumeRejected) as exc:
        portal_resume.validate_resume_bytes(
            "big.pdf",
            PDF_TYPE,
            b"%PDF-1.4\n" + b"0" * portal_resume.MAX_RESUME_BYTES,
        )
    assert exc.value.status == 413

    huge = _Call(
        handler,
        "POST",
        "/api/u/resume",
        headers=_Headers({
            **headers,
            "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": str(portal_resume.MAX_RESUME_REQUEST_BYTES + 1),
        }),
        body=b"",
    )
    huge.do_POST()
    assert huge._status == 413
    assert huge.rfile.tell() == 0

    login = _Call(
        handler,
        "POST",
        "/api/u/auth/login",
        headers=_Headers({"Content-Type": "application/json", "Content-Length": "70000"}),
        body=b"",
    )
    login.do_POST()
    assert login._status == 413
    assert login.rfile.tell() == 0


def test_server_checks_resume_cap_before_json_cap():
    text = (HERE / "server.py").read_text(encoding="utf-8")
    resume_at = text.find('if parts == ["api", "u", "resume"]:')
    json_at = text.find('if parts[:2] == ["api", "u"] and length > 65536:')
    assert 0 < resume_at < json_at
    assert "_PORTAL_RESUME_MAX_REQUEST" in text
    assert portal_resume.MAX_RESUME_BYTES == 5 * 1024 * 1024
    assert portal_resume.MAX_RESUME_REQUEST_BYTES > portal_resume.MAX_RESUME_BYTES
