"""Applicant Kit HTTP wiring (/kit, /api/kit/*) (LLM-free, local compute, no outbound).

Pages / reads (owner only — guests rejected: payloads name pipeline companies):
GET  /kit                                          page shell (OmniDex satellite theme)
GET  /api/kit/overview                       feature list + presets + headline counts
GET  /api/kit/jobs?q=                        job picker (title / company / location)
GET  /api/kit/checklist?job_id=              job-aware application checklist
GET  /api/kit/salary?job_id=                 negotiation notes from disclosed pay + peers
GET  /api/kit/concentration[?top_n=]         company concentration alerts
GET  /api/kit/presets                        commute / remote preset catalogue
GET  /api/kit/commute?preset=&home=&radius_mi=&limit=
GET  /api/kit/interview-prep?job_id=|title=  question bank from title patterns
GET  /api/kit/cover-letter?job_id=           template outline from JD keywords
GET  /api/kit/saved-searches                 stored searches
GET  /api/kit/saved-searches/check           matches + new since last check (no delivery)

Writes (owner only; only the prefs file ``data/applicant_prefs.json`` is touched):
POST /api/kit/checklist                      {job_id, item, done}
POST /api/kit/keyword-gap                    {resume_text, role?, family?, job_id?}  (compute only)
POST /api/kit/cover-letter                   {job_id} or {title, company, description}
POST /api/kit/saved-searches                 {name, filters:{q,family,seniority,mode,min_salary,city,ats}}
POST /api/kit/saved-searches/ack             {id}
POST /api/kit/saved-searches/delete          {id}

Never reads profile.json / credentials.json / resumes/ / listings/ / logs/, never writes
the job store, never calls a model or the network.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_STORE = None


def get_store():
    """Process-wide prefs store (tests swap it with ``set_store``)."""
    global _STORE
    if _STORE is None:
        import applicant_kit

        _STORE = applicant_kit.PrefsStore()
    return _STORE


def set_store(store) -> None:
    global _STORE
    _STORE = store


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _q1(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs.get(key) or [default])[0].strip()


def _int(qs: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(_q1(qs, key, str(default)))))
    except ValueError:
        return default


def _pool(handler: Any, load_data: Callable[[], dict] | None, scope: str = "active"):
    """(pool, snapshot) or None after sending a 503."""
    import market_stats

    try:
        loader = load_data or market_stats.load_market_data
        snap, pool, _memo = market_stats.cached_entry(scope, loader)
    except Exception as exc:  # noqa: BLE001 - never 500 with a traceback
        handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
        return None
    return pool, snap


def _owner_read(handler: Any) -> bool:
    """True when the request was rejected (response already sent)."""
    return bool(handler._reject_if_unauthenticated() or handler._reject_if_guest())


def _owner_write(handler: Any) -> bool:
    return bool(handler._reject_if_not_owner())


def _bad(handler: Any, msg: str, status: int = 400) -> bool:
    handler._send_json({"ok": False, "error": msg}, status)
    return True


def _need_job(handler: Any, pool: list, job_id: str):
    import applicant_kit

    if not job_id:
        _bad(handler, "job_id required")
        return None
    job = applicant_kit.find_job(pool, job_id)
    if job is None:
        _bad(handler, "job not found", 404)
        return None
    return job


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
    load_data: Callable[[], dict] | None = None,
) -> bool:
    """True when the path was handled (including auth rejects and errors)."""
    if parts == ["kit"]:
        if _owner_read(handler):
            return True
        page = static_dir / "kit.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True
    if len(parts) < 3 or parts[:2] != ["api", "kit"]:
        return False
    route = "/".join(parts[2:])
    known = {
        "overview", "jobs", "checklist", "salary", "concentration", "presets", "commute",
        "interview-prep", "cover-letter", "saved-searches", "saved-searches/check",
    }
    if route not in known:
        return False
    if _owner_read(handler):
        return True
    import applicant_bank
    import applicant_kit

    qs = _qs(parsed)

    if route == "presets":
        handler._send_json({"ok": True, "presets": list(applicant_kit.PRESETS)})
        return True
    if route == "saved-searches":
        handler._send_json({
            "ok": True,
            "searches": get_store().list_searches(),
            "max": applicant_kit.MAX_SAVED_SEARCHES,
            "delivery": "in-app only (stub) — email/push needs Yogesh's approval",
        })
        return True

    got = _pool(handler, load_data)
    if got is None:
        return True
    pool, snap = got

    if route == "overview":
        conc = applicant_kit.concentration_alerts(pool)
        handler._send_json({
            "ok": True,
            "generated_at": snap.get("generated_at"),
            "rows_in_scope": snap.get("rows_in_scope"),
            "presets": [{k: p[k] for k in ("id", "label", "description", "needs_home")} for p in applicant_kit.PRESETS],
            "n_alerts": len(conc["alerts"]),
            "n_warn": sum(1 for a in conc["alerts"] if a["level"] == "warn"),
            "interview_bank_total": sum(len(v[1]) for v in applicant_bank.BANK.values()),
            "n_saved_searches": len(get_store().list_searches()),
            "features": [
                "checklist", "salary", "concentration", "commute", "keyword-gap",
                "interview-prep", "saved-searches", "cover-letter",
            ],
            "source": "local jobs store; LLM-free",
        })
        return True
    if route == "jobs":
        handler._send_json({"ok": True, "jobs": applicant_kit.search_jobs(pool, _q1(qs, "q"), limit=_int(qs, "limit", 20, 1, 100))})
        return True
    if route == "concentration":
        handler._send_json(applicant_kit.concentration_alerts(pool, top_n=_int(qs, "top_n", 10, 1, 50)))
        return True
    if route == "commute":
        radius = _q1(qs, "radius_mi")
        try:
            radius_v = float(radius) if radius else None
        except ValueError:
            return _bad(handler, "radius_mi must be a number")
        res = applicant_kit.apply_preset(
            pool, _q1(qs, "preset", "remote_only"), home=_q1(qs, "home"), radius_mi=radius_v,
            limit=_int(qs, "limit", 50, 1, 200),
        )
        handler._send_json(res, 200 if res.get("ok") else 400)
        return True
    if route == "saved-searches/check":
        rows = applicant_kit.check_saved_searches(get_store().list_searches(), pool)
        handler._send_json({"ok": True, "searches": rows, "generated_at": snap.get("generated_at"),
                            "delivery": "none (stub): results appear here only"})
        return True
    if route == "interview-prep":
        job = None
        job_id = _q1(qs, "job_id")
        if job_id:
            job = _need_job(handler, pool, job_id)
            if job is None:
                return True
        title = (job or {}).get("title") if job else _q1(qs, "title")
        if not str(title or "").strip():
            return _bad(handler, "job_id or title required")
        handler._send_json(applicant_bank.build_prep(
            title, company=str((job or {}).get("company") or ""),
            per_topic=_int(qs, "per_topic", 4, 1, 12), offset=_int(qs, "offset", 0, 0, 1000),
            max_topics=_int(qs, "max_topics", 8, 1, 17),
        ))
        return True

    # remaining routes need a job
    job = _need_job(handler, pool, _q1(qs, "job_id"))
    if job is None:
        return True
    if route == "checklist":
        done = get_store().checklist_done(str(job.get("id")))
        handler._send_json(applicant_kit.build_checklist(job, done))
        return True
    if route == "salary":
        handler._send_json(applicant_kit.salary_notes(job, pool))
        return True
    if route == "cover-letter":
        handler._send_json(applicant_kit.cover_letter_outline(job, max_points=_int(qs, "points", 4, 1, 6)))
        return True
    return False


def try_handle_post(
    handler: Any,
    parts: list[str],
    payload: dict | None,
    *,
    load_data: Callable[[], dict] | None = None,
) -> bool:
    if len(parts) < 3 or parts[:2] != ["api", "kit"]:
        return False
    route = "/".join(parts[2:])
    known = {
        "checklist", "keyword-gap", "cover-letter", "saved-searches", "saved-searches/ack", "saved-searches/delete",
    }
    if route not in known:
        return False
    if _owner_write(handler):
        return True
    import applicant_kit

    body = payload if isinstance(payload, dict) else {}
    store = get_store()

    if route == "saved-searches":
        try:
            row = store.add_search(body.get("name"), body.get("filters") or {})
        except ValueError as exc:
            return _bad(handler, str(exc))
        handler._send_json({"ok": True, "search": row}, 201)
        return True
    if route in ("saved-searches/ack", "saved-searches/delete"):
        sid = str(body.get("id") or "").strip()
        if not sid:
            return _bad(handler, "id required")
        if route.endswith("delete"):
            ok = store.delete_search(sid)
            handler._send_json({"ok": ok, "deleted": ok}, 200 if ok else 404)
        else:
            row = store.ack_search(sid)
            handler._send_json({"ok": row is not None, "search": row}, 200 if row else 404)
        return True

    got = _pool(handler, load_data)
    if got is None:
        return True
    pool, _snap = got

    if route == "keyword-gap":
        text = body.get("resume_text")
        if not isinstance(text, str):
            return _bad(handler, "resume_text (string) required")
        job = None
        jid = str(body.get("job_id") or "").strip()
        if jid:
            job = _need_job(handler, pool, jid)
            if job is None:
                return True
        res = applicant_kit.keyword_gap(
            text, pool, role_query=str(body.get("role") or "")[:120], family=str(body.get("family") or "")[:60],
            job=job, limit=int(body.get("limit") or 25) if str(body.get("limit") or "25").isdigit() else 25,
        )
        handler._send_json(res, 200 if res.get("ok") else 400)
        return True
    if route == "cover-letter":
        jid = str(body.get("job_id") or "").strip()
        if jid:
            job = _need_job(handler, pool, jid)
            if job is None:
                return True
        else:
            title = str(body.get("title") or "").strip()
            if not title:
                return _bad(handler, "job_id or title required")
            job = {
                "title": title[:200], "company": str(body.get("company") or "")[:200],
                "job_description": str(body.get("description") or "")[:60_000],
            }
        handler._send_json(applicant_kit.cover_letter_outline(job))
        return True
    if route == "checklist":
        job = _need_job(handler, pool, str(body.get("job_id") or "").strip())
        if job is None:
            return True
        item = str(body.get("item") or "")
        cl = applicant_kit.build_checklist(job)
        try:
            store.set_checklist_item(str(job.get("id")), item, bool(body.get("done", True)), [i["id"] for i in cl["items"]])
        except ValueError as exc:
            return _bad(handler, str(exc))
        handler._send_json(applicant_kit.build_checklist(job, store.checklist_done(str(job.get("id")))))
        return True
    return False
