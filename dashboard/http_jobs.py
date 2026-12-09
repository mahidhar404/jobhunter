"""Jobs HTTP domain: stamp list, JD search, per-job GET, mutations, resumes.

GET /api/jobs is stamp-only (never opens jd_full.txt). JD search is
/api/jobs/search. No fcntl at import.
"""

from __future__ import annotations

import re
import select
import socket
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, unquote

from jobs_list import QUEUE_PAGE_SIZE, JobsListBusy, JobsListQuery

# Shown in the PDF iframe / new-tab viewer instead of raw JSON 404.
RESUME_EMPTY_HTML = """<!doctype html>
<meta charset="utf-8">
<title>Resume not found</title>
<style>
  body { font: 15px/1.45 system-ui, sans-serif; margin: 2rem;
         color: #e8eaed; background: #1a1b1e; }
  p { max-width: 36rem; }
</style>
<p>No resume PDF is on disk for this job.</p>
<p>Upload a PDF or generate a resume, then open preview again.</p>
"""


_MAX_HTTP_JOBS_PAGE = int(QUEUE_PAGE_SIZE)


def _http_jobs_list_limit(page: JobsListQuery) -> int:
    """Never hydrate an unbounded stamp dump on HTTP GET/HEAD.

    Tailscale/browser HEAD probes omit ``limit``; the full-store compat path
    holds ``_jobs_list_build_lock`` for tens of seconds and starves Deleted
    page-0 (UI poll aborts at 10–45s → empty sidebar).
    A huge client ``limit`` (old 8000 default) also 502s Tailscale Serve.
    """
    if page.limit is not None:
        return max(1, min(int(page.limit), _MAX_HTTP_JOBS_PAGE))
    return int(QUEUE_PAGE_SIZE)


def _request_client_gone(handler: Any) -> bool:
    """True when the browser already aborted (reload). Do not start a stamp build."""
    conn = getattr(handler, "connection", None)
    if conn is None:
        return False
    try:
        readable, _, _ = select.select([conn], [], [], 0)
    except (OSError, ValueError):
        return True
    if not readable:
        return False
    prev_timeout = None
    try:
        prev_timeout = conn.gettimeout()
        conn.settimeout(0)
        peek = conn.recv(1, socket.MSG_PEEK)
    except BlockingIOError:
        return False
    except OSError as exc:
        win = getattr(exc, "winerror", None)
        if win in (10035, 10036):
            return False
        err = getattr(exc, "errno", None)
        if err in (11, 35):
            return False
        return True
    finally:
        if prev_timeout is not None:
            try:
                conn.settimeout(prev_timeout)
            except OSError:
                pass
    return peek == b""


def _is_jobs_list_busy(exc: BaseException) -> bool:
    """Stamp lock or short-timeout SQLite busy — HTTP should 503 + retry."""
    if isinstance(exc, JobsListBusy):
        return True
    return type(exc).__name__ == "JobsDbBusy"


def _jobs_list_or_busy(handler: Any, cached_response: Callable[..., tuple[bytes, str]], **kwargs: Any):
    """Build the stamp list, or 503 when a reload storm is already coalesced."""
    if _request_client_gone(handler):
        return None
    try:
        return cached_response(**kwargs)
    except Exception as exc:
        if not _is_jobs_list_busy(exc):
            raise
        handler._send_json(
            {"error": "busy", "retry": True},
            503,
            headers={"Retry-After": "1", "Cache-Control": "no-store"},
        )
        return None


def handle_head_jobs(
    handler: Any,
    parsed: Any,
    *,
    origin_allowed: Callable[[str | None, str | None], bool],
    parse_query: Callable[[dict], JobsListQuery],
    cached_response: Callable[..., tuple[bytes, str]],
) -> None:
    """HEAD /api/jobs — same resource as GET, no body."""
    hdrs = getattr(handler, "headers", None)
    if hdrs is not None and not origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
        handler._send_json({"error": "origin not allowed"}, 403)
        return
    if handler._reject_if_unauthenticated():
        return
    if _request_client_gone(handler):
        return
    page = parse_query(parse_qs(parsed.query))
    try:
        body, etag = cached_response(
            limit=_http_jobs_list_limit(page),
            offset=page.offset,
            since_rev=page.since_rev,
            queue=page.queue,
            filters=page.filters or None,
        )
    except Exception as exc:
        if not _is_jobs_list_busy(exc):
            raise
        handler.send_response(503)
        handler.send_header("Retry-After", "1")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("ETag", etag)
    handler.send_header("Cache-Control", "private, max-age=0, must-revalidate")
    handler.send_header("Vary", "Accept-Encoding, Cookie")
    handler.end_headers()


def handle_get_jobs(
    handler: Any,
    parsed: Any,
    *,
    parse_query: Callable[[dict], JobsListQuery],
    cached_response: Callable[..., tuple[bytes, str]],
) -> None:
    """GET /api/jobs — stamp-only, never takes the jobs exclusive lock."""
    if _request_client_gone(handler):
        return
    if handler._reject_if_unauthenticated():
        return
    page = parse_query(parse_qs(parsed.query))
    got = _jobs_list_or_busy(
        handler,
        cached_response,
        limit=_http_jobs_list_limit(page),
        offset=page.offset,
        since_rev=page.since_rev,
        queue=page.queue,
        filters=page.filters or None,
    )
    if got is None:
        return
    body, etag = got
    headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=0, must-revalidate",
        "Vary": "Accept-Encoding, Cookie",
    }
    if handler.headers.get("If-None-Match") == etag:
        handler._send_json(status=304, headers=headers, body_bytes=b"")
    else:
        handler._send_json(headers=headers, body_bytes=body)


def handle_get_near_duplicates(
    handler: Any,
    *,
    full_payload: Callable[[], dict[str, Any]],
) -> None:
    """GET /api/jobs/near-duplicates — Dupes tab payload. Not on the stamp list."""
    if _request_client_gone(handler):
        return
    if handler._reject_if_unauthenticated():
        return
    try:
        payload = full_payload()
    except Exception as exc:
        if not _is_jobs_list_busy(exc):
            raise
        handler._send_json(
            {"error": "busy", "retry": True},
            503,
            headers={"Retry-After": "1", "Cache-Control": "no-store"},
        )
        return
    handler._send_json(payload, headers={"Cache-Control": "no-store"})


def try_handle_detail_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    search_jobs: Callable[..., list],
    read_job_list: Callable[[], list],
    fetch_description: Callable[[str], tuple],
    sanitize_description: Callable[[str], str],
    load_job: Callable[[str], dict | None],
    copy_kit: Callable[..., dict],
    parse_test_mode: Callable[[dict | None], bool],
    resume_latex: Callable[[dict], dict],
    slim_job: Callable[[dict], dict],
    job_activity: Callable[..., list],
    keyword_gap: Callable[..., dict] | None = None,
    fetch_description_html: Callable[[str], str] | None = None,
) -> bool:
    """GET /api/jobs/search and per-job GET. True when handled."""
    if parts == ["api", "jobs", "search"]:
        if handler._reject_if_unauthenticated():
            return True
        qs = parse_qs(getattr(parsed, "query", None) or "")
        raw_q = (qs.get("q") or [""])[0]
        tokens = re.split(r"[\s,]+", raw_q.strip()) if raw_q else []
        try:
            timeout_s = float((qs.get("timeout") or ["2.5"])[0])
        except (TypeError, ValueError):
            timeout_s = 2.5
        # UI search passes limit=400. Omitted limit stays on that cap so a
        # default query cannot materialize thousands of ids. Explicit
        # limit= up to 8000 still walks the full index result for that cap.
        # The job_search index itself is not trimmed.
        try:
            limit = int((qs.get("limit") or ["400"])[0])
        except (TypeError, ValueError):
            limit = 400
        if limit < 1:
            limit = 400
        if limit > 8000:
            limit = 8000
        # Do not hydrate the full store here. SQLite search streams rows and
        # stops at timeout_s; passing jobs= would call read_jobs()/load_all.
        t0 = time.monotonic()
        hits = search_jobs(tokens, timeout_s=timeout_s, limit=limit)
        handler._send_json(
            {
                "q": raw_q,
                "hits": hits,
                "ms": int((time.monotonic() - t0) * 1000),
            }
        )
        return True
    # One job, on request. Untouched jd_full/preview text. Not the sanitized
    # description route and not a catalog pass.
    if (
        len(parts) == 5
        and parts[0:2] == ["api", "jobs"]
        and parts[3] == "description"
        and parts[4] == "raw"
    ):
        reject = getattr(handler, "_reject_if_unauthenticated", None)
        if callable(reject) and reject():
            return True
        job_id = unquote(parts[2] or "")
        if (
            not job_id
            or "/" in job_id
            or "\\" in job_id
            or ".." in job_id
            or "\x00" in job_id
        ):
            handler._send_json({"error": "bad job id"}, 400)
            return True
        raw, source = fetch_description(job_id)
        if raw is None:
            handler._send_json({"error": "not found"}, 404)
            return True
        text = raw if isinstance(raw, str) else str(raw)
        handler._send_json(
            {
                "ok": True,
                "id": job_id,
                "raw": text,
                "source": source,
                "chars": len(text),
            },
            200,
            headers={"Cache-Control": "private, no-store"},
        )
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "description":
        raw, source = fetch_description(parts[2])
        if raw is None:
            handler._send_json({"error": "not found"}, 404)
            return True
        cleaned = sanitize_description(raw)
        payload = {
            "id": parts[2],
            "job_description": cleaned,
            "source": source,
            "chars": len(cleaned),
        }
        if fetch_description_html is not None:
            try:
                html_side = fetch_description_html(parts[2]) or ""
            except Exception:
                html_side = ""
            if html_side:
                payload["description_html"] = html_side
        handler._send_json(payload)
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "copy-kit":
        qs = parse_qs(getattr(parsed, "query", None) or "")
        if "test_mode" not in qs:
            handler._send_json(
                {
                    "error": (
                        "test_mode required (true = dummy identity, "
                        "false = real profile)"
                    )
                },
                400,
            )
            return True
        try:
            test_mode = parse_test_mode({"test_mode": qs.get("test_mode", [""])[0]})
        except ValueError as e:
            handler._send_json({"error": str(e)}, 400)
            return True
        job = load_job(parts[2])
        if not job:
            handler._send_json({"error": "not found"}, 404)
            return True
        handler._send_json(copy_kit(job, test_mode=test_mode))
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "keyword-gap":
        if handler._reject_if_unauthenticated():
            return True
        job = load_job(parts[2])
        if not job:
            handler._send_json({"error": "not found"}, 404)
            return True
        qs = parse_qs(getattr(parsed, "query", None) or "")
        try:
            top_n = int((qs.get("top_n") or ["20"])[0])
        except (TypeError, ValueError):
            top_n = 20
        top_n = max(1, min(top_n, 100))
        if keyword_gap is None:
            handler._send_json({"error": "keyword gap unavailable"}, 501)
            return True
        payload = keyword_gap(job, top_n=top_n)
        if isinstance(payload, dict) and not payload.get("id"):
            payload = dict(payload)
            payload["id"] = job.get("id")
        handler._send_json(payload)
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "resume-latex":
        job = load_job(parts[2])
        if not job:
            handler._send_json({"error": "not found"}, 404)
            return True
        payload = resume_latex(job)
        payload["id"] = job["id"]
        status = 409 if payload.get("missing_tex") else 200
        handler._send_json(payload, status)
        return True
    if len(parts) == 3 and parts[0:2] == ["api", "jobs"]:
        job = load_job(parts[2])
        if not job:
            handler._send_json({"error": "not found"}, 404)
            return True
        handler._send_json(slim_job(job))
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "activity":
        job = load_job(parts[2])
        if not job:
            handler._send_json({"error": "not found"}, 404)
            return True
        handler._send_json({"events": job_activity(job, tail=200)})
        return True
    return False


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
    "cart": ("_handle_cart", False),
    "claim-ready-announcement": ("_handle_claim_ready_announcement", False),
    "resume-latex": ("_handle_resume_latex_save", True),
    "start": ("_handle_start", True),
    "resolve-apply": ("_handle_resolve_apply", True),
    "fetch-jd": ("_handle_fetch_jd", True),
    "enrich": ("_handle_enrich", True),
}


def _send_resume_empty(handler: Any) -> None:
    """404 HTML so a PDF iframe does not render raw JSON."""
    body = RESUME_EMPTY_HTML.encode("utf-8")
    wfile = getattr(handler, "wfile", None)
    if wfile is not None and callable(getattr(handler, "send_response", None)):
        handler.send_response(404)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        wfile.write(body)
        return
    handler._send_json({"error": "not found"}, 404)


def _stream_resume_pdf(
    handler: Any,
    disk: Any,
    *,
    display: str,
    attachment: bool,
) -> None:
    """Stream a PDF with Content-Length when the path is a real file."""
    stat = getattr(disk, "stat", None)
    opener = getattr(disk, "open", None)
    if callable(stat) and callable(opener) and callable(getattr(handler, "send_response", None)):
        try:
            size = int(stat().st_size)
        except (OSError, TypeError, AttributeError, ValueError):
            size = -1
        if size >= 0:
            handler.send_response(200)
            handler.send_header("Content-Type", "application/pdf")
            handler.send_header("Content-Length", str(size))
            disp = "attachment" if attachment else "inline"
            name = display or getattr(disk, "name", "resume.pdf")
            handler.send_header("Content-Disposition", f'{disp}; filename="{name}"')
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            wfile = getattr(handler, "wfile", None)
            if wfile is not None:
                with opener("rb") as fh:
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        wfile.write(chunk)
            return
    handler._send_file(
        disk,
        "application/pdf",
        inline_filename=display or getattr(disk, "name", "resume.pdf"),
        attachment=attachment,
    )


def try_handle_write_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    lock: Any = None,
    read_jobs: Callable[[], dict] | None = None,
    ensure_resume_pdf: Callable[[str], Any] | None = None,
    resume_filename: Callable[[dict], str] | None = None,
    load_job: Callable[[str], dict | None] | None = None,
    resolve_resume: Callable[[dict], Any] | None = None,
) -> bool:
    """GET /resume/<id> — authenticated PDF, never the stamp list.

    Prefer ``load_job`` (``get_job`` / stamp) + disk resolve. Never take an
    exclusive lock and never ``read_jobs()`` the full store on this path.
    """
    if not (len(parts) == 2 and parts[0] == "resume"):
        return False
    if handler._reject_if_unauthenticated():
        return True
    job_id = unquote(parts[1])
    job = None
    if load_job is not None:
        job = load_job(job_id)
    elif lock is not None and read_jobs is not None:
        with lock:
            data = read_jobs()
        job = handler._job(data, job_id)
    if not job:
        _send_resume_empty(handler)
        return True
    disk = None
    if resolve_resume is not None:
        disk = resolve_resume(job)
    elif ensure_resume_pdf is not None:
        disk = ensure_resume_pdf(job["id"])
    if disk is None:
        _send_resume_empty(handler)
        return True
    is_file = getattr(disk, "is_file", None)
    if callable(is_file):
        try:
            missing = not is_file()
        except OSError:
            missing = True
        if missing:
            _send_resume_empty(handler)
            return True
    qs = parse_qs(getattr(parsed, "query", None) or "")
    want_download = (qs.get("download") or [""])[0].lower() in ("1", "true", "yes")
    display = ""
    if resume_filename is not None:
        try:
            display = (resume_filename(job) or "").strip()
        except Exception:
            display = ""
    _stream_resume_pdf(
        handler,
        disk,
        display=display or getattr(disk, "name", "resume.pdf"),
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


def try_handle_write_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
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


# --- Handler bodies (bound onto Handler in server.py) ---
# First argument is the Handler instance (`self`).

def _handle_job_delete(self, job_id):
    removed = None
    blocked = []
    session_key = None
    with locked_jobs_for_write() as data:
        for j in data["jobs"]:
            if j.get("id") == job_id:
                removed = j
                break
        if removed is None:
            self._send_json({"error": "not found"}, 404)
            return
        session_key = removed.get("session_key")
        # Soft-delete: keep row for Deleted trash view; block URLs now.
        if removed.get("status") != "deleted":
            _bump_job_fill_gen_locked(removed)
            _mark_job_soft_deleted(
                removed,
                deleted_reason="user",
                status_detail="Deleted by user from dashboard.",
            )
    # Kill any in-flight fill/tailor so it cannot undelete at fill-end.
    _graceful_stop_fill_session(session_key, job_id=job_id)
    if session_key:
        abort_gateway_session(session_key)
    try:
        close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
    except Exception as e:
        print(f"warn: PartyRock tab close on delete for {job_id}: {e}")
    try:
        blocked = block_deleted_job(removed, keep_tombstone=True)
    except TypeError:
        blocked = block_deleted_job(removed)
    except Exception as e:
        print(f"warn: block_deleted_job failed: {e}")
    self._send_json({
        "ok": True,
        "deleted": True,
        "soft": True,
        "blocked_urls": blocked,
    })

def _run_submit_followup(followup) -> None:
    """HTTP owns fill/agent Threads. Store only returns the command."""
    if not followup:
        return
    action = followup.get("action")
    if action == "retry_fill":
        threading.Thread(
            target=run_tailor_then_fill,
            args=(followup["job_id"],),
            kwargs=followup.get("kwargs") or {},
            daemon=True,
        ).start()
        return
    if action == "agent_message":
        threading.Thread(
            target=run_agent_message,
            args=(followup["session_key"], followup["answer"]),
            daemon=True,
        ).start()


def _handle_answer(self, job_id, payload):
    answer = payload.get("answer", "")
    result = submit_job_answer(job_id, answer)
    if isinstance(result, tuple):
        ok, followup = result
    else:
        ok, followup = bool(result), None
    if not ok:
        self._send_json({"error": "not found"}, 404)
        return
    _run_submit_followup(followup)
    self._send_json({"ok": True})

def _handle_approve_command(self, job_id, payload):
    approve = bool(payload.get("approve"))
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        command = job.get("pending_command") or ""
        job.setdefault("qa_log", []).append(
            {
                "question": f"[command approval] {command}",
                "answer": "approved" if approve else "denied",
                "ts": now_iso(),
            }
        )
        job["pending_command"] = None
        job["question"] = None
        job["status"] = "resuming"
        job["updated_at"] = now_iso()
        session_key = job["session_key"]

    def resume_after_command_decision():
        if approve and command:
            binary = command.split()[0]
            # OpenClaw-free: write the allowlist glob straight to the local
            # exec-approvals JSON (approvals_store), no `openclaw approvals`.
            try:
                approvals_store.allowlist_add(f"{binary}*", "job-hunter",
                                              path=EXEC_APPROVALS_FILE)
            except Exception as e:
                print(f"warn: allowlist add failed: {e}")
            _ensure_job_hunter_ask_off()
            message = f"Approved. Run this exact command now: {command}"
        else:
            message = f"Denied: '{command}'. Do not run it. Find a different approach or ask a different question."
        run_agent_message(session_key, message)

    threading.Thread(target=resume_after_command_decision, daemon=True).start()
    self._send_json({"ok": True})

def _handle_cancel(self, job_id):
    """Abort in-flight fill/tailor (or stuck/Ready/CAPTCHA).

    Stops subprocesses, wipes fill claim/profiles, and bumps fill_gen so stale
    pipeline threads cannot clobber the post-cancel status. In Progress / Stuck /
    CAPTCHA → Open (``discovered``); Ready stays ``ready_for_review``.
    """
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        status = job.get("status")
        session_key = job.get("session_key")
        with _running_procs_lock:
            proc = _running_procs.get(session_key) if session_key else None
        proc_alive = proc is not None and proc.poll() is None
        # UI offers Cancel for in-progress, stuck/CAPTCHA, resume_ready, and Ready.
        cancellable = (
            status in IN_PROGRESS_STATUSES | NOTIFY_STATUSES
            | {"resume_ready", "ready_for_review"}
            or proc_alive
        )
        if not cancellable:
            self._send_json(
                {
                    "error": f"job is not running (status={status})",
                    "status": status,
                },
                409,
            )
            return
        origin_status = status
        parked_gen = _bump_job_fill_gen_locked(job)
        _park_job_after_cancel(job, origin_status=origin_status)
        resume_kept = bool(job.get("resume_path"))
    try:
        _reset_fill_hold_caches()
    except Exception:
        pass
    _graceful_stop_fill_session(session_key, job_id=job_id)
    if session_key:
        abort_gateway_session(session_key)
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from browser_launch import wipe_fill_profiles_for_job

        wiped = wipe_fill_profiles_for_job(job_id)
        if wiped.get("removed"):
            print(f"[fill] wiped profiles on cancel for {job_id}: {wiped['removed']}")
    except Exception as e:
        print(f"warn: fill profile wipe on cancel for {job_id}: {e}")
    try:
        clear_fill_activity(job_id)
    except Exception as e:
        print(f"warn: clear_fill_activity on cancel for {job_id}: {e}")
    try:
        close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
    except Exception as e:
        print(f"warn: PartyRock tab close on cancel for {job_id}: {e}")
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        cur = job.get("status")
        # Re-park only if a stale pipeline flipped us back to a live status.
        # Never clobber applied / deleted / a newer Start (fill_gen moved).
        if (
            int(job.get("fill_gen") or 0) == parked_gen
            and cur not in ({"applied", "deleted"} | set(LEGACY_SKIP_STATUSES))
            and (cur in IN_PROGRESS_STATUSES or cur == "cancelled")
        ):
            _park_job_after_cancel(job, origin_status=origin_status)
        out_status = job.get("status")
        out_detail = job.get("status_detail")
        resume_kept = bool(job.get("resume_path")) or resume_kept
    self._send_json(
        {
            "ok": True,
            "status": out_status,
            "status_detail": out_detail,
            "resume_kept": resume_kept,
        }
    )

def _handle_skip(self, job_id, payload=None):
    """Soft-delete a job (Deleted trash) — no Skipped holding pen.

    Optional payload.reason:
      duplicate → merge URLs into winner when possible, delete loser
      contract / easy_apply / not_us / too_senior / dead_link → deleted + reason
      omitted → deleted_reason=user ("Skipped by user")

    Refuses applied / already-deleted so a stale UI cannot clobber them.
    """
    payload = payload or {}
    reason = str(payload.get("reason") or "").strip().lower()
    preferred_dup = str(payload.get("duplicate_of") or "").strip() or None
    deleted_reason, detail = SKIP_REASON_TO_DELETED.get(
        reason, ("user", "Skipped by user from dashboard.")
    )
    unskippable = {"applied", "deleted"} | set(LEGACY_SKIP_STATUSES)
    block_urls = reason != "duplicate"
    merged_into = None
    deleted_id = job_id
    survivor_id = None
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        cur = job.get("status")
        if cur in unskippable:
            self._send_json(
                {
                    "error": f"cannot skip job in terminal status (status={cur})",
                    "status": cur,
                },
                409,
            )
            return
        session_key = job.get("session_key")
        jobs_list = data.get("jobs") or []
        _bump_job_fill_gen_locked(job)

        if reason == "duplicate":
            try:
                from dedup_jobs import fold_urls_into_winner
            except Exception as e:
                print(f"warn: fold_urls_into_winner import failed: {e}")
                fold_urls_into_winner = None  # type: ignore
            pair = _find_duplicate_merge_pair(jobs_list, job, preferred_dup)
            if pair and fold_urls_into_winner is not None:
                winner, loser = pair
                fold_urls_into_winner(winner, loser)
                winner["updated_at"] = now_iso()
                merge_detail = (
                    f"Duplicate of {winner.get('id')}: URLs merged onto winner; "
                    f"loser soft-deleted."
                )
                _bump_job_fill_gen_locked(loser)
                _mark_job_soft_deleted(
                    loser,
                    deleted_reason="duplicate",
                    status_detail=merge_detail,
                    duplicate_of=winner.get("id"),
                )
                # Mirror dedup_jobs.mark_loser_merged for UI "duplicate of X".
                if winner.get("id"):
                    loser["merged_from"] = winner.get("id")

                merged_into = winner.get("id")
                deleted_id = loser.get("id")
                survivor_id = winner.get("id")
                session_key = loser.get("session_key")
                if winner.get("id") == job_id:
                    winner["status_detail"] = (
                        f"Merged duplicate {loser.get('id')} into this job "
                        f"(alternate apply URLs kept)."
                    )
                    detail = winner["status_detail"]
                else:
                    detail = merge_detail
                removed_snap = dict(loser)
                block_urls = False
            else:
                _mark_job_soft_deleted(
                    job,
                    deleted_reason="duplicate",
                    status_detail=detail,
                )
                removed_snap = dict(job)
                block_urls = True
        else:
            _mark_job_soft_deleted(
                job,
                deleted_reason=deleted_reason,
                status_detail=detail,
            )
            removed_snap = dict(job)

    if session_key:
        _graceful_stop_fill_session(session_key, job_id=job_id)
        abort_gateway_session(session_key)
    try:
        close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
    except Exception as e:
        print(f"warn: PartyRock tab close on skip for {job_id}: {e}")
    # Duplicate losers must not tombstone URLs that now live on the winner.
    blocked = []
    if block_urls:
        try:
            blocked = block_deleted_job(removed_snap, keep_tombstone=True)
        except TypeError:
            blocked = block_deleted_job(removed_snap)
        except Exception as e:
            print(f"warn: block_deleted_job on skip for {job_id}: {e}")
    job_removed = deleted_id == job_id
    self._send_json(
        {
            "ok": True,
            "status": "deleted" if job_removed else "discovered",
            "status_detail": detail,
            "deleted_reason": (
                "duplicate" if reason == "duplicate" else deleted_reason
            ),
            "deleted_id": deleted_id,
            "merged_into": merged_into,
            "survivor_id": survivor_id,
            "blocked_urls": blocked,
        }
    )

def _handle_restore(self, job_id):
    """Move a deleted (or legacy skipped/cancelled) job back to discovered."""
    with self._locked_job_row(job_id) as job:
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        cur = job.get("status")
        restorable = {
            "skipped_manual",
            "skipped_duplicate",
            "skipped_contract",
            "skipped_easy_apply",
            "cancelled",
            "deleted",
        }
        if cur not in restorable:
            self._send_json(
                {
                    "error": "only deleted (or legacy skipped/cancelled) jobs can be restored",
                    "status": cur,
                },
                409,
            )
            return
        was_deleted = cur == "deleted" or cur in LEGACY_SKIP_STATUSES
        job["status"] = "discovered"
        job["status_detail"] = "Restored to open from dashboard."
        job["updated_at"] = now_iso()
        if was_deleted or cur == "deleted":
            job.pop("deleted_at", None)
            job.pop("deleted_reason", None)
        job.pop("duplicate_of", None)
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="restored",
                detail=job["status_detail"],
                at=job["updated_at"],
            ),
        )
        job_snapshot = dict(job)
    if was_deleted:
        try:
            unblock_job(job_snapshot)
        except Exception as e:
            print(f"warn: unblock_job on restore for {job_id}: {e}")
    self._send_json({"ok": True, "status": "discovered"})

def _handle_cart(self, job_id):
    """Park an Open job in In Progress (``resume_ready``) without starting fill."""
    try:
        from stats_aggregate import queue_bucket
    except Exception:
        queue_bucket = None  # type: ignore
    busy = {
        "tailoring",
        "navigating",
        "filling",
        "resuming",
        "ready_for_review",
        "blocked_captcha",
        "stuck",
    }
    blocked_buckets = frozenset({"applied", "deleted", "progress", "ready", "stuck"})
    with self._locked_job_row(job_id) as job:
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        cur = str(job.get("status") or "")
        bucket = queue_bucket(cur) if callable(queue_bucket) else ""
        if bucket in blocked_buckets or cur in busy:
            self._send_json(
                {
                    "error": "only Open jobs can move to In Progress",
                    "status": cur,
                },
                409,
            )
            return
        now = now_iso()
        job["status"] = "resume_ready"
        job["status_detail"] = "Saved to In Progress — fill or tailor when ready."
        job["updated_at"] = now
        _bump_job_fill_gen_locked(job)
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="carted",
                detail=job["status_detail"],
                at=now,
            ),
        )
    self._send_json({"ok": True, "status": "resume_ready"})


def _handle_mark_submitted(self, job_id):
    """The agent never clicks Submit - it can't know when a real
    submission happens on the actual external site, so this is purely
    a manual action the user takes after they've actually done it."""
    with self._locked_job_row(job_id) as job:
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        session_key = job.get("session_key")
        applied_at = now_iso()
        job["status"] = "applied"
        job["status_detail"] = "Marked as applied by user from dashboard."
        _bump_job_fill_gen_locked(job)
        job["applied_at"] = applied_at
        job["updated_at"] = applied_at
        # Phase 5: never leave Applied without a mailing address when the
        # resume city → fixture bank can resolve one (same as backfill).
        if not str(job.get("applied_address") or "").strip():
            resolved = resolve_applied_address_for_job(job)
            if resolved:
                job["applied_address"] = resolved
        # Email applied using = contact email parsed from that job's resume.
        stamp_applied_email_if_missing(job)
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="applied",
                detail=job["status_detail"],
                at=job["updated_at"],
            ),
        )
        company, role = job.get("company"), job.get("title")
    # DASH2-006: kill in-flight fill/tailor like Cancel/Delete so Chromium
    # does not keep running after status is already applied.
    _graceful_stop_fill_session(session_key, job_id=job_id)
    if session_key:
        abort_gateway_session(session_key)
    _release_fill_job(job_id)
    try:
        clear_fill_activity(job_id)
    except Exception as e:
        print(f"warn: clear_fill_activity on mark-applied for {job_id}: {e}")
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from fill_pause import stop_native_hud

        stop_native_hud()
    except Exception as e:
        print(f"warn: stop native HUD on mark-applied for {job_id}: {e}")
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from browser_launch import wipe_fill_profiles_for_job

        wiped = wipe_fill_profiles_for_job(job_id)
        if wiped.get("removed"):
            print(
                f"[fill] wiped profiles on mark-applied for {job_id}: {wiped['removed']}"
            )
    except Exception as e:
        print(f"warn: fill profile wipe on mark-applied for {job_id}: {e}")
    if company:
        try:
            cmd = [PYTHON_BIN, str(ROOT / "scripts" / "tracker.py"), "update-status",
                   "--company", company, "--status", "Submitted"]
            if role:
                # Without --role, tracker.py's update-status matches
                # every row for this company - real observed impact:
                # JPMorganChase alone has 12 tracked roles, so marking
                # ONE of them submitted would have silently flipped
                # all 12 rows to "Submitted" in the Excel tracker.
                cmd += ["--role", role]
            subprocess.run(cmd, capture_output=True, timeout=15)
        except Exception as e:
            print(f"warn: failed to update tracker status for {job_id}: {e}")
    # Idempotent cleanup for legacy/manual holds; active tabs for other jobs
    # are tracked separately and left untouched.
    try:
        pr_close = close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
        if pr_close.get("target_id"):
            print(
                f"PartyRock tab for {job_id}: {pr_close.get('reason')} "
                f"target={pr_close.get('target_id')}"
            )
    except Exception as e:
        print(f"warn: PartyRock tab close on mark-applied for {job_id}: {e}")
    self._send_json({"ok": True, "status": "applied"})

def _job_needs_enrich_resolve(job: dict) -> bool:
    """True when apply URL is still LinkedIn/aggregator and worth resolving."""
    try:
        import resolve_apply_urls as rau
    except ImportError:
        return False
    if rau.is_easy_apply_job(job):
        return False
    apply = str(job.get("apply_url") or "").strip()
    if rau.apply_url_is_accepted_hop_destination(apply):
        return False
    if job.get("unresolved_apply_url"):
        return True
    if rau.apply_url_still_linkedin(job):
        return True
    return rau.needs_apply_resolution(job)

def _handle_resolve_apply(self, job_id, payload=None):
    """Resolve company ATS apply URL (LinkedIn session redirect and/or public search).

    High confidence upgrades apply_url (LinkedIn kept on job_url/alts).
    Medium records a candidate without overwriting. Easy Apply / no ATS
    host / Workday-iCIMS / CAPTCHA stay as-is. Default write=True (user
    clicked); pass ``{"write": false}`` for dry-run.
    """
    payload = payload or {}
    if _try_enqueue_job_action(self, "resolve-apply", job_id, payload):
        return
    write = True if "write" not in payload else bool(payload.get("write"))
    try:
        import resolve_apply_urls as rau
    except ImportError as e:
        self._send_json({"error": f"resolver unavailable: {e}"}, 500)
        return
    try:
        out = rau.resolve_job_id(str(job_id), write=write)
    except Exception as e:
        self._send_json({"error": str(e)[:300]}, 500)
        return
    if not isinstance(out, dict):
        self._send_json({"error": "resolver returned nothing"}, 500)
        return
    if not out.get("ok"):
        err = str(out.get("error") or "resolve failed")
        code = 404 if "no job found" in err.lower() else 400
        self._send_json(out, code)
        return
    self._send_json(out)

def _handle_fetch_jd(self, job_id, payload=None):
    """Fetch full JD from apply URL (API/HTML extract; never submit, never CAPTCHA)."""
    payload = payload or {}
    if _try_enqueue_job_action(self, "fetch-jd", job_id, payload):
        return
    force = bool(payload.get("force"))
    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        self._send_json({"error": f"fetch unavailable: {e}"}, 500)
        return
    with self._locked_job(job_id) as (_data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        snap = dict(job)
    fetch_timeout_s = 85
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(bfm.fetch_jd_for_job_record, snap, force=force)
        try:
            out = future.result(timeout=fetch_timeout_s)
        except concurrent.futures.TimeoutError:
            self._send_json(
                {
                    "ok": False,
                    "reason": "timeout",
                    "message": (
                        "Fetch JD timed out — try again or paste the JD manually."
                    ),
                },
                504,
            )
            return
    if out.get("skipped"):
        self._send_json({**out, "job": slim_job_for_list(snap)})
        return
    if not out.get("ok"):
        reason = str(out.get("reason") or "")
        if out.get("stamp_blocked") or reason in (
            "blocked",
            "challenge",
            "captcha",
            "jd_fetch_blocked",
            "jd_fetch_challenge",
        ):
            with self._locked_job(job_id) as (_data, job):
                if job is not None:
                    bfm.stamp_jd_fetch_blocked(job, reason)
                    response_job = slim_job_for_list(job)
                else:
                    response_job = None
            _invalidate_jobs_list_cache()
            payload = {**out, "job": response_job}
            self._send_json(payload, 400)
            return
        code = 404 if reason == "missing job id" else 400
        self._send_json(out, code)
        return
    text = (out.get("text") or "").strip()
    with self._locked_job(job_id) as (_data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        bfm.write_full_description(job_id, text)
        bfm.apply_jd_fields(job, text)
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
        job["updated_at"] = now_iso()
        response_job = slim_job_for_list(job)
        cleaned = sanitize_job_description_for_display(text)
    _invalidate_jobs_list_cache()
    self._send_json({
        "ok": True,
        "method": out.get("method"),
        "chars": out.get("chars"),
        "job_description": cleaned,
        "source": "jd_full.txt",
        "job": response_job,
    })

def _handle_enrich(self, job_id, payload=None):
    """Resolve ATS apply URL if needed, then fetch JD if incomplete."""
    payload = payload or {}
    if _try_enqueue_job_action(self, "enrich", job_id, payload):
        return
    force_jd = bool(payload.get("force"))
    write = True if "write" not in payload else bool(payload.get("write"))
    result: dict = {
        "ok": True,
        "resolved": False,
        "jd_filled": False,
        "resolve_method": None,
        "jd_method": None,
        "error": None,
    }
    with self._locked_job(job_id) as (_data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        snap = dict(job)

    resolve_out: dict | None = None
    if Handler._job_needs_enrich_resolve(snap):
        try:
            import resolve_apply_urls as rau
        except ImportError as e:
            self._send_json({"error": f"resolver unavailable: {e}"}, 500)
            return
        try:
            resolve_out = rau.resolve_job_id(str(job_id), write=write)
        except Exception as e:
            self._send_json({**result, "ok": False, "error": str(e)[:300]}, 500)
            return
        if not isinstance(resolve_out, dict) or not resolve_out.get("ok"):
            err = str((resolve_out or {}).get("error") or "resolve failed")
            code = 404 if "no job found" in err.lower() else 400
            self._send_json({**result, "ok": False, "error": err}, code)
            return
        result["resolve_method"] = resolve_out.get("method") or resolve_out.get("reason")
        conf = str(resolve_out.get("confidence") or "")
        if conf == "high" and resolve_out.get("url"):
            result["resolved"] = True
        elif str(resolve_out.get("reason") or "") not in ("", "not_needed"):
            result["error"] = (
                resolve_out.get("message") or resolve_out.get("reason")
            )
        with self._locked_job(job_id) as (_data, job):
            if job is None:
                self._send_json({"error": "not found"}, 404)
                return
            snap = dict(job)

    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        self._send_json({"error": f"fetch unavailable: {e}"}, 500)
        return

    jd_out: dict | None = None
    if force_jd or bfm.needs_jd(snap):
        fetch_timeout_s = 85
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(bfm.fetch_jd_for_job_record, snap, force=force_jd)
            try:
                jd_out = future.result(timeout=fetch_timeout_s)
            except concurrent.futures.TimeoutError:
                self._send_json(
                    {
                        **result,
                        "ok": False,
                        "error": (
                            "Fetch JD timed out — try again or paste the JD manually."
                        ),
                        "jd_method": "timeout",
                    },
                    504,
                )
                return
        if jd_out.get("skipped"):
            pass
        elif not jd_out.get("ok"):
            reason = str(jd_out.get("reason") or "")
            if reason == "no_upgrade":
                # Stored JD is already as full as extract could get — do not
                # fail Resolve & Fetch just because nothing fuller was found.
                result["jd_method"] = jd_out.get("method") or "no_upgrade"
            else:
                if jd_out.get("stamp_blocked") or reason in (
                    "blocked",
                    "challenge",
                    "captcha",
                    "jd_fetch_blocked",
                    "jd_fetch_challenge",
                ):
                    with self._locked_job(job_id) as (_data, job):
                        if job is not None:
                            bfm.stamp_jd_fetch_blocked(job, reason)
                            result["job"] = slim_job_for_list(job)
                    _invalidate_jobs_list_cache()
                result["jd_method"] = jd_out.get("method") or reason or None
                jd_err = jd_out.get("message") or reason or "fetch failed"
                result["error"] = result["error"] or jd_err
                if not result["resolved"]:
                    code = 404 if reason == "missing job id" else 400
                    self._send_json({**result, **jd_out}, code)
                    return
        else:
            text = (jd_out.get("text") or "").strip()
            with self._locked_job(job_id) as (_data, job):
                if job is None:
                    self._send_json({"error": "not found"}, 404)
                    return
                bfm.write_full_description(job_id, text)
                bfm.apply_jd_fields(job, text)
                job.pop("jd_fetch_status", None)
                job.pop("jd_fetch_reason", None)
                job.pop("jd_fetch_message", None)
                job.pop("jd_fetch_at", None)
                job["updated_at"] = now_iso()
                result["job"] = slim_job_for_list(job)
                result["job_description"] = sanitize_job_description_for_display(text)
                result["source"] = "jd_full.txt"
                result["chars"] = jd_out.get("chars")
            _invalidate_jobs_list_cache()
            result["jd_filled"] = True
            result["jd_method"] = jd_out.get("method")

    if resolve_out:
        for key in (
            "apply_url",
            "confidence",
            "url",
            "apply_resolve_status",
            "apply_resolve_reason",
            "apply_resolve_at",
            "apply_resolve_message",
        ):
            if key in resolve_out:
                result[key] = resolve_out[key]

    if (
        not result["resolved"]
        and not result["jd_filled"]
        and not force_jd
        and not Handler._job_needs_enrich_resolve(snap)
        and not bfm.needs_jd(snap)
    ):
        result["message"] = "Apply URL and JD already look complete."

    self._send_json(result)

def _handle_apply_url_edit(self, job_id, payload):
    try:
        apply_url = _validated_apply_url((payload or {}).get("apply_url"))
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        _apply_manual_apply_url(job, apply_url)
        job["updated_at"] = now_iso()
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="apply_url_edit",
                detail=f"Apply URL set manually: {apply_url[:160]}",
                at=job["updated_at"],
            ),
        )
        response_job = slim_job_for_list(job)
    self._send_json({"ok": True, "job": response_job})

def _handle_jd_edit(self, job_id, payload):
    """Save a user-edited JD to jd_full.txt + jobs.json preview (local only)."""
    try:
        description = _validated_job_description(payload or {})
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        try:
            persist_job_description(job, description)
        except ValueError as e:
            self._send_json({"error": str(e)}, 400)
            return
        except OSError as e:
            self._send_json({"error": str(e)[:300]}, 500)
            return
        job["updated_at"] = now_iso()
        n = len(description)
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="jd_edit",
                detail=f"Job description edited locally ({n} chars)",
                at=job["updated_at"],
            ),
        )
        cleaned = sanitize_job_description_for_display(description)
        response_job = slim_job_for_list(job)
    self._send_json({
        "ok": True,
        "job": response_job,
        "job_description": cleaned,
        "source": "jd_full.txt",
        "chars": len(cleaned),
    })

def _handle_edit_applied(self, job_id, payload):
    try:
        fields = _validated_applied_edit(payload or {})
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    if not fields:
        self._send_json({"error": "no editable fields"}, 400)
        return
    with self._locked_job_row(job_id) as job:
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") != "applied":
            self._send_json({"error": "only applied jobs can be edited here"}, 409)
            return
        if "apply_url" in fields:
            _apply_manual_apply_url(job, fields["apply_url"])
            fields = {k: v for k, v in fields.items() if k != "apply_url"}
        job.update(fields)
        job["updated_at"] = now_iso()
        _append_timeline_locked(
            job,
            _timeline_entry(
                event="applied_edit",
                detail="Applied job details edited by user.",
                at=job["updated_at"],
            ),
        )
        response_job = slim_job_for_list(job)
    self._send_json({"ok": True, "job": response_job})

def _handle_claim_ready_announcement(self, job_id):
    """Grant the spoken 'ready for review' announcement to one client only.

    Every open dashboard tab polls independently and each has its own
    in-page 'already spoken' set, so a single Ready event was announced
    once per client (observed with 11 connected clients). The flag lives
    on the job record, so exactly one client wins the claim regardless of
    how many tabs are open or whether a page was reloaded. ``_patch_job``
    clears it when the job leaves Ready, so a genuinely new Ready event
    is announced again — once.
    """
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") != "ready_for_review":
            self._send_json({"speak": False, "reason": "not ready"})
            return
        if job.get("ready_announced"):
            self._send_json({"speak": False, "reason": "already announced"})
            return
        job["ready_announced"] = True
    self._send_json({"speak": True})

def _handle_resume_upload(self, job_id: str, content_length: int) -> None:
    """Store a user-uploaded resume under resumes/<job_id>/ and set resume_path."""
    ctype = self.headers.get("Content-Type", "")
    if "multipart/form-data" not in ctype.lower():
        self._send_json({"error": "expected multipart/form-data"}, 400)
        return
    if content_length <= 0 or content_length > 25 * 1024 * 1024:
        self._send_json({"error": "invalid or too-large upload"}, 400)
        return
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") in IN_PROGRESS_STATUSES:
            self._send_json(
                {
                    "error": (
                        "resume upload blocked while fill/tailor is in progress "
                        "(UI-007). Cancel the run first."
                    ),
                },
                409,
            )
            return
    try:
        body = self.rfile.read(content_length)
        filename, file_bytes = _parse_multipart_file(body, ctype)
    except Exception as e:
        self._send_json({"error": f"multipart parse failed: {e}"[:200]}, 400)
        return
    if not file_bytes:
        self._send_json({"error": "empty file"}, 400)
        return
    ext = Path(filename or "resume.pdf").suffix.lower()
    if ext not in (".pdf", ".doc", ".docx"):
        self._send_json(
            {"error": "only .pdf / .doc / .docx resumes are accepted"},
            400,
        )
        return
    # Prefer resume.pdf so Start/Retry / View Resume share one path.
    dest_name = "resume.pdf" if ext == ".pdf" else f"uploaded_resume{ext}"
    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    dest = job_dir / dest_name
    dest.write_bytes(file_bytes)
    try:
        rel = str(dest.relative_to(ROOT))
    except ValueError:
        rel = str(dest)
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") in IN_PROGRESS_STATUSES:
            self._send_json(
                {
                    "error": (
                        "resume upload blocked while fill/tailor is in progress "
                        "(UI-007). Cancel the run first."
                    ),
                },
                409,
            )
            return
        job["resume_path"] = rel
        sync_job_resume_on_disk(job)
        stamp_applied_email_if_missing(job)
        job["status_detail"] = f"Resume uploaded ({dest_name})."
        job["updated_at"] = now_iso()
        published = None
        if dest.suffix.lower() == ".pdf":
            published = _publish_resume_by_company(job, dest, data)
    detail = f"Uploaded resume → {rel}"
    if published is not None:
        detail += f"; by_company → {published.name}"
    append_fill_activity(
        job_id,
        event="resume",
        detail=detail,
        persist=True,
    )
    payload = {
        "ok": True,
        "resume_path": rel,
        "filename": dest_name,
        "bytes": len(file_bytes),
    }
    if published is not None:
        payload["resume_by_company_path"] = job.get("resume_by_company_path")
    if dest.suffix.lower() == ".pdf":
        _enqueue_mac_desktop_resume_sync(job_id)
    self._send_json(payload)

def _handle_resume_latex_save(self, job_id: str, payload: dict) -> None:
    """Compile pasted/edited LaTeX, fit to two pages, and set job resume."""
    latex_source = payload.get("latex")
    if not isinstance(latex_source, str):
        self._send_json({"error": "latex must be a string"}, 400)
        return
    if not latex_source.strip():
        self._send_json({"error": "LaTeX source is empty"}, 400)
        return
    if len(latex_source) > RESUME_LATEX_MAX_CHARS:
        self._send_json({"error": "LaTeX source is too large (1 MB max)"}, 413)
        return
    if "\\begin{document}" not in latex_source or "\\end{document}" not in latex_source:
        self._send_json(
            {"error": "LaTeX must include \\begin{document} and \\end{document}"},
            400,
        )
        return
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") in IN_PROGRESS_STATUSES:
            self._send_json(
                {"error": "resume editing is blocked while fill/tailor is running. Cancel first."},
                409,
            )
            return

    job_dir = RESUMES_DIR / job_id
    result = _compile_resume_latex(job_dir, latex_source)
    if not result.get("ok"):
        self._send_json({"error": result.get("error") or "resume compile failed"}, 422)
        return

    resume_pdf = job_dir / "resume.pdf"
    rel = str(resume_pdf.relative_to(ROOT))
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") in IN_PROGRESS_STATUSES:
            self._send_json(
                {
                    "error": (
                        "resume compiled, but the job started running before it could "
                        "be selected. Cancel the run, then save again."
                    )
                },
                409,
            )
            return
        job["resume_path"] = rel
        sync_job_resume_on_disk(job)
        job["status_detail"] = "LaTeX resume fitted, compiled, and saved."
        job["updated_at"] = now_iso()
        published = _publish_resume_by_company(job, resume_pdf, data)
        response_job = slim_job_for_list(job)
    append_fill_activity(
        job_id,
        event="resume",
        detail=f"LaTeX resume fitted and compiled → {rel}",
        persist=True,
    )
    payload = {
        "ok": True,
        "resume_path": rel,
        "resume_on_disk": True,
        "latex": (job_dir / "resume.tex").read_text(encoding="utf-8"),
        "resume_by_company_path": (
            response_job.get("resume_by_company_path") if published is not None else None
        ),
        "job": response_job,
    }
    if result.get("warning"):
        payload["warning"] = result["warning"]
    # Dashboard/by_company (Company_resume_#####) already updated above.
    # Mac Desktop/Resumes: wait for a targeted fast push so Finder shows
    # this compile immediately (no background sweep / listdir lag).
    _sync_mac_desktop_resume_now(job_id)
    self._send_json(payload)

def _handle_resume_clear(self, job_id: str) -> None:
    """Clear job.resume_path (and local resumes/<id> files) for dossier Clear."""
    cleared = []
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        if job.get("status") in IN_PROGRESS_STATUSES:
            self._send_json(
                {
                    "error": (
                        "resume clear blocked while fill/tailor is in progress "
                        "(UI-007). Cancel the run first."
                    ),
                },
                409,
            )
            return
        job["resume_path"] = None
        job["resume_on_disk"] = False
        job.pop("resume_by_company_path", None)
        job["status_detail"] = "Resume cleared."
        job["updated_at"] = now_iso()
    job_dir = RESUMES_DIR / job_id
    for name in (
        "resume.tex",
        "resume.pdf",
        "uploaded_resume.pdf",
        "uploaded_resume.doc",
        "uploaded_resume.docx",
    ):
        p = job_dir / name
        try:
            if p.is_file():
                p.unlink()
                cleared.append(str(p.relative_to(ROOT)))
        except OSError as e:
            print(f"warn: resume clear unlink failed {p}: {e}")
    append_fill_activity(
        job_id,
        event="resume",
        detail="Cleared resume on file" + (f" ({', '.join(cleared)})" if cleared else ""),
    )
    self._send_json({"ok": True, "cleared": cleared})

def _handle_add_job(self, payload):
    url = (payload.get("url") or "").strip()
    if not url or not url.lower().startswith(("http://", "https://")):
        self._send_json({"error": "a valid http(s) url is required"}, 400)
        return
    if is_url_blocked(url):
        self._send_json({
            "error": "this URL was deleted earlier and is blocked from re-adding",
        }, 409)
        return
    with _lock:
        with locked_jobs_for_write() as data:
            norm = normalize_url(url) or url
            for job in data["jobs"]:
                for f in ("apply_url", "job_url"):
                    existing = job.get(f)
                    if not existing:
                        continue
                    if existing == url or (normalize_url(existing) or existing) == norm:
                        self._send_json({"error": "a job with this URL already exists", "id": job["id"]}, 409)
                        return
            slug_base = re.sub(r"[^a-z0-9]+", "-", urlparse(url).netloc.lower()).strip("-") or "manual"
            job_id = f"{slug_base}-{int(time.time())}"
            job = {
                "id": job_id,
                "company": "",
                "title": "",
                "location": "",
                "source": "manual",
                "date_posted": None,
                "job_url": url,
                "apply_url": url,
                "job_description": "",
                "status": "discovered",
                "status_detail": "Added manually via dashboard - fetching job details...",
                "question": None,
                "pending_command": None,
                "session_key": f"agent:job-hunter:job-{job_id}",
                "resume_path": None,
                "created_at": now_iso(),
                "updated_at": now_iso(),
                "qa_log": [],
                "timeline": [],
            }
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event="added",
                    detail=job["status_detail"],
                    at=job["created_at"],
                ),
            )
            data["jobs"].append(job)
    threading.Thread(target=_try_extract_manual_job_details, args=(job_id, url), daemon=True).start()
    self._send_json({"ok": True, "id": job_id})

def _handle_prune(self, payload=None):
    payload = payload if isinstance(payload, dict) else {}
    try:
        reasons = _normalize_prune_reasons(payload.get("reasons"))
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    summary = _run_prune_once({"reasons": reasons}, manual=True)
    self._send_json({"ok": True, **summary, "reasons": reasons})

def _jobs_export_context(self):
    """Shared JD loader + region config for filtered exports."""

    def _jd_text(job: dict) -> str:
        raw, _src = load_raw_job_description(job)
        if not raw:
            return ""
        return sanitize_job_description_for_display(raw)

    def _search_tokens(tokens: list[str], jobs: list[dict]) -> dict[str, list[str]]:
        return search_jobs_jd_tokens(tokens, jobs=jobs)

    regions = tuple(enabled_discovery_regions())
    return _jd_text, _search_tokens, regions

def _matched_jobs_for_export(self, payload):
    filters = payload if isinstance(payload, dict) else {}
    try:
        data = read_jobs()
        job_list = list(data.get("jobs") or [])
    except Exception as e:
        self._send_json({"error": f"read jobs failed: {e}"}, 500)
        return None
    _jd_text, _search_tokens, regions = self._jobs_export_context()
    matched = filter_jobs_for_export(
        job_list,
        filters,
        enabled_regions=regions,
        jd_loader=_jd_text,
        search_jd_tokens=_search_tokens,
        is_aggregator=is_aggregator_url,
    )
    return _jd_text, matched

def _handle_jobs_export_pdf(self, payload):
    """POST /api/jobs/export/pdf — filtered job listing as PDF."""
    ctx = self._matched_jobs_for_export(payload)
    if not ctx:
        return
    _jd_text, matched = ctx
    filters = payload if isinstance(payload, dict) else {}
    try:
        pdf_bytes = build_jobs_export_pdf(
            matched,
            filters=filters,
            jd_loader=_jd_text,
            is_aggregator=is_aggregator_url,
        )
    except Exception as e:
        self._send_json({"error": f"pdf build failed: {e}"}, 500)
        return

    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    filename = f"job-hunter-export-{stamp}.pdf"
    self.send_response(200)
    self.send_header("Content-Type", "application/pdf")
    self.send_header("Content-Length", str(len(pdf_bytes)))
    self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    self.send_header("X-Export-Count", str(len(matched)))
    self.end_headers()
    self.wfile.write(pdf_bytes)

def _handle_jobs_export_xlsx(self, payload):
    """POST /api/jobs/export/xlsx — filtered job listing as Excel."""
    ctx = self._matched_jobs_for_export(payload)
    if not ctx:
        return
    _jd_text, matched = ctx
    filters = payload if isinstance(payload, dict) else {}
    try:
        xlsx_bytes = build_jobs_export_xlsx(
            matched,
            filters=filters,
            jd_loader=_jd_text,
            is_aggregator=is_aggregator_url,
        )
    except Exception as e:
        self._send_json({"error": f"xlsx build failed: {e}"}, 500)
        return

    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    filename = f"job-hunter-export-{stamp}.xlsx"
    self.send_response(200)
    self.send_header(
        "Content-Type",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    self.send_header("Content-Length", str(len(xlsx_bytes)))
    self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    self.send_header("X-Export-Count", str(len(matched)))
    self.end_headers()
    self.wfile.write(xlsx_bytes)

def _handle_empty_deleted(self):
    """Hard-purge visible Deleted rows; keep excessive_yoe until category Empty.

    Silent prune leftovers (management/stale/non-US) are also kept here;
    URL/identity tombstones stay in blocked_urls.
    """
    if _sqlite_empty_deleted():
        slim = _jobs_db_mod.list_deleted_slim_jobs()
        to_purge = [
            j
            for j in slim
            if str(j.get("status") or "").strip().lower() == "deleted"
            and not is_kept_on_empty_deleted(j)
        ]
        blocked_n = _block_purged_deleted_jobs(to_purge)
        purge_ids = {j.get("id") for j in to_purge if j.get("id")}
        purged = _finish_sqlite_purge(purge_ids)
        remaining_deleted = sum(
            1
            for j in slim
            if str(j.get("status") or "").strip().lower() == "deleted"
            and j.get("id") not in purge_ids
        )
        self._send_json(
            {
                "ok": True,
                "purged": purged,
                "blocked_keys": blocked_n,
                "remaining_deleted": remaining_deleted,
                "emptied": remaining_deleted == 0,
            }
        )
        return
    keep = KEEP_ON_BULK_EMPTY_DELETED_REASONS
    with _lock:
        data = read_jobs()
        deleted = [
            j for j in (data.get("jobs") or []) if j.get("status") == "deleted"
        ]
        to_purge = [
            j
            for j in deleted
            if not is_kept_on_empty_deleted(j)
            and _job_deleted_reason_group_key(j) not in keep
        ]
    blocked_n = _block_purged_deleted_jobs(to_purge)
    purge_ids = {j.get("id") for j in to_purge if j.get("id")}
    with _lock:
        with locked_jobs_for_write(allow_purge=True) as data:
            remaining_jobs = []
            purged = 0
            for j in data.get("jobs") or []:
                drop = (
                    j.get("id") in purge_ids
                    if purge_ids
                    else (
                        j.get("status") == "deleted"
                        and not is_kept_on_empty_deleted(j)
                        and _job_deleted_reason_group_key(j) not in keep
                    )
                )
                if drop:
                    purged += 1
                    continue
                remaining_jobs.append(j)
            data["jobs"] = remaining_jobs
            remaining_deleted = sum(
                1 for j in remaining_jobs if j.get("status") == "deleted"
            )
    self._send_json(
        {
            "ok": True,
            "purged": purged,
            "blocked_keys": blocked_n,
            "remaining_deleted": remaining_deleted,
            "emptied": remaining_deleted == 0,
        }
    )

def _handle_empty_deleted_reason(self, payload=None):
    """Hard-purge deleted jobs whose sidebar reason-group matches ``reason``.

    SQLite path deletes by id from the hot status column. It does not
    hydrate every job (that held the dashboard lock, stalled polls, and
    turned the header sync dot yellow) and it does not trust body status
    (quarantine rows are column=deleted, body=discovered, blank reason).
    """
    payload = payload or {}
    reason_raw = payload.get("reason")
    reason = _normalize_deleted_reason_code(
        "" if reason_raw is None else str(reason_raw)
    )

    def _matches(j) -> bool:
        return (
            _job_matches_empty_deleted_reason(j, reason)
            and not is_permanent_prune_tombstone(j)
        )

    if _sqlite_empty_deleted():
        matched = [j for j in _jobs_db_mod.list_deleted_slim_jobs() if _matches(j)]
        blocked_n = _block_purged_deleted_jobs(matched)
        purge_ids = [j.get("id") for j in matched if j.get("id")]
        purged = _finish_sqlite_purge(purge_ids)
        self._send_json(
            {
                "ok": True,
                "purged": purged,
                "reason": reason,
                "blocked_keys": blocked_n,
            }
        )
        return

    with _lock:
        data = read_jobs()
        matched = [j for j in (data.get("jobs") or []) if _matches(j)]
    blocked_n = _block_purged_deleted_jobs(matched)
    purge_ids = {j.get("id") for j in matched if j.get("id")}
    with _lock:
        with locked_jobs_for_write(allow_purge=True) as data:
            before = len(data.get("jobs") or [])
            data["jobs"] = [
                j
                for j in (data.get("jobs") or [])
                if not (
                    (j.get("id") in purge_ids)
                    if purge_ids
                    else _matches(j)
                )
            ]
            purged = before - len(data["jobs"])
    self._send_json(
        {
            "ok": True,
            "purged": purged,
            "reason": reason,
            "blocked_keys": blocked_n,
        }
    )

def _handle_start(self, job_id, payload=None):
    # Unlocked read first - read_jobs() has its own internal file lock
    # for safe reads, no need for the broader in-process _lock here.
    payload = payload or {}
    try:
        test_mode = _parse_test_mode(payload)
    except ValueError as e:
        self._send_json({"error": str(e)}, 400)
        return
    force_partyrock = False
    if "force_partyrock" in payload:
        raw = payload.get("force_partyrock")
        if isinstance(raw, bool):
            force_partyrock = raw
        elif isinstance(raw, (int, float)):
            force_partyrock = bool(raw)
        else:
            force_partyrock = str(raw).strip().lower() not in (
                "0", "false", "no", "off", "",
            )
    resume_only = _parse_resume_only(payload)
    job = self._job(read_jobs(), job_id)
    if job is None:
        self._send_json({"error": "not found"}, 404)
        return
    # Skip PartyRock when resume already on disk (upload or prior tailor),
    # or when Test Mode toggle disables PartyRock — unless Tailor + fill
    # / explicit regenerate forces PartyRock.
    has_resume = resolve_job_resume_file(job) is not None
    # Generate-only forces PartyRock only when there is no PDF yet. An
    # existing resume stays usable; client must send force_partyrock to
    # regenerate (UI confirms first).
    if resume_only and not has_resume:
        force_partyrock = True
    if force_partyrock:
        skip_partyrock = False
    else:
        skip_partyrock = has_resume or (
            bool(test_mode) and _parse_skip_partyrock(payload)
        )
    pr_url = None if skip_partyrock else partyrock_url(test_mode=test_mode)
    pr_mode = (
        "bypassed"
        if skip_partyrock
        else partyrock_mode_label(test_mode=test_mode)
    )
    # Only block re-starting THIS job while it's already running - other
    # jobs and discovery no longer block Start at all. Uses the fast
    # local-only check (no gateway subprocess) so clicking Start →
    # tailoring isn't delayed by an ~15s `openclaw sessions list` round
    # trip. The in-lock status claim below (IN_PROGRESS_STATUSES) is the
    # authoritative double-Start guard, including for gateway agent turns.
    if _session_running_local(job["session_key"]):
        self._send_json({"error": "this job is already running"}, 409)
        return
    with self._locked_job(job_id) as (data, job):
        if job is None:
            self._send_json({"error": "not found"}, 404)
            return
        # Status claim closes the race vs Fast fill (dummy): both paths
        # register _running_procs only after Popen, so a double-click
        # could otherwise start tailor + dummy fill on the same job.
        # Leftover tailoring/navigating after web SIGTERM / failed Play
        # (no live thread or tracked proc) must be reclaimable — otherwise
        # Generate stays on the claim and never writes a new tailor log.
        if job.get("status") in IN_PROGRESS_STATUSES:
            if _fill_pipeline_live(job_id, job.get("session_key")):
                self._send_json({"error": "this job is already running"}, 409)
                return
        # UI-002: refuse second Start on same job while Ready/CAPTCHA hold
        # browser is still live.
        if (
            job.get("status") in _HOLD_BLOCK_STATUSES
            and _fill_hold_browser_active()
        ):
            self._send_json(
                {
                    "error": (
                        "this job is still held for review/CAPTCHA — "
                        "Mark as applied or close the fill browser before "
                        "starting again"
                    ),
                },
                409,
            )
            return
        if not _claim_fill_job(job_id):
            self._send_json({"error": "this job is already running"}, 409)
            return
        try:
            _reset_fill_hold_caches()
        except Exception:
            pass
        # Capture before claiming navigating/tailoring so Test Mode fill
        # can restore stuck / blocked_captcha instead of always discovered.
        prior_restore = _dummy_restore_status(job.get("status") or "discovered")
        if skip_partyrock:
            job["status"] = "navigating"
            sync_job_resume_on_disk(job)
            resume_on_disk = resolve_job_resume_file(job)
            if resume_on_disk is not None:
                display_name = (
                    conventional_resume_filename(job) or "resume on disk"
                )
                job["status_detail"] = (
                    f"{_fill_mode_prefix(test_mode)} PartyRock bypassed "
                    f"(resume on disk: {display_name}) — fill only."
                )
            elif test_mode:
                job["status_detail"] = (
                    "[DUMMY/TEST] PartyRock bypassed (test mode) — "
                    "dummy fixture + PartyRock skipped; starting fast_fill."
                )
            else:
                job["status_detail"] = (
                    f"{_fill_mode_prefix(test_mode)} PartyRock skipped — "
                    "starting fast_fill."
                )
        else:
            job["status"] = "tailoring"
            sync_job_resume_on_disk(job)
            if resume_only:
                job["status_detail"] = (
                    f"Started by user from dashboard. Generate resume only via "
                    f"PartyRock ({pr_mode}): {pr_url} — fill will not start."
                )
            else:
                job["status_detail"] = (
                    f"Started by user from dashboard. Tailoring resume via PartyRock "
                    f"({pr_mode}): {pr_url}"
                )
        fill_run_gen = _bump_job_fill_gen_locked(job)
        job["last_start_options"] = {
            "test_mode": test_mode,
            "skip_partyrock": skip_partyrock,
            "force_partyrock": force_partyrock,
            "resume_only": resume_only,
        }
        job["updated_at"] = now_iso()
        _append_timeline_locked(
            job,
            _timeline_entry(
                event=job["status"],
                detail=job["status_detail"],
                at=job["updated_at"],
            ),
        )
    clear_fill_activity(job_id)
    if not skip_partyrock:
        # Kick Chrome immediately (fire-and-forget). Overlaps JD prep +
        # tailor_resume spawn. url= is safe even on older ensure() signatures.
        _prewarm_openclaw_browser_async(url=pr_url)
    if skip_partyrock:
        start_detail = (
            "Start queued (dummy fixture / PartyRock skipped)."
            if test_mode
            else (
                "Start queued (on-disk resume — PartyRock skipped)."
                if has_resume
                else "Start queued (PartyRock skipped) — straight to fast_fill."
            )
        )
    elif resume_only:
        start_detail = (
            f"Start queued ({pr_mode}) — generate resume only (no fill)."
        )
    else:
        start_detail = (
            f"Start queued ({pr_mode}). "
            f"{'After PartyRock → fast_fill dummy.' if test_mode else 'After PartyRock → fast_fill real.'}"
        )
    append_fill_activity(job_id, event="start", detail=start_detail, persist=True)
    threading.Thread(
        target=run_tailor_then_fill,
        args=(job_id,),
        kwargs={
            "test_mode": test_mode,
            "skip_partyrock": skip_partyrock,
            "force_partyrock": force_partyrock,
            "restore_status": prior_restore,
            "fill_options": payload,
            "fill_run_gen": fill_run_gen,
            "resume_only": resume_only,
            "preclaimed": True,
        },
        daemon=True,
    ).start()
    self._send_json({
        "ok": True,
        "test_mode": test_mode,
        "skip_partyrock": skip_partyrock,
        "force_partyrock": force_partyrock,
        "resume_on_disk": has_resume,
        "resume_only": resume_only,
        "partyrock": not skip_partyrock,
        "partyrock_mode": pr_mode,
        "partyrock_url": pr_url,
        "fill_after_tailor": (
            "none"
            if resume_only
            else (
                "fast_fill_skip_tailor"
                if skip_partyrock
                else ("fast_fill_dummy" if test_mode else "fast_fill_real")
            )
        ),
    })

