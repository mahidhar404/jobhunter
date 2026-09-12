"""Stamp-only jobs list helpers for GET /api/jobs.

LAW: never open resumes/<id>/jd_full.txt and never re-parse salary / YOE /
work_mode / clearance from JD text on this path. Persist + background
backfill stamp jobs.json; detail and /api/jobs/search may read jd_full.
"""
from __future__ import annotations

import json
import re
import sys
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
_DASH = Path(__file__).resolve().parent
for _p in (_DASH, _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from jd_quality import looks_truncated_jd, preview_points_to_jd_full  # noqa: E402
from job_list_dates import attach_list_date_displays  # noqa: E402
from stats_aggregate import (  # noqa: E402
    LEGACY_SKIPPED_STATUSES,
    PROGRESS_STATUSES,
    READY_STATUSES,
    STUCK_STATUSES,
    _is_needs_url_stub,
    queue_bucket,
)
from discovery_complete import HIDDEN_FROM_DELETED_UI_REASONS  # noqa: E402

# Aliases that roll into HIDDEN_FROM_DELETED_UI_REASONS (match server /
# app.js normalizeDeletedReasonCode for these three codes only).
_HIDDEN_DELETED_REASON_ALIASES = {
    "seniority": "management_track",
    "non_us": "non_us_location",
}
# Primary strings excluded from Deleted SQL pages (aliases + canonical).
_HIDDEN_DELETED_REASON_SQL = tuple(
    sorted(
        set(HIDDEN_FROM_DELETED_UI_REASONS)
        | set(_HIDDEN_DELETED_REASON_ALIASES.keys())
    )
)

# Fields that bloat GET /api/jobs without helping the sidebar/list UI.
# Full JD lives on /api/jobs/<id>/description; activity on /activity.
_LIST_DROP_KEYS = frozenset(
    {
        "job_description",
        "timeline",
        "qa_log",
        "session_key",
        "pending_command",
    }
)
# Caps keep Tailscale Serve / Windows portproxy under multi-MB failure limits.
_MAX_LIST_SOURCES = 6
_MAX_LIST_ALT_URLS = 8
# Page / in-memory cache caps — never prewarm or retain an unbounded dump.
DEFAULT_PAGE_SIZE = 400
QUEUE_PAGE_SIZE = 80
MAX_PAGE_SIZE = 2000
# 6 queues × page-0 + US region key + a few scroll offsets.
MAX_CACHED_PAGES = 24
MAX_CACHED_BODY_BYTES = 400_000
VALID_QUEUES = frozenset(
    {"open", "applied", "ready", "stuck", "progress", "deleted", "all"}
)
COUNT_KEYS = ("open", "ready", "stuck", "progress", "applied", "deleted")
# Unknown statuses map to Open — SQL uses NOT IN this set.
NON_OPEN_STATUSES = tuple(
    sorted(
        {"deleted", "applied"}
        | set(LEGACY_SKIPPED_STATUSES)
        | set(STUCK_STATUSES)
        | set(READY_STATUSES)
        | set(PROGRESS_STATUSES)
    )
)
DELETED_STATUSES = tuple(sorted({"deleted"} | set(LEGACY_SKIPPED_STATUSES)))
STUCK_QUEUE_STATUSES = tuple(sorted(STUCK_STATUSES))
READY_QUEUE_STATUSES = tuple(sorted(READY_STATUSES))
PROGRESS_QUEUE_STATUSES = tuple(sorted(PROGRESS_STATUSES))
APPLIED_QUEUE_STATUSES = ("applied",)
_QUEUE_IN_STATUSES = {
    "deleted": DELETED_STATUSES,
    "stuck": STUCK_QUEUE_STATUSES,
    "ready": READY_QUEUE_STATUSES,
    "progress": PROGRESS_QUEUE_STATUSES,
    "applied": APPLIED_QUEUE_STATUSES,
}


class JobsListQuery(NamedTuple):
    limit: int | None
    offset: int
    since_rev: int | None
    queue: str | None
    filters: dict[str, str]


# Query-string → job_matches_list_filters keys (UI captureFilterState shape).
# ``work_mode`` is accepted as an alias for ``mode``.
_LIST_FILTER_PARAM_KEYS = (
    ("mode", "mode"),
    ("work_mode", "mode"),
    ("region", "region"),
    ("yoe", "yoe"),
    ("date", "date"),
    ("salary", "salary"),
    ("apply", "apply"),
    ("extras", "extras"),
    ("flags", "flags"),
    ("postedAccuracy", "postedAccuracy"),
    ("posted_accuracy", "postedAccuracy"),
    ("deletedReason", "deletedReason"),
    ("deleted_reason", "deletedReason"),
    ("source", "source"),
    ("search", "search"),
)


def _first_query_int(qs: dict, key: str) -> int | None:
    raw = qs.get(key) if isinstance(qs, dict) else None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _first_query_str(qs: dict, key: str) -> str | None:
    raw = qs.get(key) if isinstance(qs, dict) else None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw is None:
        return None
    text = str(raw).strip().lower()
    return text or None


def _first_query_raw_str(qs: dict, key: str) -> str | None:
    """Like ``_first_query_str`` but preserves case (search / source names)."""
    raw = qs.get(key) if isinstance(qs, dict) else None
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def parse_list_filter_params(qs: dict | None) -> dict[str, str]:
    """Extract stamp-list filter dims from GET /api/jobs query params."""
    qs = qs or {}
    out: dict[str, str] = {}
    for param, dest in _LIST_FILTER_PARAM_KEYS:
        if dest in out and out[dest]:
            continue
        if dest == "search" or dest == "source" or dest == "deletedReason":
            val = _first_query_raw_str(qs, param)
        else:
            val = _first_query_str(qs, param)
        if val:
            out[dest] = val
    return out


def filters_cache_key(filters: dict[str, str] | None) -> str:
    if not filters:
        return ""
    parts = [f"{k}={v}" for k, v in sorted(filters.items()) if v]
    return "&".join(parts)


def default_region_for_queue(queue: str | None) -> str:
    """Open default Region=US is not an extra list filter."""
    return "us" if (queue or "open") == "open" else ""


def filters_need_full_queue_scan(
    queue: str | None,
    filters: dict[str, str] | None,
) -> bool:
    """True when list filters need every stamp in the tab (not SQL LIMIT).

    Default Open ``region=us`` does not force a full Open payload walk.
    """
    extra = {k: v for k, v in (filters or {}).items() if v}
    if not extra:
        return False
    def_region = default_region_for_queue(queue)
    if extra.get("region") == def_region:
        extra.pop("region", None)
    return bool(extra)


def counts_from_status_histogram(
    hist: dict[str, int],
    *,
    open_stub_n: int = 0,
) -> dict[str, int]:
    counts = {key: 0 for key in COUNT_KEYS}
    for status, n in (hist or {}).items():
        bucket = queue_bucket(status)
        if bucket not in counts:
            continue
        counts[bucket] += int(n or 0)
    counts["open"] = max(0, counts["open"] - max(0, int(open_stub_n or 0)))
    return counts


def _normalize_list_deleted_reason(code: str) -> str:
    key = str(code or "").strip().lower()
    if not key:
        return ""
    if key in ("closed_posting", "dead_apply_url", "dead_link"):
        return "closed_posting"
    if key.startswith("dead/") or key.startswith("closed/"):
        return "closed_posting"
    return _HIDDEN_DELETED_REASON_ALIASES.get(key, key)


def deleted_reason_group_key_from_raw(
    deleted_reason: str = "",
    *,
    closed_posting: bool = False,
) -> str:
    """Sidebar group key from a raw ``deleted_reason`` string (+ closed flag)."""
    raw = str(deleted_reason or "").strip()
    if raw:
        # First code only when comma/pipe joined (mirrors app.js).
        first = re.split(r"[,|;]+", raw)[0].strip() if raw else ""
        key = _normalize_list_deleted_reason(first)
        if key:
            return key
    if closed_posting:
        return "closed_posting"
    return ""


def job_hidden_from_deleted_ui(job: dict | None) -> bool:
    """True when a deleted row must stay for rematch but not appear in Deleted UI."""
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status != "deleted" and not status.startswith("skipped_"):
        return False
    key = deleted_reason_group_key_from_raw(
        str(job.get("deleted_reason") or ""),
        closed_posting=bool(job.get("closed_posting")),
    )
    if not key:
        # deleted_reasons list: use first code
        raw = job.get("deleted_reasons")
        if isinstance(raw, (list, tuple)) and raw:
            key = _normalize_list_deleted_reason(str(raw[0]))
    return key in HIDDEN_FROM_DELETED_UI_REASONS


def rollup_deleted_reason_counts(
    raw_rows: list[tuple[str, bool, int]] | None,
) -> dict[str, int]:
    """Roll SQL ``(deleted_reason, closed_posting, n)`` into visible UI groups.

    Hidden always-on reasons (management_track / non_us_location /
    stale_listing) are omitted entirely.
    """
    out: dict[str, int] = {}
    for dr, cp, n in raw_rows or ():
        n_i = int(n or 0)
        if n_i <= 0:
            continue
        key = deleted_reason_group_key_from_raw(str(dr or ""), closed_posting=bool(cp))
        if key in HIDDEN_FROM_DELETED_UI_REASONS:
            continue
        out[key] = out.get(key, 0) + n_i
    return out


def deleted_reason_counts_from_jobs(jobs: list) -> dict[str, int]:
    """In-memory rollup for JSON-store / tests (same visibility rules as SQL)."""
    rows: list[tuple[str, bool, int]] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        status = str(job.get("status") or "").strip().lower()
        if status != "deleted" and not status.startswith("skipped_"):
            continue
        rows.append(
            (
                str(job.get("deleted_reason") or ""),
                bool(job.get("closed_posting")),
                1,
            )
        )
    return rollup_deleted_reason_counts(rows)


def apply_deleted_ui_visibility_to_counts(
    counts: dict[str, int],
    *,
    deleted_reason_counts: dict[str, int] | None = None,
    hidden_deleted_n: int | None = None,
) -> dict[str, int]:
    """Shrink ``counts['deleted']`` so the trash badge excludes hidden reasons."""
    out = dict(counts or {})
    deleted_n = int(out.get("deleted") or 0)
    if hidden_deleted_n is not None:
        out["deleted"] = max(0, deleted_n - max(0, int(hidden_deleted_n)))
        return out
    if deleted_reason_counts is not None:
        out["deleted"] = max(
            0, sum(int(v or 0) for v in deleted_reason_counts.values())
        )
    return out


def sqlite_jobs_list_data(
    *,
    queue: str | None,
    limit: int | None,
    offset: int,
    filters: dict[str, str] | None,
    list_stamps: Callable[..., list],
    count_by_status: Callable[..., dict[str, int]],
    count_open_stubs: Callable[..., int],
    get_revision: Callable[[], int],
    count_deleted_reason_raw: Callable[..., list] | None = None,
) -> dict:
    """SQLite-backed stamp page. Open does not load deleted payloads.

    Default tab (no extra filters): SQL LIMIT ~80 via idx_jobs_status.
    Extra filters: all stamps for that queue only, then Python match.
    Deleted queue excludes permanent always-on noise reasons from pages +
    badge counts; ``deleted_reason_counts`` carries full DB group totals.
    """
    revision = int(get_revision() or 0)
    hist = count_by_status()
    stub_n = 0
    try:
        stub_n = int(count_open_stubs(exclude_statuses=NON_OPEN_STATUSES) or 0)
    except TypeError:
        stub_n = int(count_open_stubs() or 0)
    counts = counts_from_status_histogram(hist, open_stub_n=stub_n)

    reason_counts: dict[str, int] | None = None
    if count_deleted_reason_raw is not None:
        reason_counts = rollup_deleted_reason_counts(count_deleted_reason_raw())
        counts = apply_deleted_ui_visibility_to_counts(
            counts, deleted_reason_counts=reason_counts
        )

    off = max(0, int(offset or 0))
    page_limit = None if limit is None else max(1, int(limit))
    active_filters = {k: v for k, v in (filters or {}).items() if v} or None
    need_scan = filters_need_full_queue_scan(queue, active_filters)

    stamp_kw: dict[str, Any] = {"fast": True, "readonly": True}
    if queue and queue != "all":
        if queue == "open":
            stamp_kw["exclude_statuses"] = NON_OPEN_STATUSES
            stamp_kw["exclude_open_stubs"] = True
        else:
            stamp_kw["statuses"] = _QUEUE_IN_STATUSES.get(queue) or (queue,)
            if queue == "deleted":
                stamp_kw["exclude_deleted_reasons"] = _HIDDEN_DELETED_REASON_SQL

    out: dict[str, Any]
    if not queue or queue == "all":
        jobs = list_stamps(**stamp_kw)
        if queue == "all":
            jobs = [j for j in jobs if not job_hidden_from_deleted_ui(j)]
        out = {"revision": revision, "jobs": jobs, "counts": counts}
    elif need_scan or page_limit is None:
        jobs = list_stamps(**stamp_kw)
        if queue == "deleted":
            jobs = [j for j in jobs if not job_hidden_from_deleted_ui(j)]
        out = {"revision": revision, "jobs": jobs, "counts": counts}
    else:
        page = list_stamps(limit=page_limit, offset=off, **stamp_kw)
        if queue == "deleted":
            page = [j for j in page if not job_hidden_from_deleted_ui(j)]
        total = int(counts.get(queue) or 0)
        out = {
            "revision": revision,
            "jobs": page,
            "counts": counts,
            "total": total,
            "list_scoped": True,
            "has_more": off + len(page) < total,
        }

    if reason_counts is not None:
        out["deleted_reason_counts"] = dict(reason_counts)
    return out


def _is_db_busy(exc: BaseException) -> bool:
    name = type(exc).__name__
    if name == "JobsDbBusy":
        return True
    if name == "OperationalError":
        msg = str(exc).lower()
        return "locked" in msg or "busy" in msg
    return False


def parse_jobs_list_query(qs: dict | None) -> JobsListQuery:
    """Parse GET /api/jobs paging + optional list filters.

    Missing ``limit`` keeps the full-list compat path. Filter params mirror the
    UI (mode/region/yoe/…) so ``total`` is the store-wide match count for the
    current chip, not the loaded page size.
    """
    qs = qs or {}
    limit_raw = _first_query_int(qs, "limit")
    offset_raw = _first_query_int(qs, "offset")
    since_raw = _first_query_int(qs, "since_rev")
    queue_raw = _first_query_str(qs, "queue")
    limit = None if limit_raw is None else max(1, min(int(limit_raw), MAX_PAGE_SIZE))
    offset = 0 if offset_raw is None else max(0, int(offset_raw))
    queue = queue_raw if queue_raw in VALID_QUEUES else None
    filters = parse_list_filter_params(qs)
    return JobsListQuery(
        limit=limit,
        offset=offset,
        since_rev=since_raw,
        queue=queue,
        filters=filters,
    )
# Deleted queue only needs identity + reason chips — not every ATS mirror URL.
_DELETED_LIST_KEYS = frozenset(
    {
        "id",
        "status",
        "title",
        "company",
        "company_key",
        "location",
        "source",
        "source_names",
        "deleted_at",
        "deleted_reason",
        "deleted_reasons",
        "date_posted",
        "date_posted_fallback",
        "posted_at_display",
        "pulled_at_display",
        "created_at",
        "updated_at",
        "closed_posting",
        "closed_posting_label",
        "has_description",
        "jd_incomplete",
        "work_mode",
        "region",
        "skill_tags",
        "job_url",
        "apply_url",
    }
)


_jobs_list_cache_lock = threading.Lock()
_jobs_list_build_lock = threading.Lock()
_jobs_list_cache: dict[str, Any] = {
    "mtime": None,
    "revision": None,
    "body_bytes": None,
    "etag": None,
    "fill_hold": None,
}


def invalidate_jobs_list_cache(cache: dict | None = None, lock: threading.Lock | None = None) -> None:
    target = cache if cache is not None else _jobs_list_cache
    with lock or _jobs_list_cache_lock:
        target.update(
            {
                "mtime": None,
                "revision": None,
                "body_bytes": None,
                "etag": None,
                "fill_hold": None,
                "counts": None,
            }
        )
        target["pages"] = OrderedDict()


def _cap_list_sources(raw: Any) -> list[dict] | None:
    if not isinstance(raw, list) or not raw:
        return None
    out: list[dict] = []
    for item in raw[:_MAX_LIST_SOURCES]:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("id") or item.get("source")
        entry: dict[str, Any] = {}
        if name:
            entry["name"] = name
        apply_url = item.get("apply_url") or item.get("url") or item.get("job_url")
        if apply_url:
            entry["apply_url"] = apply_url
        if entry:
            out.append(entry)
    return out or None


def _cap_list_alt_urls(raw: Any) -> list[str] | None:
    if not isinstance(raw, list) or not raw:
        return None
    urls: list[str] = []
    for u in raw:
        if isinstance(u, str) and u.strip():
            urls.append(u.strip())
        if len(urls) >= _MAX_LIST_ALT_URLS:
            break
    return urls or None


def _omit_empty_list_fields(out: dict) -> dict:
    """Drop null/empty optional stamps so 18k-row JSON stays Serve-friendly."""
    keep_false = {
        "has_description",
        "jd_incomplete",
        "resume_on_disk",
        "multi_opening",
        "staffing_agency",
        "c2c",
        "clearance",
        "us_person",
        "closed_posting",
    }
    slim: dict[str, Any] = {}
    for k, v in out.items():
        if v is None or v == "" or v == [] or v == {}:
            continue
        if v is False and k not in keep_false:
            continue
        slim[k] = v
    return slim


def slim_job_for_list(
    job: dict,
    *,
    resolve_resume_file: Callable[[dict], Path | None] | None = None,
    conventional_resume_filename: Callable[[dict], str] | None = None,
    root: Path | None = None,
) -> dict:
    """List payloads omit JD bodies — stamps from jobs.json only."""
    status = str(job.get("status") or "")
    out = {k: v for k, v in job.items() if k not in _LIST_DROP_KEYS}
    preview = (job.get("job_description") or "").strip()
    has_desc = bool(preview)
    out["has_description"] = has_desc
    stamped_incomplete = job.get("jd_incomplete")
    if has_desc:
        # Preview is often a 500-char trim of a complete jd_full. Never OR
        # looks_truncated_jd(preview) over a False stamp when the preview
        # points at jd_full — that misclassified nearly every complete JD.
        # Still catch stale False stamps when the *entire* body is a thin intro
        # (no jd_full pointer suffix).
        if isinstance(stamped_incomplete, bool):
            if stamped_incomplete:
                out["jd_incomplete"] = True
            elif preview_points_to_jd_full(preview):
                out["jd_incomplete"] = False
            else:
                out["jd_incomplete"] = looks_truncated_jd(preview)
        else:
            out["jd_incomplete"] = (
                False
                if preview_points_to_jd_full(preview)
                else looks_truncated_jd(preview)
            )
    elif isinstance(stamped_incomplete, bool):
        out["jd_incomplete"] = stamped_incomplete
    else:
        out["jd_incomplete"] = True

    if job.get("resume_on_disk") and resolve_resume_file is not None:
        disk = resolve_resume_file(job)
        resume_on_disk = disk is not None
    else:
        disk = None
        resume_on_disk = False
    out["resume_on_disk"] = resume_on_disk
    out["resume_display_name"] = (
        conventional_resume_filename(job)
        if resume_on_disk and conventional_resume_filename is not None
        else None
    )
    if not resume_on_disk:
        out["resume_path"] = None
    elif disk is not None and root is not None:
        try:
            out["resume_path"] = str(disk.relative_to(root))
        except ValueError:
            out["resume_path"] = str(disk)
    elif job.get("resume_path"):
        out["resume_path"] = job.get("resume_path")
    attach_list_date_displays(out, job)

    # Prefer compact source_names; keep a capped sources stub for URL chips.
    names = out.get("source_names")
    if not isinstance(names, list) or not names:
        derived: list[str] = []
        raw_sources = job.get("sources")
        if isinstance(raw_sources, list):
            for item in raw_sources:
                if isinstance(item, dict):
                    n = item.get("name") or item.get("id") or item.get("source")
                    if n:
                        derived.append(str(n))
                elif isinstance(item, str) and item.strip():
                    derived.append(item.strip())
        src = job.get("source")
        if src and str(src) not in derived:
            derived.insert(0, str(src))
        if derived:
            # de-dupe preserve order
            seen: set[str] = set()
            uniq: list[str] = []
            for n in derived:
                if n in seen:
                    continue
                seen.add(n)
                uniq.append(n)
            out["source_names"] = uniq
    capped_sources = _cap_list_sources(job.get("sources"))
    if capped_sources:
        out["sources"] = capped_sources
    else:
        out.pop("sources", None)
    capped_alts = _cap_list_alt_urls(job.get("alternate_urls"))
    if capped_alts:
        out["alternate_urls"] = capped_alts
    else:
        out.pop("alternate_urls", None)

    if status == "deleted" or status.startswith("skipped_"):
        out = {k: v for k, v in out.items() if k in _DELETED_LIST_KEYS}

    return _omit_empty_list_fields(out)


def _is_nest_list_status(status: str) -> bool:
    return status == "deleted" or status.startswith("skipped_")


def _jobs_for_page(jobs: list) -> list:
    """Live caseload first so page 0 is useful; nest/skipped trail."""
    live: list = []
    nest: list = []
    for job in jobs:
        status = str(job.get("status") or "") if isinstance(job, dict) else ""
        if _is_nest_list_status(status):
            nest.append(job)
        else:
            live.append(job)
    return live + nest


def jobs_list_counts(jobs: list) -> dict[str, int]:
    """Full-store sidebar counts. Open excludes needs_url stubs (match /api/stats).

    Deleted badge excludes permanent always-on noise reasons that stay in the
    store for rematch but are hidden from the Deleted UI.
    """
    counts = {key: 0 for key in COUNT_KEYS}
    for job in jobs:
        if not isinstance(job, dict):
            continue
        bucket = queue_bucket(job.get("status"))
        if bucket not in counts:
            continue
        if bucket == "open" and _is_needs_url_stub(job):
            continue
        if bucket == "deleted" and job_hidden_from_deleted_ui(job):
            continue
        counts[bucket] += 1
    return counts


def jobs_for_queue(jobs: list, queue: str | None) -> list:
    """Filter stamps for one sidebar tab. ``None`` / ``all`` keep the full list.

    Open matches the Open badge / ``counts.open``: exclude needs_url stubs so
    paged ``total`` is the URL-bearing Open universe, not open+stubs.
    Deleted omits hidden always-on permanent reasons (still in DB for rematch).
    """
    if not queue or queue == "all":
        if queue == "all":
            return [j for j in jobs if isinstance(j, dict) and not job_hidden_from_deleted_ui(j)]
        return list(jobs)
    out: list = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if queue_bucket(job.get("status")) != queue:
            continue
        if queue == "open" and _is_needs_url_stub(job):
            continue
        if queue == "deleted" and job_hidden_from_deleted_ui(job):
            continue
        out.append(job)
    return out


def _list_is_aggregator(url: str) -> bool:
    try:
        from apply_urls import is_aggregator_url

        return bool(is_aggregator_url(url))
    except Exception:
        return False


def _stamp_only_jd_loader(_job: dict) -> str:
    """Never open jd_full on the /api/jobs path — empty string keeps stamps only."""
    return ""


def jobs_matching_list_filters(
    jobs: list,
    filters: dict[str, str] | None,
) -> list:
    """Apply UI list filters using stamped fields only (no jd_full reads)."""
    if not filters:
        return list(jobs)
    # Drop empty values; mirror export normalize keys the matcher expects.
    norm = {k: str(v).strip() for k, v in filters.items() if v is not None and str(v).strip()}
    if not norm:
        return list(jobs)
    try:
        from jobs_export import job_matches_list_filters, job_matches_search
    except Exception:
        # Matcher unavailable — return unfiltered rather than 500 the list.
        return list(jobs)

    search_raw = norm.pop("search", "") or ""
    out: list = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if norm and not job_matches_list_filters(
            job,
            norm,
            jd_loader=_stamp_only_jd_loader,
            is_aggregator=_list_is_aggregator,
        ):
            continue
        if search_raw and not job_matches_search(
            job,
            search_raw,
            jd_loader=_stamp_only_jd_loader,
            jd_hits=None,
        ):
            continue
        out.append(job)
    return out


def jobs_list_response(
    data: dict,
    *,
    fill_hold: bool,
    remember_runtime: Callable[[dict], None] | None = None,
    slim: Callable[[dict], dict] | None = None,
    limit: int | None = None,
    offset: int = 0,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> dict:
    jobs = data.get("jobs") or []
    slim_fn = slim or (lambda j: slim_job_for_list(j))
    scoped = bool(data.get("list_scoped"))
    if remember_runtime is not None:
        for job in jobs:
            remember_runtime(job)
    counts = data.get("counts") if isinstance(data.get("counts"), dict) else None
    reason_counts = data.get("deleted_reason_counts")
    if not isinstance(reason_counts, dict):
        reason_counts = None
    if not counts:
        counts = jobs_list_counts(jobs)
        reason_counts = deleted_reason_counts_from_jobs(
            data.get("jobs_full") or jobs
        ) if reason_counts is None else reason_counts
    elif reason_counts is None and not scoped:
        # Full dump path: derive category totals from the same job list.
        reason_counts = deleted_reason_counts_from_jobs(jobs)
        counts = apply_deleted_ui_visibility_to_counts(
            counts, deleted_reason_counts=reason_counts
        )
    off = max(0, int(offset or 0))
    active_filters = {k: v for k, v in (filters or {}).items() if v}
    if scoped:
        window = jobs
        total = int(data["total"]) if data.get("total") is not None else len(window)
        has_more = data.get("has_more")
        if has_more is None:
            has_more = off + len(window) < total if limit is not None else False
    elif queue:
        scoped_jobs = jobs_for_queue(jobs, queue)
        scoped_jobs = jobs_matching_list_filters(scoped_jobs, active_filters)
        total = len(scoped_jobs)
        if limit is None:
            window = scoped_jobs
        else:
            window = scoped_jobs[off : off + max(1, int(limit))]
        has_more = off + len(window) < total if limit is not None else False
    elif limit is None:
        scoped_jobs = jobs_matching_list_filters(jobs, active_filters)
        window = scoped_jobs
        total = len(scoped_jobs)
        has_more = False
    else:
        scoped_jobs = _jobs_for_page(jobs)
        scoped_jobs = jobs_matching_list_filters(scoped_jobs, active_filters)
        total = len(scoped_jobs)
        window = scoped_jobs[off : off + max(1, int(limit))]
        has_more = off + len(window) < total
    out_jobs = [slim_fn(job) for job in window]
    payload = {
        "jobs": out_jobs,
        "fill_hold_active": bool(fill_hold),
        "revision": int(data.get("revision") or 0),
        "counts": counts,
    }
    if reason_counts is not None:
        payload["deleted_reason_counts"] = {
            str(k): int(v or 0) for k, v in reason_counts.items()
        }
    if queue:
        payload["queue"] = queue
    if active_filters:
        payload["filters"] = dict(sorted(active_filters.items()))
    if limit is not None:
        payload["total"] = total
        payload["limit"] = int(limit)
        payload["offset"] = off
        payload["has_more"] = bool(has_more)
    return payload


def _page_entry_key(
    fill_hold: bool,
    limit: int,
    offset: int,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> tuple:
    return (
        bool(fill_hold),
        int(limit),
        int(offset),
        queue or "",
        filters_cache_key(filters),
    )


def _revision_fresh(
    target: dict[str, Any],
    *,
    mtime: int,
    revision: int | None,
    use_revision_key: bool,
) -> bool:
    if use_revision_key:
        return revision is not None and target.get("revision") == revision
    return target.get("mtime") == mtime


def _cache_hit(
    target: dict[str, Any],
    *,
    mtime: int,
    revision: int | None,
    fill_hold: bool,
    use_revision_key: bool,
    limit: int | None = None,
    offset: int = 0,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> tuple[bytes, str] | None:
    if not _revision_fresh(
        target, mtime=mtime, revision=revision, use_revision_key=use_revision_key
    ):
        return None
    if limit is not None:
        pages = target.get("pages")
        if not isinstance(pages, dict):
            return None
        entry = pages.get(_page_entry_key(fill_hold, limit, offset, queue, filters))
        if not isinstance(entry, dict):
            return None
        cached_page = entry.get("body_bytes")
        etag = entry.get("etag")
        if cached_page is None or etag is None:
            return None
        return cached_page, str(etag)
    # Unpaged bodies are not keyed by filters — refuse cache when filters set.
    if filters_cache_key(filters):
        return None
    cached_body = target.get("body_bytes")
    if cached_body is None or target.get("fill_hold") != fill_hold:
        return None
    return cached_body, str(target["etag"])


def _store_list_cache(
    target: dict[str, Any],
    *,
    mtime: int,
    revision: int,
    fill_hold: bool,
    body: bytes,
    etag: str,
    limit: int | None,
    offset: int,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> None:
    if target.get("revision") != revision:
        target["pages"] = OrderedDict()
        target["body_bytes"] = None
        target["etag"] = None
    target["mtime"] = mtime
    target["revision"] = revision
    target["fill_hold"] = fill_hold
    if limit is None:
        if filters_cache_key(filters):
            # Do not poison the unpaged slot with a filtered subset.
            return
        if len(body) <= MAX_CACHED_BODY_BYTES:
            target["body_bytes"] = body
            target["etag"] = etag
        else:
            target["body_bytes"] = None
            target["etag"] = None
        return
    pages = target.get("pages")
    if not isinstance(pages, OrderedDict):
        pages = OrderedDict(pages or {})
        target["pages"] = pages
    key = _page_entry_key(fill_hold, limit, offset, queue, filters)
    pages[key] = {"body_bytes": body, "etag": etag}
    pages.move_to_end(key)
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict) and isinstance(parsed.get("counts"), dict):
            target["counts"] = parsed["counts"]
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    while len(pages) > MAX_CACHED_PAGES:
        pages.popitem(last=False)


def _list_etag(
    mtime: int,
    revision: int,
    fill_hold: bool,
    limit: int | None,
    offset: int,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> str:
    hold = 1 if fill_hold else 0
    if limit is None:
        etag = f'"{mtime:x}-{revision:x}-{hold}"'
    else:
        etag = f'"{mtime:x}-{revision:x}-{hold}-{int(limit):x}-{int(offset):x}"'
    if queue:
        etag = etag[:-1] + f'-{queue}"'
    fkey = filters_cache_key(filters)
    if fkey:
        # Keep etag token-safe (no quotes / spaces).
        safe = fkey.replace('"', "").replace(" ", "_")[:120]
        etag = etag[:-1] + f'-f{abs(hash(safe)) & 0xFFFFFFFF:x}"'
    return etag


def _unchanged_list_payload(
    *,
    revision: int,
    fill_hold: bool,
    limit: int | None,
    offset: int,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    payload: dict[str, Any] = {
        "jobs": [],
        "fill_hold_active": bool(fill_hold),
        "revision": int(revision),
        "unchanged": True,
    }
    if queue:
        payload["queue"] = queue
    active = {k: v for k, v in (filters or {}).items() if v}
    if active:
        payload["filters"] = dict(sorted(active.items()))
    if limit is not None:
        payload["limit"] = int(limit)
        payload["offset"] = int(offset)
        payload["has_more"] = False
    body = json.dumps(payload, separators=(",", ":")).encode()
    etag = f'"rev-{int(revision):x}-{1 if fill_hold else 0}"'
    if queue:
        etag = etag[:-1] + f'-{queue}"'
    fkey = filters_cache_key(filters)
    if fkey:
        safe = fkey.replace('"', "").replace(" ", "_")[:120]
        etag = etag[:-1] + f'-f{abs(hash(safe)) & 0xFFFFFFFF:x}"'
    return body, etag


def _busy_cached_page(
    target: dict[str, Any],
    *,
    fill_hold: bool,
    limit: int | None,
    offset: int,
    queue: str | None,
    filters: dict[str, str] | None,
) -> tuple[bytes, str] | None:
    """Serve last-good list page when SQLite is busy (ignore revision freshness)."""
    if limit is not None:
        pages = target.get("pages")
        if isinstance(pages, dict):
            entry = pages.get(_page_entry_key(fill_hold, limit, offset, queue, filters))
            if isinstance(entry, dict):
                body = entry.get("body_bytes")
                etag = entry.get("etag")
                if body is not None and etag is not None:
                    return body, str(etag)
            if pages:
                last = next(reversed(list(pages.values())))
                if isinstance(last, dict) and last.get("body_bytes") is not None:
                    return last["body_bytes"], str(last.get("etag") or '""')
    cached_body = target.get("body_bytes")
    etag = target.get("etag")
    if cached_body is not None and etag is not None:
        return cached_body, str(etag)
    return None


def cached_jobs_list_response(
    *,
    jobs_file: Path,
    read_jobs: Callable[[], dict],
    fill_hold_active: Callable[[], bool],
    build_response: Callable[[dict, bool], dict],
    cache: dict | None = None,
    lock: threading.Lock | None = None,
    get_revision: Callable[[], int] | None = None,
    limit: int | None = None,
    offset: int = 0,
    since_rev: int | None = None,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Build or reuse the slim /api/jobs body. Never takes a global jobs lock.

    Cache key is store ``revision`` + fill-hold verdict (mtime is kept for
    TOCTOU retry and JSON-mode fast hits). SQLite WAL commits often leave
    ``jobs.db`` mtime unchanged, so revision is the reliable stamp for list
    freshness. List filter dims (mode/region/…) are part of the page key so
    Remote vs Open totals do not collide.

    When ``get_revision`` is provided (SQLite), a cache hit avoids
    ``read_jobs()`` entirely — critical for 7k+ job pollers.

    On SQLite busy (~150ms), serve the last cached page or unchanged/304
    rather than waiting 60s.

    Paged responses (``limit`` set) are stored in a capped LRU. Unpaged
    bodies larger than ``MAX_CACHED_BODY_BYTES`` are returned but not kept.
    """
    target = cache if cache is not None else _jobs_list_cache
    cache_lock = lock or _jobs_list_cache_lock
    use_revision_key = get_revision is not None
    last_data: dict | None = None
    last_mtime = -1
    fill_hold = fill_hold_active()
    page_limit = None if limit is None else int(limit)
    page_offset = max(0, int(offset or 0))
    page_filters = {k: v for k, v in (filters or {}).items() if v} or None

    def _revision_now() -> tuple[int | None, bool]:
        if get_revision is None:
            return None, False
        try:
            return int(get_revision() or 0), False
        except (TypeError, ValueError):
            return None, False
        except Exception as exc:
            if _is_db_busy(exc):
                return None, True
            raise

    def _busy_fallback() -> tuple[bytes, str]:
        with cache_lock:
            hit = _busy_cached_page(
                target,
                fill_hold=fill_hold,
                limit=page_limit,
                offset=page_offset,
                queue=queue,
                filters=page_filters,
            )
            cached_rev = target.get("revision")
        if hit is not None:
            return hit
        rev = int(cached_rev or since_rev or 0)
        return _unchanged_list_payload(
            revision=rev,
            fill_hold=fill_hold,
            limit=page_limit,
            offset=page_offset,
            queue=queue,
            filters=page_filters,
        )

    if since_rev is not None:
        current, busy = _revision_now()
        if busy:
            return _busy_fallback()
        if current is None:
            with cache_lock:
                cached_rev = target.get("revision")
            if cached_rev is not None:
                current = int(cached_rev)
        if current is not None and current == int(since_rev):
            return _unchanged_list_payload(
                revision=current,
                fill_hold=fill_hold,
                limit=page_limit,
                offset=page_offset,
                queue=queue,
                filters=page_filters,
            )

    def _hit(mtime: int, revision: int | None) -> tuple[bytes, str] | None:
        return _cache_hit(
            target,
            mtime=mtime,
            revision=revision,
            fill_hold=fill_hold,
            use_revision_key=use_revision_key,
            limit=page_limit,
            offset=page_offset,
            queue=queue,
            filters=page_filters,
        )

    for _attempt in range(2):
        try:
            mtime = jobs_file.stat().st_mtime_ns
        except OSError:
            mtime = -1

        revision_hint, busy = _revision_now()
        if busy:
            return _busy_fallback()
        with cache_lock:
            hit = _hit(mtime, revision_hint)
            if hit is not None:
                return hit

        with _jobs_list_build_lock:
            with cache_lock:
                hit = _hit(mtime, revision_hint)
                if hit is not None:
                    return hit

            try:
                data = read_jobs()
            except Exception as exc:
                if _is_db_busy(exc):
                    return _busy_fallback()
                raise
            revision = int(data.get("revision") or 0)
            last_data = data
            last_mtime = mtime
            try:
                mtime_after = jobs_file.stat().st_mtime_ns
            except OSError:
                mtime_after = -1
            if mtime_after != mtime:
                # Writer landed mid-read — retry with a fresh snapshot.
                continue

            body = json.dumps(
                build_response(data, fill_hold), separators=(",", ":")
            ).encode()
            etag = _list_etag(
                mtime,
                revision,
                fill_hold,
                page_limit,
                page_offset,
                queue,
                page_filters,
            )
            with cache_lock:
                hit = _hit(mtime, revision)
                if hit is not None:
                    return hit
                _store_list_cache(
                    target,
                    mtime=mtime,
                    revision=revision,
                    fill_hold=fill_hold,
                    body=body,
                    etag=etag,
                    limit=page_limit,
                    offset=page_offset,
                    queue=queue,
                    filters=page_filters,
                )
            return body, etag

    # Unstable mtime after retry: return a correct body for this request
    # without poisoning the cache under a mismatched key.
    try:
        data = last_data if last_data is not None else read_jobs()
    except Exception as exc:
        if _is_db_busy(exc):
            return _busy_fallback()
        raise
    revision = int(data.get("revision") or 0)
    body = json.dumps(
        build_response(data, fill_hold), separators=(",", ":")
    ).encode()
    etag = _list_etag(
        last_mtime,
        revision,
        fill_hold,
        page_limit,
        page_offset,
        queue,
        page_filters,
    )
    return body, etag
