#!/usr/bin/env python3
"""Local-only command-center dashboard for the job-hunter agent.

No external deps (stdlib http.server). Reads/writes jobs.json as the
source of truth. Answering a stuck job resumes that job's own agent
session via `openclaw agent --agent job-hunter --session-key <key> --message <answer>`.
"""
from __future__ import annotations

import concurrent.futures
import contextvars
import hashlib
import hmac
import html
import gzip
import json
import os
import re
import secrets
import urllib.error
import urllib.request
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent.parent
DASHBOARD_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(DASHBOARD_DIR))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
from jobhunter.platform.lock import LOCK_EX, LOCK_SH, LOCK_UN, flock  # noqa: E402
from jobhunter.platform.paths import python_bin as _python_bin  # noqa: E402
from partyrock_config import (  # noqa: E402
    load_partyrock_urls,
    partyrock_mode_label,
    partyrock_url,
)
from partyrock_tabs import (  # noqa: E402
    close_idle_partyrock_tabs,
    close_job_partyrock_tab,
)
from chrome_for_testing import (  # noqa: E402
    ensure_partyrock_browser_direct,
    partyrock_exclude_markers,
    partyrock_user_data_dir,
)
# OpenClaw-free replacement modules (sibling files in dashboard/). These make
# the whole pipeline run with the `openclaw` binary/runtime completely absent:
#   agent_runner   → direct DeepSeek tool-loop (replaces `openclaw agent`)
#   scheduler_mod  → in-process daily discovery (replaces `openclaw cron`)
#   run_guard      → local flock double-start guard (replaces `sessions list`)
#   approvals_store→ local exec-approvals JSON (replaces `approvals allowlist add`)
import agent_runner  # noqa: E402
import approvals_store  # noqa: E402
import run_guard  # noqa: E402
import scheduler as scheduler_mod  # noqa: E402
from stats_aggregate import aggregate_stats  # noqa: E402
from copy_kit import build_copy_kit, build_dummy_keyword_gap  # noqa: E402
from discovery_sources import (  # noqa: E402
    ADZUNA_MISSING_KEYS_DETAIL,
    ATS_SOURCE_IDS,
    BROKEN_SOURCE_DETAIL,
    BROKEN_SOURCE_IDS,
    DISCOVERY_SOURCE_DEFS,
    DISCOVERY_SOURCE_IDS,
    INDIA_ONLY_SOURCE_IDS,
    INDIA_SOURCE_SCRIPTS,
    PRE_ATS_SOURCE_IDS,
    RECENCY_SOURCE_IDS,
    SCOUT_SOURCE_IDS,
    US_FEED_LOG_LABEL_TO_ID,
    US_FEED_SOURCE_IDS,
    US_FEED_SOURCE_SCRIPTS,
    EXPRESSKAAM_SCRIPT,
    adzuna_api_keys_present,
    discovery_source_health,
)
from discovery_normalize import (  # noqa: E402
    BUILTIN_DEFAULT_DAYS,
    BUILTIN_SUPPORTED_DAYS,
    SOURCE_DAYS_DEFAULT,
    SOURCE_DAYS_MAX,
    SOURCE_DAYS_MIN,
    clamp_source_days as _clamp_source_days,
    coerce_bool as _coerce_bool,
    load_source_days_from_raw as _load_source_days_from_raw,
    normalize_ats_fetch_mode as _normalize_ats_fetch_mode,
    normalize_builtin_days_since_updated,
    normalize_default_days,
    normalize_source_days,
    normalize_source_days_map,
)
import poll_discovery_pause as _poll_discovery_pause  # noqa: E402
import poll_orchestrator as _poll_orchestrator  # noqa: E402
from http_enrich import (  # noqa: E402
    try_enqueue_job_action as _try_enqueue_job_action,
    try_handle_work_queue_get as _http_work_queue_get,
)
from http_health import (  # noqa: E402
    handle_get_build as _http_get_build,
    handle_get_health as _http_get_health,
    handle_head_probe as _http_head_probe,
)
from http_system_health import (  # noqa: E402
    try_handle_get as _http_system_health_get,
)
from http_jobs import (  # noqa: E402
    handle_get_jobs as _http_get_jobs,
    handle_get_near_duplicates as _http_get_near_duplicates,
    handle_head_jobs as _http_head_jobs,
)
from http_jobs_detail import (  # noqa: E402
    try_handle_get as _http_jobs_detail_get,
)
from http_discovery import (  # noqa: E402
    try_handle_get as _http_discovery_get,
    try_handle_post as _http_discovery_post,
)
from http_settings import (  # noqa: E402
    try_handle_get as _http_settings_get,
    try_handle_post as _http_settings_post,
)
from http_poll import (  # noqa: E402
    try_handle_get as _http_poll_get,
    try_handle_post as _http_poll_post,
)
from http_ops import (  # noqa: E402
    try_handle_get as _http_ops_get,
    try_handle_post as _http_ops_post,
    try_handle_post_raw as _http_ops_post_raw,
)
from http_cron import (  # noqa: E402
    try_handle_get as _http_cron_get,
    try_handle_post as _http_cron_post,
)
from http_profile import (  # noqa: E402
    try_handle_get as _http_profile_get,
    try_handle_post as _http_profile_post,
)
from http_jobs_write import (  # noqa: E402
    JOB_ACTION_POST as _JOB_ACTION_POST_TABLE,
    try_handle_delete as _http_jobs_write_delete,
    try_handle_get as _http_jobs_write_get,
    try_handle_post as _http_jobs_write_post,
    try_handle_resume_upload as _http_jobs_write_resume_upload,
)
from http_static import (  # noqa: E402
    static_cache_control as _static_cache_control,
    try_handle_get as _http_static_get,
    try_handle_head as _http_static_head,
)
from http_portal import (  # noqa: E402
    get_portal_user as _b_get_portal_user,
    reject_if_portal_user_on_admin as _b_reject_portal_user_on_admin,
    try_handle_delete as _b_portal_delete,
    try_handle_get as _b_portal_get,
    try_handle_head as _b_portal_head,
    try_handle_post as _b_portal_post,
    try_handle_resume_post as _b_portal_resume_post,
)
from portal_raw_jd import try_handle_raw_description as _portal_raw_jd_get  # noqa: E402
from portal_resume import MAX_RESUME_REQUEST_BYTES as _PORTAL_RESUME_MAX_REQUEST  # noqa: E402
from jobs_list import (  # noqa: E402
    DEFAULT_PAGE_SIZE as _JOBS_LIST_DEFAULT_PAGE_SIZE,
    QUEUE_PAGE_SIZE as _JOBS_LIST_QUEUE_PAGE_SIZE,
    cached_jobs_list_response as _cached_jobs_list_response_impl,
    invalidate_jobs_list_cache as _invalidate_jobs_list_cache_impl,
    jobs_list_response as _jobs_list_response_impl,
    parse_jobs_list_query as _parse_jobs_list_query,
    slim_job_for_list as _slim_job_for_list_impl,
)
from jd_search import search_jobs_jd_tokens as _search_jobs_jd_tokens_impl  # noqa: E402
from apply_urls import is_aggregator_url, normalize_url  # noqa: E402
from blocked_urls import (  # noqa: E402
    block_deleted_job,
    block_deleted_jobs_batch,
    is_url_blocked,
    unblock_job,
)
from resume_publish import (  # noqa: E402
    conventional_resume_filename,
    publish_resume_to_by_company,
)
from jobs_lock import (  # noqa: E402
    JobsWriteRefused,
    backup_jobs_file,
    jobs_list_count,
    locked_jobs_for_write as _jl_locked_jobs_for_write,
    refuse_jobs_collapse,
    use_jobs_db as _jl_use_jobs_db,
)
import jobs_lock as _jobs_lock_mod  # noqa: E402
import jobs_db as _jobs_db_mod  # noqa: E402
from text_normalize import stamp_company_key, backfill_company_keys  # noqa: E402
from adaptive_recency import (  # noqa: E402
    ADAPTIVE_DAYS_CAP,
    ADAPTIVE_DAYS_FLOOR,
    adaptive_recency_days,
    newest_job_age_days_from_file,
    parse_iso_datetime,
    snap_builtin_days,
)
from jd_quality import looks_truncated_jd  # noqa: E402
import dashboard_auth as _dashboard_auth_mod  # noqa: E402
from discovery_complete import (  # noqa: E402
    cleanup_needs_work,
    ALWAYS_ON_PRUNE_REASONS,
    AUTO_PRUNE_REASONS,
    COMPLETION_PHASES,
    CHECKPOINT_VERSION,
    HIDDEN_FROM_DELETED_UI_REASONS,
    INGEST_TITLE_LOCATION_PRUNE_REASONS,
    KEEP_ON_BULK_EMPTY_DELETED_REASONS,
    POST_ENRICH_PRUNE_REASONS,
    POST_INGEST_EVENT_PRUNE_REASONS,
    SILENT_PRUNE_REASONS,
    STALE_PRUNE_REASON,
    STALE_PRUNE_TZ,
    et_today_iso,
    seconds_until_next_midnight_et,
    completion_all_done,
    default_completion,
    discovery_auto_resolve_enabled,
    discovery_backfill_jd_enabled,
    listing_path_key,
    maintenance_needs_work,
    mark_phase_done,
    needs_completion,
    next_incomplete_phase,
    normalize_completion,
    scan_orphan_listings,
    scout_missing_regions,
    scrape_work_remaining,
    soft_nest_prune_reasons,
    with_always_on_prune_reasons,
)
import discovery_streaming as _discovery_streaming  # noqa: E402
from discovery_filters import STALE_LISTING_MAX_AGE_DAYS  # noqa: E402


def filter_jobs_for_export(*args, **kwargs):
    """Lazy: openpyxl/fpdf stay off the dashboard RSS until an export POST."""
    from jobs_export import filter_jobs_for_export as _impl

    return _impl(*args, **kwargs)


def build_jobs_export_pdf(*args, **kwargs):
    from jobs_export import build_jobs_export_pdf as _impl

    return _impl(*args, **kwargs)


def build_jobs_export_xlsx(*args, **kwargs):
    from jobs_export import build_jobs_export_xlsx as _impl

    return _impl(*args, **kwargs)


JOBS_FILE = ROOT / "jobs.json"
# Same lock file scripts/jobs_lock.py uses - update_job.py and
# write_discovered_jobs.py run as separate OS processes with no visibility
# into this server's in-memory _lock, so a real file lock is what actually
# keeps a status update here from racing a discovery run's bulk write (or
# vice versa). _lock still serializes this process's own threads; this
# additionally guards against every other process that touches the file.
JOBS_LOCK_FILE = JOBS_FILE.with_suffix(".json.lock")
# SQLite store. JOBHUNTER_JOBS_DB points local dev at data/local-dev/jobs.db
# so this process never opens the prod file. See scripts/run_local_dashboard.sh.
JOBS_DB_FILE = _jobs_db_mod.get_db_path()
# Keep module paths aligned so flock + RMW hit the same files as scripts/.
_jobs_lock_mod.JOBS_FILE = JOBS_FILE
_jobs_lock_mod.LOCK_FILE = JOBS_LOCK_FILE
_jobs_db_mod.set_db_path(JOBS_DB_FILE)


def jobs_cache_stamp_path() -> Path:
    """mtime gate for /api/jobs list cache (DB file when SQLite is active)."""
    if _jl_use_jobs_db():
        return Path(_jobs_db_mod.get_db_path())
    return JOBS_FILE
PROFILE_FILE = ROOT / "profile.json"
STATIC_DIR = Path(__file__).parent / "static"
DASHBOARD_PORT_FILE = ROOT / "logs" / "dashboard_port"
DASHBOARD_STARTED_AT = datetime.now(timezone.utc).isoformat()
_dashboard_bound_port: int = 8787


def _compute_dashboard_build_id() -> str:
    """Short stamp for cache-bust + /api/build (git + static digest)."""
    return _dashboard_auth_mod.compute_dashboard_build_id(ROOT, STATIC_DIR)


# Auth helpers (tests + launch scripts import these from server).
SESSION_IDLE_TIMEOUT_S = _dashboard_auth_mod.SESSION_IDLE_TIMEOUT_S


def _dashboard_password() -> str | None:
    return _dashboard_auth_mod.dashboard_password(ROOT)


def _dashboard_guest_password() -> str | None:
    return _dashboard_auth_mod.dashboard_guest_password(ROOT)


def _auth_required() -> bool:
    return _dashboard_auth_mod.auth_required(ROOT)


def _open_bind_needs_auth(host: str) -> bool:
    return _dashboard_auth_mod.open_bind_needs_auth(host, ROOT)


def _assert_bind_allowed(host: str) -> None:
    _dashboard_auth_mod.assert_bind_allowed(host, ROOT)


def _session_signing_key() -> bytes:
    return _dashboard_auth_mod.session_signing_key(ROOT)


def _issue_session_token(role: str) -> str:
    return _dashboard_auth_mod.issue_session_token(ROOT, role)


def _parse_session_token(token: str) -> tuple[bool, str | None]:
    return _dashboard_auth_mod.parse_session_token(ROOT, token)


def _session_token_valid(token: str) -> bool:
    return _dashboard_auth_mod.session_token_valid(ROOT, token)


def _session_token_role(token: str) -> str | None:
    return _dashboard_auth_mod.session_token_role(ROOT, token)


def _session_token_idle_exp(token: str) -> int | None:
    return _dashboard_auth_mod.session_token_idle_exp(token)


def _guest_runtime_status() -> dict:
    return _dashboard_auth_mod.guest_runtime_status()


def _guest_discovery_status() -> dict:
    return _dashboard_auth_mod.guest_discovery_status()


DASHBOARD_BUILD_ID = _compute_dashboard_build_id()

# One copy of the shell per build. Deploy restarts the process, which drops this.
_STATIC_BYTE_CACHE: dict[tuple[str, int, int], bytes] = {}
_STATIC_BYTE_NAMES = {
    "index.html",
    "app.js",
    "job_sort.js",
    "filters_snapshot.js",
    "discovery-pipeline.js",
}


def _read_static_bytes(path: Path) -> bytes:
    """Read a build asset once per mtime. Other files always hit disk."""
    if path.name not in _STATIC_BYTE_NAMES:
        return path.read_bytes()
    try:
        st = path.stat()
        key = (str(path), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return path.read_bytes()
    cached = _STATIC_BYTE_CACHE.get(key)
    if cached is not None:
        return cached
    data = path.read_bytes()
    if len(_STATIC_BYTE_CACHE) > 8:
        _STATIC_BYTE_CACHE.clear()
    _STATIC_BYTE_CACHE[key] = data
    return data


class DashboardHTTPServer(ThreadingHTTPServer):
    """Bind with SO_REUSEADDR *before* listen so Refresh can reclaim :8787."""

    allow_reuse_address = True
    request_queue_size = 64


def _remember_bound_port(port: int) -> None:
    global _dashboard_bound_port
    _dashboard_bound_port = int(port)
    _dashboard_auth_mod.remember_bound_port(port)
    try:
        DASHBOARD_PORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        DASHBOARD_PORT_FILE.write_text(str(int(port)), encoding="utf-8")
    except OSError as e:
        print(f"warn: could not write dashboard_port: {e}")


def dashboard_build_info(*, port: int | None = None) -> dict:
    return {
        "build_id": DASHBOARD_BUILD_ID,
        "started_at": DASHBOARD_STARTED_AT,
        "port": port
        or int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip() or "8787"),
        "sticky_port": port
        if port is not None
        else _dashboard_bound_port,
    }


def _resolve_bin(env_var: str, name: str, default: str) -> str:
    """Resolve an external binary: explicit env override → PATH lookup →
    the macOS Homebrew default. Keeps the existing macOS behavior as the
    final fallback while letting Linux/containers point at their own path
    (or find it on PATH). A missing binary is not fatal here — the value is
    only invoked on demand, so the dashboard still starts if it's absent.

    On Windows, never fall back to a Homebrew path (``/opt/homebrew/...``) —
    that produces a confusing WinError 2 and can cascade into agent fallback
    that then blows up on UTF-8 ``PLAYBOOK.md`` reads under cp1252.
    """
    override = (os.environ.get(env_var) or "").strip()
    if override:
        return override
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        return name
    return default


TECTONIC_BIN = _resolve_bin("JOBHUNTER_TECTONIC_BIN", "tectonic", "/opt/homebrew/bin/tectonic")
PYTHON_BIN = str(_python_bin())
SKYVERN_PYTHON = ROOT / "skyvern_runtime" / "venv" / "bin" / "python"
FASTFILL_SCRIPT = ROOT / "scripts" / "fastfill" / "fast_fill.py"
HYBRID_FILL_SCRIPT = ROOT / "skyvern_runtime" / "scripts" / "hybrid_fill.py"
SCOUT_SCRIPT = ROOT / "scripts" / "scout.py"
LISTINGS_DIR = ROOT / "listings"
EXEC_APPROVALS_FILE = Path.home() / ".openclaw" / "exec-approvals.json"
CRON_JOB_NAME = "job-hunter-daily"
DISCOVERY_SESSION_KEY = "agent:job-hunter:discovery"
DISCOVERY_LAST_RUN_FILE = Path(__file__).parent / "discovery_last_run.json"
DISCOVERY_SETTINGS_FILE = ROOT / "logs" / "discovery_settings.json"
# SOURCE_DAYS_* / BUILTIN_* imported from discovery_normalize (stable re-export).
# Incomplete checkpoints older than this are cleared on hydrate (not resumable).
CHECKPOINT_MAX_AGE_DAYS = 7
# Auto-abort when the same discovery phase shows no progress this long.
DISCOVERY_HUNG_PHASE_S = 20 * 60
# Force-finish when Abort has been stuck (e.g. mid-prune JSON sweep) this long.
DISCOVERY_STUCK_ABORT_S = 90
PRUNE_SETTINGS_FILE = ROOT / "logs" / "prune_settings.json"
PRUNE_REASON_CODES = (
    # Personal fit (clearance, YOE, citizenship, management, non-US) is a
    # filter, not a prune code. Historical deleted rows may still carry
    # those strings; the dialog no longer offers them.
    "not_relevant",
    "stale_listing",
    "missing_url",
    "missing_jd",
    "unresolved_apply_url",
    # ATS apply/listing URL dead (404/410 / known closed page). Concrete
    # deleted_reason stamped per hit: dead/404, closed/lever, …
    "closed_posting",
)
# Default prune checkboxes: everything except opt-in unresolved_apply_url.
DEFAULT_PRUNE_REASONS = tuple(
    code for code in PRUNE_REASON_CODES if code != "unresolved_apply_url"
)
_PRUNE_REASON_ALIASES = {
    "apply_resolve_failed": "unresolved_apply_url",
    "dead_apply_url": "closed_posting",
}
# Retired prune codes still seen in old prune_settings.json / Deleted rows.
_LEGACY_PRUNE_REASON_CODES = frozenset({"staffing", "contract", "c2c"})
# Bounded HTTP liveness batch per scheduled / manual prune (oldest ATS first).
CLOSED_POSTING_PRUNE_LIMIT = 40
CLOSED_POSTING_PRUNE_BATCHES = 5
CLOSED_POSTING_PRUNE_CONCURRENCY = 6
CLOSED_POSTING_PRUNE_TIMEOUT_S = 12.0
# STALE_LISTING_MAX_AGE_DAYS is the discovery_filters cap (15), re-exported above.
PRUNE_INTERVALS_S = (0, 300, 900, 3600, 86400)
# Heal scans today plus this many prior calendar days for unmerged listings.
# Day-roll otherwise strands yesterday's Discover files forever (Sep 2 orphans).
STRANDED_LISTING_LOOKBACK_DAYS = 3
LISTINGS_MERGED_STAMP_FILE = ROOT / "logs" / "listings_merged_stamp.json"
# Per-source progress for crash/quit resume (under logs/ — gitignored).
DISCOVERY_CHECKPOINT_FILE = ROOT / "logs" / "discovery_checkpoint.json"
SCOUT_TIMEOUT_S = 1500  # raised alongside SEARCH_TERMS growing from 6 to 14 terms
# Per-platform ATS board fetch. 300s was starving Greenhouse/Ashby while
# slug-guessing ran first. Known slugs fetch first; guesses use leftover budget.
ATS_SOURCE_TIMEOUT_S = 1800
ATS_GUESS_BUDGET_S = 180
# Post-merge dedup can run long on large SQLite stores; legacy 120s caused false incompletes.
DEDUP_JOBS_TIMEOUT_S = 600
DEDUP_LISTINGS_TIMEOUT_S = 180
ATS_MAX_GUESSES = 80
TAILOR_SCRIPT = ROOT / "scripts" / "tailor_resume.py"
RESUMES_DIR = ROOT / "resumes"
TAILOR_TIMEOUT_S = 700
RESUME_LATEX_MAX_CHARS = 1_000_000
RESUME_LATEX_SAMPLE = r"""\documentclass[10pt]{article}
\usepackage[margin=0.75in]{geometry}
\usepackage{setspace}
\setstretch{1.10}
\pagestyle{empty}

\begin{document}
\section*{Candidate Name}
City, ST \textbar{} candidate@example.com \textbar{} (555) 010-0000

\section*{Summary}
Data and machine learning professional focused on reliable, measurable systems.

\section*{Experience}
\textbf{Sample Company} \hfill 2023--Present\\
\textit{Data Scientist}
\begin{itemize}
  \item Built a production analytics workflow and documented measurable results.
  \item Partnered with engineering and product teams to improve data quality.
\end{itemize}

\section*{Skills}
Python, SQL, machine learning, data pipelines, cloud platforms
\end{document}
"""
INBOUND_MEDIA_DIR = Path.home() / ".openclaw" / "media" / "inbound"
INBOUND_RESUME_MAX_AGE_S = 7 * 24 * 3600
PLAYBOOK_FILE = ROOT / "PLAYBOOK.md"
# Dummy/test fill timeouts — Playwright path must cover fill + headed hold
# + Flash refill. Hold itself is indefinite (--hold-open); once hold starts
# the subprocess waiter stops applying this deadline so review isn't killed.
# Observed live fills ~114–240s elapsed including old 90s hold — 180s falsely
# killed mid-review and left jobs looking hung.
DUMMY_FILL_PLAYWRIGHT_TIMEOUT_S = 420
DUMMY_FILL_HYBRID_TIMEOUT_S = 1800
# After hold_review begins, wait this long before treating as abandoned.
DUMMY_FILL_HOLD_GRACE_S = 7 * 24 * 3600  # effectively until Cancel / browser close
# User/terminal decisions the Start/fill daemon must never clobber.
# `cancelled` is a legacy holding-pen status (migrated to Open). Live Cancel
# parks in-queue via fill_gen + ``_park_job_after_cancel`` (not this set).
# Legacy skipped_* remain until triage migration maps them to deleted.
FILL_ABORT_STATUSES = frozenset({
    "cancelled",
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
    "deleted",
    "applied",
})
# Per-job fill generation: bumped on Start and on Cancel/Delete/Skip/Mark-applied
# so a pipeline thread that captured an older gen cannot clobber the parked
# status after Cancel (parked statuses are not in FILL_ABORT_STATUSES).
_fill_run_ctx: contextvars.ContextVar[tuple[str, int] | None] = contextvars.ContextVar(
    "_fill_run_ctx", default=None
)
# One active tailor+fill pipeline thread per job (parallel across jobs OK).
_fill_job_guard = threading.Lock()
_active_fill_jobs: set[str] = set()


# Prior Cancel/Start threads may still hold the claim while exiting; wait briefly
# so a newer Start with the live fill_gen can take over instead of demoting to stuck.
_FILL_CLAIM_WAIT_S = 15.0


# Pre-redesign holding-pen statuses (no longer a visible Skipped queue).
LEGACY_SKIP_STATUSES = frozenset({
    "skipped_manual",
    "skipped_duplicate",
    "skipped_contract",
    "skipped_easy_apply",
})
# Skip reason → (deleted_reason code, status_detail).
SKIP_REASON_TO_DELETED = {
    "duplicate": ("duplicate", "Skipped: duplicate company/role."),
    "not_us": ("non_us_location", "Skipped: not US."),
    "too_senior": ("management_track", "Skipped: too senior."),
    "contract": ("contract", "Skipped: contract/C2C."),
    "easy_apply": ("easy_apply", "Skipped: easy apply."),
    "dead_link": ("dead_link", "Skipped: dead link."),
}


_lock = threading.Lock()
_running_procs: dict[str, subprocess.Popen] = {}
# _running_procs is mutated by fill/discovery threads while status/reconcile
# paths iterate it — every touchpoint takes this small dedicated lock and
# iterates only a snapshot.
_running_procs_lock = threading.Lock()
# Last job-list metadata keyed by session key. /api/status uses this in-memory
# snapshot instead of reparsing the multi-megabyte jobs.json on every poll.
_runtime_job_snapshots: dict[str, dict] = {}
# Serialized /api/jobs response. mtime catches writes from sibling processes;
# write_jobs invalidates eagerly for writes made by this server.
# Dedicated lock — never share `_lock` with JD backfills (that hung first paint
# for minutes while salary/YOE threads held `_lock` and scanned jd_full).
_jobs_list_cache_lock = threading.Lock()
# Same stamp bytes are gzipped once. Reload storms used to recompress the
# list on every thread (GIL) until Tailscale Serve 502'd the new page.
_response_gzip_lock = threading.Lock()
_response_gzip_cache: dict[bytes, bytes] = {}
_response_gzip_wait: dict[bytes, threading.Event] = {}


def _gzip_response_body(body: bytes) -> bytes:
    """Gzip once per body. Waiters reuse the bytes; they do not recompress."""
    key = hashlib.md5(body).digest()
    owner = False
    with _response_gzip_lock:
        hit = _response_gzip_cache.get(key)
        if hit is not None:
            return hit
        ev = _response_gzip_wait.get(key)
        if ev is None:
            ev = threading.Event()
            _response_gzip_wait[key] = ev
            owner = True
    if not owner:
        ev.wait(3)
        with _response_gzip_lock:
            hit = _response_gzip_cache.get(key)
        if hit is not None:
            return hit
        return gzip.compress(body, compresslevel=1)
    try:
        # Level 1: JSON still shrinks enough for Serve. Level 6 held the GIL
        # long enough that a reload storm 502'd the proxy.
        out = gzip.compress(body, compresslevel=1)
        with _response_gzip_lock:
            if len(_response_gzip_cache) >= 12:
                _response_gzip_cache.clear()
            _response_gzip_cache[key] = out
        return out
    finally:
        with _response_gzip_lock:
            _response_gzip_wait.pop(key, None)
        ev.set()


_jobs_list_cache = {
    "mtime": None,
    "body_bytes": None,
    "etag": None,
    "fill_hold": None,
}
# Set after first list prewarm (or failure) so heavy backfills do not race
# cold-open /api/jobs for the GIL / disk.
_jobs_list_boot_ready = threading.Event()
_prune_settings_lock = threading.Lock()
_discovery_settings_lock = threading.Lock()
_prune_schedule_wakeup = threading.Event()
# Live fill-step stream for dashboard "Live activity" (fast fill path).
# Keyed by job_id; independent of OpenClaw session tail used by Start/agent.
_fill_activity_lock = threading.Lock()
_fill_activity: dict[str, list[dict]] = {}
_FILL_ACTIVITY_MAX = 200

# UI lifecycle: after the first dashboard tab heartbeats, the server exits when
# every client goes quiet (tab closed or crashed). Closing one of N tabs does
# not shut down while others keep heartbeating. CLI-only runs never arm.
# Set JOB_HUNTER_UI_LIFECYCLE=0 to keep a headless/dev server up forever.
UI_HEARTBEAT_TIMEOUT_S = 20
_ui_lock = threading.Lock()
_ui_clients: dict[str, float] = {}  # client_id -> last_seen (time.time)
_ui_lifecycle_armed = False
_shutdown_lock = threading.Lock()
_shutdown_requested = False
_shutdown_reason = ""
_restart_requested = False
# CHR3-001/002: Refresh with CAPTCHA/Ready hold — finally must not undo preserve.
_preserve_fill_cft_on_exit = False
_http_server: ThreadingHTTPServer | None = None
RESTART_FLAG_PATH = ROOT / "logs" / "dashboard_restart.flag"
CONTINUOUS_POLL_SUPERVISED_SH = ROOT / "scripts" / "run_continuous_poll_supervised.sh"
CONTINUOUS_POLL_PID_FILE = ROOT / "logs" / "continuous_poll_supervised.pid"
CONTINUOUS_POLL_LOCK_FILE = ROOT / "logs" / "continuous_poll_supervised.lock"
CONTINUOUS_POLL_LOG = ROOT / "logs" / "continuous_poll_supervised.out"
CONTINUOUS_POLL_STATE_FILE = ROOT / "logs" / "continuous_poll_state.json"
# While Discover runs, continuous poll is forced OFF; this file remembers
# whether to turn it back ON when Discover finishes (success/fail/abort).
CONTINUOUS_POLL_DISCOVERY_PAUSE_FILE = ROOT / "logs" / "continuous_poll_discovery_pause.json"
CONTINUOUS_POLL_ORCHESTRATOR_FILE = ROOT / "logs" / "continuous_poll_orchestrator.json"
POLL_METRICS_FILE = ROOT / "logs" / "poll_metrics.jsonl"
_continuous_poll_lock = threading.Lock()
# Catch-up lookback override for resolve_discovery_recency (days).
_catchup_lookback_override_days: int | None = None
_catchup_active = False
LAUNCHER_PID_PATH = ROOT / "logs" / "dashboard_launcher.pid"
LAUNCH_DASHBOARD_SH = Path(__file__).resolve().parent / "launch_dashboard.sh"
# Dedicated Chrome profiles / CDP — never the user's daily Chrome profile.
DASHBOARD_CHROME_PROFILE = ROOT / "dashboard_chrome_profile"  # legacy (Google Chrome era)
# The UI window runs on Chrome-for-Testing under this profile so that
# /Applications/Google Chrome.app stays free for the user's daily profile.
DASHBOARD_UI_PROFILE = ROOT / "dashboard_ui_profile"
PARTYROCK_CHROME_PROFILE = ROOT / "partyrock_chrome_profile"
# PartyRock tailor browser (Windows ChromePartyRock on WSL; OpenClaw CfT on Mac).
# Override: PARTYROCK_CHROME_USER_DATA_DIR / JOB_HUNTER_PARTYROCK_USER_DATA.
OPENCLAW_BROWSER_USER_DATA = partyrock_user_data_dir()
OPENCLAW_BROWSER_CDP_PORT = 18800
PARTYROCK_EXCLUDE_MARKERS = partyrock_exclude_markers()
# Each job gets its **own** PartyRock CDP tab via /json/new (see partyrock_tabs.py).
# Tabs close after the resume is collected; Cancel/stuck closes that job's
# target early. Parallel tailor + fill across jobs is allowed.

# Discovery progress for the dashboard status bar. Separate from
# _running_procs so the UI still shows a phase during the brief gap
# between "thread started" and the first subprocess, and after a step
# exits before the next one starts.
_discovery_lock = threading.Lock()
# Exit code returned by _run_subprocess_step when cooperatively aborted.
DISCOVERY_ABORT_EXIT = -2
FILL_ABORT_EXIT = -3
# Catalog / script maps live in discovery_sources.py (imported above).
# Polite per-source delays mean these run a few minutes at most.
INDIA_SOURCE_TIMEOUT_S = 600
US_FEED_SOURCE_TIMEOUT_S = 600
EXPRESSKAAM_SOURCE_TIMEOUT_S = 600
_SCOUT_GOT_RE = re.compile(r"got (\d+) new results from (indeed|linkedin)/")
_ATS_GOT_RE = re.compile(
    r"got (\d+) relevant results from ("
    + "|".join(ATS_SOURCE_IDS)
    + r")/"
)
_ATS_PROGRESS_RE = re.compile(r"\((\d+)/(\d+) done\)")
_INDIA_GOT_RE = re.compile(
    r"got (\d+) results from ("
    + "|".join(INDIA_ONLY_SOURCE_IDS)
    + r")/"
)
_US_FEED_GOT_RE = re.compile(
    r"got (\d+) (?:relevant )?results from ("
    + "|".join(re.escape(label) for label in US_FEED_LOG_LABEL_TO_ID)
    + r")/"
)
_BUILTIN_PROC_RE = re.compile(r"processed (\d+)/(\d+) \((\d+) usable so far\)")
_WROTE_LISTINGS_RE = re.compile(r"wrote (\d+) listings")
_WRITE_PROGRESS_RE = re.compile(r"progress:\s*(\d+)/(\d+)")
_WRITE_RICH_PROGRESS_RE = re.compile(
    r"progress:\s*(\d+)/(\d+)"
    r"(?:\s+added=(\d+))?(?:\s+pruned=(\d+))?(?:\s+skipped=(\d+))?"
)
_WRITE_PREPARING_RE = re.compile(r"preparing:\s*(\d+)\s+listings")
_WRITE_ADDED_RE = re.compile(r"\badded:\s*(\d+)\b")
_WRITE_TOMBSTONE_RE = re.compile(r"tombstoned \(([^)]+)\):\s*(\d+)")
_WRITE_SKIPPED_RE = re.compile(
    r"skipped \((already tracked|already in jobs\.json|user-deleted / blocked URL)\):\s*(\d+)"
)
_DEDUP_INPUT_RE = re.compile(r"input:\s*(\d+)\s+listings")
_DEDUP_MERGED_RE = re.compile(r"merged as duplicates:\s*(\d+)")
_DEDUP_QUALIFIED_RE = re.compile(r"qualified:\s*(\d+)")
_DEDUP_SKIPPED_RE = re.compile(r"skipped \(([^)]+)\):\s*(\d+)")
_DEDUP_JOBS_MERGED_RE = re.compile(r"merged (\d+) duplicate")
_BACKFILL_JD_PROGRESS_RE = re.compile(
    r"progress:\s*(\d+)/(\d+)"
    r"(?:\s+filled=(\d+))?(?:\s+failed=(\d+))?"
    r"(?:\s+skipped=(\d+))?(?:\s+remaining=(\d+))?"
)
_ADZUNA_SKIP_KEYS_RE = re.compile(
    r"disabled/skipped \((adzuna(?:-us)?)\): no Adzuna API keys",
    re.IGNORECASE,
)


_discovery_state: dict = {
    "running": False,
    "phase": None,
    "phase_label": None,
    "started_at": None,
    "finished_at": None,
    "last_finished_at": None,
    "ok": None,
    "error": None,
    # Last completed run: success | failed | interrupted | partial
    "last_outcome": None,
    "last_summary": None,
    "last_jobs_added": None,
    # Jobs added on the last fully successful run (survives incomplete finishes).
    "last_successful_jobs_added": None,
    "sources": [],
    "enabled_sources": list(DISCOVERY_SOURCE_IDS),
    "can_abort": False,
    "abort_requested": False,
    "resumed": False,
    "resume_available": False,
    "run_id": None,
    "resolve_done": None,
    "resolve_total": None,
    # Standalone POST /api/discover/resolve-links (not a full Discover scrape).
    "resolve_only": False,
    # Standalone POST /api/discover/cleanup (manual completion pipeline).
    "cleanup_only": False,
    # Current post-scrape completion step (merge, dedup_jobs, resolve, …).
    "completion_subphase": None,
    # Prior crash/abort detail for resume banner (also persisted in checkpoint).
    "last_interruption": None,
    # ISO timestamp when the current phase started (hung detection).
    "phase_entered_at": None,
    # Standardized live stats for the dashboard status bar (see
    # ``_discovery_progress_defaults`` / ``_merge_discovery_progress``).
    "progress": {},
}
# Merge bookkeeping for the active run (also persisted in the checkpoint).
_discovery_checkpoint_meta: dict = {
    "run_id": None,
    "date": None,
    "merged_paths": set(),
    "merges_ok": 0,
    "jobs_added": 0,
    "completion": default_completion(),
}
# Serialize startup auto-resume vs manual Discover clicks.
_discovery_recovery_lock = threading.Lock()
_discovery_recovery_started = False
# Periodic completion maintenance (merge/dedup/backfill/resolve/tag/prune).
_discovery_maintenance_lock = threading.Lock()
_discovery_maintenance_last_run: str | None = None


# Bounded missing-JD batches during completion / startup recovery.
COMPLETION_BACKFILL_JD_LIMIT = 20
COMPLETION_BACKFILL_JD_MAX_BATCHES = 5
# Active discovery procs keyed by track_key (per-source: …:src:{id}).
_discovery_procs_by_key: dict[str, subprocess.Popen] = {}
# Per-source aborts (do not set global abort_requested / do not finish discovery).
_discovery_source_aborts: set[str] = set()
_discovery_protect_proc = False  # True during write — finish write instead of killing mid-file.


class _DiscoveryProcSetView:
    """Set-like view over `_discovery_procs_by_key` values (tests + kill-all)."""

    def clear(self) -> None:
        _discovery_procs_by_key.clear()

    def __len__(self) -> int:
        return len(_discovery_procs_by_key)

    def __iter__(self):
        return iter(list(_discovery_procs_by_key.values()))

    def __bool__(self) -> bool:
        return bool(_discovery_procs_by_key)

    def discard(self, proc: subprocess.Popen) -> None:
        dead = [k for k, p in _discovery_procs_by_key.items() if p is proc]
        for k in dead:
            _discovery_procs_by_key.pop(k, None)


# Back-compat: len/list/clear/discard used by tests and older call sites.
_discovery_current_procs = _DiscoveryProcSetView()


DISCOVERY_PHASE_LABELS = {
    "starting": "Starting discovery…",
    "resuming": "Continuing previous run…",
    "scraping": "Scraping sources…",
    "scout": "Scouting Indeed/LinkedIn…",
    "ats": "Scraping ATS boards…",
    "builtin": "Scraping Built In…",
    "dedup": "Deduplicating listings…",
    "tracker": "Checking tracked companies…",
    "write": "Writing jobs…",
    "tagging": "Tagging & pruning jobs…",
    "dedup_jobs": "Merging duplicate jobs…",
    "resolving": "Resolving apply links…",
    "completing": "Completing discovery…",
    "backfill_jd": "Backfilling missing job descriptions…",
    "tag": "Tagging jobs from descriptions…",
    "prune": "Pruning disqualified jobs…",
    "agent_recovery": "Agent recovering from error…",
    "aborting": "Aborting discovery…",
}

# Phases that belong to the post-scrape completion pipeline.
_DISCOVERY_COMPLETION_PHASES = frozenset({
    "completing", "write", "dedup_jobs", "backfill_jd", "resolving", "tag", "prune",
})

# Statuses that mean the run still has leftover work.
_DISCOVERY_SOURCE_INCOMPLETE = frozenset({"pending", "collecting", "stopped"})
# Statuses that mean scrape+merge finished for a source (safe to skip on resume).
_DISCOVERY_SOURCE_DONE = frozenset({"completed", "merged", "skipped"})


# normalize_source_days / normalize_default_days / normalize_source_days_map /
# normalize_builtin_days_since_updated / _clamp_source_days / _coerce_bool /
# _load_source_days_from_raw / _normalize_ats_fetch_mode live in
# discovery_normalize.py (imported above; names kept for callers/tests).


# _normalize_ats_fetch_mode imported from discovery_normalize


def _apply_dashboard_env_defaults() -> None:
    """Sync persisted discovery settings into child-process env defaults."""
    # Only override ATS mode when the key was explicitly persisted — empty/missing
    # settings keep an operator env (e.g. JOBHUNTER_ATS_FETCH_MODE=full).
    explicit_mode = None
    try:
        raw = json.loads(DISCOVERY_SETTINGS_FILE.read_text())
        if isinstance(raw, dict) and "ats_fetch_mode" in raw:
            explicit_mode = _normalize_ats_fetch_mode(raw.get("ats_fetch_mode"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        explicit_mode = None
    if explicit_mode:
        os.environ["JOBHUNTER_ATS_FETCH_MODE"] = explicit_mode
    else:
        os.environ.setdefault("JOBHUNTER_ATS_FETCH_MODE", "hot")
    # Stamp-first write path is the dashboard default unless the operator unset it.
    os.environ.setdefault("WRITE_DISCOVERED_STAMP_FIRST", "1")
    _apply_discover_http_env()


_discovery_skip_urls_cache: dict = {"key": None}


def _kill_process_tree(proc: subprocess.Popen | None, *, wait_s: float = 8.0) -> None:
    """SIGTERM (then SIGKILL) a tracked child — prefer its process group.

    Discovery/fill/agent children are started with start_new_session=True so
    POSIX killpg only hits that tree (Chrome-for-Testing, JobSpy, etc.), never
    the user's unrelated browser. Windows has no ``os.killpg`` (AttributeError,
    not OSError) — the platform helper uses ``taskkill /T``.

    Prefer a longer SIGTERM wait so Chrome-for-Testing can exit cleanly;
    SIGKILL of CfT triggers macOS "quit unexpectedly".
    """
    from jobhunter.platform.spawn import kill_process_tree

    kill_process_tree(proc, wait_s=wait_s)


# Back-compat alias used by discovery abort paths.
_kill_discovery_process_tree = _kill_process_tree


def _pid_is_alive(pid: int) -> bool:
    """True if *pid* is a live (non-zombie) process.

    Uses the platform adapter (Windows OpenProcess; POSIX ``os.kill``). On
    POSIX, ``os.kill(pid, 0)`` succeeds for zombies; treat ``Z`` state as
    dead so supervised stop/status clear after SIGTERM/KILL when the parent
    has not reaped yet.
    """
    from jobhunter.platform.process import pid_alive

    if not pid_alive(int(pid or 0)):
        return False
    if os.name == "nt":
        return True
    try:
        state = subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "state="],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if state.upper().startswith("Z"):
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    return True


def _kill_all_tracked_child_procs(*, preserve_fill_procs: bool = False) -> None:
    """Kill fill/agent/discovery children registered on this server.

    Only process groups we started (start_new_session=True) — never the user's
    unrelated Chrome profile. Gap: browsers/agents not registered in
    `_running_procs` / `_discovery_current_procs` are not killed — see
    `_kill_jh_associated_browsers` for orphaned Chrome-for-Testing / PartyRock.

    CHR3-002: when *preserve_fill_procs* (Refresh + CAPTCHA/Ready hold), leave
    fill/agent process groups alive so stdin wait / hold continues; still abort
    discovery scrapes. Entries are detached from this server (dict cleared).
    """
    if preserve_fill_procs:
        with _running_procs_lock:
            _running_procs.clear()
        _kill_all_discovery_procs()
        return
    # _running_procs is mutated from several threads; snapshot under its own
    # lock, then clear, then kill outside the lock.
    with _running_procs_lock:
        procs = [p for p in list(_running_procs.values()) if p is not None]
        _running_procs.clear()
    for proc in procs:
        _kill_process_tree(proc)
    _kill_all_discovery_procs()


def _pgrep_f_pids(pattern: str, *, fresh: bool = False) -> list[int]:
    """PIDs matching a command-line pattern (adapter; no raw pgrep here)."""
    from jobhunter.platform.process import pids_matching

    return pids_matching(pattern, fresh=fresh)


def _signal_pids(pids: list[int], sig: int) -> list[int]:
    """Send *sig* to each pid; return those we signaled without ProcessLookupError."""
    signaled: list[int] = []
    for pid in pids:
        try:
            os.kill(pid, sig)
            signaled.append(pid)
        except (ProcessLookupError, PermissionError, OSError):
            continue
    return signaled


def _force_kill_pids(pids: list[int]) -> None:
    """Hard-stop PIDs that survived SIGTERM.

    Windows has no ``signal.SIGKILL``. ``taskkill /F /T`` is the force step.
    """
    if os.name == "nt":
        from jobhunter.platform.spawn import terminate_pid

        for pid in pids:
            terminate_pid(int(pid), graceful_s=2.0)
        return
    sig = getattr(signal, "SIGKILL", None)
    if sig is None:
        return
    _signal_pids(pids, sig)


def _kill_pids_term_then_kill(pids: list[int], *, wait_s: float = 5.0) -> list[int]:
    """SIGTERM then force-kill lingering PIDs. Returns PIDs we attempted to kill."""
    uniq = sorted({int(p) for p in pids if p})
    if not uniq:
        return []
    _signal_pids(uniq, signal.SIGTERM)
    deadline = time.time() + wait_s
    alive = list(uniq)
    while alive and time.time() < deadline:
        still: list[int] = []
        for pid in alive:
            try:
                os.kill(pid, 0)
                still.append(pid)
            except (ProcessLookupError, PermissionError, OSError):
                continue
        alive = still
        if alive:
            time.sleep(0.15)
    if alive:
        _force_kill_pids(alive)
    return uniq


def _pids_for_user_data_dir(user_data_dir: Path | str) -> list[int]:
    """Chrome processes whose argv includes ``--user-data-dir=<path>``."""
    path = str(user_data_dir)
    return _pgrep_f_pids(f"--user-data-dir={path}")


def _kill_chrome_user_data_dir(user_data_dir: Path | str) -> list[int]:
    return _kill_pids_term_then_kill(_pids_for_user_data_dir(user_data_dir))


_openclaw_browser_start_lock = threading.Lock()


def _should_stop_partyrock_on_exit(reason: str | None = None) -> bool:
    """Stop ChromePartyRock only on explicit OmniDex Quit.

    Refresh (``ui restart``) and supervisor hard-kill of the web role
    (``signal SIGTERM``) must leave CDP :18800 up so keep-warm / Generate
    do not cold-start. After a true Quit, the next web start kicks Chrome
    immediately.
    """
    if _restart_requested:
        return False
    text = (reason if reason is not None else _shutdown_reason) or ""
    low = str(text).lower()
    if "restart" in low:
        return False
    if low.startswith("signal "):
        return False
    return "shutdown" in low


def _kill_jh_associated_browsers(
    *,
    stop_openclaw_browser: bool = True,
    preserve_fill_cft: bool = False,
) -> dict:
    """Kill JH form-fill + PartyRock browsers only (never daily Chrome).

    Identifiers:
      - Chrome-for-Testing binary (Playwright fast_fill / hybrid leftovers),
        unless *preserve_fill_cft* (CHR2-003: Refresh while CAPTCHA/Ready hold)
      - Legacy ``partyrock_chrome_profile/`` leftovers (manual window retired;
        PartyRock now uses OpenClaw CfT profile)
      - OpenClaw managed browser (``~/.openclaw/browser/openclaw/user-data``,
        CDP :18800) when *stop_openclaw_browser* is True

    Dashboard ``dashboard_ui_profile`` is left to ``launch_dashboard.sh``
    so Refresh can keep the UI window.
    """
    summary: dict = {
        "chrome_for_testing": [],
        "partyrock_chrome_profile": [],
        "openclaw_browser": None,
        "fill_cft_preserved": False,
    }
    if preserve_fill_cft:
        summary["fill_cft_preserved"] = True
        summary["chrome_for_testing"] = []
    else:
        try:
            summary["chrome_for_testing"] = _kill_chrome_for_testing()
        except Exception as e:
            print(f"warn: chrome-for-testing cleanup: {e}")
    try:
        summary["partyrock_chrome_profile"] = _kill_chrome_user_data_dir(
            PARTYROCK_CHROME_PROFILE
        )
    except Exception as e:
        print(f"warn: partyrock chrome profile cleanup: {e}")
    if stop_openclaw_browser:
        try:
            summary["openclaw_browser"] = _stop_openclaw_managed_browser()
        except Exception as e:
            print(f"warn: openclaw browser cleanup: {e}")
            summary["openclaw_browser"] = {"error": str(e)[:200]}
    return summary


def _launcher_is_alive() -> bool:
    """True if launch_dashboard.sh recorded a live PID (waiting on this server).

    Prefers ``logs/dashboard_launcher.lockdir/pid`` (single-instance lock), then
    falls back to ``logs/dashboard_launcher.pid``. Avoids spawning a second
    ``--restart`` copy that would race the primary and kill dashboard Chrome.
    """
    candidates = [
        ROOT / "logs" / "dashboard_launcher.lockdir" / "pid",
        LAUNCHER_PID_PATH,
    ]
    for path in candidates:
        try:
            raw = path.read_text().strip()
            if not raw:
                continue
            pid = int(raw)
            from jobhunter.platform.process import pid_alive

            if pid_alive(pid):
                return True
        except (OSError, ValueError):
            continue
    return False


def _write_restart_flag() -> None:
    RESTART_FLAG_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESTART_FLAG_PATH.write_text(f"{time.time()}\n", encoding="utf-8")


def _spawn_relaunch_fallback() -> None:
    """When no launcher is waiting, spawn launch_dashboard.sh --restart.

    Mac OmniDex debug only. Native Windows web is a supervisor child — never
    ``/bin/bash`` (missing on Windows).
    """
    if os.name == "nt":
        print("warn: Mac launcher fallback skipped on Windows (supervisor owns web)")
        return
    if not LAUNCH_DASHBOARD_SH.is_file():
        print(f"warn: missing launcher script: {LAUNCH_DASHBOARD_SH}")
        return
    log_path = ROOT / "logs" / "dashboard_launcher.out"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = None
    try:
        log_f = open(log_path, "a", encoding="utf-8")
        subprocess.Popen(
            ["/bin/bash", str(LAUNCH_DASHBOARD_SH), "--restart"],
            cwd=str(ROOT),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=os.environ.copy(),
        )
        print("spawned launch_dashboard.sh --restart (no live launcher)")
    except Exception as e:
        print(f"warn: could not spawn relaunch: {e}")
    finally:
        if log_f is not None:
            log_f.close()


def ui_lifecycle_enabled() -> bool:
    raw = (os.environ.get("JOB_HUNTER_UI_LIFECYCLE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _prune_stale_ui_clients(now: float | None = None) -> None:
    """Drop clients that have not heartbeated within UI_HEARTBEAT_TIMEOUT_S.

    Caller must hold _ui_lock.
    """
    now = time.time() if now is None else now
    cutoff = now - UI_HEARTBEAT_TIMEOUT_S
    stale = [cid for cid, last in _ui_clients.items() if last < cutoff]
    for cid in stale:
        _ui_clients.pop(cid, None)


def ui_lifecycle_status() -> dict:
    with _ui_lock:
        _prune_stale_ui_clients()
        return {
            "enabled": ui_lifecycle_enabled(),
            "armed": _ui_lifecycle_armed,
            "client_count": len(_ui_clients),
            "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
            "shutdown_requested": _shutdown_requested,
            "shutdown_reason": _shutdown_reason or None,
        }


def record_ui_heartbeat(client_id: str) -> tuple[dict, int]:
    """Register/refresh a dashboard tab. Arms UI-tied lifecycle on first pulse."""
    global _ui_lifecycle_armed
    cid = (client_id or "").strip()
    if not cid:
        return {"ok": False, "error": "client_id required"}, 400
    if not ui_lifecycle_enabled():
        return {
            "ok": True,
            "armed": False,
            "client_count": 0,
            "enabled": False,
            "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
        }, 200
    with _ui_lock:
        _ui_clients[cid] = time.time()
        _ui_lifecycle_armed = True
        _prune_stale_ui_clients()
        count = len(_ui_clients)
        armed = _ui_lifecycle_armed
    return {
        "ok": True,
        "armed": armed,
        "client_count": count,
        "enabled": True,
        "heartbeat_timeout_s": UI_HEARTBEAT_TIMEOUT_S,
    }, 200


def request_ui_shutdown(client_id: str | None = None, *, force: bool = False) -> tuple[dict, int]:
    """Fast-path quit from sendBeacon / explicit shutdown.

    Removes this client (if given). Shuts down only when no live clients remain
    (or force=True). Other open tabs keep the stack alive.
    """
    if not ui_lifecycle_enabled():
        return {"ok": True, "shutdown": False, "enabled": False, "reason": "lifecycle disabled"}, 200
    cid = (client_id or "").strip()
    with _ui_lock:
        if cid:
            _ui_clients.pop(cid, None)
        _prune_stale_ui_clients()
        remaining = len(_ui_clients)
        armed = _ui_lifecycle_armed
    if force or (armed and remaining == 0):
        shutdown_dashboard_stack(
            "ui shutdown" if not force else "forced shutdown",
            client_id=cid or None,
        )
        return {
            "ok": True,
            "shutdown": True,
            "client_count": 0,
            "reason": _shutdown_reason,
        }, 200
    return {
        "ok": True,
        "shutdown": False,
        "client_count": remaining,
        "reason": "other clients still heartbeating",
    }, 200


def shutdown_dashboard_stack(reason: str, client_id: str | None = None) -> bool:
    """Abort discovery, kill tracked children + JH browsers, stop HTTP, exit.

    Idempotent. Returns True if this call initiated shutdown.

    Always tears down form-fill Chrome-for-Testing and legacy
    ``partyrock_chrome_profile`` on quit. On Refresh (``ui restart``): keeps
    OpenClaw PartyRock CDP (never counted as fill CfT — CHR3-003), and also
    preserves fill CfT + fill/agent procs when a CAPTCHA / Ready hold is live
    (CHR2-003 / CHR3-001 / CHR3-002). Dashboard UI Chrome is closed by
    ``launch_dashboard.sh``, not here.
    """
    global _shutdown_requested, _shutdown_reason, _preserve_fill_cft_on_exit
    with _shutdown_lock:
        if _shutdown_requested:
            return False
        _shutdown_requested = True
        _shutdown_reason = reason
    print(f"dashboard shutdown: {reason}" + (f" (client={client_id})" if client_id else ""))
    try:
        if _discovery_state.get("running"):
            request_discovery_abort()
            # Flush before process exit — discovery thread may not finish.
            _persist_discovery_interrupted_on_exit(reason)
    except Exception as e:
        print(f"warn: discovery abort on shutdown: {e}")
    # Orphaned Playwright windows left after process-group kill.
    is_restart = "restart" in (reason or "").lower() or _restart_requested
    preserve_fill = False
    if is_restart:
        try:
            preserve_fill = _fill_hold_browser_active()
        except Exception as e:
            print(f"warn: fill-hold probe on restart: {e}")
            preserve_fill = True  # fail closed — keep review window
    _preserve_fill_cft_on_exit = bool(preserve_fill)
    try:
        # CHR3-002: do not SIGTERM fill/agent while CAPTCHA/Ready hold is live.
        _kill_all_tracked_child_procs(preserve_fill_procs=preserve_fill)
    except Exception as e:
        print(f"warn: child cleanup on shutdown: {e}")
    try:
        browser_summary = _kill_jh_associated_browsers(
            stop_openclaw_browser=_should_stop_partyrock_on_exit(reason),
            preserve_fill_cft=preserve_fill,
        )
        print(f"dashboard browser cleanup: {browser_summary}")
    except Exception as e:
        print(f"warn: JH browser cleanup on shutdown: {e}")

    def _stop_http() -> None:
        srv = _http_server
        if srv is not None:
            try:
                srv.shutdown()
            except Exception as e:
                print(f"warn: HTTP shutdown: {e}")

    threading.Thread(target=_stop_http, daemon=True, name="dashboard-http-shutdown").start()
    return True


def request_ui_restart(client_id: str | None = None) -> tuple[dict, int]:
    """Refresh path: same child cleanup as shutdown, then relaunch the server.

    Writes `logs/dashboard_restart.flag` so `launch_dashboard.sh` respawns the
    server after exit *without* opening a new Chrome window (UI reloads in
    place). If no launcher is waiting, spawns `launch_dashboard.sh --restart`
    as a fallback. Forces cleanup even when other tabs are open.

    Deferred while discovery is running — aborting mid-scrape is worse than
    waiting for the current pass to finish.
    """
    global _restart_requested
    cid = (client_id or "").strip() or None
    if _discovery_state.get("running"):
        return {
            "ok": False,
            "restart": False,
            "shutdown": False,
            "deferred": True,
            "error": "discovery is running — refresh deferred until discovery finishes",
            "discovery": discovery_status(),
        }, 409
    _restart_requested = True
    try:
        _write_restart_flag()
    except OSError as e:
        return {"ok": False, "error": f"could not write restart flag: {e}"}, 500
    with _ui_lock:
        _ui_clients.clear()
    launcher_alive = _launcher_is_alive()
    if not launcher_alive:
        try:
            _spawn_relaunch_fallback()
        except Exception as e:
            print(f"warn: relaunch fallback failed: {e}")
    shutdown_dashboard_stack("ui restart", client_id=cid)
    return {
        "ok": True,
        "restart": True,
        "shutdown": True,
        "launcher_will_respawn": launcher_alive,
        "reason": _shutdown_reason or "ui restart",
    }, 200


def _ui_watchdog_loop() -> None:
    """Prune stale UI heartbeats; do not auto-quit on idle.

    Heartbeats still track connected clients for multi-tab shutdown
    (last explicit Quit / pagehide / Cmd+Q). Stalled pulses alone must not
    call shutdown_dashboard_stack — laptop sleep / background tabs used to
    kill the stack after UI_HEARTBEAT_TIMEOUT_S.
    """
    while True:
        time.sleep(2)
        if _shutdown_requested or not ui_lifecycle_enabled():
            return
        with _ui_lock:
            if not _ui_lifecycle_armed:
                continue
            _prune_stale_ui_clients()


def check_ui_heartbeat_timeout_for_tests(now: float | None = None) -> bool:
    """Test helper: prune stale clients. Idle never starts shutdown (returns False)."""
    if not ui_lifecycle_enabled():
        return False
    with _ui_lock:
        if not _ui_lifecycle_armed:
            return False
        _prune_stale_ui_clients(now)
    return False


class _LogTail:
    """Incrementally read new lines from a growing log file."""

    def __init__(self, path: Path):
        self.path = path
        self._pos = 0
        self._buf = ""

    def poll_lines(self) -> list[str]:
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                f.seek(self._pos)
                chunk = f.read()
                self._pos = f.tell()
        except FileNotFoundError:
            return []
        if not chunk:
            return []
        self._buf += chunk
        lines = self._buf.split("\n")
        self._buf = lines.pop() if lines else ""
        return lines


# Soft-fail log signals: empty listing + these → mark source failed so resume
# re-runs (Indeed ReadTimeout, scout exit-2 soft-fail line, etc.).
_SOFT_FAIL_LOG_RE = re.compile(
    r"(?i)(?:soft-fail:|timed out after|ReadTimeout|warn:\s*scrape failed|"
    r"warn:\s*fetch_json failed|fetch_json failed|rate-limited/transient|"
    r"ConnectionError|ConnectTimeout|MaxRetryError)"
)


_cleanup_pending = False


def _metrics_timeline_payload() -> dict:
    """Ops fill-quality trend + ratchet floors (counts only; no PII).

    Reads ``scripts/fastfill/learning_store/metrics_timeline.jsonl``. Missing
    file → empty rows with ratchet ok. Import failures never break the dashboard.
    """
    try:
        sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))
        from metrics_timeline import load_timeline, ratchet_check  # type: ignore

        rows = load_timeline()
        latest = rows[-1] if rows else None
        ok, violations = (True, [])
        if latest is not None:
            ok, violations = ratchet_check(latest, rows[:-1])
        # Slim rows for the chart (last 30).
        slim = [
            {
                "iso": r.get("iso"),
                "label": r.get("label"),
                "pass_rate": r.get("pass_rate"),
                "n": r.get("n"),
                "passed": r.get("passed"),
                "safety_fail_n": r.get("safety_fail_n"),
                "never_submit_all": r.get("never_submit_all", True),
                "by_platform": r.get("by_platform") or {},
            }
            for r in rows[-30:]
        ]
        return {
            "ok": True,
            "n": len(rows),
            "latest": slim[-1] if slim else None,
            "ratchet_ok": ok,
            "ratchet_violations": violations,
            "rows": slim,
        }
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error": f"{type(e).__name__}: {e}",
            "n": 0,
            "latest": None,
            "ratchet_ok": True,
            "ratchet_violations": [],
            "rows": [],
        }


_RUNTIME_JOB_SNAPSHOT_MAX = 32

# LinkedIn resolve session for UI (stale "not logged in" vs live Chrome).
# status_dict hits CDP — cache so /api/status polls stay snappy.
_LI_RESOLVE_STATUS_LOCK = threading.Lock()
_LI_RESOLVE_STATUS_CACHE: dict = {"at": 0.0, "payload": None}
_LI_RESOLVE_STATUS_TTL_S = 20.0


def linkedin_resolve_session_status(*, force: bool = False) -> dict:
    """Slim LinkedIn resolve login status for the dashboard (no cookies/PII)."""
    now = time.monotonic()
    with _LI_RESOLVE_STATUS_LOCK:
        cached = _LI_RESOLVE_STATUS_CACHE.get("payload")
        at = float(_LI_RESOLVE_STATUS_CACHE.get("at") or 0.0)
        if (
            not force
            and isinstance(cached, dict)
            and (now - at) < _LI_RESOLVE_STATUS_TTL_S
        ):
            return dict(cached)
    payload = {
        "session_ready": False,
        "cdp_up": False,
        "cdp_li_at": False,
        "cookies_readable": False,
    }
    try:
        scripts = str(ROOT / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        from linkedin_resolve_profile import status_dict

        raw = status_dict() or {}
        payload = {
            "session_ready": bool(raw.get("session_ready") or raw.get("logged_in")),
            "cdp_up": bool(raw.get("cdp_up")),
            "cdp_li_at": bool(raw.get("cdp_li_at")),
            "cookies_readable": bool(raw.get("cookies_readable")),
        }
    except Exception:
        pass
    try:
        from jobhunter.linkedin_resolve_drain import drain_status_for_api

        payload["drain"] = drain_status_for_api()
    except Exception:
        payload["drain"] = {"enabled": False, "error": "drain_status_unavailable"}
    try:
        from jobhunter.apply_resolve_drain import drain_status_for_api as apply_drain_status

        payload["apply_resolve_drain"] = apply_drain_status()
    except Exception:
        payload["apply_resolve_drain"] = {
            "enabled": False,
            "error": "apply_resolve_drain_unavailable",
        }
    with _LI_RESOLVE_STATUS_LOCK:
        _LI_RESOLVE_STATUS_CACHE["at"] = time.monotonic()
        _LI_RESOLVE_STATUS_CACHE["payload"] = dict(payload)
    return payload


def runtime_status() -> dict:
    """Dashboard status bar payload: discovery phase + what's actively
    running. Deliberately excludes profile/PII — ids, company, title,
    status only."""
    local_keys: set[str] = set()
    with _running_procs_lock:
        for k, p in _running_procs.items():
            if p.poll() is None:
                local_keys.add(k)
    try:
        turn_keys = agent_runner.active_turn_keys()
    except Exception as e:
        print(f"warn: active_turn_keys failed: {e}")
        turn_keys = set()
    running_keys = local_keys | turn_keys
    running_jobs = []
    job_prefix = "agent:job-hunter:job-"
    for session_key in sorted(running_keys):
        if session_key == DISCOVERY_SESSION_KEY or not session_key.startswith(job_prefix):
            continue
        snap = _runtime_job_snapshots.get(session_key)
        if snap is None:
            snap = {
                "id": session_key[len(job_prefix):],
                "company": "",
                "title": "",
                "status": "running",
            }
        running_jobs.append(dict(snap))
        if snap.get("id"):
            events = get_fill_activity(str(snap["id"]), tail=8)
            if events:
                last = events[-1]
                detail = (last.get("detail") or last.get("event") or "").strip()
                if detail:
                    running_jobs[-1]["activity_detail"] = detail[:120]
    disc = _discovery_status_in_memory()
    discovery_running = bool(disc.get("running"))
    aj = None
    if running_jobs:
        aj = running_jobs[0]
    elif discovery_running:
        aj = {"id": None, "company": "(discovery run)", "title": "", "status": "discovery"}
    return {
        "discovery": disc,
        "discovery_running": discovery_running,
        "active_job": aj,
        "running_jobs": running_jobs,
        "running_job_ids": [j["id"] for j in running_jobs],
        "ui_lifecycle": ui_lifecycle_status(),
        "linkedin_resolve": linkedin_resolve_session_status(),
    }


# mtime-gated snapshot of the last parsed jobs store, for hot read-only pollers
# (fill supervisor loop, hard-abort checks). The dedicated lock only protects
# the (mtime, data) pair — never held across file I/O.
_jobs_snapshot_lock = threading.Lock()
_jobs_snapshot: dict = {"mtime_ns": None, "revision": None, "data": None}


# Truncation note written by write_discovered_jobs.trim_description / manual add.
_JD_PREVIEW_SUFFIX_RE = re.compile(
    r"\s*(?:…|\.\.\.)\s*\[full text in resumes/[^\]]+\]\s*$",
    re.IGNORECASE,
)
# Common markdown/CommonMark backslash-escapes that look like junk in plain text.
_JD_MD_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|&<>])")
_JD_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _StripHtmlTags(HTMLParser):
    """Stdlib-only tag stripper (dashboard has no BeautifulSoup dep)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        self._parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        self._parts.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        return "".join(self._parts)


_JD_PREVIEW_CHARS = 500
_JD_MAX_CHARS = 200_000


@contextmanager
def locked_jobs_for_write(*, allow_purge: bool = False):
    """Hold EX flock for an entire read-mutate-write (scripts/jobs_lock).

    Mutate the yielded dict in place; it is written on clean exit. Always
    prefer this over ``read_jobs()`` → mutate → ``write_jobs(snapshot)``.
    """
    # Keep jobs_lock paths synced when tests patch dashboard JOBS_FILE.
    _jobs_lock_mod.JOBS_FILE = JOBS_FILE
    _jobs_lock_mod.LOCK_FILE = JOBS_LOCK_FILE
    with _jl_locked_jobs_for_write(allow_purge=allow_purge) as data:
        yield data
    _invalidate_jobs_list_cache()


# Load persisted last-run + incomplete checkpoint once at import
# (after now_iso — hydrate may rewrite checkpoint timestamps).

def _adopt_fn(fn):
    """Rebind a domain/HTTP function so LOAD_GLOBAL hits this module (tests patch server.X)."""
    import types as _types_adopt

    if not isinstance(fn, _types_adopt.FunctionType):
        return fn
    adopted = _types_adopt.FunctionType(
        fn.__code__,
        globals(),
        fn.__name__,
        fn.__defaults__,
        fn.__closure__,
    )
    if fn.__kwdefaults__:
        adopted.__kwdefaults__ = dict(fn.__kwdefaults__)
    if getattr(fn, "__annotations__", None):
        adopted.__annotations__ = dict(fn.__annotations__)
    adopted.__doc__ = fn.__doc__
    adopted.__qualname__ = fn.__qualname__
    return adopted


def _adopt_domain_module(mod) -> None:
    """Rebind domain functions into this module so tests can patch server.X."""
    import types as _types_adopt

    for name, obj in list(vars(mod).items()):
        if name.startswith("__"):
            continue
        if isinstance(obj, _types_adopt.FunctionType) and obj.__module__ == mod.__name__:
            globals()[name] = _adopt_fn(obj)
        elif isinstance(obj, type) and obj.__module__ == mod.__name__:
            globals()[name] = obj


import discovery_engine as _discovery_engine  # noqa: E402
import fill_engine as _fill_engine  # noqa: E402
import poll_supervisor as _poll_supervisor  # noqa: E402
import jobs_store as _jobs_store  # noqa: E402

_adopt_domain_module(_discovery_engine)
_adopt_domain_module(_fill_engine)
_adopt_domain_module(_poll_supervisor)
_adopt_domain_module(_jobs_store)
# Adopt copies functions only — scalar flags stay on jobs_store unless synced.
# Missing this left every /api/jobs as NameError while /api/build stayed 200.
_jobs_list_prewarm_kicked = bool(
    getattr(_jobs_store, "_jobs_list_prewarm_kicked", False)
)


def _try_pi_satellite_get(handler, parts, parsed) -> bool:
    """Serve Pi satellite pages when those modules are installed.

    The Mac tree does not ship hive/market/applicant routers. ImportError
    leaves the main dashboard routes unchanged.
    """
    modules = (
        "http_hive",
        "http_market",
        "http_market_explore",
        "http_cover_letter",
        "http_tools",
        "http_applicant",
        "http_applicant_dashboard",
        "http_applicant_signals",
        "http_kit",
    )
    loaded = []
    for name in modules:
        try:
            loaded.append(__import__(name))
        except ImportError:
            continue
    if not loaded:
        return False
    static = STATIC_DIR
    readers = globals().get("read_jobs")
    for mod in loaded:
        fn = getattr(mod, "try_handle_get", None)
        if fn is None:
            continue
        kwargs = {"static_dir": static}
        code = getattr(fn, "__code__", None)
        varnames = code.co_varnames if code is not None else ()
        if "read_jobs" in varnames and readers is not None:
            kwargs["read_jobs"] = readers
        if "load_data" in varnames:
            kwargs["load_data"] = None
        if fn(handler, parts, parsed, **kwargs):
            return True
    return False


def _try_pi_satellite_post(handler, parts, payload) -> bool:
    """POST counterparts for Pi satellite pages. No-op when modules are absent."""
    for name in (
        "http_tools",
        "http_applicant_dashboard",
        "http_market_explore",
        "http_kit",
    ):
        try:
            mod = __import__(name)
        except ImportError:
            continue
        fn = getattr(mod, "try_handle_post", None)
        if fn is None:
            continue
        kwargs = {}
        code = getattr(fn, "__code__", None)
        varnames = code.co_varnames if code is not None else ()
        if "load_data" in varnames:
            kwargs["load_data"] = None
        if fn(handler, parts, payload, **kwargs):
            return True
    return False
# Adopted fill_engine ensure() LOAD_GLOBALs this name. Windows copies of
# fill_engine.py must still work if this module omitted the Lock.
if not isinstance(globals().get("_openclaw_browser_start_lock"), type(threading.Lock())):
    _openclaw_browser_start_lock = getattr(
        _fill_engine, "_openclaw_browser_start_lock", None
    ) or threading.Lock()
# Fill-hold memo lives in fill_engine (15s, stamp-after-scan). Adopted
# LOAD_GLOBAL must see the same objects — do not keep a leftover 3s TTL here.
_FILL_HOLD_MEMO_S = getattr(_fill_engine, "_FILL_HOLD_MEMO_S", 15.0)
_FILL_SCRIPT_PATTERNS = getattr(
    _fill_engine,
    "_FILL_SCRIPT_PATTERNS",
    ("fast_fill.py", "run_fill_visible.sh", "hybrid_fill.py", "real_job_test.py"),
)
_fill_hold_state = getattr(_fill_engine, "_fill_hold_state", {"verdict": False, "at": None})
_fill_hold_cache_lock = getattr(
    _fill_engine, "_fill_hold_cache_lock", threading.RLock()
)

_load_discovery_last_run()
_hydrate_discovery_resume_banner()


_ORPHAN_STUCK_DETAIL_MARKER = (
    "No running fill/tailor process — in-progress status was orphaned"
)


TIMING_LOG = ROOT / "logs" / "timing.log"


_TIMELINE_MAX = 200


_FILL_STEP_LINE_RE = re.compile(
    r"^\[fill-step\s+(?P<n>\d+)\]\s*(?P<body>.*)$", re.IGNORECASE
)
_FILL_TAG_LINE_RE = re.compile(
    r"^\[(?P<tag>[a-zA-Z][a-zA-Z0-9_-]{0,31})\]\s*(?P<body>.*)$"
)
# Keep readable; skip pure JSON dumps that blow up the feed.
_SKIP_FILL_LINE_PREFIXES = (
    "{",
    "║",
    "╔",
    "╚",
)


# Statuses that block Start/Fast-fill when a headed fill hold is still live.
_HOLD_BLOCK_STATUSES = frozenset({"ready_for_review", "blocked_captcha"})


_APPLIED_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


_TAIL_LINE_RE = re.compile(
    r"^(?P<time>\d\d:\d\d:\d\d)\s+(?P<event>\S+)\s+\S+\s*(?P<detail>.*)$"
)


_last_stale_catchup_heal_check_mono: float = 0.0
_STALE_CATCHUP_HEAL_CHECK_INTERVAL_S = 30.0
_stale_catchup_heal_active = False
_stale_catchup_heal_schedule_lock = threading.Lock()
_stale_catchup_heal_thread: threading.Thread | None = None


_POLL_WEDGE_STALE_S = 900.0
_last_poll_wedge_heal_check_mono: float = 0.0
_POLL_WEDGE_HEAL_CHECK_INTERVAL_S = 60.0
_poll_wedge_heal_active = False
_poll_wedge_heal_schedule_lock = threading.Lock()
_poll_wedge_heal_thread: threading.Thread | None = None

# Throttle logs/poll_daily_YYYY-MM-DD.json writes from /api/continuous-poll/activity.
_last_poll_daily_write_fp: str | None = None
_last_poll_daily_write_mono: float = 0.0
_POLL_DAILY_WRITE_MIN_INTERVAL_S = 30.0

# Short TTL so OmniDex /activity polls do not re-parse multi-MB JSONL every hit.
# Mirrored in poll_supervisor for unit tests; adopted fns LOAD_GLOBAL here.
_activity_response_cache: dict = {"limit": None, "mono": 0.0, "payload": None}
_ACTIVITY_RESPONSE_TTL_S = 2.5
_activity_response_lock = threading.Lock()


def _find_cron_job() -> dict | None:
    """The daily discovery schedule, as a cron-job-shaped dict.

    OpenClaw-free: backed by the in-process scheduler's local settings
    (``logs/cron_settings.json``) instead of ``openclaw cron list``. Always
    returns a job dict (the schedule always "exists" as a local setting), so
    the dashboard toggle/schedule controls keep working."""
    return scheduler_mod.settings_to_job_dict()


def _parse_cron_hm(expr: str | None) -> tuple[int, int]:
    """Return (minute, hour) from a 5-field cron expr. Default 0 9 * * *."""
    parts = str(expr or "").strip().split()
    if len(parts) < 2:
        return 0, 9
    try:
        minute = int(parts[0])
        hour = int(parts[1])
    except ValueError:
        return 0, 9
    if not (0 <= minute <= 59 and 0 <= hour <= 23):
        return 0, 9
    return minute, hour


def _cron_job_public(job: dict) -> dict:
    """Enrich cron job JSON with hour/minute for the dashboard UI."""
    out = dict(job)
    schedule = job.get("schedule") if isinstance(job.get("schedule"), dict) else {}
    minute, hour = _parse_cron_hm(schedule.get("expr"))
    out["minute"] = minute
    out["hour"] = hour
    out["time"] = f"{hour:02d}:{minute:02d}"
    return out


def get_activity(session_key: str, tail: int = 60) -> list[dict]:
    """Structured lifecycle events for a session's agent turns.

    OpenClaw-free: reads the events the in-process ``agent_runner`` appends to
    ``logs/agent_events_<key>.jsonl`` (including a terminal ``session.ended``),
    replacing ``openclaw sessions tail``. The reconcile loop keys its
    auto-retry decision off the same ``session.ended`` event as before."""
    try:
        return agent_runner.read_events(session_key, tail=tail)
    except Exception as e:
        return [{"time": "", "event": "error", "detail": str(e)}]


IN_PROGRESS_STATUSES = {"navigating", "filling", "tailoring", "resuming"}
RECONCILE_INTERVAL_S = 20
STALE_AFTER_S = 90
# Startup reconcile uses ignore_age, but still spare jobs updated this recently
# so a mid-PartyRock dashboard restart does not instantly stuck+close the tab.
STARTUP_ORPHAN_GRACE_S = 120
NOTIFY_STATUSES = {"stuck", "blocked_captcha"}
NOTIFY_INTERVAL_S = 5
# Nest prune default when prune_settings.json is missing. Live settings use
# interval_s=86400 (daily). 0 = off until Nest settings enable a schedule.
AUTO_DELETE_SWEEP_INTERVAL_S = 0
_notified_fingerprints: dict[str, str] = {}

# Apply / application URL opens (dashboard click + CAPTCHA "Open Application").
# Default: Brave on macOS. Override app name via JOB_HUNTER_APPLY_BROWSER.
DEFAULT_APPLY_BROWSER_APP = "Brave Browser"


def open_url_in_brave(url: str) -> dict:
    """Open an http(s) apply URL in Brave Browser (macOS).

    Returns ``{"ok": True, "browser": "brave"}`` or
    ``{"ok": False, "error": "..."}``. Never shells unvalidated schemes.
    """
    url = (url or "").strip()
    if not url:
        return {"ok": False, "error": "url required"}
    try:
        parsed = urlparse(url)
    except Exception:
        return {"ok": False, "error": "invalid url"}
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return {"ok": False, "error": "url must be http(s) with a host"}

    app = (
        (os.environ.get("JOB_HUNTER_APPLY_BROWSER") or DEFAULT_APPLY_BROWSER_APP)
        .strip()
        or DEFAULT_APPLY_BROWSER_APP
    )
    if sys.platform == "darwin":
        cmd = ["open", "-a", app, url]
        browser_label = "brave" if app == DEFAULT_APPLY_BROWSER_APP else app
    elif shutil.which("xdg-open"):
        cmd = ["xdg-open", url]
        browser_label = "default"
    else:
        cmd = ["open", url]
        browser_label = "default"

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=20
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "open failed").strip()
        return {"ok": False, "error": err[:300]}
    return {"ok": True, "browser": browser_label}


def _send_desktop_notification(job: dict) -> None:
    """A stuck job otherwise only surfaces by having the dashboard tab open
    and looking at it - nothing pings you if you're away. `display dialog`
    (not `display notification`) is used deliberately: a notification
    banner auto-dismisses after a few seconds no matter what, that's a
    system-level behavior with no per-call override - a real modal dialog
    is the only osascript primitive that stays on screen until dismissed.

    For blocked_captcha specifically, the agent has correctly stopped
    rather than solving/bypassing the CAPTCHA (never do that) - the only
    legitimate way forward is a human finishing it by hand, so this offers
    an "Open Application" button that opens apply_url directly, landing
    exactly where the agent left off instead of making you dig the URL out
    of the dashboard yourself.

    Runs in its own thread since the dialog blocks until the user clicks a
    button (could be minutes) - it must never block notify_stuck_jobs_loop's
    5s poll, or a second job going stuck wouldn't be noticed until the
    first dialog is dismissed."""
    company = job.get("company") or "A job"
    is_captcha = job.get("status") == "blocked_captcha"
    if is_captcha:
        body = job.get("status_detail") or f"{job.get('title', '')} - blocked by CAPTCHA"
    else:
        body = job.get("question") or job.get("status_detail") or "Needs your input"
    body = body.strip().replace("\n", " ")[:300]
    title = f"Job Hunter needs you: {company}"
    apply_url = (job.get("apply_url") or job.get("job_url") or "").strip()

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    offer_open = is_captcha and apply_url
    if offer_open:
        script = (
            f'display dialog "{esc(body)}" with title "{esc(title)}" '
            'buttons {"Dismiss", "Open Application"} default button "Open Application" '
            'with icon caution'
        )
    else:
        script = (
            f'display dialog "{esc(body)}" with title "{esc(title)}" '
            'buttons {"OK"} default button "OK" with icon caution'
        )

    def _run():
        try:
            result = subprocess.run(
                ["osascript", "-e", "beep", "-e", script],
                capture_output=True, text=True,
            )
            if offer_open and "Open Application" in result.stdout:
                open_url_in_brave(apply_url)
        except Exception as e:
            print(f"warn: desktop notification failed: {e}")

    threading.Thread(target=_run, daemon=True).start()


def _send_answer_dialog(job: dict) -> None:
    """For a stuck job with an open question, an OK-only dialog still means
    walking to the dashboard to type the actual reply. `display dialog`'s
    `default answer` bakes a real text field into the same dialog - typing
    an answer and clicking Send calls submit_job_answer() directly, the
    exact same path the dashboard's own "Send answer" button uses, so the
    reply reaches the agent without ever opening the browser tab. Clicking
    Cancel (or closing the dialog) just leaves the job stuck, unchanged -
    the dashboard is still there as a fallback."""
    job_id = job["id"]
    company = job.get("company") or "A job"
    question = (job.get("question") or "").strip().replace("\n", " ")[:300]
    title = f"Job Hunter needs you: {company}"

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    script = (
        f'display dialog "{esc(question)}" with title "{esc(title)}" '
        'default answer "" buttons {"Cancel", "Send"} default button "Send" with icon caution'
    )

    def _run():
        try:
            result = subprocess.run(
                ["osascript", "-e", "beep", "-e", script],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                return  # Cancel clicked, or dialog dismissed - nothing to send
            m = re.search(r"text returned:(.*)$", result.stdout.strip())
            answer = m.group(1).strip() if m else ""
            if answer:
                result = submit_job_answer(job_id, answer)
                if isinstance(result, tuple):
                    ok, followup = result
                else:
                    ok, followup = bool(result), None
                if ok:
                    _run_submit_followup(followup)
        except Exception as e:
            print(f"warn: answer dialog failed: {e}")

    threading.Thread(target=_run, daemon=True).start()


def _notify_store_revision() -> int | None:
    """SQLite revision (or jobs.json mtime) so notify can skip unchanged stores."""
    if _jl_use_jobs_db():
        try:
            return int(_jobs_db_mod.get_revision(readonly=True, fast=True) or 0)
        except Exception:
            return None
    try:
        return int(JOBS_FILE.stat().st_mtime_ns)
    except OSError:
        return None


def notify_stuck_jobs_loop() -> None:
    """The agent edits jobs.json directly via its own exec/write tools,
    bypassing every one of this server's API handlers - polling here is the
    only place that catches every path into a stuck state, not just the
    ones that happen to go through _handle_answer/_handle_start. Seeds
    "already notified" from whatever's already stuck at startup so a server
    restart doesn't re-fire notifications for old, already-seen blockers."""
    last_rev: int | None = None
    try:
        for job in _jobs_for_statuses(NOTIFY_STATUSES):
            jid = job.get("id")
            if jid:
                _notified_fingerprints[jid] = _job_fingerprint(job)
        last_rev = _notify_store_revision()
        _drop_jobs_snapshot(collect=False)
    except Exception:
        pass
    while True:
        time.sleep(NOTIFY_INTERVAL_S)
        try:
            # Status-scoped SQLite read — never hydrate 5k jobs every 5s.
            rev = _notify_store_revision()
            if rev is not None and rev == last_rev:
                continue
            last_rev = rev
            still_stuck_ids = set()
            for job in _jobs_for_statuses(NOTIFY_STATUSES):
                jid = job.get("id")
                if not jid:
                    continue
                still_stuck_ids.add(jid)
                fp = _job_fingerprint(job)
                if _notified_fingerprints.get(jid) != fp:
                    _notified_fingerprints[jid] = fp
                    if job.get("status") == "stuck" and job.get("question"):
                        _send_answer_dialog(job)
                    else:
                        _send_desktop_notification(job)
            for job_id in list(_notified_fingerprints):
                if job_id not in still_stuck_ids:
                    _notified_fingerprints.pop(job_id, None)
        except Exception as e:
            print(f"warn: notify_stuck_jobs_loop error: {e}")


_auto_retried_job_ids: set[str] = set()


def _force_stuck_orphaned_in_progress(*, ignore_age: bool = False) -> list[str]:
    """DASH2-002: IN_PROGRESS with no live tracked proc → stuck.

    After a dashboard crash/restart, local fast-fill jobs can remain
    ``filling``/``navigating``/``tailoring`` forever because reconcile used
    to require an OpenClaw ``session.ended`` event. Call with
    ``ignore_age=True`` at startup (no procs survived the restart); the
    reconcile loop uses age > ``STALE_AFTER_S``.
    """
    forced: list[str] = []
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                if job.get("status") not in IN_PROGRESS_STATUSES:
                    continue
                if job.get("status") in FILL_ABORT_STATUSES:
                    continue
                session_key = job.get("session_key")
                jid = str(job.get("id") or "").strip()
                # Live tailor/fill thread owns the claim even between
                # subprocesses (PartyRock → tectonic → fit). Orphaning those
                # false-stucks jobs after successful LaTeX/PDF (Wayve 2026-09-17).
                if jid and _fill_pipeline_live(jid, session_key):
                    continue
                with _running_procs_lock:
                    proc = _running_procs.get(session_key) if session_key else None
                if proc is not None and proc.poll() is None:
                    continue
                if not ignore_age:
                    try:
                        updated_ts = datetime.fromisoformat(
                            str(job.get("updated_at") or "").replace("Z", "+00:00")
                        )
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STALE_AFTER_S:
                        continue
                else:
                    # ignore_age (startup): procs are gone, but give a short grace so a
                    # restart mid-PartyRock wait does not immediately stuck + CDP-close.
                    try:
                        updated_ts = datetime.fromisoformat(
                            str(job.get("updated_at") or "").replace("Z", "+00:00")
                        )
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STARTUP_ORPHAN_GRACE_S:
                        continue
                jid = job.get("id") or "?"
                job["status"] = "stuck"
                job["status_detail"] = (
                    "No running fill/tailor process — in-progress status was orphaned "
                    "(server restart or crashed worker). Use Retry or Skip."
                )
                job["question"] = (
                    "This job was left in-progress with nothing running. "
                    "Check Live Activity, then Retry or Skip."
                )
                job["updated_at"] = now_iso()
                _append_timeline_locked(
                    job,
                    _timeline_entry(
                        event="stuck",
                        detail=job["status_detail"],
                        at=job["updated_at"],
                    ),
                )
                forced.append(str(jid))
    # CDP close is intentionally outside the jobs lock: a restart/dead worker
    # must not leave its tracked PartyRock page idle, and network I/O must not
    # block unrelated dashboard reads/writes.
    for jid in forced:
        try:
            close_job_partyrock_tab(jid, RESUMES_DIR / jid)
        except Exception as e:
            print(f"warn: PartyRock tab close on orphan reconcile for {jid}: {e}")
    return forced


def reconcile_loop():
    """Background thread: if a job's status claims it's in progress but its
    process isn't actually running anymore, surface that in the dashboard
    instead of showing a status that's gone stale forever. This catches
    error/aborted/timeout endings AND a plain successful completion that
    simply never updated jobs.json's own status - observed live: a turn
    can end cleanly (session.ended/success) without the agent making any
    further status-changing move, which left a job showing "resuming"
    long after the gateway itself considered the session done. From the
    dashboard's perspective a stale in-progress status with nothing
    actually running is equally broken either way.

    Before bothering a human, tries exactly one automatic retry - this
    covers the class of problem actually observed live (a transient
    DeepSeek API timeout that killed a turn 26 seconds in, with no error
    surfaced, on an otherwise-healthy job). Capped at one attempt per job
    id so a genuinely broken job doesn't retry forever silently; the
    second failure goes to a human exactly as before, noting a retry
    already happened.

    DASH2-002: local fast-fill orphans (no gateway ``session.ended``) are
    force-stuck once age exceeds ``STALE_AFTER_S`` with no live proc.
    """
    while True:
        time.sleep(RECONCILE_INTERVAL_S)
        try:
            # Phase 1 (locked, fast): find which jobs look stale enough to
            # need a get_activity() check - no subprocess calls in here.
            candidates = []
            with _lock:
                for job in _jobs_for_statuses(IN_PROGRESS_STATUSES):
                    if job.get("status") not in IN_PROGRESS_STATUSES:
                        continue
                    session_key = job.get("session_key")
                    jid = str(job.get("id") or "").strip()
                    with _running_procs_lock:
                        proc = _running_procs.get(session_key)
                    if proc and proc.poll() is None:
                        continue  # genuinely still running (tracked subprocess)
                    # Local generate/fill thread still claimed — do not orphan
                    # during gaps between tailor/tectonic/fit subprocesses.
                    if jid and _fill_pipeline_live(jid, session_key):
                        continue
                    # Agent turns run in-process (no Popen); the runner's
                    # active-turn registry is authoritative for those.
                    if session_key and agent_runner.is_turn_active(session_key):
                        continue
                    try:
                        updated_ts = datetime.fromisoformat(job["updated_at"].replace("Z", "+00:00"))
                    except Exception:
                        updated_ts = None
                    age_s = (now_dt() - updated_ts).total_seconds() if updated_ts else 9999
                    if age_s < STALE_AFTER_S:
                        continue  # give it a moment before flagging
                    candidates.append((job["id"], session_key, job.get("status") or ""))

            if not candidates:
                continue

            # Phase 2 (unlocked, slow): the actual gateway subprocess calls.
            # This must never happen while _lock is held - it used to, and
            # every other dashboard request (any GET/POST needing the lock)
            # would queue up behind however long these calls took.
            to_retry = []  # (job_id, session_key, detail)
            to_stuck = []  # (job_id, detail)
            to_orphan_stuck = []  # (job_id, detail) — local fill, no session.ended
            for job_id, session_key, job_status in candidates:
                events = get_activity(session_key, tail=5) if session_key else []
                last = events[-1] if events else None
                # UI-018 / DASH2-010: only agent turns (tailoring/resuming) get
                # auto agent retry. Local fast_fill uses filling/navigating —
                # never spawn run_agent_message for those.
                agentish = job_status in ("tailoring", "resuming")
                if last and last.get("event") == "session.ended" and agentish:
                    detail = last.get("detail") or "session.ended"
                    if job_id not in _auto_retried_job_ids:
                        _auto_retried_job_ids.add(job_id)
                        to_retry.append((job_id, session_key, detail))
                    else:
                        to_stuck.append((job_id, detail))
                else:
                    # DASH2-002 / UI-018: no live proc + aged past STALE, or
                    # non-agent fill with session.ended noise. Force stuck —
                    # do not spawn an agent retry for a local fill.
                    to_orphan_stuck.append(
                        (
                            job_id,
                            "No running fill/tailor process; in-progress status "
                            "orphaned past stale window.",
                        )
                    )

            if not to_retry and not to_stuck and not to_orphan_stuck:
                continue

            # Phase 3 (locked, fast): apply whatever changed. Re-reads
            # jobs.json fresh in case something else wrote to it during
            # phase 2's unlocked window.
            with _lock:
                with locked_jobs_for_write() as data:
                    by_id = {j["id"]: j for j in data["jobs"]}
                    for job_id, session_key, detail in to_retry:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status_detail"] = (
                            f"Previous run ended ({detail}) without finishing - "
                            "automatically retrying once before asking for help."
                        )
                        job["updated_at"] = now_iso()
                    for job_id, detail in to_stuck:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status"] = "stuck"
                        job["status_detail"] = (
                            f"Session ended ({detail}) and nothing is currently running - an "
                            "automatic retry was already attempted once and also didn't finish."
                        )
                        job["question"] = (
                            f"The last two runs ended ({detail}) without reaching a stopping "
                            "point, including one automatic retry. Check Live Activity for "
                            "details. Reply here to give guidance, or use Start to retry "
                            "manually / Skip to give up on this one."
                        )
                        job["updated_at"] = now_iso()
                    for job_id, detail in to_orphan_stuck:
                        job = by_id.get(job_id)
                        if job is None:
                            continue
                        if job.get("status") not in IN_PROGRESS_STATUSES:
                            continue
                        job["status"] = "stuck"
                        job["status_detail"] = (
                            "No running fill/tailor process — in-progress status was orphaned "
                            "(server restart or crashed worker). Use Retry or Skip."
                        )
                        job["question"] = (
                            "This job was left in-progress with nothing running. "
                            "Check Live Activity, then Retry or Skip."
                        )
                        job["updated_at"] = now_iso()
                        _append_timeline_locked(
                            job,
                            _timeline_entry(
                                event="stuck",
                                detail=job["status_detail"],
                                at=job["updated_at"],
                            ),
                        )

            # Fire retry turns after releasing the lock - each spawns its
            # own thread anyway, no reason to hold the lock for it.
            for job_id, session_key, detail in to_retry:
                retry_message = (
                    "Your previous turn on this job ended without reaching a "
                    f"stopping point (session ended: {detail}). Check the job's "
                    "current real-world state (jobs.json status/status_detail, and "
                    "the actual page if a browser session is open) and continue from "
                    "there - don't restart from scratch if progress was already made. "
                    "If you're genuinely stuck, set status to stuck with a question "
                    "as usual."
                )
                threading.Thread(
                    target=run_agent_message, args=(session_key, retry_message),
                    daemon=True,
                ).start()
        except Exception as e:
            print(f"warn: reconcile_loop error: {e}")


_PROGRESS_CANCEL_ORIGINS = frozenset(
    {"tailoring", "navigating", "filling", "resuming", "resume_ready"}
)
_STUCK_CANCEL_ORIGINS = frozenset({"stuck", "blocked_captcha"})
_READY_CANCEL_ORIGINS = frozenset({"ready_for_review"})
# Live Cancel on In Progress / Stuck demotes to Open (``discovered``); Ready stays Ready.
_CANCEL_TO_OPEN_ORIGINS = _PROGRESS_CANCEL_ORIGINS | _STUCK_CANCEL_ORIGINS


# Same-origin UI is served from this loopback port; anything else presenting a
# cross-origin browser Origin on /api/* gets 403. Requests with no Origin
# header (curl/CLI/same-origin GET navigations) are always allowed.
DASHBOARD_ALLOWED_ORIGINS = _dashboard_auth_mod.DASHBOARD_ALLOWED_ORIGINS


def _dashboard_loopback_origins() -> frozenset[str]:
    """Loopback origins for the bound dashboard port (CSRF guard)."""
    return _dashboard_auth_mod.dashboard_loopback_origins()


def _origin_allowed(origin: str | None, request_host: str | None = None) -> bool:
    """Allow no-Origin requests, loopback, Tailscale, RFC1918 LAN, and configured hosts."""
    return _dashboard_auth_mod.origin_allowed(origin, request_host)


# Remote fill worker (Mac Chrome) — when set, fast_fill runs on the worker host.
_fill_worker_events: dict[str, threading.Event] = {}
_fill_worker_results: dict[str, tuple[int, bool]] = {}
_fill_worker_events_lock = threading.Lock()


from http_ops import (  # noqa: E402
    _handle_login as _ops__handle_login,
    _handle_logout as _ops__handle_logout,
    _handle_session_info as _ops__handle_session_info,
    _handle_fill_worker_report as _ops__handle_fill_worker_report,
    _handle_open_url as _ops__handle_open_url,
)
from http_discovery import (  # noqa: E402
    _handle_discover as _discovery__handle_discover,
    _handle_discover_abort as _discovery__handle_discover_abort,
    _handle_discover_resolve_links as _discovery__handle_discover_resolve_links,
    _handle_discover_cleanup as _discovery__handle_discover_cleanup,
)
from http_poll import (  # noqa: E402
    _handle_continuous_poll_start as _poll__handle_continuous_poll_start,
    _handle_continuous_poll_stop as _poll__handle_continuous_poll_stop,
    _handle_continuous_poll_sources as _poll__handle_continuous_poll_sources,
)
from http_settings import (  # noqa: E402
    _handle_profile_update as _settings__handle_profile_update,
    _handle_discover_settings as _settings__handle_discover_settings,
    _handle_prune_settings as _settings__handle_prune_settings,
    _handle_cron_toggle as _settings__handle_cron_toggle,
    _handle_cron_schedule as _settings__handle_cron_schedule,
)
from http_jobs import (  # noqa: E402
    _handle_job_delete as _jobs__handle_job_delete,
    _run_submit_followup as _jobs__run_submit_followup,
    _handle_answer as _jobs__handle_answer,
    _handle_approve_command as _jobs__handle_approve_command,
    _handle_cancel as _jobs__handle_cancel,
    _handle_skip as _jobs__handle_skip,
    _handle_restore as _jobs__handle_restore,
    _handle_mark_submitted as _jobs__handle_mark_submitted,
    _job_needs_enrich_resolve as _jobs__job_needs_enrich_resolve,
    _handle_resolve_apply as _jobs__handle_resolve_apply,
    _handle_fetch_jd as _jobs__handle_fetch_jd,
    _handle_enrich as _jobs__handle_enrich,
    _handle_apply_url_edit as _jobs__handle_apply_url_edit,
    _handle_jd_edit as _jobs__handle_jd_edit,
    _handle_edit_applied as _jobs__handle_edit_applied,
    _handle_claim_ready_announcement as _jobs__handle_claim_ready_announcement,
    _handle_resume_upload as _jobs__handle_resume_upload,
    _handle_resume_latex_save as _jobs__handle_resume_latex_save,
    _handle_resume_clear as _jobs__handle_resume_clear,
    _handle_add_job as _jobs__handle_add_job,
    _handle_prune as _jobs__handle_prune,
    _jobs_export_context as _jobs__jobs_export_context,
    _matched_jobs_for_export as _jobs__matched_jobs_for_export,
    _handle_jobs_export_pdf as _jobs__handle_jobs_export_pdf,
    _handle_jobs_export_xlsx as _jobs__handle_jobs_export_xlsx,
    _handle_empty_deleted as _jobs__handle_empty_deleted,
    _handle_empty_deleted_reason as _jobs__handle_empty_deleted_reason,
    _handle_start as _jobs__handle_start,
)

_run_submit_followup = _adopt_fn(_jobs__run_submit_followup)

class Handler(BaseHTTPRequestHandler):
    # HTTP/1.1 keep-alive so portal boot (me + jobs + catalog) reuses one TCP socket.
    protocol_version = "HTTP/1.1"
    # Do not sit on a dead Tailscale/browser socket past Serve's 502 window.
    timeout = 15

    def handle_one_request(self):
        # Keep-alive reuses this handler instance; drop request-scoped portal auth memo.
        try:
            from http_portal import clear_portal_user_request_cache

            clear_portal_user_request_cache(self)
        except Exception:
            for attr in ("_cached_portal_user", "_cached_portal_token"):
                if hasattr(self, attr):
                    delattr(self, attr)
        return super().handle_one_request()

    def log_message(self, fmt, *args):
        pass

    def end_headers(self) -> None:
        """Every response path (JSON, static, portal, HEAD, redirects) lands here."""
        if not getattr(self, "_jh_security_headers_sent", False):
            self._jh_security_headers_sent = True
            for name, value in _dashboard_auth_mod.security_headers():
                self.send_header(name, value)
        super().end_headers()

    def do_HEAD(self):
        """HEAD must succeed — some embedded browsers / proxies probe before GET."""
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if _b_portal_head(
            self,
            parts,
            parsed,
            origin_allowed=_origin_allowed,
        ):
            return
        if _b_reject_portal_user_on_admin(
            self,
            parts,
            has_explicit_owner_auth=self._request_has_owner_credentials(),
        ):
            return
        # Match GET /api/jobs so probes do not 404 while the list endpoint works.
        if parts == ["api", "jobs"]:
            _http_head_jobs(
                self,
                parsed,
                origin_allowed=_origin_allowed,
                parse_query=_parse_jobs_list_query,
                cached_response=_cached_jobs_list_response,
            )
            return
        if parts == ["api", "build"] or parts == ["api", "health"]:
            _http_head_probe(self, parts, dashboard_build_info)
            return
        if _http_static_head(
            self, parts, static_dir=STATIC_DIR, build_id=DASHBOARD_BUILD_ID
        ):
            return
        self.send_response(404)
        self.end_headers()

    def _parse_cookies(self) -> dict[str, str]:
        raw = self.headers.get("Cookie") or ""
        out: dict[str, str] = {}
        for part in raw.split(";"):
            if "=" not in part:
                continue
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
        return out

    def _request_host_header(self) -> str:
        return (self.headers.get("Host") or "").split(":", 1)[0].strip().lower()

    def _request_client_is_loopback(self) -> bool:
        # Handler.__new__ unit tests may omit client_address; treat as non-loopback.
        peer = (getattr(self, "client_address", None) or ("", 0))[0]
        return peer in ("127.0.0.1", "::1")

    def _request_host_is_loopback(self) -> bool:
        host = self._request_host_header()
        return host in ("127.0.0.1", "localhost", "::1")

    def _request_has_owner_credentials(self) -> bool:
        cookies = self._parse_cookies()
        token = cookies.get(_dashboard_auth_mod.SESSION_COOKIE_NAME)
        if token and _session_token_valid(token):
            role = _session_token_role(token) or "owner"
            if role == "owner":
                return True
        bearer = _dashboard_auth_mod.bearer_role(ROOT, self.headers.get("Authorization"))
        return bearer == "owner"

    def _request_is_portal_user_only(self) -> bool:
        """True when request carries a valid portal user cookie without owner auth."""
        if _b_get_portal_user(self) is None:
            return False
        return not Handler._request_has_owner_credentials(self)

    def _request_is_local_owner_bypass(self) -> bool:
        if Handler._request_is_portal_user_only(self):
            return False
        if not _auth_required():
            return False
        return self._request_client_is_loopback() and self._request_host_is_loopback()

    def _resolve_request_role(self) -> str | None:
        if self._request_is_local_owner_bypass():
            return "owner"
        cookies = self._parse_cookies()
        token = cookies.get(_dashboard_auth_mod.SESSION_COOKIE_NAME)
        if token and _session_token_valid(token):
            role = _session_token_role(token) or "owner"
            self._pending_session_token = _issue_session_token(role)
            return role
        bearer = _dashboard_auth_mod.bearer_role(ROOT, self.headers.get("Authorization"))
        if bearer:
            return bearer
        return None

    def _request_role(self) -> str | None:
        role = getattr(self, "_cached_request_role", None)
        if role is not None:
            return role
        role = self._resolve_request_role()
        self._cached_request_role = role
        return role

    def _request_authenticated(self) -> bool:
        return self._request_role() is not None or not _auth_required()

    def _request_is_guest(self) -> bool:
        return self._request_role() == "guest"

    def _reject_if_unauthenticated(self) -> bool:
        if Handler._request_is_portal_user_only(self):
            self._send_json(
                {"error": "forbidden", "role": "user", "action": "access admin dashboard"},
                403,
            )
            return True
        if not _auth_required():
            return False
        if self._request_is_local_owner_bypass():
            return False
        if self._request_role() is not None:
            return False
        self._clear_session_cookie()
        self._send_json({"error": "authentication required"}, 401)
        return True

    def _reject_if_guest(self, action: str = "modify dashboard state") -> bool:
        if not self._request_is_guest():
            return False
        self._send_json(
            {"error": "forbidden", "role": "guest", "action": action},
            403,
        )
        return True

    def _reject_if_not_owner(self, action: str = "modify dashboard state") -> bool:
        if self._reject_if_unauthenticated():
            return True
        if self._reject_if_guest(action=action):
            return True
        return False

    def _request_is_https(self) -> bool:
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",", 1)[0].strip().lower()
        if proto == "https":
            return True
        return (self.headers.get("X-Forwarded-Ssl") or "").lower() == "on"

    def _set_session_cookie(self, token: str) -> None:
        self.send_header(
            "Set-Cookie",
            _dashboard_auth_mod.format_session_cookie(
                token,
                max_age=SESSION_IDLE_TIMEOUT_S,
                secure=self._request_is_https(),
            ),
        )

    def _clear_session_cookie(self) -> None:
        """Queue a session-clear cookie for the next ``_send_json`` / response.

        Must NOT call ``send_header`` before ``send_response`` — BaseHTTP would
        emit ``Set-Cookie`` before the status line, which breaks Windows
        portproxy / Tailscale Serve (protocol violation → 502).
        """
        self._pending_session_token = None
        self._pending_clear_session_cookie = True

    def _emit_clear_session_cookie(self) -> None:
        self.send_header(
            "Set-Cookie",
            _dashboard_auth_mod.format_session_cookie(
                "",
                max_age=0,
                secure=self._request_is_https(),
            ),
        )

    def _flush_session_cookie_header(self) -> None:
        token = getattr(self, "_pending_session_token", None)
        if token:
            self._set_session_cookie(token)
            self._pending_session_token = None
            self._pending_clear_session_cookie = False
            return
        if getattr(self, "_pending_clear_session_cookie", False):
            self._emit_clear_session_cookie()
            self._pending_clear_session_cookie = False

    def _login_wants_html_redirect(self) -> bool:
        ct = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        return ct == "application/x-www-form-urlencoded"

    _handle_login = _adopt_fn(_ops__handle_login)

    _handle_logout = _adopt_fn(_ops__handle_logout)

    _handle_session_info = _adopt_fn(_ops__handle_session_info)

    _handle_fill_worker_report = _adopt_fn(_ops__handle_fill_worker_report)

    def _serve_login_or_index(self) -> None:
        if self._request_is_portal_user_only():
            self.send_response(302)
            self.send_header("Location", "/portal")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if _auth_required() and not self._request_authenticated():
            if self._request_is_local_owner_bypass():
                self._send_file(STATIC_DIR / "index.html", "text/html")
                return
            login_path = STATIC_DIR / "login.html"
            if login_path.is_file():
                self._send_file(login_path, "text/html")
            else:
                self._send_json({"error": "authentication required"}, 401)
            return
        self._send_file(STATIC_DIR / "index.html", "text/html")

    def _reject_if_origin_blocked(self) -> bool:
        """Return True after sending 403 when Origin is not allowed."""
        hdrs = getattr(self, "headers", None)
        if hdrs is not None and not _origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
            self._send_json({"error": "origin not allowed"}, 403)
            return True
        return False

    def _send_json(self, obj=None, status=200, *, headers=None, body_bytes=None):
        body = body_bytes if body_bytes is not None else json.dumps(obj).encode()
        hdrs = getattr(self, "headers", None)
        if hdrs is not None and not _origin_allowed(hdrs.get("Origin"), hdrs.get("Host")):
            body = json.dumps({"error": "origin not allowed"}).encode()
            status = 403
        # Gzip large JSON for phone/Tailscale polls (stamp lists can be multi-MB).
        # Tailscale Serve often omits Accept-Encoding when proxying upstream; without
        # forced gzip, a ~30MB /api/jobs body 502s on Serve/portproxy. Browsers and
        # modern curl (--compressed) accept Content-Encoding: gzip.
        accept = ""
        host = ""
        if hdrs is not None:
            accept = (hdrs.get("Accept-Encoding") or "").lower()
            host = (hdrs.get("Host") or "").lower()
        force_gzip = len(body) >= 512_000  # Serve/portproxy choke on multi-MB plaintext
        client_gzip = "gzip" in accept or host.endswith(".ts.net")
        use_gzip = (
            status != 304
            and len(body) >= 2048
            and (client_gzip or force_gzip)
        )
        out = _gzip_response_body(body) if use_gzip else body
        self.send_response(status)
        self._flush_session_cookie_header()
        if status != 304:
            self.send_header("Content-Type", "application/json")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(out)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if out:
            try:
                self.wfile.write(out)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                return

    def _send_file(self, path: Path, content_type: str, inline_filename: str | None = None, *, attachment: bool = False, extra_headers: dict[str, str] | None = None):
        if not path.exists():
            self._send_json({"error": "not found"}, 404)
            return
        query_v = ""
        try:
            query_v = str(
                (parse_qs(urlparse(getattr(self, "path", "") or "").query).get("v") or [""])[0]
            ).strip()
        except Exception:
            query_v = ""
        cache_control = _static_cache_control(
            content_type=content_type,
            filename=path.name,
            query_v=query_v,
            build_id=DASHBOARD_BUILD_ID,
        )
        etag = f'"{DASHBOARD_BUILD_ID}"'
        if content_type == "text/html":
            # Nonce is process-stable; include it so a restart cannot 304 HTML
            # whose inline scripts were stamped with the previous nonce.
            nonce = _dashboard_auth_mod.csp_nonce()
            etag = (
                f'"{DASHBOARD_BUILD_ID}.{nonce}"'
                if DASHBOARD_BUILD_ID
                else f'"{nonce}"'
            )
        if (
            cache_control == "public, max-age=0, must-revalidate"
            and DASHBOARD_BUILD_ID
        ):
            inm = ""
            hdrs = getattr(self, "headers", None)
            if hdrs is not None:
                try:
                    inm = str(hdrs.get("If-None-Match") or "")
                except Exception:
                    inm = ""
            if etag and etag in {part.strip() for part in inm.split(",") if part.strip()}:
                self.send_response(304)
                self._flush_session_cookie_header()
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache_control)
                self.send_header("X-JH-Build", DASHBOARD_BUILD_ID)
                self.end_headers()
                return
        body = _read_static_bytes(path)
        if path.name == "portal.html" and content_type == "text/html":
            from portal_onboarding import inject_onboarding_assets

            body = inject_onboarding_assets(body)
        # Cache-bust ops JS on every server start so hard-refresh isn't folklore.
        if path.name in ("index.html", "portal.html") and content_type == "text/html":
            stamp = DASHBOARD_BUILD_ID.encode("ascii", "ignore")
            for asset in (
                b"/theme.css",
                b"/theme.js",
                b"/portal.css",
                b"/omnidex-shell.css",
                b"/portal_onboarding.css",
                b"/portal_onboarding.js",
                b"/portal.js",
                b"/job_sort.js",
                b"/discovery-pipeline.js",
                b"/filters_snapshot.js",
                b"/ops_filter_presets.js",
                b"/fit_filters.js",
                b"/app.js",
            ):
                body = body.replace(
                    b'src="' + asset + b'"',
                    b'src="' + asset + b'?v=' + stamp + b'"',
                )
                body = body.replace(
                    b'href="' + asset + b'"',
                    b'href="' + asset + b'?v=' + stamp + b'"',
                )
            if path.name == "index.html":
                meta = (
                    b'<meta name="jh-build" content="'
                    + stamp
                    + b'">\n<meta name="jh-port" content="'
                    + str(_dashboard_bound_port).encode("ascii", "ignore")
                    + b'">\n'
                )
                if b'name="jh-build"' not in body:
                    body = body.replace(b"</head>", meta + b"</head>", 1)
        if content_type == "text/html":
            body = _dashboard_auth_mod.stamp_html_script_nonces(body)
        self.send_response(200)
        # Reload of / or /portal must slide the OmniDex cookie Max-Age the same
        # way JSON polls do — otherwise a quiet tab expires despite activity.
        self._flush_session_cookie_header()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # Versioned ?v=<build> assets are immutable. The unversioned shell
        # revalidates with an ETag so a reload of this build is a 304.
        if cache_control:
            self.send_header("Cache-Control", cache_control)
            if cache_control == "no-cache, no-store, must-revalidate":
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
            elif cache_control == "public, max-age=0, must-revalidate":
                self.send_header("ETag", etag)
            self.send_header("X-JH-Build", DASHBOARD_BUILD_ID)
        if inline_filename:
            # Without this, some browsers default to downloading a PDF
            # rather than opening it in the tab - explicit "inline" (not
            # "attachment") forces the view-in-tab behavior regardless of
            # the browser's own default.
            disp = "attachment" if attachment else "inline"
            self.send_header("Content-Disposition", f'{disp}; filename="{inline_filename}"')
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _job(self, data, job_id):
        want = str(job_id)
        return next((j for j in data["jobs"] if str(j.get("id")) == want), None)

    @contextmanager
    def _locked_job(self, job_id, *, allow_purge: bool = False):
        """Hold ``_lock`` + EX flock while yielding ``(data, job)``.

        Full read-mutate-write under ``locked_jobs_for_write`` so discovery
        adds cannot be wiped by a stale snapshot. Callers mutate ``data`` in
        place; it is written on clean exit (do not call ``write_jobs``).
        """
        with _lock:
            with locked_jobs_for_write(allow_purge=allow_purge) as data:
                yield data, self._job(data, job_id)

    @contextmanager
    def _locked_job_row(self, job_id):
        """Single-row read-modify-write for status handlers; yields ``job`` or None.

        SQLite: ``get_job`` + one-row ``apply_rmw_diff`` (same optimistic
        conflict check, revision bump, slim/url-gen deltas as the full-store
        path, without hydrating every job). ``_lock`` is held only for the
        list-cache invalidation. Handlers must not need sibling jobs.
        JSON store: falls back to ``_locked_job``.
        """
        if not _jl_use_jobs_db():
            with self._locked_job(job_id) as (_data, job):
                yield job
            return
        jid = str(job_id or "").strip()
        jdb = _jobs_db_mod
        if not jdb.db_file_exists():
            jdb.init_db()
        with jdb.write_serial():
            job = jdb.get_job(jid) if jid else None
            if job is None:
                yield None
                return
            before = jdb.fingerprint_jobs([job])
            yield job
            if str(job.get("id") or "").strip() != jid:
                job["id"] = jid
            if jdb.fingerprint_jobs([job]) != before:
                jdb.apply_rmw_diff(before, [job])
        _jobs_lock_mod.maybe_export_jobs_json()
        with _lock:
            _invalidate_jobs_list_cache()

    # POST /api/jobs/<id>/<action> → (handler method name, whether it takes the
    # JSON payload). Data-driven replacement for the hand-unrolled per-action
    # `len(parts)==4 and parts[3]=="…"` index checks. Matching + precedence are
    # identical: dispatch is gated on the same `len==4 and parts[0:2]==api/jobs`
    # guard, and any action not in this table falls through to the exact-path
    # routes below exactly as an unmatched `if` chain did. (The multipart
    # `resume` upload is intentionally absent — it is routed before the body is
    # read, above.)
    _JOB_ACTION_POST = _JOB_ACTION_POST_TABLE

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if _portal_raw_jd_get(
            self,
            parts,
            fetch_description=fetch_job_description_for_api,
            origin_allowed=_origin_allowed,
        ):
            return
        if _b_portal_get(
            self,
            parts,
            parsed,
            static_dir=STATIC_DIR,
            fetch_description=fetch_job_description_for_api,
            sanitize_description=sanitize_job_description_for_display,
            fetch_description_html=fetch_job_description_html,
            origin_allowed=_origin_allowed,
        ):
            return
        if _b_reject_portal_user_on_admin(
            self,
            parts,
            has_explicit_owner_auth=self._request_has_owner_credentials(),
        ):
            return
        if _http_static_get(self, parts, static_dir=STATIC_DIR):
            return
        if _http_ops_get(
            self,
            parts,
            lock=_lock,
            read_jobs=read_jobs,
            aggregate_stats=aggregate_stats,
            guest_status=_guest_runtime_status,
            owner_status=runtime_status,
            metrics_timeline=_metrics_timeline_payload,
        ):
            return
        if parts == ["api", "jobs", "near-duplicates"]:
            from jobs_list import open_near_duplicates_full_payload

            _http_get_near_duplicates(
                self,
                full_payload=open_near_duplicates_full_payload,
            )
            return
        if parts == ["api", "jobs"]:
            # Stamp-only paged list — never opens resumes/<id>/jd_full.txt.
            # If-None-Match / ETag + paging live in http_jobs.handle_get_jobs.
            # Do not take `_lock`; omit JD bodies (GET …/description on expand).
            _http_get_jobs(
                self,
                parsed,
                parse_query=_parse_jobs_list_query,
                cached_response=_cached_jobs_list_response,
            )
            return
        if parts == ["api", "build"]:
            _http_get_build(self, dashboard_build_info)
            return
        if parts == ["api", "health"]:
            _http_get_health(self)
            return
        if _http_system_health_get(self, parts, parsed):
            return
        if _http_work_queue_get(self, parts):
            return
        if _http_discovery_get(
            self,
            parts,
            guest_status=_guest_discovery_status,
            owner_status=discovery_status,
        ):
            return
        if _http_settings_get(
            self,
            parts,
            load_discovery=load_discovery_settings,
            load_prune=load_prune_settings,
        ):
            return
        if _http_poll_get(
            self,
            parts,
            parsed,
            status=continuous_poll_status,
            sources=continuous_poll_sources_payload,
            activity=continuous_poll_activity,
        ):
            return
        if _http_jobs_detail_get(
            self,
            parts,
            parsed,
            search_jobs=search_jobs_jd_tokens,
            read_job_list=_http_read_job_list_for_search,
            fetch_description=fetch_job_description_for_api,
            sanitize_description=sanitize_job_description_for_display,
            fetch_description_html=fetch_job_description_html,
            load_job=lambda job_id: _http_load_job_dict(self, job_id),
            copy_kit=_copy_kit_for_job,
            parse_test_mode=_parse_test_mode,
            resume_latex=_resume_latex_for_job,
            slim_job=slim_job_for_list,
            job_activity=get_job_activity,
            keyword_gap=build_dummy_keyword_gap,
        ):
            return
        if _http_profile_get(
            self,
            parts,
            load_profile=lambda: (
                json.loads(PROFILE_FILE.read_text()) if PROFILE_FILE.exists() else {}
            ),
        ):
            return
        if _http_cron_get(
            self,
            parts,
            find_job=_find_cron_job,
            public_job=_cron_job_public,
        ):
            return
        if _http_jobs_write_get(
            self,
            parts,
            parsed,
            load_job=_http_load_job_stamp,
            resolve_resume=resolve_job_resume_file,
            resume_filename=conventional_resume_filename,
        ):
            return
        if _try_pi_satellite_get(self, parts, parsed):
            return
        if parts == ["api", "filter-presets"]:
            if self._reject_if_not_owner("read filter favorites"):
                return
            from filter_presets import OMNIDEX_SCOPE, list_store

            self._send_json(list_store(OMNIDEX_SCOPE))
            return
        self._send_json({"error": "not found"}, 404)

    # --------------------------------------------------------------- POST
    def do_POST(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        # PUT / PATCH delegate here; self.command keeps the real verb.
        if _b_reject_portal_user_on_admin(
            self,
            parts,
            has_explicit_owner_auth=self._request_has_owner_credentials(),
            method=str(getattr(self, "command", "") or "POST"),
        ):
            return
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except (TypeError, ValueError):
            length = 0
        if parts == ["api", "u", "resume"]:
            if length < 0 or length > _PORTAL_RESUME_MAX_REQUEST:
                self._send_json({"error": "payload too large"}, 413)
                return
            raw_resume = self.rfile.read(length) if length else b""
            _b_portal_resume_post(
                self,
                parts,
                raw_resume,
                self.headers.get("Content-Type") or "",
                origin_allowed=_origin_allowed,
            )
            return
        if parts == ["api", "u", "extras", "files"]:
            if length < 0 or length > _PORTAL_RESUME_MAX_REQUEST:
                self._send_json({"error": "payload too large"}, 413)
                return
            raw_file = self.rfile.read(length) if length else b""
            from http_user_extras import try_handle_job_file_post

            try_handle_job_file_post(
                self,
                parts,
                raw_file,
                self.headers.get("Content-Type") or "",
                db_path=None,
                origin_allowed=_origin_allowed,
            )
            return
        if parts[:2] == ["api", "u"] and length > 65536:
            self._send_json({"error": "payload too large"}, 413)
            return
        if _http_jobs_write_resume_upload(self, parts, length):
            return
        raw = self.rfile.read(length) if length else b"{}"
        if _http_ops_post_raw(self, parts, raw):
            return
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            # sendBeacon sometimes arrives as text/plain; tolerate empty body.
            if not raw.strip():
                payload = {}
            else:
                try:
                    payload = json.loads(raw.decode("utf-8", errors="replace"))
                except Exception:
                    self._send_json({"error": "bad json"}, 400)
                    return
        if not isinstance(payload, dict):
            payload = {}
        if _b_portal_post(
            self,
            parts,
            payload,
            origin_allowed=_origin_allowed,
        ):
            return
        if _http_ops_post(
            self,
            parts,
            payload,
            record_heartbeat=record_ui_heartbeat,
            request_shutdown=request_ui_shutdown,
            request_restart=request_ui_restart,
        ):
            return
        if _http_jobs_write_post(self, parts, payload):
            return
        if _http_profile_post(self, parts, payload):
            return
        if _http_settings_post(self, parts, payload):
            return
        if _http_discovery_post(self, parts, payload):
            return
        if _http_cron_post(self, parts, payload):
            return
        if _http_poll_post(self, parts, payload):
            return
        if _try_pi_satellite_post(self, parts, payload):
            return
        if parts == ["api", "filter-presets"]:
            if self._reject_if_not_owner("save filter favorites"):
                return
            from filter_presets import OMNIDEX_SCOPE, replace_store

            try:
                store = replace_store(OMNIDEX_SCOPE, payload or {})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, 400)
                return
            self._send_json(store)
            return
        self._send_json({"error": "not found"}, 404)

    def do_PUT(self):
        """PUT /api/u/jobs/<id>/status — delegates to POST handler."""
        self.do_POST()

    def do_PATCH(self):
        """PATCH /api/continuous-poll/sources or /api/u/jobs/<id>/status."""
        self.do_POST()

    # ------------------------------------------------------------- DELETE
    def do_DELETE(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if parts[:3] == ["api", "u", "resume"]:
            if _b_portal_delete(
                self,
                parts,
                parsed,
                origin_allowed=_origin_allowed,
            ):
                return
        if _b_reject_portal_user_on_admin(
            self,
            parts,
            has_explicit_owner_auth=self._request_has_owner_credentials(),
            method="DELETE",
        ):
            return
        if self._reject_if_origin_blocked() or self._reject_if_not_owner():
            return
        if _http_jobs_write_delete(self, parts):
            return
        self._send_json({"error": "not found"}, 404)

    # ----------------------------------------------------------- handlers
    _handle_job_delete = _adopt_fn(_jobs__handle_job_delete)

    _run_submit_followup = _adopt_fn(_jobs__run_submit_followup)
    _handle_answer = _adopt_fn(_jobs__handle_answer)

    _handle_approve_command = _adopt_fn(_jobs__handle_approve_command)

    _handle_cancel = _adopt_fn(_jobs__handle_cancel)

    _handle_skip = _adopt_fn(_jobs__handle_skip)

    _handle_restore = _adopt_fn(_jobs__handle_restore)

    _handle_mark_submitted = _adopt_fn(_jobs__handle_mark_submitted)

    _job_needs_enrich_resolve = staticmethod(_adopt_fn(_jobs__job_needs_enrich_resolve))

    _handle_resolve_apply = _adopt_fn(_jobs__handle_resolve_apply)

    _handle_fetch_jd = _adopt_fn(_jobs__handle_fetch_jd)

    _handle_enrich = _adopt_fn(_jobs__handle_enrich)

    _handle_apply_url_edit = _adopt_fn(_jobs__handle_apply_url_edit)

    _handle_jd_edit = _adopt_fn(_jobs__handle_jd_edit)

    _handle_edit_applied = _adopt_fn(_jobs__handle_edit_applied)

    _handle_claim_ready_announcement = _adopt_fn(_jobs__handle_claim_ready_announcement)

    _handle_resume_upload = _adopt_fn(_jobs__handle_resume_upload)

    _handle_resume_latex_save = _adopt_fn(_jobs__handle_resume_latex_save)

    _handle_resume_clear = _adopt_fn(_jobs__handle_resume_clear)

    _handle_open_url = _adopt_fn(_ops__handle_open_url)

    _handle_add_job = _adopt_fn(_jobs__handle_add_job)

    _handle_profile_update = _adopt_fn(_settings__handle_profile_update)

    _handle_discover = _adopt_fn(_discovery__handle_discover)

    _handle_discover_settings = _adopt_fn(_settings__handle_discover_settings)

    _handle_discover_abort = _adopt_fn(_discovery__handle_discover_abort)

    _handle_discover_resolve_links = _adopt_fn(_discovery__handle_discover_resolve_links)

    _handle_discover_cleanup = _adopt_fn(_discovery__handle_discover_cleanup)

    _handle_prune = _adopt_fn(_jobs__handle_prune)

    _handle_prune_settings = _adopt_fn(_settings__handle_prune_settings)

    _jobs_export_context = _adopt_fn(_jobs__jobs_export_context)

    _matched_jobs_for_export = _adopt_fn(_jobs__matched_jobs_for_export)

    _handle_jobs_export_pdf = _adopt_fn(_jobs__handle_jobs_export_pdf)

    _handle_jobs_export_xlsx = _adopt_fn(_jobs__handle_jobs_export_xlsx)

    _handle_empty_deleted = _adopt_fn(_jobs__handle_empty_deleted)

    _handle_empty_deleted_reason = _adopt_fn(_jobs__handle_empty_deleted_reason)

    _handle_start = _adopt_fn(_jobs__handle_start)

    _handle_continuous_poll_start = _adopt_fn(_poll__handle_continuous_poll_start)

    _handle_continuous_poll_stop = _adopt_fn(_poll__handle_continuous_poll_stop)

    _handle_continuous_poll_sources = _adopt_fn(_poll__handle_continuous_poll_sources)

    _handle_cron_toggle = _adopt_fn(_settings__handle_cron_toggle)

    _handle_cron_schedule = _adopt_fn(_settings__handle_cron_schedule)


# Continuous low-priority HTTP apply-resolve for unresolved aggregators
# left over from before Discover's since_iso window. Small batches only.
APPLY_RESOLVE_BACKLOG_INTERVAL_S = 180
APPLY_RESOLVE_BACKLOG_LIMIT = 8
APPLY_RESOLVE_BACKLOG_CONCURRENCY = 3
# Public-search recovery for already-pruned Unresolved URL rows (LinkedIn +
# aggregators). Checkpointed; drains until exhausted across cycles.
# Reliable-only pass (sibling + ATS board API) runs first each cycle and
# ignores the search checkpoint so registry growth can still restore rows.
APPLY_RESOLVE_RERESOLVE_LIMIT = 40
APPLY_RESOLVE_RERESOLVE_WORKERS = 4
APPLY_RESOLVE_RELIABLE_LIMIT = 80
APPLY_RESOLVE_RELIABLE_WORKERS = 6
# Ongoing missing-JD fetch after the one-shot v1 marker (small batches).
MISSING_JD_BACKFILL_INTERVAL_S = 300
MISSING_JD_BACKFILL_LIMIT = 5


        # Intentionally idle — see policy comment above.


# Bump when detection / full-JD backfill logic changes so stamps get
# another pass (including previously wrong tags, not only undetermined).
_YOE_WM_BACKFILL_MARKER = ROOT / "logs" / "yoe_wm_full_jd_backfill_v5.done"
# Tier-2 display fallbacks (min_yoe_fallback / work_mode_fallback) — separate
# marker so an older strict pass is not the only refresh.
_YOE_WM_FALLBACK_MARKER = ROOT / "logs" / "yoe_wm_fallback_v4.done"
# Salary stamps (display only). Marker under logs/.
_SALARY_BACKFILL_MARKER = ROOT / "logs" / "salary_full_jd_backfill_v2.done"
# Clearance / U.S. Person chips (and prune signals that live only in jd_full).
_CLEARANCE_US_PERSON_BACKFILL_MARKER = ROOT / "logs" / "clearance_us_person_backfill_v1.done"


# Keep in sync with dashboard/static/app.js normalizeDeletedReasonCode /
# deletedReasonGroupKey (Deleted queue category Empty button).
_DELETED_REASON_ALIASES = {
    "clearance": "clearance_or_intel",
    "seniority": "management_track",
    "non_us": "non_us_location",
    "manual": "user",
    "apply_resolve_failed": "unresolved_apply_url",
    "dead_apply_url": "closed_posting",
}


def _install_lifecycle_signal_handlers() -> None:
    """SIGTERM/SIGINT → same teardown as /api/shutdown (tracked child trees).

    launch_dashboard.sh may kill this process when the Desktop applet gets
    Cmd+Q; without handlers, start_new_session children (fills/discovery)
    would be orphaned.
    """

    def _on_signal(signum: int, _frame) -> None:
        try:
            name = signal.Signals(signum).name
        except (ValueError, AttributeError):
            name = str(signum)
        # Run teardown off the signal handler so killpg/wait are safer.
        threading.Thread(
            target=shutdown_dashboard_stack,
            args=(f"signal {name}",),
            daemon=True,
            name="dashboard-signal-shutdown",
        ).start()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError) as e:
            print(f"warn: could not install handler for {sig}: {e}")


def _startup_reconcile_async() -> None:
    """Orphan + triage migrate after listen — never block first HTML/API."""
    _wait_jobs_list_boot()
    try:
        orphaned = _force_stuck_orphaned_in_progress(ignore_age=True)
        if orphaned:
            print(
                f"reconcile startup: force-stuck {len(orphaned)} orphaned "
                f"in-progress job(s): {', '.join(orphaned[:8])}"
                + ("…" if len(orphaned) > 8 else "")
            )
    except Exception as e:
        print(f"warn: startup orphan reconcile failed: {e}")
    try:
        triage = migrate_triage_holding_pen_once()
        if triage.get("skipped_to_deleted") or triage.get("cancelled_to_open"):
            print(
                "triage migrate: "
                f"{triage.get('skipped_to_deleted', 0)} skipped_* → deleted, "
                f"{triage.get('cancelled_to_open', 0)} cancelled → open"
            )
    except Exception as e:
        print(f"warn: triage holding-pen migration failed: {e}")
    try:
        _drop_jobs_snapshot()
    except Exception:
        pass
    # Do NOT call sweep_unresolved_apply_urls on startup. Unresolved apply URLs
    # stay in Open with a chip; soft-delete only via opt-in Prune checkbox.
    # No startup HTTP closed-posting prune — rule-based only in completion pipeline.


def _serial_stamp_backfills() -> None:
    """Run boot stamp backfills one at a time so RSS does not spike ~1GB."""
    started = time.time()
    try:
        _wait_jobs_list_boot()
    except Exception:
        pass
    poll_hb = ROOT / "logs" / "roles" / "poll.json"
    deadline = started + 90.0
    while time.time() < deadline:
        try:
            if poll_hb.is_file() and poll_hb.stat().st_mtime > started:
                break
        except OSError:
            pass
        time.sleep(2.0)
    stamp_steps = (
        _backfill_company_key_loop,
        _backfill_multi_opening_loop,
        _backfill_yoe_work_mode_loop,
        _backfill_salary_loop,
        _backfill_clearance_us_person_loop,
    )
    for step in stamp_steps:
        try:
            step()
        except Exception as e:
            print(f"warn: stamp backfill {getattr(step, '__name__', step)} failed: {e}")
        try:
            _drop_jobs_snapshot(collect=True)
        except Exception:
            pass
    threading.Thread(
        target=_backfill_auto_delete_loop,
        daemon=True,
        name="nest-auto-prune",
    ).start()


def main():
    global _http_server
    _apply_dashboard_env_defaults()
    # Dedicated Chromes start on demand (Generate / resolve) and idle-close.
    # Refresh must not tear PartyRock down (CHR3). Full quit still can.
    # Never wipe ChromePartyRock. Fill CfT is still on-demand.
    try:
        start_partyrock_keepwarm()
    except Exception as e:
        print(f"warn: PartyRock keep-warm failed to start: {e}")
    _install_lifecycle_signal_handlers()
    # Listen ASAP. Orphan reconcile / triage / list prewarm run as daemons
    # so Refresh and cold open are not blocked on jobs.json sweeps.
    threading.Thread(
        target=_startup_reconcile_async,
        daemon=True,
        name="startup-reconcile",
    ).start()
    if _discovery_auto_resume_enabled():
        threading.Thread(
            target=_startup_discovery_recovery,
            daemon=True,
            name="discovery-startup-recovery",
        ).start()
    else:
        print(
            "discovery auto-resume: disabled "
            "(unset JOBHUNTER_DISCOVERY_AUTO_RESUME or set =1 to re-enable)"
        )
        # Still heal stranded catch-up / incomplete merge + pause reconcile.
        threading.Thread(
            target=_startup_discovery_recovery,
            daemon=True,
            name="discovery-startup-heal",
        ).start()
    if _discovery_auto_maintenance_enabled():
        threading.Thread(
            target=_discovery_maintenance_loop,
            daemon=True,
            name="discovery-maintenance",
        ).start()
    else:
        print(
            "discovery auto-maintenance: disabled "
            "(set JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=0 to disable)"
        )
    threading.Thread(target=reconcile_loop, daemon=True).start()
    threading.Thread(target=notify_stuck_jobs_loop, daemon=True).start()
    # OpenClaw-free daily coverage scheduler (replaces `openclaw cron`).
    # Merge on → POST /api/continuous-poll/start (catch-up+poll); never raw Discover.
    # Merge off → legacy POST /api/discover.
    try:
        _bind_host_env = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip()
        _sched_host = "127.0.0.1" if _bind_host_env in ("", "0.0.0.0") else _bind_host_env
        try:
            _sched_port = int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip())
        except ValueError:
            _sched_port = 8787
        scheduler_mod.DiscoveryScheduler(host=_sched_host, port=_sched_port).start()
    except Exception as e:
        print(f"warn: could not start discovery scheduler: {e}")
    threading.Thread(target=_ui_watchdog_loop, daemon=True, name="ui-lifecycle-watchdog").start()
    threading.Thread(
        target=_serial_stamp_backfills,
        daemon=True,
        name="stamp-backfills",
    ).start()
    if (os.environ.get("JOBHUNTER_SEPARATE_WORKER") or "").strip() in (
        "1",
        "true",
        "yes",
    ):
        print("missing JD backfill: owned by jobhunter worker (not web)")
    else:
        threading.Thread(
            target=_backfill_missing_jds_loop,
            daemon=True,
            name="missing-jd-backfill",
        ).start()
    # Nest auto-prune starts at end of _serial_stamp_backfills (not in parallel with stamps).
    # Auto prune on startup/completion pipeline; manual Prune still runs full HTTP sweep.
    # apply-resolve backlog thread removed — resolution runs in completion pipeline.
    # PID file for launch_dashboard.sh wait/cleanup (best-effort).
    # Companion files (also under logs/): dashboard_launcher.pid,
    # dashboard_chrome.pid — see launch_dashboard.sh header.
    try:
        pid_path = ROOT / "logs" / "dashboard_server.pid"
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text(str(os.getpid()))
    except OSError as e:
        print(f"warn: could not write dashboard pid file: {e}")
    try:
        from jobhunter import roles as _jh_roles

        os.environ.setdefault("JOBHUNTER_ROLE", "web")
        _jh_roles.write_heartbeat("web")
    except Exception as e:
        print(f"warn: could not write web role heartbeat: {e}")
    # Host/port default to loopback:8787 (unchanged macOS behavior). Containers
    # set JOBHUNTER_DASHBOARD_HOST=0.0.0.0 so the port is reachable from the host.
    # Sticky port: never hop to :8788+ from this process — launcher must pass
    # JOBHUNTER_DASHBOARD_PORT=8787 (or explicit override).
    _bind_host = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip()
    _assert_bind_allowed(_bind_host)
    try:
        _bind_port = int((os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip())
    except ValueError:
        _bind_port = 8787
    server = DashboardHTTPServer((_bind_host, _bind_port), Handler)
    _http_server = server
    _remember_bound_port(_bind_port)
    print(
        f"job-hunter dashboard: http://{_bind_host}:{_bind_port} "
        f"(build={DASHBOARD_BUILD_ID})"
    )
    # Warm portal catalog from disk/SQLite off the listen path so first Open
    # after recycle does not pay a sync ~2s rebuild on the request thread.
    def _portal_catalog_prewarm_boot() -> None:
        try:
            from portal_catalog import prewarm_portal_catalog

            info = prewarm_portal_catalog()
            print(
                "portal catalog prewarm: "
                f"rev={info.get('revision')} count={info.get('count')} "
                f"hit={info.get('cache_hit')} {info.get('ms')}ms "
                f"gzip={info.get('gzip_bytes')}"
            )
        except Exception as e:
            print(f"warn: portal catalog prewarm failed: {e}")

    threading.Thread(
        target=_portal_catalog_prewarm_boot,
        daemon=True,
        name="portal-catalog-prewarm",
    ).start()
    if ui_lifecycle_enabled():
        print(
            "UI lifecycle on: heartbeats track connected tabs; quit only via "
            "explicit POST /api/shutdown (header × / last window close / "
            "Cmd+Q) or POST /api/restart (Refresh). Idle heartbeat stall "
            "does not shut down the stack."
        )
    # First /api/jobs kicks deferred stamp; do not hydrate 5k jobs at listen.
    try:
        server.serve_forever()
    finally:
        # Belt-and-suspenders: never leave Discover forever-running on disk.
        try:
            _persist_discovery_interrupted_on_exit(
                _shutdown_reason or "serve_forever returned"
            )
        except Exception as e:
            print(f"warn: discovery exit flush: {e}")
        # Belt-and-suspenders: kill any children still registered if shutdown
        # raced or HTTP stopped without going through shutdown_dashboard_stack.
        # CHR3-001/002: Refresh + hold must keep fill procs and fill CfT.
        preserve_fill = bool(_preserve_fill_cft_on_exit)
        if _restart_requested and not preserve_fill:
            try:
                preserve_fill = _fill_hold_browser_active()
            except Exception:
                preserve_fill = True
        try:
            _kill_all_tracked_child_procs(preserve_fill_procs=preserve_fill)
        except Exception as e:
            print(f"warn: final child cleanup: {e}")
        try:
            # Refresh / supervisor SIGTERM must not kill ChromePartyRock.
            # Explicit UI Quit still stops it; keep-warm relaunches on next web start.
            _kill_jh_associated_browsers(
                stop_openclaw_browser=_should_stop_partyrock_on_exit(),
                preserve_fill_cft=preserve_fill if _restart_requested else False,
            )
        except Exception as e:
            print(f"warn: final JH browser cleanup: {e}")
        try:
            server.server_close()
        except Exception:
            pass
        try:
            (ROOT / "logs" / "dashboard_server.pid").unlink(missing_ok=True)
        except TypeError:
            # py<3.8 compat — not expected here, but keep cleanup best-effort
            p = ROOT / "logs" / "dashboard_server.pid"
            if p.exists():
                p.unlink()
        except OSError:
            pass
        print(f"dashboard stopped ({_shutdown_reason or 'serve_forever returned'})")


if __name__ == "__main__":
    main()
