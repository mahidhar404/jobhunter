"""Filter jobs for dashboard export and render a PDF listing.

Mirrors the ops UI list filters (app.js) so POST /api/jobs/export/pdf can
apply the same criteria server-side.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Callable

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from discovery_filters import (  # noqa: E402
    MAX_ACCEPTABLE_MIN_YOE,
    detect_work_mode,
    detect_work_mode_fallback,
    extract_min_required_yoe,
    extract_min_required_yoe_fallback,
    extract_salary,
    extract_salary_fallback,
    is_clearly_non_us_location,
    is_excluded_title,
    is_india_location,
    location_matches_regions,
    region_for_location,
    requires_excessive_experience,
    requires_security_clearance,
    requires_us_citizen_or_greencard,
)
from apply_urls import (  # noqa: E402
    apply_url_is_accepted_hop_destination,
    is_easy_apply_job,
)
from text_to_pdf import normalize_for_latin1  # noqa: E402

LEGACY_SKIPPED_STATUSES = frozenset({
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
})
STUCK_STATUSES = frozenset({"stuck", "blocked_captcha"})
READY_STATUSES = frozenset({"ready_for_review"})
PROGRESS_STATUSES = frozenset({
    "tailoring", "navigating", "filling", "resuming", "resume_ready",
})
OPEN_STATUSES = frozenset({"discovered"})
STALE_LISTING_MAX_AGE_DAYS = 10
DEFAULT_ENABLED_REGIONS = ("us",)
JD_EXPORT_MAX_CHARS = 6000
EXPORT_JOB_CAP = 500

_SEARCH_FIELD_ALIAS = {
    "jd": "jd",
    "description": "jd",
    "title": "title",
    "company": "company",
    "id": "id",
    "source": "source",
    "location": "location",
    "tag": "tag",
    "mode": "tag",
}


def _stamped_approx(value: Any) -> bool:
    return isinstance(value, str) and value.strip().startswith("~")


def _parse_iso_ms(value: Any) -> tuple[int | None, bool]:
    if value is None or value == "":
        return None, False
    text = str(value).strip()
    if not text:
        return None, False
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000), False
    except ValueError:
        return None, False


def job_posted_display(job: dict) -> dict[str, Any]:
    exact = job.get("date_posted")
    if exact not in (None, ""):
        t, _ = _parse_iso_ms(exact)
        if t is not None:
            return {"time": t, "iso": exact, "approx": False}
    fb = job.get("date_posted_fallback")
    if fb not in (None, ""):
        t, _ = _parse_iso_ms(fb)
        if t is not None:
            return {"time": t, "iso": fb, "approx": True}
    return {"time": None, "iso": None, "approx": False}


def posted_age_days(job: dict, *, now_ms: int | None = None) -> int | None:
    """Whole local calendar days since posted (matches job_sort.js postedAgeDays).

    Date-only stamps and evening local time must not flip to ``1d`` while the
    posting is still dated today — continuous UTC age disagreed with the UI
    age column and with Nd list filters.
    """
    posted = job_posted_display(job)
    t = posted.get("time")
    if t is None:
        return None
    iso = str(posted.get("iso") or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso):
        from datetime import date as _date

        posted_day = _date.fromisoformat(iso)
        if now_ms is None:
            ref_day = datetime.now().astimezone().date()
        else:
            ref_day = datetime.fromtimestamp(now_ms / 1000).astimezone().date()
        return max(0, (ref_day - posted_day).days)
    if now_ms is None:
        ref = datetime.now().astimezone()
    else:
        ref = datetime.fromtimestamp(now_ms / 1000).astimezone()
    posted_dt = datetime.fromtimestamp(int(t) / 1000).astimezone()
    return max(0, (ref.date() - posted_dt.date()).days)


def _job_description_text(job: dict, jd_loader: Callable[[dict], str] | None) -> str:
    if jd_loader is not None:
        try:
            text = jd_loader(job)
            if text and str(text).strip():
                return str(text)
        except Exception:
            pass
    return str(job.get("job_description") or "")


def job_min_yoe_display(job: dict, jd_loader: Callable[[dict], str] | None = None) -> dict:
    if "min_yoe" in job:
        if job.get("min_yoe") not in (None, ""):
            try:
                return {"n": int(job["min_yoe"]), "approx": False}
            except (TypeError, ValueError):
                pass
        if job.get("min_yoe_fallback") not in (None, ""):
            try:
                return {"n": int(job["min_yoe_fallback"]), "approx": True}
            except (TypeError, ValueError):
                pass
        return {"n": None, "approx": False}
    desc = _job_description_text(job, jd_loader)
    live = extract_min_required_yoe(None, title=job.get("title"), description=desc)
    if live is not None:
        return {"n": live, "approx": False}
    fb = extract_min_required_yoe_fallback(None, title=job.get("title"), description=desc)
    if fb is not None:
        return {"n": fb, "approx": True}
    return {"n": None, "approx": False}


def _resolve_work_mode(title: str, location: str, description: str, *, fallback: bool) -> str:
    detect = detect_work_mode_fallback if fallback else detect_work_mode
    ok = {"remote", "hybrid", "onsite"}
    combined = detect(title=title, location=location, description=description)
    if combined in ok:
        return combined
    if description.strip():
        body = detect(title=title, location="", description=description)
        if body in ok:
            return body
    if location.strip():
        loc_only = detect(title=title, location=location, description="")
        if loc_only in ok:
            return loc_only
    return "unknown"


def job_work_mode_display(job: dict, jd_loader: Callable[[dict], str] | None = None) -> dict:
    raw = job.get("work_mode")
    if raw in ("remote", "hybrid", "onsite"):
        return {"mode": raw, "approx": False}
    if "work_mode" in job:
        fb = job.get("work_mode_fallback")
        if fb in ("remote", "hybrid", "onsite"):
            return {"mode": fb, "approx": True}
        return {"mode": "unknown", "approx": False}
    desc = _job_description_text(job, jd_loader)
    args = (job.get("title") or "", job.get("location") or "", desc)
    strict = _resolve_work_mode(*args, fallback=False)
    if strict != "unknown":
        return {"mode": strict, "approx": False}
    fb = job.get("work_mode_fallback")
    if fb in ("remote", "hybrid", "onsite"):
        return {"mode": fb, "approx": True}
    fb_detect = _resolve_work_mode(*args, fallback=True)
    if fb_detect != "unknown":
        return {"mode": fb_detect, "approx": True}
    return {"mode": "unknown", "approx": False}


def job_salary_display(job: dict, jd_loader: Callable[[dict], str] | None = None) -> dict:
    if job.get("salary_min") not in (None, ""):
        try:
            lo = int(job["salary_min"])
            hi_raw = job.get("salary_max")
            hi = int(hi_raw) if hi_raw not in (None, "") else None
            return {"min": lo, "max": hi, "approx": False}
        except (TypeError, ValueError):
            pass
    desc = _job_description_text(job, jd_loader)
    live = extract_salary(title=job.get("title"), description=desc)
    if live:
        return {"min": live.get("min"), "max": live.get("max"), "approx": False}
    if job.get("salary_min_fallback") not in (None, ""):
        try:
            lo = int(job["salary_min_fallback"])
            hi_raw = job.get("salary_max_fallback")
            hi = int(hi_raw) if hi_raw not in (None, "") else None
            return {"min": lo, "max": hi, "approx": True}
        except (TypeError, ValueError):
            pass
    fb = extract_salary_fallback(title=job.get("title"), description=desc)
    if fb:
        return {"min": fb.get("min"), "max": fb.get("max"), "approx": True}
    return {"min": None, "max": None, "approx": False}


def _format_compact_salary_k(n: int) -> str:
    k = n / 1000.0
    nearest = round(k)
    if abs(k - nearest) < 0.05:
        return f"{nearest}K"
    one_dec = round(k * 10) / 10
    if abs(one_dec - round(one_dec)) < 0.05:
        return f"{round(one_dec)}K"
    return f"{one_dec}K"


def format_salary_label(min_val: int | None, max_val: int | None, *, approx: bool = False) -> str:
    if min_val is None and max_val is None:
        return ""
    lo_ok = min_val is not None
    hi_ok = max_val is not None
    if not lo_ok and not hi_ok:
        return ""
    fmt = lambda n: f"${_format_compact_salary_k(int(n))}"
    if lo_ok and hi_ok and min_val != max_val:
        body = f"{fmt(min_val)}–{fmt(max_val)}"
    else:
        body = fmt(min_val if lo_ok else max_val)
    return f"{'~' if approx else ''}{body}"


def format_work_mode(mode: str, approx: bool = False) -> str:
    m = str(mode or "").lower()
    label = {
        "remote": "Remote",
        "hybrid": "Hybrid",
        "onsite": "In-person",
    }.get(m, "")
    if not label:
        return ""
    return f"{'~' if approx else ''}{label}"


def format_yoe_label(n: int | None, approx: bool = False) -> str:
    if n is None:
        return ""
    return f"{'~' if approx else ''}{n}+"


def format_date_short(value: Any) -> str:
    if value in (None, ""):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return text[:10]


def job_source_names(job: dict) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    def push(n: Any) -> None:
        s = str(n or "").strip()
        if not s:
            return
        key = s.lower()
        if key in seen:
            return
        seen.add(key)
        names.append(s)

    for n in job.get("source_names") or []:
        push(n)
    for s in job.get("sources") or []:
        if isinstance(s, dict):
            push(s.get("name") or s.get("id"))
        else:
            push(s)
    push(job.get("source"))
    return names


def application_href(job: dict, *, is_aggregator: Callable[[str], bool]) -> str:
    candidates = [
        str(u).strip()
        for u in (job.get("apply_url"), job.get("job_url"), job.get("source_url"))
        if u
    ]
    for u in candidates:
        if not is_aggregator(u):
            return u
    return candidates[0] if candidates else ""


def apply_url_needs_resolution(job: dict, *, is_aggregator: Callable[[str], bool]) -> bool:
    if not job or is_easy_apply_job(job):
        return False
    href = application_href(job, is_aggregator=is_aggregator)
    if not href:
        return False
    if apply_url_is_accepted_hop_destination(href):
        return False
    if not is_aggregator(href):
        return False
    res = job.get("apply_url_resolution")
    if (
        isinstance(res, dict)
        and res.get("confidence") == "high"
        and res.get("url")
        and (
            not is_aggregator(str(res.get("url")))
            or apply_url_is_accepted_hop_destination(str(res.get("url")))
        )
    ):
        return False
    return True


def job_is_unresolved_apply_url(
    job: dict, *, is_aggregator: Callable[[str], bool]
) -> bool:
    """Chip/filter: true only when still on LinkedIn / unwrap-landing."""
    if not job:
        return False
    href = application_href(job, is_aggregator=is_aggregator)
    apply = str(job.get("apply_url") or "").strip()
    if href and apply_url_is_accepted_hop_destination(href):
        return False
    if apply and apply_url_is_accepted_hop_destination(apply):
        return False
    return bool(
        job.get("unresolved_apply_url")
        or apply_url_needs_resolution(job, is_aggregator=is_aggregator)
    )


def job_has_description(job: dict, jd_loader: Callable[[dict], str] | None = None) -> bool:
    if job.get("has_description") is True:
        return True
    text = _job_description_text(job, jd_loader)
    return bool(str(text or "").strip())


def _normalize_deleted_reason_code(code: str) -> str:
    key = str(code or "").strip().lower()
    if not key:
        return ""
    aliases = {
        "clearance": "clearance_or_intel",
        "seniority": "management_track",
        "non_us": "non_us_location",
        "manual": "user",
        "apply_resolve_failed": "unresolved_apply_url",
        "dead_apply_url": "closed_posting",
    }
    return aliases.get(key, key)


def deleted_reason_codes(job: dict) -> list[str]:
    raw = job.get("deleted_reason")
    if raw is None or raw == "":
        raw = job.get("deleted_reasons")
    if raw is None or raw == "":
        return []
    parts = (
        [str(c).strip() for c in raw if str(c).strip()]
        if isinstance(raw, list)
        else [p.strip() for p in re.split(r"[,|;]+", str(raw)) if p.strip()]
    )
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        norm = _normalize_deleted_reason_code(part)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        out.append(norm)
    return out


def _is_closed_posting_reason_key(key: str) -> bool:
    k = str(key or "").strip().lower()
    if not k:
        return False
    if k in ("closed_posting", "dead_apply_url", "dead_link"):
        return True
    return bool(re.match(r"^(dead|closed)/", k))


def job_is_closed_or_dead(job: dict) -> bool:
    if job.get("closed_posting"):
        return True
    for code in deleted_reason_codes(job):
        if _is_closed_posting_reason_key(code):
            return True
    dr = str(job.get("deleted_reason") or "")
    return bool(re.match(r"^(dead|closed)/", dr))


def queue_bucket(status: str) -> str:
    if status in LEGACY_SKIPPED_STATUSES or status == "deleted":
        return "deleted"
    if status in STUCK_STATUSES:
        return "stuck"
    if status in READY_STATUSES:
        return "ready"
    if status in PROGRESS_STATUSES:
        return "progress"
    if status in OPEN_STATUSES:
        return "open"
    if status == "cancelled":
        return "open"
    if status == "applied":
        return "applied"
    return "open"


def is_needs_url_listing(job: dict, *, is_aggregator: Callable[[str], bool]) -> bool:
    if job.get("needs_url") is True:
        return True
    src = str(job.get("source") or "").lower()
    return src == "recovered" and not application_href(job, is_aggregator=is_aggregator)


def is_stale_listing(job: dict, *, now_ms: int | None = None) -> bool:
    posted = job_posted_display(job)
    if posted.get("time") is None or posted.get("approx"):
        return False
    days = posted_age_days(job, now_ms=now_ms)
    if days is None:
        return False
    return days >= STALE_LISTING_MAX_AGE_DAYS


def is_hidden_untouched_listing(
    job: dict,
    *,
    enabled_regions: tuple[str, ...] = DEFAULT_ENABLED_REGIONS,
    is_aggregator: Callable[[str], bool],
    jd_loader: Callable[[dict], str] | None = None,
    now_ms: int | None = None,
) -> bool:
    if job.get("status") != "discovered":
        return False
    desc = _job_description_text(job, jd_loader)
    if is_excluded_title(job.get("title")):
        return True
    if is_stale_listing(job, now_ms=now_ms):
        return True
    if not location_matches_regions(job.get("location"), enabled_regions):
        return True
    if requires_security_clearance(
        title=job.get("title"),
        company=job.get("company"),
        location=job.get("location"),
        description=desc,
        url=job.get("apply_url") or job.get("job_url") or "",
    ):
        return True
    if requires_excessive_experience(title=job.get("title"), description=desc):
        return True
    if requires_us_citizen_or_greencard(title=job.get("title"), description=desc):
        return True
    return False


def _list_filter_unsure_passes(unknown: bool, approx: bool) -> bool:
    return bool(unknown or approx)


_APPLY_FILTER_VALUES = frozenset({
    "has_url",
    "missing_url",
    "unresolved_url",
    "resolved_ats",
    "aggregator_url",
    "easy_apply",
    "needs_url",
})
_FLAGS_FILTER_VALUES = frozenset({
    "multi_opening",
    "multi_source",
    "no_jd",
    "has_jd",
    "stale",
    "closed_dead",
    "clearance",
    "us_person",
    "staffing_agency",
    "c2c",
    "no_visa",
    "yes_visa",
})


def _resolve_apply_filter(filters: dict[str, str]) -> str:
    apply = filters.get("apply") or ""
    if apply:
        return apply
    extras = filters.get("extras") or ""
    if extras in _APPLY_FILTER_VALUES:
        return extras
    return ""


def _resolve_flags_filter(filters: dict[str, str]) -> str:
    flags = filters.get("flags") or ""
    if flags:
        return flags
    extras = filters.get("extras") or ""
    if extras in _FLAGS_FILTER_VALUES:
        return extras
    return ""


def _normalize_filters(payload: dict | None) -> dict[str, str]:
    src = payload if isinstance(payload, dict) else {}
    keys = (
        "search", "source", "sort", "mode", "yoe", "date",
        "salary", "extras", "apply", "postedAccuracy", "flags",
        "deletedReason", "region", "queue",
    )
    out: dict[str, str] = {}
    for k in keys:
        v = src.get(k)
        out[k] = str(v).strip() if v is not None else ""
    if not out["queue"]:
        out["queue"] = "open"
    if not out["sort"]:
        out["sort"] = "date"
    return out


def _tokenize_search_input(raw: str) -> list[dict[str, Any]]:
    s = str(raw or "")
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(s):
        while i < len(s) and s[i].isspace():
            i += 1
        if i >= len(s):
            break
        if s[i] == '"':
            i += 1
            buf: list[str] = []
            while i < len(s) and s[i] != '"':
                buf.append(s[i])
                i += 1
            if i < len(s) and s[i] == '"':
                i += 1
            out.append({"quoted": True, "text": "".join(buf)})
            continue
        j = i
        while j < len(s) and not s[j].isspace():
            j += 1
        out.append({"quoted": False, "text": s[i:j]})
        i = j
    return out


def parse_search_query(raw: str) -> dict[str, Any]:
    tokens = _tokenize_search_input(raw)
    fields: dict[str, list[str]] = {}
    bare: list[str] = []
    field_re = re.compile(
        r"^(jd|description|title|company|id|source|location|tag|mode):(.*)$",
        re.I,
    )

    def add_field_alts(key: str, alts: list[str]) -> None:
        canon = _SEARCH_FIELD_ALIAS.get(str(key or "").lower())
        if not canon:
            return
        fields.setdefault(canon, [])
        for alt in alts:
            v = str(alt or "").strip().lower()
            if v and v not in fields[canon]:
                fields[canon].append(v)

    def is_field_tok(tok: dict) -> bool:
        return bool(tok and not tok.get("quoted") and field_re.match(tok.get("text") or ""))

    def push_unquoted_alts(text: str, alts: list[str]) -> None:
        for part in str(text or "").split(","):
            v = part.strip()
            if v:
                alts.append(v)

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok.get("quoted"):
            m = field_re.match(tok.get("text") or "")
            if m:
                alts: list[str] = []
                if m.group(2):
                    push_unquoted_alts(m.group(2), alts)
                i += 1
                while i < len(tokens) and not is_field_tok(tokens[i]):
                    n = tokens[i]
                    if n.get("quoted"):
                        alts.append(n.get("text") or "")
                    else:
                        push_unquoted_alts(n.get("text") or "", alts)
                    i += 1
                add_field_alts(m.group(1), alts)
                continue
        if tok.get("quoted"):
            v = str(tok.get("text") or "").strip().lower()
            if v:
                bare.append(v)
        else:
            push_unquoted_alts(tok.get("text") or "", bare)
        i += 1

    bare_out: list[str] = []
    for t in bare:
        v = str(t or "").strip().lower()
        if v and v not in bare_out:
            bare_out.append(v)
    return {"fields": fields, "bare": bare_out}


def job_search_slim_haystack(job: dict, jd_loader: Callable[[dict], str] | None = None) -> str:
    parts = [job.get("company"), job.get("title"), job.get("id"), job.get("location")]
    parts.extend(job_source_names(job))
    wm = job_work_mode_display(job, jd_loader)
    if wm.get("mode") and wm["mode"] != "unknown":
        parts.append(wm["mode"])
        parts.append(format_work_mode(wm["mode"], wm.get("approx", False)))
    y = job_min_yoe_display(job, jd_loader)
    if y.get("n") is not None:
        parts.append(format_yoe_label(y["n"], y.get("approx", False)))
    s = job_salary_display(job, jd_loader)
    if s.get("min") is not None or s.get("max") is not None:
        parts.append(format_salary_label(s.get("min"), s.get("max"), approx=s.get("approx", False)))
    if job.get("clearance"):
        parts.append("clearance")
    if job.get("us_person"):
        parts.extend(["us person", "us_person"])
    if job.get("staffing_agency"):
        parts.extend(["staffing agency", "staffing_agency"])
    if job.get("visa_sponsorship") == "no":
        parts.extend(["no visa", "visa_sponsorship"])
    if job.get("visa_sponsorship") == "yes":
        parts.extend(["yes visa", "visa_sponsorship"])
    if job.get("c2c"):
        parts.extend(["c2c", "contract"])
    if job.get("unresolved_apply_url"):
        parts.extend(["unresolved url", "unresolved_apply_url"])
    if job.get("closed_posting") or job.get("closed_posting_label"):
        parts.append(str(job.get("closed_posting_label") or job.get("deleted_reason") or ""))
    if job.get("multi_opening"):
        parts.append("multi")
    if job.get("jd_incomplete") or not (
        job.get("has_description")
        or str(job.get("job_description") or "").strip()
    ):
        parts.extend(["incomplete", "incomplete jd", "no jd"])
    return " ".join(str(p) for p in parts if p).lower()


def _search_field_or_match(haystack: str, alts: list[str]) -> bool:
    if not alts:
        return True
    h = str(haystack or "").lower()
    return any(str(a or "").lower() in h for a in alts)


def _search_tokens_needing_jd(parsed: dict) -> list[str]:
    out: list[str] = []
    for t in parsed.get("fields", {}).get("jd") or []:
        if t and t not in out:
            out.append(t)
    for t in parsed.get("bare") or []:
        if t and t not in out:
            out.append(t)
    return out


def job_matches_search(
    job: dict,
    search: str,
    *,
    jd_hits: dict[str, list[str]] | None,
    jd_loader: Callable[[dict], str] | None = None,
    require_jd: bool = True,
) -> bool:
    raw = str(search or "").strip()
    if not raw:
        return True
    parsed = parse_search_query(raw)
    fields = parsed.get("fields") or {}
    bare = parsed.get("bare") or []
    if not fields and not bare:
        return True

    slim = job_search_slim_haystack(job, jd_loader)
    company = str(job.get("company") or "").lower()
    title = str(job.get("title") or "").lower()
    jid = str(job.get("id") or "").lower()
    location = str(job.get("location") or "").lower()
    source = " ".join(job_source_names(job)).lower()

    if not _search_field_or_match(company, fields.get("company") or []):
        return False
    if not _search_field_or_match(title, fields.get("title") or []):
        return False
    if not _search_field_or_match(jid, fields.get("id") or []):
        return False
    if not _search_field_or_match(location, fields.get("location") or []):
        return False
    if not _search_field_or_match(source, fields.get("source") or []):
        return False
    if not _search_field_or_match(slim, fields.get("tag") or []):
        return False

    def token_in_jd(token: str) -> bool:
        key = str(token or "").lower()
        if jd_hits and key in jd_hits:
            return str(job.get("id") or "") in jd_hits[key]
        desc = _job_description_text(job, jd_loader).lower()
        return key in desc if key else False

    for t in fields.get("jd") or []:
        if not require_jd and not (jd_hits and str(t).lower() in jd_hits):
            continue
        if not token_in_jd(t):
            return False
    for t in bare:
        if t in slim or token_in_jd(t):
            continue
        if not require_jd:
            continue
        return False
    return True


def job_matches_list_filters(
    job: dict,
    filters: dict[str, str],
    *,
    jd_loader: Callable[[dict], str] | None = None,
    is_aggregator: Callable[[str], bool],
) -> bool:
    mode = filters.get("mode") or ""
    yoe = filters.get("yoe") or ""
    date = filters.get("date") or ""
    salary = filters.get("salary") or ""
    apply = _resolve_apply_filter(filters)
    posted_accuracy = filters.get("postedAccuracy") or ""
    flags = _resolve_flags_filter(filters)
    deleted_reason = filters.get("deletedReason") or ""
    region = filters.get("region") or ""
    source = filters.get("source") or ""

    if mode:
        if _stamped_approx(job.get("work_mode")):
            raw = str(job.get("work_mode") or "").strip().lstrip("~").lower()
            if mode == "unknown":
                return False
            if raw != mode:
                return False
        else:
            wm = job_work_mode_display(job, jd_loader)
            if mode == "unknown":
                if wm.get("mode") != "unknown":
                    return False
            elif wm.get("mode") != mode:
                return False

    if yoe:
        y = job_min_yoe_display(job, jd_loader)
        ymin = y.get("n")
        approx = y.get("approx", False)
        if yoe == "has":
            if ymin is None:
                return False
        elif yoe == "unknown":
            if ymin is not None:
                return False
        elif _list_filter_unsure_passes(ymin is None, approx):
            pass
        elif yoe == "le3" and ymin is not None and ymin > 3:
            return False
        elif yoe == "le5" and ymin is not None and ymin > 5:
            return False
        elif yoe == "le6" and ymin is not None and ymin > 6:
            return False
        elif yoe == "lt5" and ymin is not None and ymin >= 5:
            return False

    if date:
        posted = job_posted_display(job)
        t = posted.get("time")
        unknown = t is None
        approx = posted.get("approx", False)
        if not _list_filter_unsure_passes(unknown, approx):
            age_days = posted_age_days(job)
            if age_days is None:
                return False
            if date == "older":
                if age_days <= 30:
                    return False
            else:
                m = re.match(r"^(\d+)d$", date)
                if m and age_days > int(m.group(1)):
                    return False

    if posted_accuracy:
        posted_acc = job_posted_display(job)
        t_acc = posted_acc.get("time")
        approx_acc = posted_acc.get("approx", False)
        if posted_accuracy == "exact":
            if t_acc is None or approx_acc:
                return False
        elif posted_accuracy == "approx":
            if t_acc is None or not approx_acc:
                return False
        elif posted_accuracy == "unknown":
            if t_acc is not None:
                return False

    if salary:
        s = job_salary_display(job, jd_loader)
        smin = s.get("min")
        approx = s.get("approx", False)
        if salary == "has":
            if smin is None:
                return False
        elif salary == "unknown":
            if smin is not None:
                return False
        elif _list_filter_unsure_passes(smin is None, approx):
            pass
        elif salary == "ge100" and smin is not None and smin < 100_000:
            return False
        elif salary == "ge150" and smin is not None and smin < 150_000:
            return False
        elif salary == "ge200" and smin is not None and smin < 200_000:
            return False
        elif salary == "le120" and smin is not None and smin > 120_000:
            return False

    apply_key = apply
    if apply_key:
        href = application_href(job, is_aggregator=is_aggregator)
        if apply_key == "has_url" and not href:
            return False
        if apply_key == "missing_url" and href:
            return False
        if apply_key == "unresolved_url" and not job_is_unresolved_apply_url(
            job, is_aggregator=is_aggregator
        ):
            return False
        if apply_key == "resolved_ats" and not (
            href and not is_aggregator(href) and not is_easy_apply_job(job)
        ):
            return False
        if apply_key == "aggregator_url" and not (
            href and is_aggregator(href) and not is_easy_apply_job(job)
        ):
            return False
        if apply_key == "easy_apply" and not is_easy_apply_job(job):
            return False
        if apply_key == "needs_url" and not is_needs_url_listing(
            job, is_aggregator=is_aggregator
        ):
            return False

    flags_key = flags
    if flags_key:
        if flags_key == "multi_opening" and not job.get("multi_opening"):
            return False
        if flags_key == "multi_source" and len(job_source_names(job)) <= 1:
            return False
        if flags_key == "no_jd" and not (
            job.get("jd_incomplete") is True
            or not job_has_description(job, jd_loader)
        ):
            return False
        if flags_key == "has_jd" and (
            not job_has_description(job, jd_loader)
            or job.get("jd_incomplete") is True
        ):
            return False
        if flags_key == "stale" and not is_stale_listing(job):
            return False
        if flags_key == "closed_dead" and not job_is_closed_or_dead(job):
            return False
        if flags_key == "clearance" and not job.get("clearance"):
            return False
        if flags_key == "us_person" and not job.get("us_person"):
            return False
        if flags_key == "staffing_agency" and not job.get("staffing_agency"):
            return False
        if flags_key == "c2c" and not job.get("c2c"):
            return False
        if flags_key == "no_visa" and job.get("visa_sponsorship") != "no":
            return False
        if flags_key == "yes_visa" and job.get("visa_sponsorship") != "yes":
            return False

    if deleted_reason:
        codes = deleted_reason_codes(job)
        if deleted_reason == "__none__":
            # Same bucket as sidebar group key "" — not closed-posting rows
            # that merely lack a reason code.
            if codes or job.get("closed_posting"):
                return False
        elif _is_closed_posting_reason_key(deleted_reason) or _is_closed_posting_reason_key(
            _normalize_deleted_reason_code(deleted_reason)
        ):
            if not job_is_closed_or_dead(job):
                return False
        else:
            want = _normalize_deleted_reason_code(deleted_reason)
            if want not in codes and deleted_reason not in codes:
                return False

    if region:
        stamped = str(job.get("region") or "").strip()
        if _stamped_approx(stamped):
            pass
        elif stamped in ("us", "india"):
            if stamped != region:
                return False
        else:
            loc = str(job.get("location") or "").strip()
            if _stamped_approx(loc):
                pass
            else:
                r = region_for_location(loc)
                if r in ("us", "india"):
                    if r != region:
                        return False
                elif region == "us":
                    # Match app.js jobMatchesRegion: exclude clearly non-US.
                    if is_clearly_non_us_location(loc):
                        return False
                elif region == "india":
                    # Match app.js: india OR not-clearly-non-US (inclusive unknown).
                    if not (
                        is_india_location(loc) or not is_clearly_non_us_location(loc)
                    ):
                        return False

    if source:
        names = job_source_names(job)
        if not names:
            return False
        if any(_stamped_approx(n) for n in names):
            pass
        else:
            want = source.lower()
            if not any(str(n).lower() == want for n in names) and str(
                job.get("source") or ""
            ).lower() != want:
                return False

    return True


def job_matches_queue(
    job: dict,
    queue: str,
    *,
    is_aggregator: Callable[[str], bool],
) -> bool:
    bucket = queue_bucket(str(job.get("status") or ""))
    if queue == "stuck":
        return bucket == "stuck"
    if queue == "ready":
        return bucket == "ready"
    if queue == "progress":
        return bucket == "progress"
    if queue == "open":
        return bucket == "open" and not is_needs_url_listing(job, is_aggregator=is_aggregator)
    if queue == "applied":
        return bucket == "applied"
    if queue == "deleted":
        return bucket == "deleted"
    if queue == "all":
        return bucket not in ("applied", "deleted")
    return True


def filter_jobs_for_export(
    jobs: list[dict],
    filters: dict | None,
    *,
    enabled_regions: tuple[str, ...] = DEFAULT_ENABLED_REGIONS,
    jd_loader: Callable[[dict], str] | None = None,
    search_jd_tokens: Callable[[list[str], list[dict]], dict[str, list[str]]] | None = None,
    is_aggregator: Callable[[str], bool],
    now_ms: int | None = None,
) -> list[dict]:
    norm = _normalize_filters(filters)
    queue = norm["queue"]
    parsed = parse_search_query(norm.get("search") or "")
    jd_tokens = _search_tokens_needing_jd(parsed)
    jd_hits: dict[str, list[str]] | None = None
    if jd_tokens and search_jd_tokens is not None:
        try:
            jd_hits = search_jd_tokens(jd_tokens, jobs)
        except Exception:
            jd_hits = None

    out: list[dict] = []
    for job in jobs:
        status = str(job.get("status") or "")
        if queue == "deleted":
            if status != "deleted" and status not in LEGACY_SKIPPED_STATUSES:
                continue
        else:
            if status == "deleted" or status in LEGACY_SKIPPED_STATUSES:
                continue
            if is_hidden_untouched_listing(
                job,
                enabled_regions=enabled_regions,
                is_aggregator=is_aggregator,
                jd_loader=jd_loader,
                now_ms=now_ms,
            ):
                continue
        if not job_matches_queue(job, queue, is_aggregator=is_aggregator):
            continue
        if not job_matches_list_filters(
            job, norm, jd_loader=jd_loader, is_aggregator=is_aggregator
        ):
            continue
        if not job_matches_search(
            job,
            norm.get("search") or "",
            jd_hits=jd_hits,
            jd_loader=jd_loader,
        ):
            continue
        out.append(job)

    sort_key = norm.get("sort") or "date"
    if sort_key == "company":
        out.sort(key=lambda j: str(j.get("company") or "").lower())
    elif sort_key == "status":
        out.sort(key=lambda j: str(j.get("status") or ""))
    elif sort_key == "yoe":
        out.sort(key=lambda j: (job_min_yoe_display(j, jd_loader).get("n") is None,
                                job_min_yoe_display(j, jd_loader).get("n") or 0))
    elif sort_key in ("salary", "salary_asc"):
        asc = sort_key == "salary_asc"
        out.sort(
            key=lambda j: (
                job_salary_display(j, jd_loader).get("min") is None,
                job_salary_display(j, jd_loader).get("min") or 0,
            ),
            reverse=not asc,
        )
    elif sort_key == "multi_opening":
        out.sort(key=lambda j: (not bool(j.get("multi_opening")),))
    else:
        out.sort(
            key=lambda j: (
                job_posted_display(j).get("time") is None,
                -(job_posted_display(j).get("time") or 0),
            )
        )
    return out[:EXPORT_JOB_CAP]


class _ExportPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 8, normalize_for_latin1(f"Page {self.page_no()}"), align="C")


def _truncate_cell(text: str, max_len: int) -> str:
    s = normalize_for_latin1(str(text or "").strip())
    if len(s) <= max_len:
        return s
    return s[: max(0, max_len - 3)] + "..."


def _job_summary_columns(
    job: dict,
    *,
    jd_loader: Callable[[dict], str] | None,
    is_aggregator: Callable[[str], bool],
) -> dict[str, str]:
    wm = job_work_mode_display(job, jd_loader)
    posted = job_posted_display(job)
    posted_label = format_date_short(posted.get("iso"))
    if posted_label and posted.get("approx"):
        posted_label = f"~{posted_label}"
    sal = job_salary_display(job, jd_loader)
    yoe = job_min_yoe_display(job, jd_loader)
    href = application_href(job, is_aggregator=is_aggregator)
    return {
        "company": str(job.get("company") or ""),
        "title": str(job.get("title") or "(untitled)"),
        "location": str(job.get("location") or ""),
        "mode": format_work_mode(wm.get("mode") or "", wm.get("approx", False)),
        "posted": posted_label,
        "source": ", ".join(job_source_names(job)),
        "pay": format_salary_label(sal.get("min"), sal.get("max"), approx=sal.get("approx", False)),
        "yoe": format_yoe_label(yoe.get("n"), yoe.get("approx", False)) if yoe.get("n") is not None else "",
        "href": href,
        "status": str(job.get("status") or "").replace("_", " "),
    }


_SUMMARY_COLS: tuple[tuple[str, str, float], ...] = (
    ("Company", "company", 28),
    ("Title", "title", 42),
    ("Location", "location", 30),
    ("Mode", "mode", 16),
    ("Posted", "posted", 18),
    ("Source", "source", 24),
    ("Pay", "pay", 18),
    ("YOE", "yoe", 12),
    ("Apply link", "href", 38),
    ("Status", "status", 18),
)


def _pdf_section_title(pdf: FPDF, text: str) -> None:
    pdf.set_font("Helvetica", "B", 12)
    pdf.multi_cell(0, 7, normalize_for_latin1(text))
    pdf.ln(1)


def _pdf_line(pdf: FPDF, label: str, value: str) -> None:
    if not value:
        return
    pdf.set_font("Helvetica", size=10)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 5, normalize_for_latin1(f"{label}: {value}"))


def _pdf_link_line(pdf: FPDF, label: str, url: str) -> None:
    if not url:
        return
    pdf.set_font("Helvetica", size=10)
    pdf.set_x(pdf.l_margin)
    pdf.set_text_color(0, 0, 180)
    pdf.multi_cell(0, 5, normalize_for_latin1(f"{label}: {url}"), link=url)
    pdf.set_text_color(0, 0, 0)


def _job_tags(job: dict) -> list[str]:
    tags: list[str] = []
    if job.get("clearance"):
        tags.append("Clearance")
    if job.get("us_person"):
        tags.append("US Person")
    if job.get("staffing_agency"):
        tags.append("Staffing agency")
    if job.get("visa_sponsorship") == "no":
        tags.append("no visa")
    elif job.get("visa_sponsorship") == "yes":
        tags.append("yes visa")
    if job.get("c2c"):
        tags.append("C2C")
    if job.get("multi_opening"):
        tags.append("Multi-opening")
    if job.get("unresolved_apply_url"):
        tags.append("Unresolved URL")
    if job.get("closed_posting") or job.get("closed_posting_label"):
        tags.append(str(job.get("closed_posting_label") or job.get("deleted_reason") or "Closed posting"))
    if job.get("jd_incomplete"):
        tags.append("Incomplete JD")
    return tags


def _pdf_wrapped_text(pdf: FPDF, text: str, line_h: float = 4.5) -> None:
    """Write body text with sane wrapping (breaks long unbroken tokens)."""
    s = normalize_for_latin1(text)
    chunk = 90
    for para in s.split("\n"):
        line = ""
        for word in para.split(" "):
            if not word:
                continue
            parts = [word[i : i + chunk] for i in range(0, len(word), chunk)] if len(word) > chunk else [word]
            for piece in parts:
                trial = piece if not line else f"{line} {piece}"
                if len(trial) > chunk and line:
                    pdf.set_x(pdf.l_margin)
                    pdf.multi_cell(0, line_h, line)
                    line = piece
                else:
                    line = trial
        if line:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, line_h, line)
        pdf.ln(1)


def _render_job_detail_page(
    pdf: _ExportPDF,
    job: dict,
    idx: int,
    *,
    jd_loader: Callable[[dict], str] | None,
    is_aggregator: Callable[[str], bool],
) -> None:
    """One job per portrait page — full dashboard fields + description."""
    pdf.add_page(orientation="P")
    cols = _job_summary_columns(job, jd_loader=jd_loader, is_aggregator=is_aggregator)
    _pdf_section_title(pdf, f"{idx}. {cols['title']}")
    if cols["company"]:
        _pdf_line(pdf, "Company", cols["company"])
    if cols["location"]:
        _pdf_line(pdf, "Location", cols["location"])
    if cols["mode"]:
        _pdf_line(pdf, "Work mode", cols["mode"])
    if cols["posted"]:
        _pdf_line(pdf, "Date posted", cols["posted"])
    if cols["source"]:
        _pdf_line(pdf, "Source(s)", cols["source"])
    if cols["href"]:
        _pdf_link_line(pdf, "Apply URL", cols["href"])
    if cols["pay"]:
        _pdf_line(pdf, "Pay", cols["pay"])
    if cols["yoe"]:
        _pdf_line(pdf, "Experience", cols["yoe"])
    tags = _job_tags(job)
    if tags:
        _pdf_line(pdf, "Tags", ", ".join(tags))
    if cols["status"]:
        _pdf_line(pdf, "Status", cols["status"])
    if job.get("id"):
        _pdf_line(pdf, "Job ID", str(job["id"]))

    desc = _job_description_text(job, jd_loader).strip()
    if desc:
        truncated = len(desc) > JD_EXPORT_MAX_CHARS
        if truncated:
            desc = desc[:JD_EXPORT_MAX_CHARS].rstrip() + "\n\n[Description truncated — full text in dashboard]"
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 10)
        pdf.multi_cell(
            0,
            5,
            normalize_for_latin1("Description" + (" (truncated)" if truncated else "")),
        )
        pdf.set_font("Helvetica", size=9)
        _pdf_wrapped_text(pdf, desc, line_h=4.5)


def build_jobs_export_pdf(
    jobs: list[dict],
    *,
    filters: dict | None = None,
    jd_loader: Callable[[dict], str] | None = None,
    is_aggregator: Callable[[str], bool],
    generated_at: datetime | None = None,
    include_details: bool = True,
) -> bytes:
    when = generated_at or datetime.now(tz=timezone.utc)
    pdf = _ExportPDF(format="letter")
    pdf.set_auto_page_break(auto=True, margin=15)

    # Page 1: landscape summary table only (compact header + table, no JDs).
    pdf.add_page(orientation="L")
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, normalize_for_latin1("Job Hunter — filtered export"), ln=1)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(
        0,
        5,
        normalize_for_latin1(
            f"Generated {when.strftime('%Y-%m-%d %H:%M UTC')} · {len(jobs)} job(s)"
        ),
        ln=1,
    )
    norm = _normalize_filters(filters)
    active = [f"{k}={v}" for k, v in norm.items() if v and k not in ("sort",)]
    if active:
        pdf.multi_cell(0, 4, normalize_for_latin1("Filters: " + ", ".join(active)))
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 9)
    row_h = 6
    for label, _key, width in _SUMMARY_COLS:
        pdf.cell(width, row_h, normalize_for_latin1(label), border=1)
    pdf.ln()
    pdf.set_font("Helvetica", size=7)
    max_chars = {
        "company": 22,
        "title": 34,
        "location": 24,
        "mode": 10,
        "posted": 12,
        "source": 20,
        "pay": 14,
        "yoe": 8,
        "href": 30,
        "status": 14,
    }
    for job in jobs:
        if pdf.get_y() + row_h > pdf.h - pdf.b_margin:
            pdf.add_page(orientation="L")
            pdf.set_font("Helvetica", "B", 9)
            for label, _key, width in _SUMMARY_COLS:
                pdf.cell(width, row_h, normalize_for_latin1(label), border=1)
            pdf.ln()
            pdf.set_font("Helvetica", size=7)
        cols = _job_summary_columns(job, jd_loader=jd_loader, is_aggregator=is_aggregator)
        for _label, key, width in _SUMMARY_COLS:
            raw = cols.get(key) or ""
            if key == "href" and raw:
                try:
                    from urllib.parse import urlparse

                    host = urlparse(raw).hostname or "Apply"
                    link_label = _truncate_cell(host.replace("www.", ""), max_chars.get(key, 20))
                except Exception:
                    link_label = "Apply"
                pdf.set_text_color(0, 0, 180)
                pdf.cell(width, row_h, link_label, border=1, link=raw)
                pdf.set_text_color(0, 0, 0)
            else:
                txt = _truncate_cell(raw, max_chars.get(key, 20))
                pdf.cell(width, row_h, txt, border=1)
        pdf.ln()

    if include_details:
        for idx, job in enumerate(jobs, start=1):
            _render_job_detail_page(
                pdf,
                job,
                idx,
                jd_loader=jd_loader,
                is_aggregator=is_aggregator,
            )

    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()


_EXCEL_HEADERS: tuple[str, ...] = (
    "Company",
    "Title",
    "Location",
    "Mode",
    "Posted",
    "Source",
    "Pay",
    "YOE",
    "Apply URL",
    "Status",
    "Job ID",
    "Tags",
    "Description",
)


def build_jobs_export_xlsx(
    jobs: list[dict],
    *,
    filters: dict | None = None,
    jd_loader: Callable[[dict], str] | None = None,
    is_aggregator: Callable[[str], bool],
    generated_at: datetime | None = None,
) -> bytes:
    when = generated_at or datetime.now(tz=timezone.utc)
    wb = Workbook()
    ws = wb.active
    ws.title = "Jobs"

    ws.append(["Job Hunter — filtered export"])
    ws.append([f"Generated {when.strftime('%Y-%m-%d %H:%M UTC')} · {len(jobs)} job(s)"])
    norm = _normalize_filters(filters)
    active = [f"{k}={v}" for k, v in norm.items() if v and k not in ("sort",)]
    if active:
        ws.append(["Filters: " + ", ".join(active)])
    ws.append([])

    header_row = ws.max_row + 1
    ws.append(list(_EXCEL_HEADERS))
    for cell in ws[header_row]:
        cell.font = Font(bold=True)

    for job in jobs:
        cols = _job_summary_columns(job, jd_loader=jd_loader, is_aggregator=is_aggregator)
        desc = _job_description_text(job, jd_loader).strip()
        if len(desc) > JD_EXPORT_MAX_CHARS:
            desc = desc[:JD_EXPORT_MAX_CHARS].rstrip() + "…"
        tags = ", ".join(_job_tags(job))
        row = [
            cols["company"],
            cols["title"],
            cols["location"],
            cols["mode"],
            cols["posted"],
            cols["source"],
            cols["pay"],
            cols["yoe"],
            cols["href"],
            cols["status"],
            str(job.get("id") or ""),
            tags,
            desc,
        ]
        ws.append(row)
        if cols["href"]:
            link_cell = ws.cell(row=ws.max_row, column=9)
            link_cell.hyperlink = cols["href"]
            link_cell.font = Font(color="0563C1", underline="single")

    widths = (22, 36, 24, 12, 12, 20, 14, 8, 40, 14, 14, 24, 60)
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
