"""GET /api/jobs/search and per-job GET routes. No fcntl.

Stamp list stays in http_jobs.py (never opens jd_full.txt). This module
serves JD search and per-job payloads. URL contracts:
GET  /api/jobs/search?q=&timeout=&limit=
GET  /api/jobs/<id>
GET  /api/jobs/<id>/description
GET  /api/jobs/<id>/copy-kit?test_mode=
GET  /api/jobs/<id>/resume-latex
GET  /api/jobs/<id>/activity
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs


def try_handle_get(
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
) -> bool:
    """True when this path was handled (including auth rejects)."""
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
        try:
            limit = int((qs.get("limit") or ["8000"])[0])
        except (TypeError, ValueError):
            limit = 8000
        try:
            job_list = read_job_list()
        except Exception:
            job_list = []
        t0 = time.monotonic()
        hits = search_jobs(tokens, jobs=job_list, timeout_s=timeout_s, limit=limit)
        handler._send_json(
            {
                "q": raw_q,
                "hits": hits,
                "ms": int((time.monotonic() - t0) * 1000),
            }
        )
        return True
    if len(parts) == 4 and parts[0:2] == ["api", "jobs"] and parts[3] == "description":
        raw, source = fetch_description(parts[2])
        if raw is None:
            handler._send_json({"error": "not found"}, 404)
            return True
        cleaned = sanitize_description(raw)
        handler._send_json(
            {
                "id": parts[2],
                "job_description": cleaned,
                "source": source,
                "chars": len(cleaned),
            }
        )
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
