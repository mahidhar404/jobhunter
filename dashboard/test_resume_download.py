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
from contextlib import contextmanager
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
        "file_id": "99999",
        "resume_path": f"resumes/{job_id}/resume.pdf",
        "resume_by_company_path": f"resumes/{job_id}/FixtureCo_resume_99999.pdf",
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
            mock.patch.object(srv, "_http_load_job_stamp", return_value=job), \
            mock.patch.object(srv, "resolve_job_resume_file", return_value=published), \
            mock.patch.object(
                srv, "read_jobs", side_effect=AssertionError("no full read_jobs")
            ):
        os.environ.pop("JOBHUNTER_DASHBOARD_PASSWORD", None)
        handler.do_GET()

    return captured, handler.wfile.getvalue()


def _get_resume_live_ensure(
    srv,
    job_id: str,
    *,
    query: str = "",
    root: Path,
    job: dict,
    publish_result=None,
):
    """Call GET /resume/<id> with the real ensure helper (publish mocked)."""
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

    @contextmanager
    def fake_locked(**_kwargs):
        yield {"jobs": [job]}

    with mock.patch.dict(os.environ, _auth_off_env(), clear=False), \
            mock.patch.object(srv, "ROOT", root), \
            mock.patch.object(srv, "RESUMES_DIR", root / "resumes"), \
            mock.patch.object(srv, "_http_load_job_stamp", return_value=job), \
            mock.patch.object(
                srv, "read_jobs", side_effect=AssertionError("no full read_jobs")
            ), \
            mock.patch.object(srv, "locked_jobs_for_write", fake_locked), \
            mock.patch.object(
                srv, "_publish_resume_by_company", return_value=publish_result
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
    assert (captured.get("headers") or {}).get("Content-Length") == str(len(body))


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


def test_resume_preview_200_when_publish_fails_but_source_exists():
    """Job-dir PDF must still preview if by_company publish returns None."""
    srv = _load_server()
    job_id = "dummy-slug-preview"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        job_dir = root / "resumes" / job_id
        job_dir.mkdir(parents=True)
        pdf_bytes = b"%PDF-1.4 dummy resume for download test\n"
        (job_dir / "resume.pdf").write_bytes(pdf_bytes)
        job = {
            "id": job_id,
            "company": "FixtureCo",
            "title": "Dummy Role",
            "file_id": "22823",
            "resume_path": f"resumes/{job_id}/resume.pdf",
            "resume_by_company_path": "resumes/by_company/FixtureCo_resume_22823.pdf",
            "resume_on_disk": True,
        }
        captured, body = _get_resume_live_ensure(
            srv, job_id, root=root, job=job, publish_result=None
        )
    assert captured.get("status") == 200
    assert body.startswith(b"%PDF")
    ctype = (captured.get("headers") or {}).get("Content-Type", "")
    assert ctype == "application/pdf"
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert cd.startswith("inline;")
    assert "FixtureCo_resume_22823.pdf" in cd


def test_resume_download_200_when_publish_fails():
    srv = _load_server()
    job_id = "dummy-slug-dl"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        job_dir = root / "resumes" / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "resume.pdf").write_bytes(
            b"%PDF-1.4 dummy resume for download test\n"
        )
        job = {
            "id": job_id,
            "company": "FixtureCo",
            "file_id": "22823",
            "resume_path": f"resumes/{job_id}/resume.pdf",
            "resume_on_disk": True,
        }
        captured, body = _get_resume_live_ensure(
            srv,
            job_id,
            query="?download=1",
            root=root,
            job=job,
            publish_result=None,
        )
    assert captured.get("status") == 200
    assert body.startswith(b"%PDF")
    cd = (captured.get("headers") or {}).get("Content-Disposition", "")
    assert cd.startswith("attachment;")


def test_resume_missing_is_html_empty_state_not_json():
    srv = _load_server()
    job_id = "dummy-missing-pdf"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "resumes" / job_id).mkdir(parents=True)
        job = {
            "id": job_id,
            "company": "FixtureCo",
            "resume_path": f"resumes/{job_id}/resume.pdf",
            "resume_on_disk": True,
        }
        captured, body = _get_resume_live_ensure(
            srv, job_id, root=root, job=job, publish_result=None
        )
    assert captured.get("status") == 404
    ctype = (captured.get("headers") or {}).get("Content-Type", "")
    assert "text/html" in ctype
    assert b"%PDF" not in body
    assert b'"error"' not in body
    assert b"No resume PDF is on disk" in body


def test_resume_unknown_job_is_html_empty_state_not_json():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        captured: dict = {}

        class FakeHandler(srv.Handler):
            def __init__(self):
                self.path = "/resume/no-such-job"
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
        with mock.patch.dict(os.environ, _auth_off_env(), clear=False), \
                mock.patch.object(srv, "ROOT", root), \
                mock.patch.object(srv, "_http_load_job_stamp", return_value=None), \
                mock.patch.object(
                    srv, "read_jobs", side_effect=AssertionError("no full read_jobs")
                ):
            os.environ.pop("JOBHUNTER_DASHBOARD_PASSWORD", None)
            handler.do_GET()
        body = handler.wfile.getvalue()
    assert captured.get("status") == 404
    assert "text/html" in (captured.get("headers") or {}).get("Content-Type", "")
    assert b'"error": "not found"' not in body
    assert b"No resume PDF is on disk" in body


def test_resolve_job_resume_file_finds_pre_desktop_backup():
    srv = _load_server()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        resumes = root / "resumes"
        backup = resumes / "by_company.pre-desktop-20260820-135354"
        backup.mkdir(parents=True)
        pdf = backup / "FixtureCo_resume_99999.pdf"
        pdf.write_bytes(b"%PDF-1.4 dummy resume for download test\n")
        job = {
            "id": "dummy-backup-only",
            "company": "FixtureCo",
            "file_id": "99999",
            "resume_path": "resumes/dummy-backup-only/resume.pdf",
            "resume_by_company_path": "resumes/by_company/FixtureCo_resume_99999.pdf",
        }
        with mock.patch.object(srv, "ROOT", root), mock.patch.object(
            srv, "RESUMES_DIR", resumes
        ):
            found = srv.resolve_job_resume_file(job)
        assert found == pdf


if __name__ == "__main__":
    test_resume_preview_is_inline()
    test_resume_download_is_attachment()
    test_resume_preview_200_when_publish_fails_but_source_exists()
    test_resume_download_200_when_publish_fails()
    test_resume_missing_is_html_empty_state_not_json()
    test_resume_unknown_job_is_html_empty_state_not_json()
    test_resolve_job_resume_file_finds_pre_desktop_backup()
    print("OK test_resume_download")
