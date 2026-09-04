"""Job-store write HTTP wiring + resume download. No fcntl.

Stamp GET /api/jobs stays in http_jobs.py. Per-job GET stays in
http_jobs_detail.py. This module owns POST/DELETE mutations and GET /resume/<id>.

URL contracts:
GET    /resume/<id>?download=
POST   /api/jobs/<id>/{answer,approve_command,cancel,skip,restore,edit,
                       apply-url,jd,submitted,claim-ready-announcement,
                       resume-latex,start,resolve-apply,fetch-jd,enrich}
POST   /api/jobs/<id>/resume          (multipart, before JSON parse)
POST   /api/jobs/add
POST   /api/jobs/empty-deleted
POST   /api/jobs/empty-deleted-reason
POST   /api/jobs/export/pdf
POST   /api/jobs/export/xlsx
POST   /api/prune
DELETE /api/jobs/<id>
DELETE /api/jobs/<id>/resume
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

# (Handler method name, takes_payload). Keep in sync with Handler._JOB_ACTION_POST.
JOB_ACTION_POST: dict[str, tuple[str, bool]] = {
    "answer": ("_handle_answer", True),
    "approve_command": ("_handle_approve_command", True),
    "cancel": ("_handle_cancel", False),
    "skip": ("_handle_skip", True),
    "restore": ("_handle_restore", False),
    "edit": ("_handle_edit_applied", True),
    "apply-url": ("_handle_apply_url_edit", True),
    "jd": ("_handle_jd_edit", True),
    "submitted": ("_handle_mark_submitted", False),
    "claim-ready-announcement": ("_handle_claim_ready_announcement", False),
    "resume-latex": ("_handle_resume_latex_save", True),
    "start": ("_handle_start", True),
    "resolve-apply": ("_handle_resolve_apply", True),
    "fetch-jd": ("_handle_fetch_jd", True),
    "enrich": ("_handle_enrich", True),
}


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    lock: Any,
    read_jobs: Callable[[], dict],
    ensure_resume_pdf: Callable[[str], Any],
) -> bool:
    """GET /resume/<id> — authenticated PDF, never the stamp list."""
    if not (len(parts) == 2 and parts[0] == "resume"):
        return False
    if handler._reject_if_unauthenticated():
        return True
    with lock:
        data = read_jobs()
    job = handler._job(data, parts[1])
    if not job:
        handler._send_json({"error": "not found"}, 404)
        return True
    disk = ensure_resume_pdf(job["id"])
    if disk is None:
        handler._send_json({"error": "not found"}, 404)
        return True
    qs = parse_qs(getattr(parsed, "query", None) or "")
    want_download = (qs.get("download") or [""])[0].lower() in ("1", "true", "yes")
    handler._send_file(
        disk,
        "application/pdf",
        inline_filename=disk.name,
        attachment=want_download,
    )
    return True


def try_handle_resume_upload(handler: Any, parts: list[str], length: int) -> bool:
    """Multipart resume POST — True when handled (before JSON body read)."""
    if not (len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume"):
        return False
    if handler._reject_if_not_owner():
        return True
    handler._handle_resume_upload(parts[2], length)
    return True


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    """Per-job actions, add/empty/export/prune. Owner-only."""
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"]:
        table = getattr(handler, "_JOB_ACTION_POST", JOB_ACTION_POST)
        route = table.get(parts[3])
        if route is not None:
            if handler._reject_if_not_owner():
                return True
            if parts[3] == "start" and handler._reject_if_origin_blocked():
                return True
            method_name, takes_payload = route
            method = getattr(handler, method_name)
            if takes_payload:
                method(parts[2], payload)
            else:
                method(parts[2])
            return True
    if parts == ["api", "jobs", "add"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_add_job(payload)
        return True
    if parts == ["api", "jobs", "empty-deleted"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_empty_deleted()
        return True
    if parts == ["api", "jobs", "empty-deleted-reason"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_empty_deleted_reason(payload)
        return True
    if parts == ["api", "jobs", "export", "pdf"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        handler._handle_jobs_export_pdf(payload)
        return True
    if parts == ["api", "jobs", "export", "xlsx"]:
        if handler._reject_if_origin_blocked() or handler._reject_if_not_owner():
            return True
        handler._handle_jobs_export_xlsx(payload)
        return True
    if parts == ["api", "prune"]:
        if handler._reject_if_not_owner():
            return True
        handler._handle_prune(payload)
        return True
    return False


def try_handle_delete(handler: Any, parts: list[str]) -> bool:
    """DELETE resume or job. Caller already gated origin + owner."""
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume":
        handler._handle_resume_clear(parts[2])
        return True
    if len(parts) == 3 and parts[0:2] == ["api", "jobs"]:
        handler._handle_job_delete(parts[2])
        return True
    return False
