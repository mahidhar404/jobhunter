"""Applicant satellite pages + read-only JSON (LLM-free, no writes).

GET /applicant/checklist | /applications/checklist   pipeline checklist page
GET /applicant/prep                                  interview prep page
GET /applicant/gap                                   resume keyword gap page
GET /api/applicant/checklist[?scope=&limit=&refresh=1]   jobs.db pipeline steps (application_checklist)
GET /api/applicant/prep?title=                       title-pattern prep questions (applicant_tools)
GET /api/applicant/gap?title=                        fixture-skill gap vs title (applicant_tools; dummy skills only)
GET /applicant/funnel                                 application funnel panel (queue + checklist)
GET /api/applicant/funnel[?refresh=1&since=]          turbo funnel JSON (application_funnel; owner, not guest)
GET /api/applicant/holidays[?year=]                   observed US federal holidays (follow_up_plan; guest OK)
GET /api/applicant/follow-up-plan?applied_on=&now=   business-day checkpoints (follow_up_plan; guest OK)
GET /api/applicant/follow-up-plan.ics?applied_on=    text/calendar of those checkpoints (no send; guest OK)

NOTE (restored 2026-10-30 ~01:55): an overlapping peer ("applicant kit" lead) briefly overwrote
this file with a different surface; it now lives in ``http_kit.py`` (``/kit``, ``/api/kit/*``).
This file is back to the checklist/prep/gap contract used by ``test_satellite_nav.py`` and
``test_application_checklist.py`` and by ``server.py`` (``read_jobs=`` kwarg).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_PAGES = {
    ("applicant", "checklist"): "applicant_checklist.html",
    ("applications", "checklist"): "applicant_checklist.html",
    ("applicant", "prep"): "applicant_prep.html",
    ("applicant", "gap"): "applicant_gap.html",
    ("applicant", "funnel"): "applicant_funnel.html",
    ("prep",): "applicant_prep.html",
}


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _q1(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs.get(key) or [default])[0].strip()


def _send_calendar(handler: Any, text: str, filename: str) -> None:
    """Attachment download. Falls back to JSON when the handler has no socket."""
    raw = text.encode("utf-8")
    safe = filename if filename.endswith(".ics") else "follow-ups.ics"
    wfile = getattr(handler, "wfile", None)
    if wfile is not None and callable(getattr(handler, "send_response", None)):
        handler.send_response(200)
        flush = getattr(handler, "_flush_session_cookie_header", None)
        if callable(flush):
            flush()
        handler.send_header("Content-Type", "text/calendar; charset=utf-8")
        handler.send_header("Content-Disposition", f'attachment; filename="{safe}"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        wfile.write(raw)
        return
    send = getattr(handler, "_send_calendar", None)
    if callable(send):
        send(raw, safe, 200)
        return
    handler._send_json(
        {"ok": True, "llm_free": True, "content_type": "text/calendar", "filename": safe, "ics": text}
    )


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
    read_jobs: Callable[[], dict] | None = None,
) -> bool:
    """True when the path was handled (including auth rejects)."""
    page = _PAGES.get(tuple(parts))
    if page is not None:
        if handler._reject_if_unauthenticated():
            return True
        path = static_dir / page
        if path.is_file():
            handler._send_file(path, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts in (["api", "applicant", "prep", "tracks"], ["api", "prep", "tracks"]):
        if handler._reject_if_unauthenticated():
            return True
        import interview_prep as ip
        handler._send_json({"ok": True, "tracks": ip.list_tracks(), "llm_free": True})
        return True

    if parts == ["api", "applicant", "holidays"]:
        if handler._reject_if_unauthenticated():
            return True
        import follow_up_plan as fp

        qs = _qs(parsed)
        raw_year = _q1(qs, "year", str(date.today().year))
        try:
            year = int(raw_year)
        except ValueError:
            handler._send_json({"ok": False, "error": "year must be an integer"}, 400)
            return True
        try:
            handler._send_json(fp.build_holidays_payload(year))
        except ValueError as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if parts == ["api", "applicant", "follow-up-plan"]:
        if handler._reject_if_unauthenticated():
            return True
        import follow_up_plan as fp

        qs = _qs(parsed)
        applied_on = _q1(qs, "applied_on")
        if not applied_on:
            handler._send_json({"ok": False, "error": "applied_on is required (YYYY-MM-DD)"}, 400)
            return True
        now = _q1(qs, "now") or None
        try:
            handler._send_json(fp.plan_follow_ups(applied_on, now=now))
        except (ValueError, TypeError) as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
        return True

    if parts == ["api", "applicant", "follow-up-plan.ics"]:
        if handler._reject_if_unauthenticated():
            return True
        import follow_up_ics as fui

        qs = _qs(parsed)
        applied_on = _q1(qs, "applied_on")
        if not applied_on:
            handler._send_json({"ok": False, "error": "applied_on is required (YYYY-MM-DD)"}, 400)
            return True
        now = _q1(qs, "now") or None
        try:
            body = fui.ics_for_applied(
                applied_on,
                now=now,
                company=_q1(qs, "company"),
                title=_q1(qs, "title"),
            )
        except (ValueError, TypeError) as exc:
            handler._send_json({"ok": False, "error": str(exc)}, 400)
            return True
        _send_calendar(handler, body, fui.ics_filename(applied_on[:10]))
        return True

    is_applicant_api = len(parts) == 3 and parts[:2] == ["api", "applicant"] and parts[2] in (
        "checklist",
        "prep",
        "gap",
        "funnel",
    )
    is_prep_api = parts == ["api", "prep"]

    if is_applicant_api or is_prep_api:
        if handler._reject_if_unauthenticated():
            return True
        qs = _qs(parsed)
        route = "prep" if is_prep_api else parts[2]
        if route == "checklist":
            guest_gate = getattr(handler, "_reject_if_guest", None)
            if callable(guest_gate) and guest_gate():
                return True
            import application_checklist as ac

            try:
                limit = int(_q1(qs, "limit", "400"))
            except ValueError:
                limit = 400
            force = _q1(qs, "refresh") in ("1", "true", "yes")
            payload = ac.cached_payload(
                scope=_q1(qs, "scope", "pipeline") or "pipeline",
                limit=limit,
                force=force,
                read_jobs=read_jobs,
            )
            handler._send_json(payload, 200 if payload.get("ok") else 503)
            return True
        if route == "funnel":
            guest_gate = getattr(handler, "_reject_if_guest", None)
            if callable(guest_gate) and guest_gate():
                return True
            import application_funnel as af

            force = _q1(qs, "refresh") in ("1", "true", "yes")
            since_txt = _q1(qs, "since")
            since_rev: int | None = None
            if since_txt:
                try:
                    since_rev = int(since_txt)
                except ValueError:
                    handler._send_json({"ok": False, "error": "since must be an integer"}, 400)
                    return True
            payload = af.cached_payload(force=force, read_jobs=read_jobs, since=since_rev)
            handler._send_json(payload, 200 if payload.get("ok") else 503)
            return True
        import applicant_tools as at

        title = _q1(qs, "title")
        if route == "prep":
            job_id = _q1(qs, "job_id")
            if not title and job_id and callable(read_jobs):
                try:
                    jobs_data = read_jobs()
                    job_list = jobs_data.get("jobs", []) if isinstance(jobs_data, dict) else (jobs_data or [])
                    for j in job_list:
                        if str(j.get("id")) == job_id:
                            title = j.get("title", "")
                            break
                except Exception:
                    pass
            track = _q1(qs, "track") or None
            category = _q1(qs, "category") or None
            difficulty = _q1(qs, "difficulty") or None
            query = _q1(qs, "q") or None
            payload = at.prep_payload(
                title=title,
                track_override=track,
                category=category,
                difficulty=difficulty,
                query=query,
            )
            handler._send_json(payload)
        else:
            handler._send_json(at.gap_payload(title=title))
        return True
    return False
