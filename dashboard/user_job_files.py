"""Per-job resume and job-description files for one portal user.

Inspired by self-hosted trackers that keep the CV you sent and a copy of the
posting next to the application (local files, no mail). Bytes live under
``data/user_resumes/<user_id>/jobs/<job_id>/``. Metadata is in
``user_portal.db``. This module does not read ``profile.json``,
``credentials.json``, the tailored ``resumes/`` tree, or ``jobs.db``.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import portal_resume
import user_job_notes as notes
from portal_resume import ResumeRejected
from user_job_notes import ExtrasError
from user_portal_db import connect_portal_db

KINDS = frozenset({"resume", "jd"})
TEXT_TYPE = "text/plain"
MAX_FILES = 400
_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_job_files (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('resume', 'jd')),
  filename TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  content_type TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  PRIMARY KEY (user_id, job_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_user_job_files_user
  ON user_job_files(user_id);
"""
_STORED = {
    ("resume", ".pdf"): "resume.pdf",
    ("resume", ".docx"): "resume.docx",
    ("jd", ".pdf"): "jd.pdf",
    ("jd", ".docx"): "jd.docx",
    ("jd", ".txt"): "jd.txt",
}
_ensured: set[str] = set()


def _ensure(conn: Any) -> None:
    key = ""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        key = str(row[2] if row is not None else "")
    except Exception:
        key = ""
    if key and key in _ensured:
        return
    conn.executescript(_SCHEMA)
    if key:
        _ensured.add(key)


def _connect(path: Any) -> Any:
    conn = connect_portal_db(path)
    _ensure(conn)
    return conn


def _kind(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    if text not in KINDS:
        raise ExtrasError("File kind must be resume or jd.")
    return text


def _job_id(raw: Any) -> str:
    try:
        text = notes.clean_job_id(raw)
    except ExtrasError:
        raise
    if text in {".", ".."} or text.startswith("."):
        raise ExtrasError("Job id is missing or not usable.")
    return text


def _job_dir(user_id: int, job_id: str) -> Path:
    root = portal_resume.resumes_root()
    root.mkdir(parents=True, exist_ok=True)
    if root.is_symlink():
        raise ResumeRejected("resume storage is unavailable", 500, "storage")
    root_real = root.resolve()
    dest = (root_real / str(int(user_id)) / "jobs" / job_id).resolve()
    try:
        dest.relative_to(root_real)
    except ValueError as exc:
        raise ResumeRejected("resume storage is unavailable", 500, "storage") from exc
    if dest.is_symlink():
        raise ResumeRejected("resume storage is unavailable", 500, "storage")
    return dest


def _disposition_param(header: str, name: str) -> str:
    star = re.search(rf"{name}\*=(?:UTF-8''|utf-8'')([^;\r\n]+)", header, re.I)
    if star:
        return unquote(star.group(1).strip().strip('"'))
    quoted = re.search(rf'{name}="([^"]*)"', header, re.I)
    if quoted:
        return quoted.group(1)
    bare = re.search(rf"{name}=([^;\r\n]+)", header, re.I)
    if bare:
        return bare.group(1).strip().strip('"')
    return ""


def parse_job_file_form(content_type: str, body: bytes) -> tuple[str, str, str, str, bytes]:
    """Return job_id, kind, filename, part content-type, and file bytes."""
    header = str(content_type or "")
    if "multipart/form-data" not in header.lower():
        raise ResumeRejected("multipart form is required", 415, "bad_content_type")
    match = re.search(r'boundary="?([^";]+)"?', header, re.I)
    if not match:
        raise ResumeRejected("multipart boundary is missing", 400, "bad_multipart")
    boundary = match.group(1).strip().encode("utf-8", errors="strict")
    if not boundary or len(boundary) > 200:
        raise ResumeRejected("multipart boundary is invalid", 400, "bad_multipart")
    if not isinstance(body, (bytes, bytearray)):
        raise ResumeRejected("file is required", 400, "missing_file")
    fields: dict[str, str] = {}
    found: tuple[str, str, bytes] | None = None
    for chunk in bytes(body).split(b"--" + boundary):
        if chunk.startswith(b"--") or chunk in (b"", b"\r\n", b"\n"):
            continue
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        elif chunk.startswith(b"\n"):
            chunk = chunk[1:]
        sep = b"\r\n\r\n" if b"\r\n\r\n" in chunk else b"\n\n"
        header_blob, found_sep, data = chunk.partition(sep)
        if not found_sep:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        elif data.endswith(b"\n"):
            data = data[:-1]
        text = header_blob.decode("utf-8", errors="replace")
        disposition = ""
        part_type = ""
        for line in text.splitlines():
            lower = line.lower()
            if lower.startswith("content-disposition:"):
                disposition = line.split(":", 1)[1].strip()
            elif lower.startswith("content-type:"):
                part_type = line.split(":", 1)[1].strip()
        name = _disposition_param(disposition, "name")
        if "filename" in disposition.lower():
            filename = _disposition_param(disposition, "filename")
            chosen = (filename, part_type, data)
            if name in {"file", "resume", "jd"}:
                found = chosen
            elif found is None:
                found = chosen
            continue
        if name in {"job_id", "kind"}:
            fields[name] = data.decode("utf-8", errors="replace").strip()
    if found is None:
        raise ResumeRejected("file is required", 400, "missing_file")
    filename, part_type, data = found
    return fields.get("job_id", ""), fields.get("kind", ""), filename, part_type, data


def _validate(kind: str, filename: str, content_type: str, data: bytes) -> tuple[str, str, str]:
    blob = bytes(data)
    if kind == "resume":
        display, ext, canonical = portal_resume.validate_resume_bytes(filename, content_type, blob)
        return display, ext, canonical
    cleaned = str(filename or "").replace("\\", "/").replace("\x00", "")
    base = Path(cleaned).name.strip()
    ext = Path(base).suffix.lower()
    if ext not in {".pdf", ".docx", ".txt"}:
        raise ResumeRejected("job description files must be PDF, DOCX, or TXT", 415, "bad_type")
    if ext in {".pdf", ".docx"}:
        display, ext, canonical = portal_resume.validate_resume_bytes(filename, content_type, blob)
        return display, ext, canonical
    got = str(content_type or "").split(";", 1)[0].strip().lower()
    if got not in {TEXT_TYPE, "application/octet-stream", ""}:
        raise ResumeRejected("text job descriptions must be plain text", 415, "bad_type")
    if len(blob) > portal_resume.MAX_RESUME_BYTES:
        raise ResumeRejected("file is larger than 5 MB", 413, "too_large")
    if len(blob) < 1:
        raise ResumeRejected("file is empty", 400, "empty")
    if b"\x00" in blob:
        raise ResumeRejected("file is not plain text", 415, "bad_type")
    try:
        blob.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ResumeRejected("file is not UTF-8 text", 415, "bad_type") from exc
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(base).stem).strip(" .") or "description"
    return f"{stem[:120]}.txt", ".txt", TEXT_TYPE


def _public(row: Any) -> dict[str, Any]:
    return {
        "filename": str(row["filename"]),
        "size": int(row["size"]),
        "uploaded_at": str(row["uploaded_at"]),
        "content_type": str(row["content_type"]),
    }


def list_files(user_id: int, *, path: Any = None) -> dict[str, dict[str, Any]]:
    conn = _connect(path)
    try:
        rows = conn.execute(
            """
            SELECT job_id, kind, filename, size, uploaded_at, content_type
            FROM user_job_files
            WHERE user_id = ?
            ORDER BY uploaded_at DESC
            LIMIT ?
            """,
            (int(user_id), MAX_FILES),
        ).fetchall()
    finally:
        conn.close()
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        slot = out.setdefault(str(row["job_id"]), {})
        slot[str(row["kind"])] = _public(row)
    return out


def save_file(
    user_id: int,
    job_id: Any,
    kind: Any,
    filename: str,
    content_type: str,
    data: bytes,
    *,
    path: Any = None,
) -> dict[str, Any]:
    uid = int(user_id)
    clean_id = _job_id(job_id)
    clean_kind = _kind(kind)
    display, ext, canonical = _validate(clean_kind, filename, content_type, data)
    stored = _STORED[(clean_kind, ext)]
    blob = bytes(data)
    digest = hashlib.sha256(blob).hexdigest()
    uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with portal_resume._lock_for(uid):
        conn = _connect(path)
        try:
            existing = conn.execute(
                "SELECT 1 FROM user_job_files WHERE user_id = ? AND job_id = ? AND kind = ?",
                (uid, clean_id, clean_kind),
            ).fetchone()
            if existing is None:
                count = conn.execute(
                    "SELECT COUNT(*) AS n FROM user_job_files WHERE user_id = ?",
                    (uid,),
                ).fetchone()
                if count is not None and int(count["n"]) >= MAX_FILES:
                    raise ExtrasError(f"File storage is limited to {MAX_FILES} files.")
        finally:
            conn.close()
        folder = _job_dir(uid, clean_id)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / ".upload.tmp"
        try:
            tmp.write_bytes(blob)
            os.chmod(tmp, 0o640)
            final = folder / stored
            os.replace(tmp, final)
            for other in ("resume.pdf", "resume.docx", "jd.pdf", "jd.docx", "jd.txt"):
                if not other.startswith(clean_kind):
                    continue
                if other == stored:
                    continue
                stale = folder / other
                if stale.is_file() and not stale.is_symlink():
                    stale.unlink()
        except OSError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise ResumeRejected("could not store file", 500, "storage") from exc
        conn = _connect(path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO user_job_files (
                  user_id, job_id, kind, filename, size, sha256, uploaded_at, content_type, stored_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, job_id, kind) DO UPDATE SET
                  filename = excluded.filename,
                  size = excluded.size,
                  sha256 = excluded.sha256,
                  uploaded_at = excluded.uploaded_at,
                  content_type = excluded.content_type,
                  stored_name = excluded.stored_name
                """,
                (uid, clean_id, clean_kind, display, len(blob), digest, uploaded_at, canonical, stored),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
    return {"ok": True, "job_id": clean_id, "kind": clean_kind, "file": {
        "filename": display,
        "size": len(blob),
        "uploaded_at": uploaded_at,
        "content_type": canonical,
    }}


def read_file(user_id: int, job_id: Any, kind: Any, *, path: Any = None) -> tuple[dict[str, Any], bytes] | None:
    uid = int(user_id)
    clean_id = _job_id(job_id)
    clean_kind = _kind(kind)
    conn = _connect(path)
    try:
        row = conn.execute(
            """
            SELECT filename, size, sha256, uploaded_at, content_type, stored_name
            FROM user_job_files
            WHERE user_id = ? AND job_id = ? AND kind = ?
            """,
            (uid, clean_id, clean_kind),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    stored = str(row["stored_name"])
    allowed = {name for (k, _ext), name in _STORED.items() if k == clean_kind}
    if stored not in allowed:
        return None
    file_path = _job_dir(uid, clean_id) / stored
    if not file_path.is_file() or file_path.is_symlink():
        return None
    data = file_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != str(row["sha256"]):
        return None
    return _public(row), data


def delete_file(user_id: int, job_id: Any, kind: Any, *, path: Any = None) -> dict[str, Any]:
    uid = int(user_id)
    clean_id = _job_id(job_id)
    clean_kind = _kind(kind)
    conn = _connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            SELECT stored_name FROM user_job_files
            WHERE user_id = ? AND job_id = ? AND kind = ?
            """,
            (uid, clean_id, clean_kind),
        ).fetchone()
        conn.execute(
            "DELETE FROM user_job_files WHERE user_id = ? AND job_id = ? AND kind = ?",
            (uid, clean_id, clean_kind),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    if row is not None:
        stored = str(row["stored_name"])
        file_path = _job_dir(uid, clean_id) / stored
        if file_path.is_file() and not file_path.is_symlink():
            try:
                file_path.unlink()
            except OSError:
                pass
    return {"ok": True, "job_id": clean_id, "kind": clean_kind, "removed": row is not None}
