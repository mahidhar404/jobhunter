"""HTTP for /api/u/extras/*. Portal session required. No outbound email.

Reads and writes stay on user_portal.db. The shared job catalog is not loaded.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import user_job_files as job_files
import user_job_notes as notes
from portal_resume import ResumeRejected
from user_job_notes import ExtrasError


def _send(handler: Any, obj: dict[str, Any], status: int = 200, *, headers: dict[str, str] | None = None) -> None:
    from http_portal import _send_portal_json

    _send_portal_json(handler, obj, status, headers=headers)


def _etag(user_id: int, rev: int) -> str:
    return f'"ux-{int(user_id)}-r{int(rev)}"'


def _if_none_match(handler: Any, etag: str) -> bool:
    hdrs = getattr(handler, "headers", None)
    if hdrs is None:
        return False
    try:
        raw = str(hdrs.get("If-None-Match") or "")
    except Exception:
        return False
    wanted = etag.strip()
    for part in raw.split(","):
        token = part.strip()
        if token == wanted or token == "*":
            return True
    return False


def _error(handler: Any, exc: ExtrasError) -> None:
    _send(handler, {"error": exc.message}, exc.status)


def try_user_extras_get(
    handler: Any,
    user: Any,
    parts: list[str],
    *,
    db_path: Path | None = None,
) -> bool:
    if len(parts) < 3 or parts[:2] != ["api", "u"] or parts[2] != "extras":
        return False
    if user is None:
        _send(handler, {"error": "authentication required"}, 401)
        return True
    try:
        if parts == ["api", "u", "extras"]:
            bundle = notes.get_bundle(user.id, path=db_path)
            files = job_files.list_files(user.id, path=db_path)
            bundle["files"] = files
            file_tag = hashlib.blake2s(
                json.dumps(files, sort_keys=True, separators=(",", ":")).encode("utf-8"),
                digest_size=4,
            ).hexdigest()
            etag = f'"ux-{int(user.id)}-r{int(bundle.get("rev") or 0)}-f{file_tag}"'
            if _if_none_match(handler, etag):
                handler.send_response(304)
                handler.send_header("ETag", etag)
                handler.send_header("Cache-Control", "private, max-age=0, must-revalidate")
                handler.send_header("Vary", "Cookie")
                handler.end_headers()
                return True
            _send(
                handler,
                bundle,
                200,
                headers={
                    "ETag": etag,
                    "Cache-Control": "private, max-age=0, must-revalidate",
                    "Vary": "Cookie",
                },
            )
            return True
        if len(parts) == 5 and parts[3] == "share":
            payload = notes.read_share(unquote(parts[4]), path=db_path)
            _send(handler, payload, 200)
            return True
        if len(parts) == 6 and parts[3] == "files":
            loaded = job_files.read_file(user.id, unquote(parts[4]), unquote(parts[5]), path=db_path)
            if loaded is None:
                _send(handler, {"error": "file not found"}, 404)
                return True
            meta, data = loaded
            from http_portal import _send_resume_file

            _send_resume_file(handler, meta, data)
            return True
    except (ExtrasError, ResumeRejected) as exc:
        _error(handler, exc)
        return True
    _send(handler, {"error": "not found"}, 404)
    return True


def try_user_extras_post(
    handler: Any,
    user: Any,
    parts: list[str],
    data: dict[str, Any] | None,
    *,
    db_path: Path | None = None,
) -> bool:
    if len(parts) < 3 or parts[:2] != ["api", "u"] or parts[2] != "extras":
        return False
    if user is None:
        _send(handler, {"error": "authentication required"}, 401)
        return True
    body = data if isinstance(data, dict) else {}
    try:
        if parts == ["api", "u", "extras", "seen"]:
            saved = notes.mark_seen(user.id, body.get("ids"), path=db_path)
            _send(handler, saved, 200)
            return True
        if parts == ["api", "u", "extras", "follow"]:
            follow_raw = body.get("follow", True)
            follow = follow_raw is True or str(follow_raw).strip().lower() in {"1", "true", "yes"}
            if "follow" in body and str(body.get("follow")).strip().lower() in {"0", "false", "no"}:
                follow = False
            saved = notes.set_follow(
                user.id,
                body.get("company"),
                follow=follow,
                path=db_path,
            )
            _send(handler, saved, 200)
            return True
        if parts == ["api", "u", "extras", "visit"]:
            saved = notes.mark_visit(user.id, path=db_path)
            _send(handler, saved, 200)
            return True
        if parts == ["api", "u", "extras", "share"]:
            saved = notes.create_share(user.id, body.get("filters") if "filters" in body else {}, path=db_path)
            _send(handler, saved, 200)
            return True
        if parts == ["api", "u", "extras", "files", "remove"]:
            saved = job_files.delete_file(
                user.id,
                body.get("job_id"),
                body.get("kind"),
                path=db_path,
            )
            _send(handler, saved, 200)
            return True
        if parts == ["api", "u", "extras", "notes"]:
            saved = notes.save_note(
                user.id,
                body.get("job_id"),
                note=body.get("note") or "",
                checklist=body.get("checklist"),
                reminder_date=body.get("reminder_date") or "",
                path=db_path,
            )
            _send(handler, saved, 200)
            return True
    except (ExtrasError, ResumeRejected) as exc:
        _error(handler, exc)
        return True
    _send(handler, {"error": "not found"}, 404)
    return True


def try_handle_job_file_post(
    handler: Any,
    parts: list[str],
    body: bytes,
    content_type: str,
    *,
    db_path: Path | None = None,
    origin_allowed: Any = None,
) -> bool:
    """POST /api/u/extras/files multipart. Caller enforces the byte cap."""
    if parts != ["api", "u", "extras", "files"]:
        return False
    from http_portal import _reject_if_origin_blocked, get_portal_user

    if _reject_if_origin_blocked(handler, origin_allowed):
        return True
    user = get_portal_user(handler, db_path=db_path)
    if user is None:
        _send(handler, {"error": "authentication required"}, 401)
        return True
    try:
        job_id, kind, filename, part_type, data = job_files.parse_job_file_form(content_type, body)
        saved = job_files.save_file(
            user.id,
            job_id,
            kind,
            filename,
            part_type,
            data,
            path=db_path,
        )
    except (ExtrasError, ResumeRejected) as exc:
        _error(handler, exc)
        return True
    _send(handler, saved, 201)
    return True
