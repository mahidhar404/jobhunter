"""Worker-side JD / resolve / enrich. Never imported by web at module load.

No CAPTCHA solve. No submit. No profile/credentials reads.
"""

from __future__ import annotations

import html
import re
import sys
from contextlib import contextmanager
from typing import Any, Iterator

from jobhunter.platform.paths import repo_root

_ROOT = repo_root()
_SCRIPTS = _ROOT / "scripts"
_DASH = _ROOT / "dashboard"
for _p in (_SCRIPTS, _DASH):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _safe_jd_text(text: str) -> str:
    if not text:
        return ""
    out = html.unescape(str(text))
    if "<" in out and ">" in out:
        out = re.sub(r"<[^>]+>", "", out)
    return out.strip()


def _slim(job: dict[str, Any]) -> dict[str, Any]:
    try:
        from jobs_list import slim_job_for_list

        return slim_job_for_list(job)
    except Exception:
        skip = {"job_description", "timeline", "qa_log"}
        return {k: v for k, v in job.items() if k not in skip}


def _use_sqlite() -> bool:
    try:
        from jobs_lock import use_jobs_db
    except Exception:
        return False
    try:
        return bool(use_jobs_db())
    except Exception:
        return False


def _read_job(job_id: str) -> dict[str, Any] | None:
    """One job. SQLite reads that row; JSON mode still scans the file."""
    jid = str(job_id or "").strip()
    if not jid:
        return None
    if _use_sqlite():
        import jobs_db

        try:
            job = jobs_db.get_job(jid, readonly=True)
        except Exception:
            job = None
        return dict(job) if isinstance(job, dict) else None
    from jobs_lock import locked_jobs_for_read

    with locked_jobs_for_read() as data:
        for job in data.get("jobs") or []:
            if str(job.get("id") or "") == jid:
                return dict(job)
    return None


@contextmanager
def _locked_one(job_id: str) -> Iterator[dict[str, Any] | None]:
    """In-place mutate one job. SQLite upserts that row; no full-store hydrate."""
    jid = str(job_id or "").strip()
    if _use_sqlite():
        from jobs_lock import locked_job_for_write

        with locked_job_for_write(jid) as job:
            yield job if isinstance(job, dict) else None
        return
    from jobs_lock import locked_jobs_for_write

    with locked_jobs_for_write() as data:
        job = next(
            (
                j
                for j in (data.get("jobs") or [])
                if isinstance(j, dict) and str(j.get("id") or "") == jid
            ),
            None,
        )
        yield job


def _write_jd_to_job(job_id: str, text: str) -> dict[str, Any] | None:
    """Persist jd_full + stamps. Returns slim job or None if missing."""
    from datetime import datetime, timezone

    import backfill_missing_jds as bfm

    cleaned = (text or "").strip()
    if not cleaned:
        return None
    with _locked_one(job_id) as job:
        if not isinstance(job, dict):
            return None
        bfm.write_full_description(job_id, cleaned)
        bfm.apply_jd_fields(job, cleaned)
        job.pop("jd_fetch_status", None)
        job.pop("jd_fetch_reason", None)
        job.pop("jd_fetch_message", None)
        job.pop("jd_fetch_at", None)
        job["updated_at"] = datetime.now(timezone.utc).isoformat()
        return _slim(job)


def _note_resolve_wall(body: dict | None) -> None:
    """Back off the host that walled us. Other sites keep moving."""
    if not isinstance(body, dict):
        return
    try:
        from jobhunter.apply_resolve_drain import maybe_note_wall_from_result

        maybe_note_wall_from_result(body)
    except Exception:
        pass


def _jd_text_is_complete(text: str) -> bool:
    """True when the HTTP body already has a usable JD — do not fetch again."""
    cleaned = (text or "").strip()
    if len(cleaned) < 200:
        return False
    try:
        from jd_quality import classify_jd_text

        kind = classify_jd_text(cleaned)
        if kind in ("blocked", "template", "challenge", "captcha"):
            return False
        if kind == "ok":
            return True
    except Exception:
        pass
    return len(cleaned) >= 800


def _wall_host_from_job(job: dict | None) -> str:
    from urllib.parse import urlparse

    if not isinstance(job, dict):
        return ""
    for key in ("apply_url", "job_url", "source_url"):
        host = (urlparse(str(job.get(key) or "")).hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            return host
    return ""


_EASY_APPLY_STATUS_DETAIL = "Easy Apply — kept in Open."


def _prune_easy_apply_job(
    job_id: str,
    *,
    message: str | None = None,
) -> dict[str, Any] | None:
    """Tag Easy Apply and keep the row Open. Does not delete or block the URL."""
    from datetime import datetime, timezone

    detail = (message or "").strip() or _EASY_APPLY_STATUS_DETAIL
    if len(detail) > 500:
        detail = detail[:499] + "…"
    snap: dict[str, Any] | None = None
    with _locked_one(job_id) as job:
        if not isinstance(job, dict):
            return None
        now = datetime.now(timezone.utc).isoformat()
        status = str(job.get("status") or "").strip().lower()
        if status == "deleted" and str(job.get("deleted_reason") or "") == "easy_apply":
            job["status"] = "discovered"
            job.pop("deleted_reason", None)
            job.pop("deleted_at", None)
        elif status in ("", "open", "new", "pending"):
            job["status"] = "discovered"
        job["easy_apply"] = True
        job["apply_kind"] = "easy_apply"
        job["apply_resolve_status"] = "easy_apply"
        job["apply_resolve_reason"] = "easy_apply"
        job["apply_resolve_at"] = now
        job["apply_resolve_message"] = detail[:200]
        job["updated_at"] = now
        job.pop("unresolved_apply_url", None)
        snap = dict(job)
    return _slim(snap) if snap else None


def _soft_delete_discovered(
    job_id: str,
    *,
    reason: str,
    message: str | None = None,
    closed_posting_label: str | None = None,
) -> dict[str, Any] | None:
    """Soft-delete an Open job after ingest or a drip found a prune condition."""
    from datetime import datetime, timezone

    code = str(reason or "").strip() or "closed_posting"
    detail = (message or "").strip() or f"Pruned after drip ({code})."
    if len(detail) > 500:
        detail = detail[:499] + "…"
    snap: dict[str, Any] | None = None
    with _locked_one(job_id) as job:
        if not isinstance(job, dict):
            return None
        if str(job.get("status") or "").strip().lower() not in ("discovered", "", "open", "new", "pending"):
            return _slim(job)
        now = datetime.now(timezone.utc).isoformat()
        job["status"] = "deleted"
        job["deleted_reason"] = code
        job["deleted_at"] = now
        job["updated_at"] = now
        job["status_detail"] = detail
        job.pop("unresolved_apply_url", None)
        job.pop("linkedin_auto_enrich_pending", None)
        if code == "easy_apply":
            # Caller should use _prune_easy_apply_job. Never tombstone.
            job["status"] = "discovered"
            job.pop("deleted_reason", None)
            job.pop("deleted_at", None)
            job["easy_apply"] = True
            job["apply_kind"] = "easy_apply"
            job["apply_resolve_status"] = "easy_apply"
            job["apply_resolve_reason"] = "easy_apply"
            job["apply_resolve_at"] = now
            job["apply_resolve_message"] = detail[:200]
            snap = dict(job)
            return _slim(snap)
        elif code == "closed_posting":
            job["closed_posting"] = True
            if closed_posting_label:
                job["closed_posting_label"] = str(closed_posting_label).strip()[:60]
            job["apply_resolve_status"] = "closed_posting"
            job["apply_resolve_reason"] = "closed_posting"
            job["apply_resolve_at"] = now
            job["apply_resolve_message"] = detail[:200]
            job["jd_incomplete"] = False
        snap = dict(job)
    if snap is not None:
        try:
            from blocked_urls import block_deleted_job

            block_deleted_job(snap, keep_tombstone=True)
        except Exception:
            pass
    return _slim(snap) if snap else None


def _apply_drip_prune(job_id: str, result: dict[str, Any]) -> dict[str, Any]:
    """After the drip has new URL/JD, prune if a condition now matches."""
    if not isinstance(result, dict) or result.get("pruned"):
        return result
    try:
        from jobhunter.apply_resolve_drain import prune_reason_after_drip
    except Exception:
        return result
    snap = _read_job(job_id)
    if not isinstance(snap, dict):
        return result
    reason = prune_reason_after_drip(snap, result)
    if not reason:
        return result
    msg = str(result.get("message") or "").strip() or None
    pruned = _soft_delete_discovered(job_id, reason=reason, message=msg)
    return {
        **result,
        "ok": True,
        "pruned": True,
        "deleted_reason": reason,
        "reason": reason,
        "job": pruned,
    }


def _persist_linkedin_listing(job_id: str, listing: dict[str, Any]) -> dict[str, Any] | None:
    """Write apply URL + JD from a LinkedIn listing extract. No ATS crawl."""
    out_job = None
    apply_url = str(listing.get("apply_url") or "").strip()
    if apply_url and str(listing.get("confidence") or "") == "high":
        try:
            import resolve_apply_urls as rau

            scored = {
                "confidence": "high",
                "url": apply_url,
                "reason": listing.get("reason") or "linkedin_apply_href",
                "method": listing.get("method")
                or listing.get("jd_method")
                or "linkedin_listing",
                "score": listing.get("score") or 1.0,
                "captcha": False,
            }
            for key in ("date_posted", "date_posted_fallback", "date_posted_source"):
                if listing.get(key):
                    scored[key] = listing[key]
            out_job = rau.persist_job_resolution(job_id, scored)
        except Exception:
            out_job = None
        if isinstance(out_job, dict):
            out_job = _slim(out_job)
    text = str(listing.get("jd_text") or "").strip()
    if text:
        written = _write_jd_to_job(job_id, text)
        if written is not None:
            out_job = written
    return out_job


def _persist_adzuna_listing(job_id: str, listing: dict[str, Any]) -> dict[str, Any] | None:
    """Write ATS URL and/or listing JD from Adzuna extract. No public SERP."""
    out_job = None
    apply_url = str(listing.get("apply_url") or "").strip()
    conf = str(listing.get("confidence") or "").strip().lower()
    try:
        import resolve_apply_urls as rau
    except ImportError:
        rau = None  # type: ignore[assignment]
    if rau is not None and apply_url and conf in ("high", "medium"):
        scored = {
            "confidence": conf,
            "url": apply_url,
            "reason": listing.get("reason") or "board_unwrap",
            "method": listing.get("method")
            or listing.get("jd_method")
            or "adzuna_listing",
            "score": listing.get("score") or (1.0 if conf == "high" else 0.5),
            "captcha": False,
        }
        try:
            out_job = rau.persist_job_resolution(job_id, scored)
        except Exception:
            out_job = None
        if isinstance(out_job, dict):
            out_job = _slim(out_job)
    elif str(listing.get("reason") or "").strip() == "tracker_backed_off":
        # Leave the earlier challenge stamp. This pass only tried ATS/careers.
        out_job = None
    elif rau is not None and not apply_url:
        # Do not relabel a WAF/bot-check hop as no_ats_host. "no ATS found"
        # is only for a real miss — an Apply href that exists is not that.
        listing_reason = str(listing.get("reason") or "").strip()
        if listing_reason in ("challenge", "blocked_captcha", "site_blocked"):
            reason = listing_reason
        elif listing_reason == "captcha":
            reason = "blocked_captcha"
        else:
            reason = "no_ats_host"
        scored = {
            "confidence": "low",
            "url": None,
            "reason": reason,
            "message": listing.get("message")
            or (
                "Bot check / challenge page — stopped (never solve CAPTCHA)."
                if reason == "challenge"
                else "No company/ATS apply URL on Adzuna — kept listing JD."
            ),
            "score": 0.0,
            "captcha": reason in ("blocked_captcha", "challenge"),
        }
        try:
            out_job = rau.persist_job_resolution(job_id, scored)
        except Exception:
            out_job = None
        if isinstance(out_job, dict):
            out_job = _slim(out_job)
    text = str(listing.get("jd_text") or "").strip()
    if text:
        written = _write_jd_to_job(job_id, text)
        if written is not None:
            out_job = written
    return out_job


def _json_board_url_from(*blobs: dict | None) -> str | None:
    """First Greenhouse/Lever/Ashby posting URL on a listing or job record."""
    try:
        from extract_job_posting import is_json_board_job_url
    except ImportError:
        return None
    for blob in blobs:
        if not isinstance(blob, dict):
            continue
        for key in ("apply_url", "url", "job_url", "source_url"):
            u = str(blob.get(key) or "").strip()
            if u and is_json_board_job_url(u):
                return u
        for u in blob.get("alternate_urls") or []:
            s = str(u or "").strip()
            if s and is_json_board_job_url(s):
                return s
    return None


def job_needs_enrich_resolve(job: dict) -> bool:
    try:
        import resolve_apply_urls as rau
    except ImportError:
        return False
    if rau.is_easy_apply_job(job):
        return False
    if job.get("unresolved_apply_url"):
        return True
    if rau.apply_url_still_linkedin(job):
        return True
    return bool(rau.needs_apply_resolution(job))


def run_resolve(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    write = True if "write" not in payload else bool(payload.get("write"))
    try:
        import resolve_apply_urls as rau
    except ImportError as e:
        return 500, {"error": f"resolver unavailable: {e}"}
    try:
        out = rau.resolve_job_id(str(job_id), write=write)
    except Exception as e:
        return 500, {"error": str(e)[:300]}
    if not isinstance(out, dict):
        return 500, {"error": "resolver returned nothing"}
    if not out.get("ok"):
        err = str(out.get("error") or "resolve failed")
        code = 404 if "no job found" in err.lower() else 400
        _note_resolve_wall(out)
        return code, out
    _note_resolve_wall(out)
    return 200, out


def run_fetch_jd(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    force = bool(payload.get("force"))
    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        return 500, {"error": f"fetch unavailable: {e}"}
    snap = _read_job(job_id)
    if snap is None:
        return 404, {"error": "not found"}
    try:
        out = bfm.fetch_jd_for_job_record(snap, force=force)
    except Exception as e:
        return 500, {"ok": False, "error": str(e)[:300]}
    if out.get("skipped"):
        return 200, {**out, "job": _slim(snap)}
    if not out.get("ok"):
        reason = str(out.get("reason") or "")
        if reason == "closed":
            pruned = _soft_delete_discovered(
                job_id,
                reason="closed_posting",
                message=str(
                    out.get("message") or "Posting appears closed (404/410)."
                ),
            )
            return 200, {
                **out,
                "ok": True,
                "pruned": True,
                "deleted_reason": "closed_posting",
                "reason": "closed",
                "job": pruned,
            }
        stamp_kind = out.get("stamp_quality") or (
            "blocked"
            if out.get("stamp_blocked")
            or reason
            in (
                "blocked",
                "challenge",
                "captcha",
                "jd_fetch_blocked",
                "jd_fetch_challenge",
            )
            else None
        )
        if stamp_kind:
            with _locked_one(job_id) as job:
                if isinstance(job, dict):
                    bfm.stamp_jd_quality(job, str(stamp_kind), reason=reason)
                    response_job = _slim(job)
                else:
                    response_job = None
            return 400, {**out, "job": response_job}
        code = 404 if reason == "missing job id" else 400
        return code, out
    text = (out.get("text") or "").strip()
    response_job = _write_jd_to_job(job_id, text)
    if response_job is None:
        return 404, {"error": "not found"}
    return 200, {
        "ok": True,
        "method": out.get("method"),
        "chars": out.get("chars"),
        "job_description": _safe_jd_text(text),
        "source": "jd_full.txt",
        "job": response_job,
    }


def run_enrich(job_id: str, payload: dict | None = None) -> tuple[int, dict[str, Any]]:
    payload = payload or {}
    force_jd = bool(payload.get("force"))
    write = True if "write" not in payload else bool(payload.get("write"))
    result: dict[str, Any] = {
        "ok": True,
        "resolved": False,
        "jd_filled": False,
        "resolve_method": None,
        "jd_method": None,
        "error": None,
    }
    snap = _read_job(job_id)
    if snap is None:
        return 404, {"error": "not found"}

    allow_browser = payload.get("allow_browser", True)
    allow_browser = True if allow_browser is None else bool(allow_browser)
    wall_host = _wall_host_from_job(snap)
    if wall_host:
        result["wall_host"] = wall_host

    if not force_jd:
        try:
            import backfill_missing_jds as bfm_early

            jd_needed = bool(bfm_early.needs_jd(snap))
        except Exception:
            jd_needed = True
        if not jd_needed and not job_needs_enrich_resolve(snap):
            result["message"] = "Apply URL and JD already look complete."
            return 200, result

    listing: dict[str, Any] | None = None
    skip_resolve = False
    skip_jd = False
    adzuna_listing_tried = False
    try:
        from linkedin_resolve_apply import extract_linkedin_listing, job_linkedin_url

        li_url = job_linkedin_url(snap)
    except ImportError:
        li_url = None
    if li_url:
        try:
            # CDP when LINKEDIN_ALLOW_CDP=1 or live ChromeLinkedInResolve has li_at.
            listing = extract_linkedin_listing(
                li_url, allow_cdp=None if allow_browser else False, follow_ats=False
            )
        except Exception:
            listing = None
    else:
        # Adzuna: HTML-first listing extract (JD + Apply href / redirects).
        # Playwright click-through is last resort inside extract_adzuna_listing.
        try:
            from adzuna_auto_enrich import (
                extract_adzuna_listing,
                is_adzuna_job,
                job_adzuna_url,
            )
        except ImportError:
            extract_adzuna_listing = None  # type: ignore[assignment]
            is_adzuna_job = None  # type: ignore[assignment]
            job_adzuna_url = None  # type: ignore[assignment]
        if (
            extract_adzuna_listing is not None
            and is_adzuna_job is not None
            and is_adzuna_job(snap)
            and job_adzuna_url(snap)
        ):
            adzuna_listing_tried = True
            try:
                skip_tracker = bool(payload.get("skip_tracker"))
                if not skip_tracker:
                    try:
                        from jobhunter.apply_resolve_drain import (
                            adzuna_tracker_backed_off,
                        )

                        skip_tracker = adzuna_tracker_backed_off(snap)
                    except Exception:
                        skip_tracker = False
                # Playwright is last resort after HTML+HTTP miss, and only
                # when the tracker host is not already backed off.
                listing = extract_adzuna_listing(
                    snap,
                    allow_playwright=bool(allow_browser) and not skip_tracker,
                    skip_tracker=skip_tracker,
                )
            except Exception:
                listing = None
    if listing and adzuna_listing_tried:
        if listing.get("captcha") or listing.get("reason") == "blocked_captcha":
            msg = listing.get("message") or "CAPTCHA / bot check — stopped (never solve)."
            wall = {
                **result,
                "ok": False,
                "error": msg,
                "reason": "blocked_captcha",
                "captcha": True,
            }
            _note_resolve_wall(wall)
            return 400, wall
        listing_reason = str(listing.get("reason") or "")
        hop_wall = str(listing.get("wall_host") or "").strip()
        if hop_wall:
            # Wall the hop that actually blocked (Appcast, /land/ad/), not
            # every Adzuna listing that shared the attempt.
            result["wall_host"] = hop_wall
        if listing_reason == "tracker_backed_off":
            jd_text = str(listing.get("jd_text") or "").strip()
            if jd_text:
                written = _write_jd_to_job(job_id, jd_text)
                if written is not None:
                    result["job"] = written
                    result["jd_filled"] = True
                    result["jd_method"] = listing.get("jd_method")
            return 200, {
                **result,
                "ok": True,
                "resolved": False,
                "reason": "tracker_backed_off",
                "message": listing.get("message"),
            }
        if listing_reason == "easy_apply":
            msg = (
                listing.get("message")
                or "Adzuna Easy Apply — kept in Open."
            )
            tagged = _prune_easy_apply_job(job_id, message=str(msg))
            jd_text = str(listing.get("jd_text") or "").strip()
            if jd_text:
                written = _write_jd_to_job(job_id, jd_text)
                if written is not None:
                    tagged = written
            return 200, {
                **result,
                "ok": True,
                "pruned": False,
                "tagged": True,
                "easy_apply": True,
                "apply_kind": "easy_apply",
                "reason": "easy_apply",
                "message": str(msg)[:300],
                "job": tagged,
            }
        persisted = _persist_adzuna_listing(job_id, listing)
        if listing.get("apply_url") and str(listing.get("confidence") or "") == "high":
            result["resolved"] = True
            result["resolve_method"] = listing.get("method") or listing.get("reason")
            result["url"] = listing.get("apply_url")
            result["apply_url"] = listing.get("apply_url")
            result["confidence"] = listing.get("confidence")
            skip_resolve = True
        else:
            # Unwrap (+ optional board stamp) already ran — do not SERP.
            skip_resolve = True
            listing_reason = str(listing.get("reason") or "")
            if listing_reason not in ("", "adzuna_jd", "not_needed"):
                result["error"] = (
                    listing.get("message") or listing_reason or "no_ats_host"
                )
            elif listing.get("message") and not listing.get("apply_url"):
                result["error"] = listing.get("message")
            result["resolve_method"] = listing.get("method") or listing.get("reason")
            if isinstance(persisted, dict):
                for key in (
                    "apply_resolve_status",
                    "apply_resolve_reason",
                    "apply_resolve_at",
                    "apply_resolve_message",
                ):
                    if key in persisted:
                        result[key] = persisted.get(key)
        jd_text = str(listing.get("jd_text") or "").strip()
        json_ats = _json_board_url_from(listing, snap)
        if jd_text:
            result["jd_filled"] = True
            result["jd_method"] = listing.get("jd_method")
            result["job_description"] = _safe_jd_text(jd_text)
            result["source"] = "jd_full.txt"
            result["chars"] = len(jd_text)
            skip_jd = _jd_text_is_complete(jd_text)
        if persisted:
            result["job"] = persisted if isinstance(persisted, dict) else None
        snap = _read_job(job_id) or snap
        json_ats = json_ats or _json_board_url_from(listing, snap)
        if json_ats and not _jd_text_is_complete(jd_text):
            skip_jd = False
        if skip_jd and skip_resolve:
            return 200, _apply_drip_prune(job_id, result)
    elif listing:
        if listing.get("captcha") or listing.get("reason") == "blocked_captcha":
            msg = listing.get("message") or "CAPTCHA / bot check — stopped (never solve)."
            wall = {
                **result,
                "ok": False,
                "error": msg,
                "reason": "blocked_captcha",
                "captcha": True,
            }
            _note_resolve_wall(wall)
            return 400, wall
        listing_reason = str(listing.get("reason") or "")
        if listing_reason == "easy_apply":
            msg = (
                listing.get("message")
                or "Easy Apply — kept in Open."
            )
            tagged = _prune_easy_apply_job(job_id, message=str(msg))
            jd_text = str(listing.get("jd_text") or "").strip()
            if jd_text:
                written = _write_jd_to_job(job_id, jd_text)
                if written is not None:
                    tagged = written
            return 200, {
                **result,
                "ok": True,
                "pruned": False,
                "tagged": True,
                "easy_apply": True,
                "apply_kind": "easy_apply",
                "reason": "easy_apply",
                "message": str(msg)[:300],
                "job": tagged,
            }
        if listing_reason == "closed_posting":
            msg = (
                listing.get("message")
                or "LinkedIn job is no longer accepting applications — pruned."
            )
            label = str(listing.get("closed_posting_label") or "closed/linkedin")
            pruned = _soft_delete_discovered(
                job_id,
                reason="closed_posting",
                message=str(msg),
                closed_posting_label=label,
            )
            return 200, {
                **result,
                "ok": True,
                "pruned": True,
                "deleted_reason": "closed_posting",
                "reason": "closed_posting",
                "closed_posting": True,
                "closed_posting_label": label,
                "message": str(msg)[:300],
                "job": pruned,
            }
        if listing_reason in ("chrome_not_attached", "profile_in_use", "browser_error"):
            msg = (
                listing.get("message")
                or listing.get("error")
                or (
                    "Chrome not attached"
                    if listing_reason == "chrome_not_attached"
                    else listing_reason
                )
            )
            code = 504 if listing_reason == "chrome_not_attached" else 400
            return code, {
                **result,
                "ok": False,
                "error": str(msg)[:300],
                "reason": listing_reason,
            }
        persisted = _persist_linkedin_listing(job_id, listing)
        if listing.get("apply_url") and listing.get("confidence") == "high":
            result["resolved"] = True
            result["resolve_method"] = listing.get("method") or listing.get("reason")
            result["url"] = listing.get("apply_url")
            result["apply_url"] = listing.get("apply_url")
            result["confidence"] = listing.get("confidence")
            skip_resolve = True
        if listing.get("reason") in ("easy_apply", "blocked_captcha"):
            skip_resolve = True
        jd_text = str(listing.get("jd_text") or "").strip()
        json_ats = _json_board_url_from(listing, snap)
        if jd_text:
            result["jd_filled"] = True
            result["jd_method"] = listing.get("jd_method")
            result["job_description"] = _safe_jd_text(jd_text)
            result["source"] = "jd_full.txt"
            result["chars"] = len(jd_text)
            skip_jd = _jd_text_is_complete(jd_text)
        if persisted:
            result["job"] = persisted if isinstance(persisted, dict) else None
        snap = _read_job(job_id) or snap
        json_ats = json_ats or _json_board_url_from(listing, snap)
        if json_ats and jd_text and not _jd_text_is_complete(jd_text):
            skip_jd = False
        if skip_jd and (skip_resolve or not job_needs_enrich_resolve(snap)):
            if listing.get("followed_ats"):
                result["error"] = "listing extract followed ATS unexpectedly"
            return 200, _apply_drip_prune(job_id, result)

    if (
        not allow_browser
        and (li_url or adzuna_listing_tried)
        and not result.get("resolved")
        and job_needs_enrich_resolve(snap)
    ):
        # HTTP did not contain the Apply link. Browser is the slow path —
        # yield so a different host is not stuck behind it.
        return 200, {**result, "ok": True, "needs_browser": True, "wall_host": wall_host}

    resolve_out: dict | None = None
    if (not skip_resolve) and job_needs_enrich_resolve(snap):
        code, resolve_out = run_resolve(job_id, {"write": write})
        if code != 200:
            _note_resolve_wall(resolve_out if isinstance(resolve_out, dict) else None)
            return code, {**result, "ok": False, "error": resolve_out.get("error")}
        result["resolve_method"] = resolve_out.get("method") or resolve_out.get("reason")
        conf = str(resolve_out.get("confidence") or "")
        resolve_reason = str(resolve_out.get("reason") or "")
        resolve_status = str(resolve_out.get("apply_resolve_status") or "")
        if resolve_reason == "easy_apply" or resolve_status == "easy_apply":
            msg = (
                resolve_out.get("message")
                or "Easy Apply — kept in Open."
            )
            tagged = _prune_easy_apply_job(job_id, message=str(msg))
            return 200, {
                **result,
                "ok": True,
                "pruned": False,
                "tagged": True,
                "easy_apply": True,
                "apply_kind": "easy_apply",
                "reason": "easy_apply",
                "message": str(msg)[:300],
                "apply_resolve_status": "easy_apply",
                "apply_resolve_reason": "easy_apply",
                "job": tagged,
            }
        if resolve_reason == "closed_posting" or resolve_status == "closed_posting":
            msg = (
                resolve_out.get("message")
                or "LinkedIn job is no longer accepting applications — pruned."
            )
            label = str(resolve_out.get("closed_posting_label") or "closed/linkedin")
            pruned = _soft_delete_discovered(
                job_id,
                reason="closed_posting",
                message=str(msg),
                closed_posting_label=label,
            )
            return 200, {
                **result,
                "ok": True,
                "pruned": True,
                "deleted_reason": "closed_posting",
                "reason": "closed_posting",
                "closed_posting": True,
                "closed_posting_label": label,
                "message": str(msg)[:300],
                "apply_resolve_status": "closed_posting",
                "apply_resolve_reason": "closed_posting",
                "job": pruned,
            }
        if conf == "high" and resolve_out.get("url"):
            result["resolved"] = True
        elif resolve_reason not in ("", "not_needed"):
            result["error"] = resolve_out.get("message") or resolve_out.get("reason")
        snap = _read_job(job_id) or snap

    try:
        import backfill_missing_jds as bfm
    except ImportError as e:
        return 500, {"error": f"fetch unavailable: {e}"}

    if (not skip_jd) and (force_jd or bfm.needs_jd(snap)):
        jd_code, jd_out = run_fetch_jd(job_id, {"force": force_jd})
        if jd_out.get("skipped"):
            pass
        elif not jd_out.get("ok") and jd_code != 200:
            reason = str(jd_out.get("reason") or "")
            result["jd_method"] = jd_out.get("method") or reason or None
            result["error"] = result["error"] or jd_out.get("message") or reason or "fetch failed"
            result["job"] = jd_out.get("job")
            # Listing JD already kept (Adzuna/LinkedIn) — soft-success, not 400.
            if result.get("jd_filled") or result.get("resolved"):
                pass
            elif not result["resolved"]:
                return jd_code, {**result, **jd_out}
        else:
            if jd_out.get("pruned"):
                return 200, {**result, **jd_out, "ok": True, "pruned": True}
            result["jd_filled"] = bool(jd_out.get("ok") and jd_out.get("job_description"))
            result["jd_method"] = jd_out.get("method")
            result["job"] = jd_out.get("job")
            result["job_description"] = jd_out.get("job_description")
            result["source"] = jd_out.get("source")
            result["chars"] = jd_out.get("chars")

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
        and not job_needs_enrich_resolve(snap)
        and not bfm.needs_jd(snap)
    ):
        result["message"] = "Apply URL and JD already look complete."
    _note_resolve_wall(result)
    return 200, _apply_drip_prune(job_id, result)


def run_backfill_batch(limit: int = 5, *, force: bool = True) -> tuple[int, dict[str, Any]]:
    """One missing-JD backfill pass via the existing script (subprocess)."""
    import subprocess

    from jobhunter.platform.paths import python_bin
    from jobhunter.platform.spawn import run_cmd

    script = _SCRIPTS / "backfill_missing_jds.py"
    if not script.is_file():
        return 500, {"ok": False, "error": "backfill_missing_jds.py missing"}
    lim = int(limit)
    argv = [str(python_bin()), str(script)]
    if force:
        argv.append("--force")
    argv.extend(["--limit", str(lim)])
    try:
        from maintenance_priority import maintenance_slot, nice_prefix
    except ImportError:
        from contextlib import contextmanager

        @contextmanager
        def maintenance_slot(_name: str = ""):
            yield

        def nice_prefix(cmd: list[str]) -> list[str]:
            return list(cmd)

    import backfill_missing_jds as bfm

    timeout_s = bfm.backfill_subprocess_timeout_s(lim)
    timed_out = False
    stdout_text = ""
    stderr_text = ""
    returncode: int | None = None
    try:
        with maintenance_slot("backfill"):
            proc = run_cmd(nice_prefix(argv), cwd=_ROOT, timeout_s=timeout_s)
        returncode = proc.returncode
        stdout_text = proc.stdout or ""
        stderr_text = proc.stderr or ""
        del proc
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        returncode = None
        stdout_text = (exc.stdout or "") if exc.stdout is not None else ""
        stderr_text = (exc.stderr or "") if exc.stderr is not None else ""
        bfm.write_backfill_worker_outcome(
            batch_status="timeout",
            limit=lim,
            stdout=stdout_text,
            error=str(exc)[:500],
        )
    except Exception as exc:
        from jobhunter.platform.spawn import release_captured_output_heap

        release_captured_output_heap()
        bfm.write_backfill_worker_outcome(
            batch_status="error",
            limit=lim,
            stdout=stdout_text,
            error=str(exc)[:500],
        )
        return 500, {"ok": False, "error": str(exc)[:300]}

    from jobhunter.platform.spawn import release_captured_output_heap

    release_captured_output_heap()
    if not timed_out and returncode not in (0, None):
        bfm.write_backfill_worker_outcome(
            batch_status="error",
            limit=lim,
            stdout=stdout_text,
            error=f"exit {returncode}",
        )
    body = {
        "ok": not timed_out and returncode == 0,
        "timed_out": timed_out,
        "returncode": returncode,
        "timeout_s": timeout_s,
        "stdout_tail": stdout_text[-2000:],
        "stderr_tail": stderr_text[-500:],
    }
    http = 200 if body["ok"] else (504 if timed_out else 500)
    return http, body


HANDLERS = {
    "enrich": run_enrich,
    "fetch-jd": run_fetch_jd,
    "resolve-apply": run_resolve,
    "backfill": lambda _jid, payload: run_backfill_batch(
        int((payload or {}).get("limit") or 5),
        force=bool((payload or {}).get("force", True)),
    ),
}
