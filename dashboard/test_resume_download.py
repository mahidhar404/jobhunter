#!/usr/bin/env python3
"""GET /resume/<id>?download=1 uses Content-Disposition: attachment.

Dummy PDF only — never real resumes or profile PII.
"""
from __future__ import annotations

import importlib.util
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SERVER_PATH = HERE / "server.py"


def _load_server():
    spec = importlib.util.spec_from_file_location("jh_resume_download_srv", SERVER_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _auth_off_env() -> dict[str, str]:
    """Point password file at a missing path so local logs/dashboard_password
    does not force 401 during unit tests."""
    return {"JOBHUNTER_DASHBOARD_PASSWORD_FILE": "/no/such/jh_dashboard_password"}


def _get_resume(srv, job_id: str, *, query: str = "", root: Path):
    captured: dict = {}

    class FakeHandler(srv.Handler):
        def __init__(self):
            self.path = f"/resume/{job_id}{query}"
            self.headers = {}
            self.wfile = io.BytesIO()
            self._response_status = None
            self._headers_out: list[tuple[str, str]] = []

        def send_response(self, code, message=None):
            self._response_status = code

        def send_header(self, keyword, value):
            self._headers_out.append((keyword, value))

        def end_headers(self):
            captured["status"] = self._response_status
            captured["headers"] = dict(self._headers_out)

        def log_message(self, fmt, *args):
            pass

    handler = FakeHandler()
    job = {
        "id": job_id,
        "company": "FixtureCo",
        "title": "Dummy Role",
        "resume_path": f"resumes/{job_id}/resume.pdf",
        "resume_on_disk": True,
    }
    pdf_bytes = b"%PDF-1.4 dummy resume for download test\n"
    job_dir = root / "resumes" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "resume.pdf").write_bytes(pdf_bytes)

    published = job_dir / "FixtureCo_resume_99999.pdf"
    published.write_bytes(pdf_bytes)

    with mock.patch.dict(os.environ, _auth_off_env(), clear=False), \
            mock.patch.object(srv, "ROOT", root), \
            mock.patch.object(srv, "RESUMES_DIR", root / "resumes"), \
            mock.patch.object(srv, "read_jobs", return_value={"jobs": [job]}), \
            mock.patch.object(srv, "_lock", mock.MagicMock()), \
            mock.patch.object(
                srv,
                "_ensure_conventional_resume_pdf",
                return_value=published,
            ):
        os.environ.pop("JOBHUNTER_DASHBOARD_PASSWORD", None)
        handler.do_GET()

    return captured, handler.wfile.getvalue()


def test_resume_preview_is_inline():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        captured, body = _get_resume(srv, "dummy-dl-1", root=Path(td))
    assert captured.get("status") == 200
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert cd.startswith("inline;")
    assert "FixtureCo_resume_99999.pdf" in cd
    assert body.startswith(b"%PDF")


def test_resume_download_is_attachment():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        captured, body = _get_resume(
            srv, "dummy-dl-2", query="?download=1", root=Path(td)
        )
    assert captured.get("status") == 200
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert cd.startswith("attachment;")
    assert "FixtureCo_resume_99999.pdf" in cd
    assert body.startswith(b"%PDF")


if __name__ == "__main__":
    test_resume_preview_is_inline()
    test_resume_download_is_attachment()
    print("OK test_resume_download")
