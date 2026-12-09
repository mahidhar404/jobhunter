"""Per-user portal resume storage.

Account files only. Autofill, fastfill, and PartyRock must not read this tree.
Files live under ``data/user_resumes/<user_id>/`` (or ``JOBHUNTER_USER_RESUMES_DIR``).
Metadata (filename, size, sha256, uploaded_at, content_type) lives in
``user_portal.db``. This module never reads ``profile.json``, ``credentials.json``,
or the tailored ``resumes/`` folder.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from user_portal_db import connect_portal_db

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RESUMES_ROOT = ROOT / "data" / "user_resumes"

PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ALLOWED_TYPES = {
    ".pdf": PDF_TYPE,
    ".docx": DOCX_TYPE,
}
STORED_NAMES = {
    ".pdf": "resume.pdf",
    ".docx": "resume.docx",
}

MAX_RESUME_BYTES = 5 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 64 * 1024
MAX_RESUME_REQUEST_BYTES = MAX_RESUME_BYTES + MULTIPART_OVERHEAD_BYTES

_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_resumes (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  uploaded_at TEXT NOT NULL,
  content_type TEXT NOT NULL,
  stored_name TEXT NOT NULL
);
"""

_locks_guard = threading.Lock()
_user_locks: dict[int, threading.Lock] = {}


class ResumeRejected(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "invalid_resume"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def resumes_root() -> Path:
    env = (os.environ.get("JOBHUNTER_USER_RESUMES_DIR") or "").strip()
    return Path(env) if env else DEFAULT_RESUMES_ROOT


def _lock_for(user_id: int) -> threading.Lock:
    with _locks_guard:
        lock = _user_locks.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _user_locks[user_id] = lock
        return lock


def _ensure_table(conn: Any) -> None:
    conn.executescript(_SCHEMA)


def _user_id(raw: int) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise ResumeRejected("invalid user", 400, "bad_user")
    return raw


def _user_dir(user_id: int) -> Path:
    uid = _user_id(user_id)
    root = resumes_root()
    root.mkdir(parents=True, exist_ok=True)
    root_real = root.resolve()
    if root.is_symlink():
        raise ResumeRejected("resume storage is unavailable", 500, "storage")
    dest = root_real / str(uid)
    if dest.parent != root_real:
        raise ResumeRejected("resume storage is unavailable", 500, "storage")
    if dest.is_symlink():
        raise ResumeRejected("resume storage is unavailable", 500, "storage")
    return dest


def _norm_type(raw: str | None) -> str:
    return str(raw or "").split(";", 1)[0].strip().lower()


def _display_name(filename: str) -> tuple[str, str]:
    cleaned = str(filename or "").replace("\\", "/").replace("\x00", "")
    base = Path(cleaned).name.strip()
    if not base or base in {".", ".."}:
        raise ResumeRejected("filename is required", 400, "bad_filename")
    ext = Path(base).suffix.lower()
    if ext not in ALLOWED_TYPES:
        raise ResumeRejected("only PDF and DOCX resumes are allowed", 415, "bad_type")
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(base).stem).strip(" .") or "resume"
    display = f"{stem[:120]}{ext}"
    return display, ext


def validate_resume_bytes(filename: str, content_type: str, data: bytes) -> tuple[str, str, str]:
    """Return display filename, extension, and canonical content type."""
    if not isinstance(data, (bytes, bytearray)):
        raise ResumeRejected("resume file is required", 400, "missing_file")
    blob = bytes(data)
    display, ext = _display_name(filename)
    expected = ALLOWED_TYPES[ext]
    got = _norm_type(content_type)
    if got != expected:
        raise ResumeRejected(
            "content type does not match the file extension",
            415,
            "bad_type",
        )
    if len(blob) > MAX_RESUME_BYTES:
        raise ResumeRejected("resume is larger than 5 MB", 413, "too_large")
    if len(blob) < 8:
        raise ResumeRejected("resume file is empty", 400, "empty")
    if ext == ".pdf" and not blob.startswith(b"%PDF"):
        raise ResumeRejected("file is not a PDF", 415, "bad_type")
    if ext == ".docx" and not blob.startswith(b"PK\x03\x04"):
        raise ResumeRejected("file is not a DOCX", 415, "bad_type")
    return display, ext, expected


def _disposition_param(header: str, name: str) -> str:
    star = re.search(
        rf"{name}\*=(?:UTF-8''|utf-8'')([^;\r\n]+)",
        header,
        re.I,
    )
    if star:
        return unquote(star.group(1).strip().strip('"'))
    quoted = re.search(rf'{name}="([^"]*)"', header, re.I)
    if quoted:
        return quoted.group(1)
    bare = re.search(rf"{name}=([^;\r\n]+)", header, re.I)
    if bare:
        return bare.group(1).strip().strip('"')
    return ""


def parse_resume_upload(content_type: str, body: bytes) -> tuple[str, str, bytes]:
    """Pull the resume file part out of a multipart body."""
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
        raise ResumeRejected("resume file is required", 400, "missing_file")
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
        if "filename" not in disposition.lower():
            continue
        field = _disposition_param(disposition, "name")
        filename = _disposition_param(disposition, "filename")
        chosen = (filename, part_type, data)
        if field in {"resume", "file"}:
            return chosen
        if found is None:
            found = chosen
    if found is None:
        raise ResumeRejected("resume file is required", 400, "missing_file")
    return found


def _public_meta(row: Any) -> dict[str, Any]:
    return {
        "filename": str(row["filename"]),
        "size": int(row["size"]),
        "sha256": str(row["sha256"]),
        "uploaded_at": str(row["uploaded_at"]),
        "content_type": str(row["content_type"]),
    }


def get_resume(user_id: int, *, path: Path | None = None) -> dict[str, Any] | None:
    uid = _user_id(user_id)
    conn = connect_portal_db(path)
    try:
        _ensure_table(conn)
        row = conn.execute(
            """
            SELECT filename, size, sha256, uploaded_at, content_type, stored_name
            FROM user_resumes WHERE user_id = ?
            """,
            (uid,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return _public_meta(row)


def _stored_row(user_id: int, *, path: Path | None = None) -> Any:
    uid = _user_id(user_id)
    conn = connect_portal_db(path)
    try:
        _ensure_table(conn)
        return conn.execute(
            "SELECT * FROM user_resumes WHERE user_id = ?",
            (uid,),
        ).fetchone()
    finally:
        conn.close()


def read_resume_file(user_id: int, *, path: Path | None = None) -> tuple[dict[str, Any], bytes] | None:
    row = _stored_row(user_id, path=path)
    if row is None:
        return None
    stored = str(row["stored_name"])
    if stored not in {"resume.pdf", "resume.docx"}:
        return None
    file_path = _user_dir(int(row["user_id"])) / stored
    if not file_path.is_file() or file_path.is_symlink():
        return None
    data = file_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != str(row["sha256"]):
        return None
    return _public_meta(row), data


def save_resume(
    user_id: int,
    filename: str,
    content_type: str,
    data: bytes,
    *,
    path: Path | None = None,
) -> dict[str, Any]:
    uid = _user_id(user_id)
    display, ext, canonical = validate_resume_bytes(filename, content_type, data)
    blob = bytes(data)
    digest = hashlib.sha256(blob).hexdigest()
    stored = STORED_NAMES[ext]
    uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _lock_for(uid):
        folder = _user_dir(uid)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / ".upload.tmp"
        try:
            tmp.write_bytes(blob)
            os.chmod(tmp, 0o640)
            final = folder / stored
            os.replace(tmp, final)
        except OSError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise ResumeRejected("could not store resume", 500, "storage") from exc
        conn = connect_portal_db(path)
        try:
            _ensure_table(conn)
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO user_resumes (
                  user_id, filename, size, sha256, uploaded_at, content_type, stored_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                  filename = excluded.filename,
                  size = excluded.size,
                  sha256 = excluded.sha256,
                  uploaded_at = excluded.uploaded_at,
                  content_type = excluded.content_type,
                  stored_name = excluded.stored_name
                """,
                (uid, display, len(blob), digest, uploaded_at, canonical, stored),
            )
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()
        other = "resume.docx" if ext == ".pdf" else "resume.pdf"
        leftover = folder / other
        if leftover.is_file() and not leftover.is_symlink():
            try:
                leftover.unlink()
            except OSError:
                pass
    meta = get_resume(uid, path=path)
    if meta is None:
        raise ResumeRejected("could not store resume", 500, "storage")
    return meta


def delete_resume(user_id: int, *, path: Path | None = None) -> bool:
    uid = _user_id(user_id)
    with _lock_for(uid):
        conn = connect_portal_db(path)
        try:
            _ensure_table(conn)
            cur = conn.execute("DELETE FROM user_resumes WHERE user_id = ?", (uid,))
            removed = int(cur.rowcount or 0) > 0
        finally:
            conn.close()
        folder = _user_dir(uid)
        if folder.is_dir() and not folder.is_symlink():
            for name in ("resume.pdf", "resume.docx", ".upload.tmp"):
                item = folder / name
                if item.is_file() and not item.is_symlink():
                    try:
                        item.unlink()
                    except OSError:
                        pass
        return removed
