"""Stamp-only jobs list helpers for GET /api/jobs.

LAW: never open resumes/<id>/jd_full.txt and never re-parse salary / YOE /
work_mode / clearance from JD text on this path. Persist + background
backfill stamp jobs.json; detail and /api/jobs/search may read jd_full.
"""
from __future__ import annotations

import json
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
from apply_urls import job_has_concrete_listing_url  # noqa: E402
from discovery_complete import (  # noqa: E402
    deleted_reason_counts_from_jobs,
    is_silent_deleted_job,
    rollup_deleted_reason_counts,
)
from jd_quality import looks_truncated_jd, preview_points_to_jd_full  # noqa: E402
from job_list_dates import attach_list_date_displays  # noqa: E402
from stats_aggregate import _is_needs_url_stub, queue_bucket  # noqa: E402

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
MAX_CACHED_PAGES = 4
MAX_CACHED_BODY_BYTES = 262_144
VALID_QUEUES = frozenset(
    {"open", "applied", "ready", "stuck", "progress", "deleted", "all"}
)
COUNT_KEYS = ("open", "ready", "stuck", "progress", "applied", "deleted")
# Dupes tab payload caps. groups_total still counts every open company+title pair.
MAX_NEAR_DUP_OPEN_GROUPS = 64
MAX_NEAR_DUP_OPEN_IDS = 64
MAX_NEAR_DUP_FULL_GROUPS = 500
MAX_NEAR_DUP_FULL_IDS = 40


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
# Deleted queue: identity + reason + sidebar chip stamps — not ATS mirror URL
# bloat (sources / alternate_urls still dropped below). Chip stamps must match
# Open list so Excessive YOE / salary / mode rows stay visible without JD parse.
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
        "work_mode_fallback",
        "min_yoe",
        "min_yoe_fallback",
        "salary_min",
        "salary_max",
        "salary_min_fallback",
        "salary_max_fallback",
        "clearance",
        "us_person",
        "staffing_agency",
        "visa_sponsorship",
        "c2c",
        "multi_opening",
        "unresolved_apply_url",
        "region",
        "skill_tags",
        "job_url",
        "apply_url",
    }
)


class JobsListBusy(Exception):
    """Stamp build already has a waiter. HTTP should 503 so the UI retries."""


_jobs_list_cache_lock = threading.Lock()
_jobs_list_build_lock = threading.Lock()
# One builder plus one coalesced waiter. Further reload-storm GETs fail fast
# instead of blocking until Tailscale Serve turns the queue into 502s.
_jobs_list_slow_lock = threading.Lock()
_jobs_list_slow_slots = 0
_JOBS_LIST_SLOW_SLOTS = 2
_jobs_list_cache: dict[str, Any] = {
    "mtime": None,
    "revision": None,
    "body_bytes": None,
    "etag": None,
    "fill_hold": None,
}


def _acquire_jobs_list_slow_slot() -> None:
    global _jobs_list_slow_slots
    with _jobs_list_slow_lock:
        if _jobs_list_slow_slots >= _JOBS_LIST_SLOW_SLOTS:
            raise JobsListBusy("jobs list already building")
        _jobs_list_slow_slots += 1


def _release_jobs_list_slow_slot() -> None:
    global _jobs_list_slow_slots
    with _jobs_list_slow_lock:
        if _jobs_list_slow_slots > 0:
            _jobs_list_slow_slots -= 1


def jobs_list_cache_snapshot() -> dict[str, Any]:
    """Lightweight /api/jobs list cache stats for system health."""
    with _jobs_list_cache_lock:
        pages = _jobs_list_cache.get("pages")
        page_count = len(pages) if isinstance(pages, dict) else 0
        body = _jobs_list_cache.get("body_bytes")
        return {
            "revision": _jobs_list_cache.get("revision"),
            "etag": _jobs_list_cache.get("etag"),
            "fill_hold": _jobs_list_cache.get("fill_hold"),
            "body_bytes": len(body) if isinstance(body, (bytes, bytearray)) else None,
            "page_entries": page_count,
            "slow_slots_in_use": _jobs_list_slow_slots,
            "slow_slot_cap": _JOBS_LIST_SLOW_SLOTS,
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

    # Always resolve when a resolver is provided. Trusting a False/missing
    # resume_on_disk stamp without a disk check left Resume red even when
    # resumes/<id>/resume.pdf already existed (Generate was required only to
    # re-sync the stamp). True stamps are still re-checked so missing files
    # do not stay green.
    if resolve_resume_file is not None:
        disk = resolve_resume_file(job)
        resume_on_disk = disk is not None
    else:
        disk = None
        resume_on_disk = bool(job.get("resume_on_disk"))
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

    # Same rule as the portal catalog: a direct ATS/company URL clears a
    # stale Unresolved URL stamp. Does not write jobs.db.
    if out.get("unresolved_apply_url") and job_has_concrete_listing_url(job):
        out["unresolved_apply_url"] = False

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

    Deleted badge is visible categories only (silent prune reasons omitted).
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
        if bucket == "deleted" and is_silent_deleted_job(job):
            continue
        counts[bucket] += 1
    return counts


def jobs_for_queue(jobs: list, queue: str | None) -> list:
    """Filter stamps for one sidebar tab. ``None`` / ``all`` keep the full list.

    Open matches the Open badge / ``counts.open``: exclude needs_url stubs so
    paged ``total`` is the URL-bearing Open universe, not open+stubs.
    """
    if not queue or queue == "all":
        return list(jobs)
    out: list = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if queue_bucket(job.get("status")) != queue:
            continue
        if queue == "open" and _is_needs_url_stub(job):
            continue
        if queue == "deleted" and is_silent_deleted_job(job):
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
            require_jd=False,
        ):
            continue
        out.append(job)
    return out


def _region_stamp_matches(
    job: dict,
    region: str,
    region_for_location,
    is_clearly_non_us_location,
    is_india_location,
    india_only_sources,
) -> bool:
    """Region branch of production ``job_matches_list_filters``.

    Stamped us/india wins. India-only boards are India unless stamped.
    A blank location stays on US only. An unstamped India hit requires a
    clear India location, not the older inclusive unknown rule.
    """
    want = str(region or "").strip()
    if not want:
        return True
    stamped = str(job.get("region") or "").strip()
    if stamped.startswith("~"):
        return True
    if stamped in ("us", "india"):
        return stamped == want
    src = str(job.get("source") or "").strip().lower()
    if src in india_only_sources:
        return want != "us"
    loc = str(job.get("location") or "").strip()
    if loc.startswith("~"):
        return True
    if not loc:
        return want != "india"
    inferred = region_for_location(loc)
    if inferred in ("us", "india"):
        return inferred == want
    if want == "us":
        return not is_clearly_non_us_location(loc)
    if want == "india":
        return bool(is_india_location(loc))
    return True


def _region_match_helpers():
    from discovery_filters import (
        is_clearly_non_us_location,
        is_india_location,
        region_for_location,
    )
    from discovery_sources import INDIA_ONLY_SOURCE_IDS

    return (
        region_for_location,
        is_clearly_non_us_location,
        is_india_location,
        INDIA_ONLY_SOURCE_IDS,
    )


def job_matches_region_stamp(job: dict, region: str) -> bool:
    """Region list rule used by the Open key scan."""
    helpers = _region_match_helpers()
    return _region_stamp_matches(job, region, *helpers)


def filter_ids_for_region(rows: list, region: str) -> list[str]:
    """Ids whose stamp or location matches ``region``, in input order."""

    helpers = _region_match_helpers()
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jid = row.get("id")
        if not jid:
            continue
        if _region_stamp_matches(row, region, *helpers):
            out.append(str(jid))
    return out


def _region_key_sql(where_sql: str, *, indexed: bool = False) -> str:
    """``indexed`` reads the stored ``region_list`` column via the covering index.

    The partial index already applied the open-stub predicate, so this select
    does not parse ``payload_json``.
    """
    region_expr = (
        "region_list" if indexed else "json_extract(payload_json, '$.region')"
    )
    index_clause = " INDEXED BY idx_jobs_open_region_keys" if indexed else ""
    return (
        "SELECT id, location, source, created_at, "
        + region_expr
        + " AS region FROM jobs"
        + index_clause
        + " WHERE "
        + where_sql
        + " ORDER BY created_at DESC, id ASC"
    )


def _region_keys_from_rows(fetched) -> list[dict]:
    out: list[dict] = []
    for row in fetched:
        jid = row["id"]
        if not jid:
            continue
        region = row["region"]
        out.append(
            {
                "id": jid,
                "location": row["location"] if row["location"] is not None else "",
                "source": row["source"] if row["source"] is not None else "",
                "created_at": row["created_at"],
                "region": "" if region is None else region,
            }
        )
    return out


def _region_key_before(left: dict, right: dict) -> bool:
    """True when ``left`` sorts first for ``ORDER BY created_at DESC, id ASC``."""
    left_created = left.get("created_at")
    right_created = right.get("created_at")
    left_id = str(left.get("id") or "")
    right_id = str(right.get("id") or "")
    if left_created is None and right_created is None:
        return left_id < right_id
    if left_created is None:
        return False
    if right_created is None:
        return True
    if left_created != right_created:
        return str(left_created) > str(right_created)
    return left_id < right_id


def _merge_region_keys(left: list[dict], right: list[dict]) -> list[dict]:
    if not right:
        return left
    if not left:
        return right
    merged: list[dict] = []
    i = 0
    j = 0
    while i < len(left) and j < len(right):
        if _region_key_before(left[i], right[j]):
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    if i < len(left):
        merged.extend(left[i:])
    if j < len(right):
        merged.extend(right[j:])
    return merged


def _fetch_region_keys(
    conn, db, where_sql: str, params: list, *, indexed: bool = False
) -> list[dict]:
    return _region_keys_from_rows(
        db._hot_fetchall(
            conn, _region_key_sql(where_sql, indexed=indexed), list(params)
        )
    )


def _load_open_region_keys(db) -> list[dict]:
    """Open keys via ``idx_jobs_status``.

    ``status NOT IN (...)`` walks every row and parses JSON. Discovered is
    almost all of Open, so each open status is an index lookup plus the same
    stub predicate ``list_stamps`` uses. Rows are merged in stamp order.
    """
    stub = "NOT " + db._OPEN_STUB_SQL
    non_open = set(db._NON_OPEN_STATUSES)
    conn = None
    try:
        conn = db.connect_readonly_hot()
        indexed = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'index' "
                "AND name = 'idx_jobs_open_region_keys'"
            ).fetchone()
            is not None
        )
        status_rows = db._hot_fetchall(
            conn, "SELECT status FROM jobs GROUP BY status", []
        )
        open_statuses: list[str] = []
        null_status = False
        for row in status_rows:
            status = row["status"]
            if status is None:
                null_status = True
            elif status not in non_open:
                open_statuses.append(str(status))
        parts: list[list[dict]] = []
        if "discovered" in open_statuses:
            parts.append(
                _fetch_region_keys(
                    conn,
                    db,
                    "status = 'discovered' AND " + stub,
                    [],
                    indexed=indexed,
                )
            )
        for status in open_statuses:
            if status == "discovered":
                continue
            parts.append(
                _fetch_region_keys(
                    conn,
                    db,
                    "status = ? AND " + stub,
                    [status],
                    indexed=False,
                )
            )
        if null_status:
            parts.append(
                _fetch_region_keys(
                    conn, db, "status IS NULL AND " + stub, [], indexed=False
                )
            )
    finally:
        if conn is not None:
            conn.close()
    merged: list[dict] = []
    for part in parts:
        merged = _merge_region_keys(merged, part)
    return [
        {
            "id": row["id"],
            "location": row["location"],
            "source": row["source"],
            "region": row["region"],
        }
        for row in merged
    ]


def load_region_keys(queue: str) -> list[dict]:
    """Stamp-order id, location, and region. No chip payload and no JD text."""
    import jobs_db as db

    if str(queue or "") == "open":
        return _load_open_region_keys(db)
    where, params = db._stamp_where(
        status=None,
        statuses=None,
        queue=queue,
        exclude_open_stubs=False,
    )
    conn = None
    try:
        conn = db.connect_readonly_hot()
        if where:
            fetched = _fetch_region_keys(conn, db, where[len(" WHERE ") :], list(params))
        else:
            fetched = _region_keys_from_rows(
                db._hot_fetchall(
                    conn,
                    "SELECT id, location, source, created_at, "
                    "json_extract(payload_json, '$.region') AS region "
                    "FROM jobs ORDER BY created_at DESC, id ASC",
                    [],
                )
            )
    finally:
        if conn is not None:
            conn.close()
    return [
        {
            "id": row["id"],
            "location": row["location"],
            "source": row["source"],
            "region": row["region"],
        }
        for row in fetched
    ]


def load_chips_for_ids(ids: list[str]) -> list[dict]:
    """Chip rows for ``ids``, in that order. Page slice only — not the queue."""
    import jobs_db as db

    wanted = [str(i) for i in ids if i]
    if not wanted:
        return []
    by_id: dict[str, dict] = {}
    conn = None
    try:
        conn = db.connect_readonly_hot()
        for start in range(0, len(wanted), 400):
            chunk = wanted[start : start + 400]
            placeholders = ",".join("?" * len(chunk))
            sql = db._CHIP_LIST_SELECT + f" WHERE id IN ({placeholders})"
            for row in db._hot_fetchall(conn, sql, chunk):
                job = db._chip_job_from_row(row)
                if not isinstance(job, dict):
                    continue
                jid = str(job.get("id") or "")
                if jid:
                    by_id[jid] = job
    finally:
        if conn is not None:
            conn.close()
    return [by_id[i] for i in wanted if i in by_id]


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
    if remember_runtime is not None:
        for job in jobs:
            remember_runtime(job)
    pre_counts = data.get("counts")
    counts = (
        {k: int(pre_counts.get(k) or 0) for k in COUNT_KEYS}
        if isinstance(pre_counts, dict)
        else jobs_list_counts(jobs)
    )
    off = max(0, int(offset or 0))
    active_filters = {k: v for k, v in (filters or {}).items() if v}
    if data.get("page_already_sliced"):
        window = list(jobs)
        if data.get("page_total") is not None:
            total = int(data.get("page_total") or 0)
        else:
            total = len(window)
    elif queue:
        scoped = jobs_for_queue(jobs, queue)
        scoped = jobs_matching_list_filters(scoped, active_filters)
        total = len(scoped)
        if limit is None:
            window = scoped
        else:
            window = scoped[off : off + max(1, int(limit))]
    elif limit is None:
        scoped = jobs_matching_list_filters(jobs, active_filters)
        window = scoped
        total = len(scoped)
    else:
        scoped = _jobs_for_page(jobs)
        scoped = jobs_matching_list_filters(scoped, active_filters)
        total = len(scoped)
        window = scoped[off : off + max(1, int(limit))]
    out_jobs = [slim_fn(job) for job in window]
    reason_counts = data.get("deleted_reason_counts")
    if not isinstance(reason_counts, dict):
        reason_counts = deleted_reason_counts_from_jobs(jobs)
    payload = {
        "jobs": out_jobs,
        "fill_hold_active": bool(fill_hold),
        "revision": int(data.get("revision") or 0),
        "counts": counts,
        "deleted_reason_counts": {
            str(k): int(v) for k, v in reason_counts.items() if int(v or 0) > 0
        },
    }
    if queue:
        payload["queue"] = queue
    if active_filters:
        payload["filters"] = dict(sorted(active_filters.items()))
    if limit is not None:
        payload["total"] = total
        payload["limit"] = int(limit)
        payload["offset"] = off
        payload["has_more"] = off + len(out_jobs) < total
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
        return _apply_store_counts_to_list_bytes(cached_page), str(etag)
    # Unpaged bodies are not keyed by filters — refuse cache when filters set.
    if filters_cache_key(filters):
        return None
    cached_body = target.get("body_bytes")
    if cached_body is None or target.get("fill_hold") != fill_hold:
        return None
    return _apply_store_counts_to_list_bytes(cached_body), str(target["etag"])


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


def _apply_store_counts_to_list_bytes(body: bytes) -> bytes:
    """Re-patch cached list bodies with the latest store-wide queue counts."""
    try:
        payload = json.loads(body.decode())
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return body
    if not isinstance(payload, dict):
        return body
    try:
        from jobs_store import merge_store_counts_into_payload

        merge_store_counts_into_payload(payload)
    except Exception:
        return body
    return json.dumps(payload, separators=(",", ":")).encode()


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
    try:
        from jobs_store import merge_store_counts_into_payload

        merge_store_counts_into_payload(payload)
    except Exception:
        pass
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
    hold = 1 if fill_hold else 0
    if limit is None:
        etag = f'"rev-{int(revision):x}-{hold}"'
    else:
        etag = f'"rev-{int(revision):x}-{hold}-{int(limit):x}-{int(offset):x}"'
    if queue:
        etag = etag[:-1] + f'-{queue}"'
    fkey = filters_cache_key(filters)
    if fkey:
        safe = fkey.replace('"', "").replace(" ", "_")[:120]
        etag = etag[:-1] + f'-f{abs(hash(safe)) & 0xFFFFFFFF:x}"'
    return body, etag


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
    post_build: Callable[[dict], None] | None = None,
) -> tuple[bytes, str]:
    """Build or reuse the slim /api/jobs body. Never takes a global jobs lock.

    Cache key is store ``revision`` + fill-hold verdict (mtime is kept for
    TOCTOU retry and JSON-mode fast hits). SQLite WAL commits often leave
    ``jobs.db`` mtime unchanged, so revision is the reliable stamp for list
    freshness. List filter dims (mode/region/…) are part of the page key so
    Remote vs Open totals do not collide.

    When ``get_revision`` is provided (SQLite), a cache hit avoids
    ``read_jobs()`` entirely — critical for 7k+ job pollers.

    Paged responses (``limit`` set) are stored in a capped LRU. Unpaged
    bodies larger than ``MAX_CACHED_BODY_BYTES`` are returned but not kept.

    ``fill_hold_active()`` runs only on a stamp cache miss (list path uses a
    memo-only verdict — never CIM/process snapshot). ``since_rev``
    unchanged and revision/mtime hits reuse the memoized fill-hold bit
    already stored on the cache — list GETs must not fork CIM/PowerShell.
    """
    target = cache if cache is not None else _jobs_list_cache
    cache_lock = lock or _jobs_list_cache_lock
    use_revision_key = get_revision is not None
    last_data: dict | None = None
    last_mtime = -1
    page_limit = None if limit is None else int(limit)
    page_offset = max(0, int(offset or 0))
    page_filters = {k: v for k, v in (filters or {}).items() if v} or None

    def _maybe_post_build(data: dict) -> None:
        if post_build is None or not isinstance(data, dict):
            return
        if not data.get("page_already_sliced"):
            return
        try:
            post_build(data)
        except Exception:
            pass

    def _cached_hold() -> bool | None:
        hold = target.get("fill_hold")
        return None if hold is None else bool(hold)

    if since_rev is not None:
        current = None
        if get_revision is not None:
            try:
                current = int(get_revision() or 0)
            except (TypeError, ValueError):
                current = None
        if current is None:
            with cache_lock:
                cached_rev = target.get("revision")
            if cached_rev is not None:
                current = int(cached_rev)
        if current is not None and current == int(since_rev):
            with cache_lock:
                hold = _cached_hold()
            return _unchanged_list_payload(
                revision=current,
                fill_hold=bool(hold) if hold is not None else False,
                limit=page_limit,
                offset=page_offset,
                queue=queue,
                filters=page_filters,
            )

    def _hit(
        mtime: int, revision: int | None, fill_hold: bool
    ) -> tuple[bytes, str] | None:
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

    try:
        mtime0 = jobs_file.stat().st_mtime_ns
    except OSError:
        mtime0 = -1
    try:
        revision_hint0 = get_revision() if get_revision is not None else None
    except Exception as exc:
        if type(exc).__name__ != "JobsDbBusy":
            raise
        raise JobsListBusy("revision busy") from exc
    with cache_lock:
        cached_hold = _cached_hold()
        if cached_hold is not None and _revision_fresh(
            target,
            mtime=mtime0,
            revision=revision_hint0,
            use_revision_key=use_revision_key,
        ):
            hit = _hit(mtime0, revision_hint0, cached_hold)
            if hit is not None:
                return hit

    # Miss only. Reuse the last fill-hold bit when the store revision moved
    # (poll writes) so list GETs never CIM-herd. write_jobs clears fill_hold.
    with cache_lock:
        cached_hold = _cached_hold()
    if cached_hold is not None:
        fill_hold = bool(cached_hold)
    else:
        # List first-paint must not CIM. A hung Win32 process snapshot
        # serialized every /api/jobs behind `_jobs_list_build_lock`.
        fill_hold = False
        with cache_lock:
            if target.get("fill_hold") is None:
                target["fill_hold"] = False

    slow_ticket = False
    try:
        for _attempt in range(2):
            try:
                mtime = jobs_file.stat().st_mtime_ns
            except OSError:
                mtime = -1

            revision_hint = get_revision() if get_revision is not None else None
            with cache_lock:
                hit = _hit(mtime, revision_hint, fill_hold)
                if hit is not None:
                    return hit

            if not slow_ticket:
                _acquire_jobs_list_slow_slot()
                slow_ticket = True

            with _jobs_list_build_lock:
                with cache_lock:
                    hit = _hit(mtime, revision_hint, fill_hold)
                    if hit is not None:
                        return hit

                data = read_jobs()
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
                    hit = _hit(mtime, revision, fill_hold)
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
                _maybe_post_build(data)
                return body, etag

        # Unstable mtime after retry: return a correct body for this request
        # without poisoning the cache under a mismatched key.
        data = last_data if last_data is not None else read_jobs()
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
        if last_data is not None:
            _maybe_post_build(data)
        return body, etag
    finally:
        if slow_ticket:
            _release_jobs_list_slow_slot()


def _near_duplicate_company_key(job: dict) -> str:
    persisted = str(job.get("company_key") or "").strip().lower()
    if persisted:
        return persisted
    from text_normalize import normalize_company

    return normalize_company(job.get("company"))


def _near_dup_member_stub(job: dict) -> dict[str, str]:
    apply = str(job.get("apply_url") or job.get("job_url") or "").strip()
    return {
        "id": str(job.get("id") or "").strip(),
        "company": str(job.get("company") or "").strip(),
        "title": str(job.get("title") or "").strip(),
        "apply_url": apply,
        "source": str(job.get("source") or "").strip(),
    }


def _near_dup_group_confidence(members: list[dict]) -> str:
    """UI signal only. same_apply_url is the only group Hide extras may touch."""
    if len(members) < 2:
        return "ambiguous"
    from apply_urls import normalize_url

    keys: list[str] = []
    for member in members:
        if not isinstance(member, dict):
            continue
        raw = str(member.get("apply_url") or "").strip()
        if not raw:
            continue
        keys.append(normalize_url(raw) or raw)
    if len(keys) < 2:
        return "ambiguous"
    return "same_apply_url" if len(set(keys)) == 1 else "similar_title"


def summarize_open_near_duplicates(
    jobs: list,
    *,
    max_groups: int | None = MAX_NEAR_DUP_OPEN_GROUPS,
    max_ids_per_group: int | None = MAX_NEAR_DUP_OPEN_IDS,
) -> dict[str, Any]:
    """Near-duplicate open listings by normalized company+title. No JD reads."""
    from text_normalize import normalize_title

    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for job in jobs:
        if not isinstance(job, dict):
            continue
        if queue_bucket(job.get("status")) != "open":
            continue
        if _is_needs_url_stub(job):
            continue
        company_key = _near_duplicate_company_key(job)
        title_key = normalize_title(job.get("title"))
        if not company_key or not title_key:
            continue
        key = (company_key, title_key)
        group = buckets.get(key)
        if group is None:
            group = {
                "company_key": company_key,
                "title_key": title_key,
                "company": str(job.get("company") or "").strip() or "(unknown company)",
                "title": str(job.get("title") or "").strip() or "(unknown title)",
                "count": 0,
                "job_ids": [],
                "members": [],
            }
            buckets[key] = group
        group["count"] = int(group.get("count") or 0) + 1
        jid = str(job.get("id") or "").strip()
        if not jid:
            continue
        under_cap = (
            max_ids_per_group is None
            or len(group["job_ids"]) < int(max_ids_per_group)
        )
        if under_cap:
            group["job_ids"].append(jid)
            group["members"].append(_near_dup_member_stub(job))

    groups = [g for g in buckets.values() if int(g.get("count") or 0) > 1]
    groups.sort(
        key=lambda g: (
            -int(g.get("count") or 0),
            str(g.get("company_key") or ""),
            str(g.get("title_key") or ""),
        )
    )
    shown = groups if max_groups is None else groups[: int(max_groups)]
    return {
        "groups_total": len(groups),
        "jobs_total": sum(int(g.get("count") or 0) for g in groups),
        "truncated": len(groups) > len(shown),
        "pending": False,
        "groups": [
            {
                "company": str(g.get("company") or ""),
                "title": str(g.get("title") or ""),
                "count": int(g.get("count") or 0),
                "company_key": str(g.get("company_key") or ""),
                "title_key": str(g.get("title_key") or ""),
                "job_ids": [str(i) for i in (g.get("job_ids") or []) if str(i)],
                "members": [
                    m
                    for m in (g.get("members") or [])
                    if isinstance(m, dict) and str(m.get("id") or "").strip()
                ],
                "members_truncated": int(g.get("count") or 0) > len(g.get("job_ids") or []),
                "confidence": _near_dup_group_confidence(g.get("members") or []),
            }
            for g in shown
        ],
    }


def open_near_duplicates_full_payload() -> dict:
    """On-demand Dupes payload. Identity columns only — no jd_full reads."""
    import jobs_db as jdb
    from jobs_store import slim_job_for_list

    keys = jdb.list_open_near_dup_keys(readonly=True, fast=True)
    near = summarize_open_near_duplicates(
        keys,
        max_groups=MAX_NEAR_DUP_FULL_GROUPS,
        max_ids_per_group=MAX_NEAR_DUP_FULL_IDS,
    )
    revision = int(jdb.get_revision(readonly=True, fast=True) or 0)
    return {
        "revision": revision,
        "near_duplicate_open": near,
        "jobs": [],
    }
