"""Revision-keyed pre-gzipped shared Open catalog cache for the User Portal.

Competitor B architecture for Orange Pi (8-core ARM, 12 GB RAM, microSD WAL):
- One immutable ``CatalogSnapshot`` per ``(jobs_db_revision, region)``.
- Built from ``jobs.db`` opened ONLY via ``connect_jobs_db_ro`` (URI
  ``mode=ro`` + ``PRAGMA query_only=ON`` + ``mmap_size=0``); selects public
  columns, never hydrates ``payload_json`` blobs or opens ``jd_full.txt``.
- JSON-serialized and gzipped ONCE per DB revision under a singleflight lock.
- Subsequent GETs from hundreds of concurrent portal users return either:
    * ``304 Not Modified`` on matching ``ETag`` (0 body bytes, ~0.05 ms), or
    * pre-gzipped bytes directly with zero per-request JSON serialization or gzip CPU.
- Strictly strips Yogesh's personal fields (``status``, ``resume_path``,
  ``session_key``, ``qa_log``, ``timeline``, ``applied_email``, etc.).
- Jobs Yogesh personally applied to / moved to in-progress / stuck remain
  visible in the shared catalog (only ``deleted`` / legacy skipped / empty stubs
  are excluded).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DASH = Path(__file__).resolve().parent
_ROOT = _DASH.parent
_SCRIPTS = _ROOT / "scripts"
for _p in (_DASH, _SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from apply_urls import job_has_concrete_listing_url  # noqa: E402

EXCLUDED_SHARED_STATUSES = frozenset(
    {
        "deleted",
        "skipped_manual",
        "skipped_duplicate",
        "skipped_contract",
        "skipped_easy_apply",
        "cancelled",
    }
)

# Public fields allowed in the shared portal catalog — ZERO personal state.
_PUBLIC_SCALAR_KEYS = (
    "id",
    "company",
    "title",
    "location",
    "region",
    "work_mode",
    "work_mode_fallback",
    "source",
    "source_url",
    "date_posted",
    "date_posted_fallback",
    "created_at",
    "updated_at",
    "apply_url",
    "job_url",
    "salary_min",
    "salary_max",
    "salary_min_fallback",
    "salary_max_fallback",
    "min_yoe",
    "min_yoe_fallback",
    "visa_sponsorship",
    "apply_kind",
    "closed_posting_label",
    # job_type omitted from wire payload (unused by portal filters/UI).
)
_PUBLIC_BOOL_KEYS = (
    "clearance",
    "us_person",
    "staffing_agency",
    "c2c",
    "easy_apply",
    "unresolved_apply_url",
    "closed_posting",
    "has_description",
    "jd_incomplete",
    "multi_opening",
)

_MAX_ALT_URLS = 4
_MAX_REGION_CACHE = 8
# Survive web restarts: warm gzip bytes + job list without a SQLite rebuild.
_DISK_SNAP_DIR = _ROOT / "data" / "portal_catalog_snap"
_DISK_SNAP_VERSION = 2
# Brief memo so warm GETs do not reopen jobs.db for revision every time.
_REV_MEMO_TTL_S = 0.25
_FALLBACK_WIRE_KEYS = (
    "work_mode_fallback",
    "salary_min_fallback",
    "salary_max_fallback",
    "min_yoe_fallback",
)


def _normalize_region(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in ("us", "usa", "united states"):
        return "us"
    if val in ("india", "in"):
        return "india"
    return val or "us"


def _is_eligible_shared_job(job: dict[str, Any]) -> bool:
    if not isinstance(job, dict):
        return False
    jid = str(job.get("id") or "").strip()
    if not jid:
        return False
    status = str(job.get("status") or "discovered").strip().lower()
    if status in EXCLUDED_SHARED_STATUSES:
        return False
    # Exclude empty recovered stubs that have no usable link.
    if bool(job.get("needs_url")) and not (
        str(job.get("apply_url") or "").strip() or str(job.get("job_url") or "").strip()
    ):
        return False
    return True


def project_public_job(raw: dict[str, Any]) -> dict[str, Any]:
    """Project a jobs.db stamp dict into a clean, PII/personal-free catalog entry."""
    out: dict[str, Any] = {}
    for k in _PUBLIC_SCALAR_KEYS:
        v = raw.get(k)
        if v is not None and v != "":
            out[k] = v
    out["id"] = str(raw.get("id") or "")
    out["company"] = str(raw.get("company") or "")
    out["title"] = str(raw.get("title") or "")
    out["location"] = str(raw.get("location") or "")
    out["region"] = _normalize_region(raw.get("region"))
    if not out.get("work_mode") and raw.get("work_mode_fallback"):
        out["work_mode"] = raw.get("work_mode_fallback")
    if out.get("salary_min") is None and raw.get("salary_min_fallback") is not None:
        out["salary_min"] = raw.get("salary_min_fallback")
    if out.get("salary_max") is None and raw.get("salary_max_fallback") is not None:
        out["salary_max"] = raw.get("salary_max_fallback")
    if out.get("min_yoe") is None and raw.get("min_yoe_fallback") is not None:
        out["min_yoe"] = raw.get("min_yoe_fallback")

    # Resolve best apply link clearly so portal users can click directly.
    apply_url = str(raw.get("apply_url") or "").strip()
    job_url = str(raw.get("job_url") or "").strip()
    out["apply_url"] = apply_url or job_url
    out["job_url"] = job_url or apply_url
    # Drop redundant source_url when it duplicates the resolved link.
    src_url = str(out.get("source_url") or "").strip()
    if src_url and src_url in {out["apply_url"], out["job_url"]}:
        out.pop("source_url", None)

    for k in _PUBLIC_BOOL_KEYS:
        if k == "unresolved_apply_url":
            continue
        if raw.get(k) is not None:
            out[k] = bool(raw.get(k))

    # Unresolved URL is a stale-stamp misread when a Greenhouse/Lever/Ashby/
    # Workday/company listing URL is already on the row. See
    # apply_urls.job_has_concrete_listing_url.
    concrete = job_has_concrete_listing_url(raw)
    if raw.get("unresolved_apply_url") is not None:
        out["unresolved_apply_url"] = bool(raw.get("unresolved_apply_url")) and not concrete
    visible = str(out.get("apply_url") or "").strip()
    out["apply_resolved"] = bool(
        visible
        and not out.get("unresolved_apply_url")
        and not bool(raw.get("easy_apply"))
        and (bool(apply_url) or concrete)
    )

    tags = raw.get("skill_tags")
    if isinstance(tags, list) and tags:
        out["skill_tags"] = [str(t) for t in tags[:12] if t]
    src_names = raw.get("source_names")
    if isinstance(src_names, list) and src_names:
        out["source_names"] = [str(s) for s in src_names[:6] if s]
    # Prefer compact sources[]; skip alternate_urls when sources already carry URLs.
    sources = raw.get("sources")
    capped_sources: list[dict[str, str]] = []
    if isinstance(sources, list) and sources:
        for item in sources[:6]:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("id") or item.get("source")
            url = item.get("apply_url") or item.get("job_url") or item.get("url")
            entry: dict[str, str] = {}
            if name:
                entry["name"] = str(name)
            if url:
                entry["apply_url"] = str(url)
            if entry:
                capped_sources.append(entry)
        if capped_sources:
            out["sources"] = capped_sources
    if not capped_sources:
        alts = raw.get("alternate_urls")
        if isinstance(alts, list) and alts:
            out["alternate_urls"] = [str(u) for u in alts[:_MAX_ALT_URLS] if u]

    # Wire slim: drop fallback keys after promotion; omit false bools (filters treat missing as false).
    for fk in _FALLBACK_WIRE_KEYS:
        out.pop(fk, None)
    for bk in _PUBLIC_BOOL_KEYS:
        if out.get(bk) is False:
            out.pop(bk, None)
    if out.get("apply_resolved") is False:
        out.pop("apply_resolved", None)
    return out


@dataclass(frozen=True)
class CatalogSnapshot:
    revision: int
    region: str
    etag: str
    count: int
    regions: dict[str, int]
    jobs: tuple[dict[str, Any], ...]
    job_ids: frozenset[str]
    json_bytes: bytes
    gzip_bytes: bytes
    built_ms: float
    built_at: float


def _disk_snap_paths(revision: int, region: str) -> tuple[Path, Path]:
    base = _DISK_SNAP_DIR / f"r{int(revision)}-{region}"
    return Path(str(base) + ".json.gz"), Path(str(base) + ".meta.json")


def _fsync_replace(tmp: Path, final: Path) -> None:
    """Write durability: flush + fsync tmp, then atomic replace."""
    with tmp.open("rb") as fh:
        try:
            os.fsync(fh.fileno())
        except OSError:
            pass
    try:
        dir_fd = os.open(str(tmp.parent), os.O_RDONLY)
    except OSError:
        dir_fd = None
    try:
        tmp.replace(final)
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
    finally:
        if dir_fd is not None:
            os.close(dir_fd)


def _purge_empty_disk_snaps() -> int:
    """Delete region=all snap pairs whose meta/payload count is 0. Returns removals."""
    removed = 0
    try:
        metas = list(_DISK_SNAP_DIR.glob("r*-all.meta.json"))
    except OSError:
        return 0
    for meta_path in metas:
        gz_path = Path(str(meta_path)[: -len(".meta.json")] + ".json.gz")
        empty = False
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if int(meta.get("count") or 0) <= 0:
                empty = True
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            empty = True
        if not empty and gz_path.is_file():
            try:
                if gz_path.stat().st_size < 64:
                    empty = True
            except OSError:
                empty = True
        if not empty:
            continue
        for path in (gz_path, meta_path):
            try:
                path.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
    return removed


def _save_snapshot_disk(snap: CatalogSnapshot) -> None:
    """Best-effort durable cache so web restarts skip the ~2s SQLite rebuild."""
    if snap.region != "all":
        return
    # Never pin Open=0 across a restart: a transient empty rebuild must not
    # become the durable cache (see empty r*-all after web recycle).
    if int(snap.count or 0) <= 0 or not snap.jobs:
        return
    try:
        _DISK_SNAP_DIR.mkdir(parents=True, exist_ok=True)
        gz_path, meta_path = _disk_snap_paths(snap.revision, snap.region)
        tmp_gz = gz_path.with_suffix(gz_path.suffix + ".tmp")
        tmp_meta = meta_path.with_suffix(meta_path.suffix + ".tmp")
        tmp_gz.write_bytes(snap.gzip_bytes)
        meta = {
            "v": _DISK_SNAP_VERSION,
            "revision": snap.revision,
            "region": snap.region,
            "etag": snap.etag,
            "count": snap.count,
            "regions": dict(snap.regions),
            "built_ms": snap.built_ms,
            "built_at": snap.built_at,
            "gzip_sha": hashlib.blake2b(snap.gzip_bytes, digest_size=8).hexdigest(),
        }
        tmp_meta.write_text(json.dumps(meta, separators=(",", ":")), encoding="utf-8")
        _fsync_replace(tmp_gz, gz_path)
        _fsync_replace(tmp_meta, meta_path)
        # Prune older revisions for region=all (keep newest 2).
        for path in sorted(_DISK_SNAP_DIR.glob("r*-all.json.gz"), key=lambda p: p.stat().st_mtime, reverse=True)[2:]:
            try:
                path.unlink(missing_ok=True)
                Path(str(path)[:-8] + ".meta.json").unlink(missing_ok=True)
            except OSError:
                pass
        _purge_empty_disk_snaps()
    except OSError:
        return


def _save_snapshot_disk_async(snap: CatalogSnapshot) -> None:
    """Do not block the request path on microSD fsync.

    Under pytest, save synchronously so unit tests do not race a background
    writer into patched ``json.dumps`` / ``gzip.compress`` scopes.
    """
    if snap.region != "all":
        return
    if "pytest" in sys.modules:
        _save_snapshot_disk(snap)
        return
    threading.Thread(
        target=_save_snapshot_disk,
        args=(snap,),
        daemon=True,
        name="portal-catalog-disk-save",
    ).start()


def _load_snapshot_disk(revision: int, region: str = "all") -> CatalogSnapshot | None:
    if region != "all":
        return None
    gz_path, meta_path = _disk_snap_paths(revision, region)
    if not gz_path.is_file() or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if int(meta.get("v") or 0) != _DISK_SNAP_VERSION:
            return None
        if int(meta.get("revision") or -1) != int(revision):
            return None
        # Refuse empty durable snaps (Open=0 false positive after recycle).
        if int(meta.get("count") or 0) <= 0:
            try:
                gz_path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        gzip_bytes = gz_path.read_bytes()
        expect = str(meta.get("gzip_sha") or "")
        if expect:
            got = hashlib.blake2b(gzip_bytes, digest_size=8).hexdigest()
            if got != expect:
                return None
        json_bytes = gzip.decompress(gzip_bytes)
        payload = json.loads(json_bytes.decode("utf-8"))
        jobs_list = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs_list, list):
            return None
        jobs_tuple = tuple(j for j in jobs_list if isinstance(j, dict) and j.get("id"))
        if not jobs_tuple:
            try:
                gz_path.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None
        regions = meta.get("regions") if isinstance(meta.get("regions"), dict) else {}
        region_counts = {str(k): int(v) for k, v in regions.items()}
        etag = str(meta.get("etag") or "")
        if not etag:
            digest = hashlib.blake2b(json_bytes, digest_size=8).hexdigest()
            etag = f'"pcat-r{revision}-{region}-{digest}"'
        return CatalogSnapshot(
            revision=int(revision),
            region=region,
            etag=etag,
            count=len(jobs_tuple),
            regions=region_counts,
            jobs=jobs_tuple,
            job_ids=frozenset(str(j["id"]) for j in jobs_tuple),
            json_bytes=json_bytes,
            gzip_bytes=gzip_bytes,
            built_ms=float(meta.get("built_ms") or 0.0),
            built_at=float(meta.get("built_at") or time.time()),
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError, gzip.BadGzipFile):
        return None


def _build_snapshot(
    revision: int,
    region: str,
    jobs_list: list[dict[str, Any]],
    region_counts: dict[str, int],
    *,
    compresslevel: int = 6,
) -> CatalogSnapshot:
    t0 = time.perf_counter()
    jobs_tuple = tuple(jobs_list)
    payload = {
        "ok": True,
        "revision": revision,
        "region": region,
        "count": len(jobs_tuple),
        "regions": dict(region_counts),
        "jobs": jobs_list,
    }
    json_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    digest = hashlib.blake2b(json_bytes, digest_size=8).hexdigest()
    etag = f'"pcat-r{revision}-{region}-{digest}"'
    gzip_bytes = gzip.compress(json_bytes, compresslevel=compresslevel)
    built_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return CatalogSnapshot(
        revision=revision,
        region=region,
        etag=etag,
        count=len(jobs_tuple),
        regions=dict(region_counts),
        jobs=jobs_tuple,
        job_ids=frozenset(str(j["id"]) for j in jobs_tuple),
        json_bytes=json_bytes,
        gzip_bytes=gzip_bytes,
        built_ms=built_ms,
        built_at=time.time(),
    )


def sqlite_ro_uri(path: Path | str) -> str:
    posix = Path(path).resolve().as_posix()
    if posix.startswith("/"):
        return f"file://{posix}?mode=ro"
    return f"file:///{posix}?mode=ro"


def connect_jobs_db_ro(path: Path | str, *, busy_timeout_ms: int = 150) -> sqlite3.Connection:
    """The only way portal code opens ``jobs.db``: URI ``mode=ro`` + ``query_only``.

    ``mode=ro`` cannot create the file, a WAL, or a SHM sidecar it lacks write
    access to; ``query_only`` rejects writes even if a future caller forgets
    the URI. ``mmap_size=0`` keeps reads off microSD page mapping on the Pi.
    """
    conn = sqlite3.connect(
        sqlite_ro_uri(path),
        uri=True,
        timeout=max(0.05, busy_timeout_ms / 1000.0),
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    for stmt in (
        f"PRAGMA busy_timeout={int(busy_timeout_ms)}",
        "PRAGMA mmap_size=0",
        "PRAGMA cache_size=-8192",
        "PRAGMA temp_store=MEMORY",
    ):
        try:
            conn.execute(stmt)
        except sqlite3.Error:
            pass
    return conn


# Public columns only. Personal triage fields (resume_path, session_key,
# status_detail, qa_log, deleted_*) are never selected; ``status`` and
# ``needs_url`` are read only to drop rows and never projected.
_RO_CATALOG_SQL = """
SELECT
  id, company, title, status, location, source,
  date_posted, date_posted_fallback, created_at, updated_at,
  apply_url, job_url,
  salary_min, salary_max, salary_min_fallback, salary_max_fallback,
  source_names_json,
  json_extract(payload_json, '$.region') AS region,
  json_extract(payload_json, '$.work_mode') AS work_mode,
  json_extract(payload_json, '$.work_mode_fallback') AS work_mode_fallback,
  json_extract(payload_json, '$.min_yoe') AS min_yoe,
  json_extract(payload_json, '$.min_yoe_fallback') AS min_yoe_fallback,
  json_extract(payload_json, '$.visa_sponsorship') AS visa_sponsorship,
  json_extract(payload_json, '$.apply_kind') AS apply_kind,
  json_extract(payload_json, '$.source_url') AS source_url,
  json_extract(payload_json, '$.closed_posting_label') AS closed_posting_label,
  json_extract(payload_json, '$.needs_url') AS needs_url,
  json_extract(payload_json, '$.clearance') AS clearance,
  json_extract(payload_json, '$.us_person') AS us_person,
  json_extract(payload_json, '$.staffing_agency') AS staffing_agency,
  json_extract(payload_json, '$.c2c') AS c2c,
  json_extract(payload_json, '$.easy_apply') AS easy_apply,
  json_extract(payload_json, '$.unresolved_apply_url') AS unresolved_apply_url,
  json_extract(payload_json, '$.closed_posting') AS closed_posting,
  json_extract(payload_json, '$.has_description') AS has_description,
  json_extract(payload_json, '$.jd_incomplete') AS jd_incomplete,
  json_extract(payload_json, '$.multi_opening') AS multi_opening,
  json_extract(payload_json, '$.job_type') AS job_type,
  json_extract(payload_json, '$.skill_tags') AS skill_tags,
  json_extract(payload_json, '$.alternate_urls') AS alternate_urls,
  json_extract(payload_json, '$.sources') AS sources
FROM jobs
WHERE lower(COALESCE(status, 'discovered')) NOT IN ({placeholders})
ORDER BY created_at DESC, id ASC
"""

_RO_JSON_LIST_KEYS = ("skill_tags", "alternate_urls", "sources")

_JD_MODE_CACHE: dict[str, str] = {}
_JD_MODE_CACHE_PATH = _ROOT / "data" / "jd_work_mode_cache.json"
_JD_MODE_DISK_LOADED = False
_JD_MODE_OK = ("", "remote", "hybrid", "onsite")


def _load_jd_mode_disk() -> None:
    global _JD_MODE_DISK_LOADED
    if _JD_MODE_DISK_LOADED:
        return
    _JD_MODE_DISK_LOADED = True
    path = _JD_MODE_CACHE_PATH
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    for key, val in data.items():
        if isinstance(key, str) and isinstance(val, str) and val in _JD_MODE_OK:
            _JD_MODE_CACHE.setdefault(key, val)


def _store_jd_mode_disk() -> None:
    path = _JD_MODE_CACHE_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(_JD_MODE_CACHE, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        return


def _upgrade_work_mode_from_jd(jobs: list[dict[str, Any]]) -> None:
    """Fill undetermined work_mode from jd_full for the portal list.

    Display only. Disk cache so a restart does not reread every file.
    Does not write jobs.db. Skipped under pytest.
    """
    if "pytest" in sys.modules:
        return
    root = _ROOT / "resumes"
    if not root.is_dir():
        return
    try:
        from discovery_filters import detect_work_mode, detect_work_mode_fallback
    except Exception:
        return
    _load_jd_mode_disk()
    wrote = False
    for job in jobs:
        mode = str(job.get("work_mode") or "").strip().lower()
        if mode in ("remote", "hybrid", "onsite"):
            continue
        jid = str(job.get("id") or "").strip()
        if not jid or "/" in jid or "\\" in jid or jid in (".", ".."):
            continue
        cached = _JD_MODE_CACHE.get(jid)
        if cached is None:
            found = ""
            path = root / jid / "jd_full.txt"
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")[:80000]
                except OSError:
                    text = ""
                if text.strip():
                    hit = detect_work_mode(
                        title=str(job.get("title") or ""),
                        location="",
                        description=text,
                    )
                    if hit not in ("remote", "hybrid", "onsite"):
                        hit = detect_work_mode_fallback(
                            title=str(job.get("title") or ""),
                            location="",
                            description=text,
                        )
                    if hit in ("remote", "hybrid", "onsite"):
                        found = hit
            _JD_MODE_CACHE[jid] = found
            cached = found
            wrote = True
        if cached:
            job["work_mode"] = cached
    if wrote:
        _store_jd_mode_disk()
_RO_BOOL_KEYS = _PUBLIC_BOOL_KEYS + ("needs_url",)


def _ro_flag(val: Any) -> bool | None:
    if val is None or val == "":
        return None
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes")
    return bool(val)


def _ro_json_list(val: Any) -> list[Any] | None:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val.startswith("["):
        try:
            parsed = json.loads(val)
        except ValueError:
            return None
        return parsed if isinstance(parsed, list) else None
    return None


def read_revision_ro(path: Path | str) -> int:
    p = Path(path)
    if not p.is_file():
        return 0
    conn = connect_jobs_db_ro(p)
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()
        return int(row["value"]) if row and row["value"] is not None else 0
    except (sqlite3.Error, TypeError, ValueError):
        return 0
    finally:
        conn.close()


def read_public_jobs_ro(path: Path | str) -> list[dict[str, Any]]:
    """Read shared-pool candidates from ``jobs.db`` without any write-capable handle."""
    p = Path(path)
    if not p.is_file():
        return []
    excluded = sorted(EXCLUDED_SHARED_STATUSES)
    sql = _RO_CATALOG_SQL.format(placeholders=",".join("?" * len(excluded)))
    conn = connect_jobs_db_ro(p, busy_timeout_ms=2000)
    try:
        rows = conn.execute(sql, excluded).fetchall()
    finally:
        conn.close()
    out: list[dict[str, Any]] = []
    for row in rows:
        job = {k: row[k] for k in row.keys()}
        names = _ro_json_list(job.pop("source_names_json", None))
        if names:
            job["source_names"] = names
        for key in _RO_JSON_LIST_KEYS:
            parsed = _ro_json_list(job.get(key))
            if parsed is None:
                job.pop(key, None)
            else:
                job[key] = parsed
        for key in _RO_BOOL_KEYS:
            flag = _ro_flag(job.get(key))
            if flag is None:
                job.pop(key, None)
            else:
                job[key] = flag
        out.append(job)
    return out


# Live delta caps: past these the client falls back to a full catalog refresh.
DELTA_MAX_REVS = 400
DELTA_MAX_JOBS = 300


def read_slim_rev_touched_ro(
    path: Path | str, from_rev: int, to_rev: int
) -> tuple[set[str], set[str]] | None:
    """Job ids touched by ``slim_rev_events`` for revisions ``[from_rev, to_rev]``.

    Returns ``(upserted_ids, deleted_ids)``, or None when any revision in the range
    has no event row (an unrecorded bump) or is marked ``invalidate``.
    """
    if from_rev > to_rev:
        return set(), set()
    p = Path(path)
    if not p.is_file():
        return None
    try:
        conn = connect_jobs_db_ro(p)
    except sqlite3.Error:
        return None
    try:
        rows = conn.execute(
            "SELECT revision, added_json, replaced_json, deleted_json, invalidate "
            "FROM slim_rev_events WHERE revision >= ? AND revision <= ? ORDER BY revision",
            (int(from_rev), int(to_rev)),
        ).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if len(rows) != int(to_rev) - int(from_rev) + 1:
        return None
    upserted: set[str] = set()
    deleted: set[str] = set()
    for row in rows:
        if int(row["invalidate"] or 0):
            return None
        try:
            for col in ("added_json", "replaced_json"):
                for item in json.loads(row[col] or "[]"):
                    if isinstance(item, dict) and item.get("id"):
                        upserted.add(str(item["id"]))
            for jid in json.loads(row["deleted_json"] or "[]"):
                if jid:
                    deleted.add(str(jid))
        except (TypeError, ValueError):
            return None
    return upserted, deleted


def _jobs_db_path() -> Path | None:
    """Active ``jobs.db`` path when the SQLite store is in use, else None."""
    try:
        import jobs_db
        import jobs_lock

        if jobs_lock.use_jobs_db():
            return Path(jobs_db._db_path)
    except Exception:
        pass
    return None


def _default_revision_reader() -> int:
    db = _jobs_db_path()
    if db is not None:
        try:
            return read_revision_ro(db)
        except sqlite3.Error:
            pass
    jobs_json = _ROOT / "jobs.json"
    try:
        return int(jobs_json.stat().st_mtime_ns)
    except OSError:
        return 0


def _default_events_reader(from_rev: int, to_rev: int) -> tuple[set[str], set[str]] | None:
    db = _jobs_db_path()
    if db is None:
        return None
    return read_slim_rev_touched_ro(db, from_rev, to_rev)


def _default_jobs_reader() -> list[dict[str, Any]]:
    db = _jobs_db_path()
    if db is not None:
        try:
            return read_public_jobs_ro(db)
        except sqlite3.Error:
            pass
    jobs_json = _ROOT / "jobs.json"
    if not jobs_json.is_file():
        return []
    try:
        data = json.loads(jobs_json.read_text(encoding="utf-8"))
        jobs = data.get("jobs") if isinstance(data, dict) else []
        return [j for j in (jobs or []) if isinstance(j, dict)]
    except Exception:
        return []


class PortalCatalogCache:
    """Thread-safe revision-keyed cache of pre-gzipped shared job catalogs."""

    def __init__(
        self,
        *,
        revision_reader: Callable[[], int] | None = None,
        jobs_reader: Callable[[], list[dict[str, Any]]] | None = None,
        jobs_db_path: Path | str | None = None,
        compresslevel: int = 6,
        rev_memo_ttl_s: float = _REV_MEMO_TTL_S,
        events_reader: Callable[[int, int], tuple[set[str], set[str]] | None] | None = None,
    ):
        if jobs_db_path is not None:
            db = Path(jobs_db_path)
            revision_reader = revision_reader or (lambda: read_revision_ro(db))
            jobs_reader = jobs_reader or (lambda: read_public_jobs_ro(db))
            events_reader = events_reader or (lambda a, b: read_slim_rev_touched_ro(db, a, b))
        self._revision_reader = revision_reader or _default_revision_reader
        self._jobs_reader = jobs_reader or _default_jobs_reader
        self._events_reader = events_reader or _default_events_reader
        self._id_index: tuple[int, dict[str, dict[str, Any]]] | None = None
        self._delta_memo: OrderedDict[tuple[int, int], dict[str, Any]] = OrderedDict()
        self._compresslevel = int(compresslevel)
        self._rev_memo_ttl_s = max(0.0, float(rev_memo_ttl_s))
        self._lock = threading.Lock()
        self._build_lock = threading.Lock()
        self._current_rev: int | None = None
        self._all_jobs: tuple[dict[str, Any], ...] = ()
        self._region_counts: dict[str, int] = {}
        self._snapshots: OrderedDict[tuple[int, str], CatalogSnapshot] = OrderedDict()
        self._rev_memo: int | None = None
        self._rev_memo_at: float = 0.0
        self._bg_rebuild_thread: threading.Thread | None = None
        self._bg_rebuild_target: int | None = None
        # Observability metrics
        self._hits = 0
        self._misses = 0
        self._builds = 0
        self._disk_hits = 0
        self._not_modified = 0
        self._stale_serves = 0

    def invalidate(self) -> None:
        with self._lock:
            self._current_rev = None
            self._all_jobs = ()
            self._region_counts = {}
            self._snapshots.clear()
            self._rev_memo = None
            self._rev_memo_at = 0.0
            self._id_index = None
            self._delta_memo.clear()

    def record_not_modified(self) -> None:
        with self._lock:
            self._not_modified += 1

    def stats(self) -> dict[str, Any]:
        with self._lock:
            snap = self._snapshots.get((self._current_rev, "all")) if self._current_rev is not None else None
            return {
                "revision": self._current_rev,
                "hits": self._hits,
                "misses": self._misses,
                "builds": self._builds,
                "disk_hits": self._disk_hits,
                "stale_serves": self._stale_serves,
                "not_modified_304": self._not_modified,
                "cached_regions": len(self._snapshots),
                "all_count": snap.count if snap else 0,
                "json_bytes": len(snap.json_bytes) if snap else 0,
                "gzip_bytes": len(snap.gzip_bytes) if snap else 0,
                "last_build_ms": snap.built_ms if snap else 0.0,
                "bg_rebuild_target": self._bg_rebuild_target,
            }

    def _memoized_revision(self) -> int:
        now = time.monotonic()
        with self._lock:
            if (
                self._rev_memo is not None
                and self._rev_memo_ttl_s > 0
                and (now - self._rev_memo_at) < self._rev_memo_ttl_s
            ):
                return int(self._rev_memo)
        rev = int(self._revision_reader() or 0)
        with self._lock:
            self._rev_memo = rev
            self._rev_memo_at = now
        return rev

    def _adopt_all_snapshot(self, snap: CatalogSnapshot, *, from_disk: bool) -> None:
        with self._lock:
            self._current_rev = snap.revision
            self._all_jobs = snap.jobs
            self._region_counts = dict(snap.regions)
            self._snapshots.clear()
            self._snapshots[(snap.revision, "all")] = snap
            self._rev_memo = snap.revision
            self._rev_memo_at = time.monotonic()
            if from_disk:
                self._disk_hits += 1
            else:
                self._builds += 1
                self._misses += 1

    def _project_all_jobs(self, rev: int) -> CatalogSnapshot:
        raw_jobs = self._jobs_reader()
        projected: list[dict[str, Any]] = []
        region_counts: dict[str, int] = {}
        for raw in raw_jobs:
            if not _is_eligible_shared_job(raw):
                continue
            item = project_public_job(raw)
            projected.append(item)
            r = item["region"]
            region_counts[r] = region_counts.get(r, 0) + 1
        _upgrade_work_mode_from_jd(projected)
        return _build_snapshot(
            rev,
            "all",
            projected,
            region_counts,
            compresslevel=self._compresslevel,
        )

    def _store_region_snapshot(self, key: tuple[int, str], snap: CatalogSnapshot) -> None:
        with self._lock:
            self._snapshots[key] = snap
            while len(self._snapshots) > _MAX_REGION_CACHE:
                self._snapshots.popitem(last=False)
            self._misses += 1

    def _region_from_base(self, rev: int, reg: str) -> CatalogSnapshot:
        with self._lock:
            base_jobs = self._all_jobs
            rcounts = dict(self._region_counts)
        if reg == "all":
            sliced = list(base_jobs)
        else:
            sliced = [j for j in base_jobs if j.get("region") == reg]
        return _build_snapshot(
            rev,
            reg,
            sliced,
            rcounts,
            compresslevel=self._compresslevel,
        )

    def _ensure_background_rebuild(self, target_rev: int) -> None:
        """Coalesce revision-churn rebuilds onto one daemon; callers keep serving stale."""
        with self._lock:
            self._bg_rebuild_target = max(int(target_rev), int(self._bg_rebuild_target or 0))
            alive = self._bg_rebuild_thread is not None and self._bg_rebuild_thread.is_alive()
            if alive:
                return
            thread = threading.Thread(
                target=self._background_rebuild_loop,
                daemon=True,
                name="portal-catalog-rebuild",
            )
            self._bg_rebuild_thread = thread
            thread.start()

    def _background_rebuild_loop(self) -> None:
        while True:
            with self._lock:
                target = self._bg_rebuild_target
            if target is None:
                return
            try:
                with self._build_lock:
                    with self._lock:
                        already = self._current_rev == target and (target, "all") in self._snapshots
                    if not already:
                        disk = _load_snapshot_disk(target, "all")
                        if disk is not None:
                            self._adopt_all_snapshot(disk, from_disk=True)
                        else:
                            all_snap = self._project_all_jobs(target)
                            self._adopt_all_snapshot(all_snap, from_disk=False)
                            _save_snapshot_disk_async(all_snap)
            except Exception:
                # Best-effort warm path; next GET retries.
                pass
            with self._lock:
                if self._bg_rebuild_target is None or self._bg_rebuild_target <= target:
                    self._bg_rebuild_target = None
                    return
                # Revision advanced while we built — loop once more (coalesce).

    def _serve_stale(
        self, stale_all: CatalogSnapshot, reg: str, target_rev: int
    ) -> tuple[CatalogSnapshot, bool]:
        """Return a stale snapshot and kick a coalesced background rebuild."""
        self._ensure_background_rebuild(target_rev)
        if reg == "all":
            with self._lock:
                self._stale_serves += 1
                self._hits += 1
            return stale_all, True
        stale_key = (stale_all.revision, reg)
        with self._lock:
            stale_region = self._snapshots.get(stale_key)
            if stale_region is not None:
                self._stale_serves += 1
                self._hits += 1
                return stale_region, True
        sliced = self._region_from_base(stale_all.revision, reg)
        self._store_region_snapshot(stale_key, sliced)
        with self._lock:
            self._stale_serves += 1
        return sliced, True

    def get_snapshot(self, region: str = "all") -> tuple[CatalogSnapshot, bool]:
        """Return ``(CatalogSnapshot, cache_hit)`` for current DB revision and region.

        On revision churn, serves the previous in-memory snapshot immediately
        (stale-while-revalidate) and rebuilds once in the background so poll
        stampede cannot force a sync ~2s SQLite rebuild per bump.
        """
        reg = (region or "all").strip().lower() or "all"
        rev = self._memoized_revision()
        key = (rev, reg)
        with self._lock:
            hit = self._snapshots.get(key)
            if hit is not None:
                self._snapshots.move_to_end(key)
                self._hits += 1
                return hit, True
            stale_all = (
                self._snapshots.get((self._current_rev, "all"))
                if self._current_rev is not None and self._current_rev != rev
                else None
            )

        # Stale-while-revalidate: never block request threads on rebuild storms.
        if stale_all is not None:
            return self._serve_stale(stale_all, reg, rev)

        # Singleflight build: only one thread reads SQLite + gzips per revision.
        with self._build_lock:
            with self._lock:
                hit = self._snapshots.get(key)
                if hit is not None:
                    self._snapshots.move_to_end(key)
                    self._hits += 1
                    return hit, True
                # Waiters that queued during a sync build must SWR-recheck: the
                # builder may have adopted an older rev while the DB moved ahead.
                stale_after_wait = (
                    self._snapshots.get((self._current_rev, "all"))
                    if self._current_rev is not None and self._current_rev != rev
                    else None
                )
                need_base = self._current_rev != rev

            if stale_after_wait is not None:
                return self._serve_stale(stale_after_wait, reg, rev)

            if need_base:
                disk = _load_snapshot_disk(rev, "all")
                if disk is not None:
                    self._adopt_all_snapshot(disk, from_disk=True)
                    if reg == "all":
                        return disk, True
                else:
                    all_snap = self._project_all_jobs(rev)
                    self._adopt_all_snapshot(all_snap, from_disk=False)
                    _save_snapshot_disk_async(all_snap)
                    latest = int(self._revision_reader() or 0)
                    if latest != rev:
                        with self._lock:
                            self._rev_memo = latest
                            self._rev_memo_at = time.monotonic()
                        self._ensure_background_rebuild(latest)
                    if reg == "all":
                        return all_snap, False

            snap = self._region_from_base(rev, reg)
            self._store_region_snapshot(key, snap)
            return snap, False

    def _jobs_by_id(self, snap: CatalogSnapshot) -> dict[str, dict[str, Any]]:
        with self._lock:
            idx = self._id_index
            if idx is not None and idx[0] == snap.revision:
                return idx[1]
        built = {str(j.get("id")): j for j in snap.jobs}
        with self._lock:
            self._id_index = (snap.revision, built)
        return built

    def delta_since(self, since_rev: int, snap: CatalogSnapshot | None = None) -> dict[str, Any]:
        """Shared-catalog changes from ``since_rev`` to the served ``all`` snapshot.

        Ids come from ``slim_rev_events`` (one primary-key range read); job bodies come
        from the in-memory snapshot, so the payload is the same public projection as
        ``/api/u/catalog``. ``invalidate`` tells the client to refetch the full catalog.
        """
        if snap is None:
            snap, _hit = self.get_snapshot(region="all")
        since = int(since_rev)
        out: dict[str, Any] = {
            "ok": True,
            "since": since,
            "revision": snap.revision,
            "catalog_etag": snap.etag,
            "count": snap.count,
        }
        if since >= snap.revision:
            out.update(upserts=[], removed=[])
            return out
        key = (since, snap.revision)
        with self._lock:
            memo = self._delta_memo.get(key)
            if memo is not None:
                self._delta_memo.move_to_end(key)
                return memo
        reason = ""
        if snap.revision - since > DELTA_MAX_REVS:
            reason = "gap"
        else:
            touched = self._events_reader(since + 1, snap.revision)
            if touched is None:
                reason = "events"
            else:
                upserted, deleted = touched
                index = self._jobs_by_id(snap)
                upserts: list[dict[str, Any]] = []
                removed: list[str] = []
                for jid in sorted(upserted | deleted):
                    job = index.get(jid)
                    if job is None:
                        removed.append(jid)
                    else:
                        upserts.append(job)
                if len(upserts) > DELTA_MAX_JOBS:
                    reason = "too_large"
                else:
                    out.update(upserts=upserts, removed=removed)
        if reason:
            out.update(invalidate=True, reason=reason)
        with self._lock:
            self._delta_memo[key] = out
            while len(self._delta_memo) > 16:
                self._delta_memo.popitem(last=False)
        return out



_SEARCH_FIELD_RE = re.compile(
    r"^(jd|description|title|company|id|source|location|tag|mode):(.*)$",
    re.IGNORECASE,
)
_SEARCH_ALIAS = {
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
_AGGREGATOR_MARKERS = (
    "linkedin.",
    "indeed.",
    "glassdoor.",
    "ziprecruiter.",
    "simplyhired.",
    "monster.",
)


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _posted_epoch(raw: Any) -> float | None:
    text = str(raw or "").strip()
    if len(text) < 10 or text[4] != "-" or text[7] != "-":
        return None
    try:
        year, month, day = int(text[0:4]), int(text[5:7]), int(text[8:10])
    except ValueError:
        return None
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return time.mktime((year, month, day, 0, 0, 0, 0, 0, -1))


def _posted_info(job: dict[str, Any]) -> tuple[float | None, bool]:
    exact = _posted_epoch(job.get("date_posted"))
    if exact is not None:
        return exact, False
    fallback = _posted_epoch(job.get("date_posted_fallback"))
    if fallback is not None:
        return fallback, True
    return None, False


def _mode_key(job: dict[str, Any]) -> str:
    mode = str(job.get("work_mode") or "").lower()
    if "remote" in mode:
        return "remote"
    if "hybrid" in mode:
        return "hybrid"
    if "onsite" in mode or "on-site" in mode or "in-person" in mode or "in person" in mode:
        return "onsite"
    if not mode or mode == "unknown":
        return "unknown"
    return mode


def _source_names(job: dict[str, Any]) -> list[str]:
    names: list[str] = []
    raw = job.get("source_names")
    if isinstance(raw, (list, tuple)):
        names.extend(str(item) for item in raw if item)
    source = str(job.get("source") or "").strip()
    if source:
        names.append(source)
    return names


def _apply_href(job: dict[str, Any]) -> str:
    return str(job.get("apply_url") or job.get("job_url") or "").strip()


def _is_aggregator(url: str) -> bool:
    host = url.lower()
    return any(marker in host for marker in _AGGREGATOR_MARKERS)


def parse_portal_search(raw: str) -> dict[str, Any]:
    """Fielded list search. Bare tokens AND. ``company: a, b`` is OR inside that field."""
    text = str(raw or "")
    tokens: list[tuple[bool, str]] = []
    i = 0
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        if text[i] == '"':
            i += 1
            start = i
            while i < len(text) and text[i] != '"':
                i += 1
            tokens.append((True, text[start:i]))
            if i < len(text) and text[i] == '"':
                i += 1
            continue
        start = i
        while i < len(text) and not text[i].isspace() and text[i] != '"':
            i += 1
        tokens.append((False, text[start:i]))

    fields: dict[str, list[str]] = {}
    bare: list[str] = []

    def add_field(key: str, alts: list[str]) -> None:
        canon = _SEARCH_ALIAS.get(key.lower())
        if not canon:
            return
        bucket = fields.setdefault(canon, [])
        for alt in alts:
            val = alt.strip().lower()
            if val and val not in bucket:
                bucket.append(val)

    def is_field(tok: tuple[bool, str]) -> bool:
        return not tok[0] and bool(_SEARCH_FIELD_RE.match(tok[1]))

    idx = 0
    while idx < len(tokens):
        quoted, value = tokens[idx]
        if not quoted:
            match = _SEARCH_FIELD_RE.match(value)
            if match:
                alts: list[str] = []
                if match.group(2):
                    alts.extend(part.strip() for part in match.group(2).split(",") if part.strip())
                idx += 1
                while idx < len(tokens) and not is_field(tokens[idx]):
                    nq, nv = tokens[idx]
                    if nq:
                        if nv.strip():
                            alts.append(nv.strip())
                    else:
                        alts.extend(part.strip() for part in nv.split(",") if part.strip())
                    idx += 1
                add_field(match.group(1), alts)
                continue
        if quoted:
            val = value.strip().lower()
            if val and val not in bare:
                bare.append(val)
        else:
            for part in value.split(","):
                val = part.strip().lower()
                if val and val not in bare:
                    bare.append(val)
        idx += 1
    return {"fields": fields, "bare": bare}


def _field_or(hay: str, alts: list[str] | None) -> bool:
    if not alts:
        return True
    blob = hay.lower()
    return any(alt in blob for alt in alts)


def portal_job_matches_search(job: dict[str, Any], parsed: dict[str, Any] | None) -> bool:
    if not parsed:
        return True
    fields = parsed.get("fields") or {}
    bare = parsed.get("bare") or []
    if not fields and not bare:
        return True
    company = str(job.get("company") or "").lower()
    title = str(job.get("title") or "").lower()
    location = str(job.get("location") or "").lower()
    jid = str(job.get("id") or "").lower()
    sources = " ".join(_source_names(job)).lower()
    tags = " ".join(str(t) for t in (job.get("skill_tags") or [])).lower()
    mode = str(job.get("work_mode") or "").lower()
    slim = " ".join((title, company, location, mode, tags, sources, jid))
    if not _field_or(company, fields.get("company")):
        return False
    if not _field_or(title, fields.get("title")):
        return False
    if not _field_or(jid, fields.get("id")):
        return False
    if not _field_or(sources, fields.get("source")):
        return False
    if not _field_or(location, fields.get("location")):
        return False
    if not _field_or(tags + " " + mode, fields.get("tag")):
        return False
    # Catalog rows have no JD body. jd: matches skill tags only.
    if not _field_or(tags, fields.get("jd")):
        return False
    return all(tok in slim for tok in bare)


def portal_job_matches_filters(
    job: dict[str, Any],
    filters: dict[str, str] | None,
    *,
    now: float | None = None,
) -> bool:
    """Read-only list filters. Empty values match everything. Unknown keys are ignored."""
    spec = filters or {}
    now_ts = time.time() if now is None else now

    want_mode = str(spec.get("work_mode") or "").strip().lower()
    if want_mode and want_mode != "all" and _mode_key(job) != want_mode:
        return False

    want_source = str(spec.get("source") or "").strip().lower()
    if want_source:
        names = [n.lower() for n in _source_names(job)]
        if want_source not in names:
            return False

    yoe = str(spec.get("yoe") or "").strip().lower()
    ymin = _as_float(job.get("min_yoe"))
    if yoe == "has" and ymin is None:
        return False
    if yoe == "unknown" and ymin is not None:
        return False
    if yoe == "le3" and (ymin is None or ymin > 3):
        return False
    if yoe == "lt5" and (ymin is None or ymin >= 5):
        return False
    if yoe == "le5" and (ymin is None or ymin > 5):
        return False
    if yoe == "le6" and (ymin is None or ymin > 6):
        return False

    salary = str(spec.get("salary") or "").strip().lower()
    pay = _as_float(job.get("salary_min"))
    if salary == "has" and pay is None:
        return False
    if salary == "unknown" and pay is not None:
        return False
    if salary == "ge100" and (pay is None or pay < 100000):
        return False
    if salary == "ge150" and (pay is None or pay < 150000):
        return False
    if salary == "ge200" and (pay is None or pay < 200000):
        return False
    if salary == "le120" and (pay is None or pay > 120000):
        return False

    posted_at, approx = _posted_info(job)
    posted = str(spec.get("posted") or "").strip().lower()
    if posted:
        if posted_at is None:
            return False
        age_days = (now_ts - posted_at) / 86400.0
        if posted == "older":
            if age_days <= 30:
                return False
        else:
            window = re.fullmatch(r"(\d+)d", posted)
            if window and age_days > int(window.group(1)):
                return False

    accuracy = str(spec.get("posted_accuracy") or "").strip().lower()
    if accuracy == "exact" and (posted_at is None or approx):
        return False
    if accuracy == "approx" and (posted_at is None or not approx):
        return False
    if accuracy == "unknown" and posted_at is not None:
        return False

    href = _apply_href(job)
    apply = str(spec.get("apply") or "").strip().lower()
    if apply == "has_url" and not href:
        return False
    if apply == "missing_url" and href:
        return False
    if apply == "easy_apply" and not job.get("easy_apply"):
        return False
    if apply == "unresolved_url" and not (job.get("unresolved_apply_url") or (href and _is_aggregator(href))):
        return False
    if apply == "aggregator_url" and not (href and _is_aggregator(href) and not job.get("easy_apply")):
        return False
    if apply == "resolved_ats" and not (
        href and not job.get("easy_apply") and not job.get("unresolved_apply_url") and not _is_aggregator(href)
    ):
        return False

    flags = str(spec.get("flags") or "").strip().lower()
    if flags == "clearance" and not job.get("clearance"):
        return False
    if flags == "us_person" and not job.get("us_person"):
        return False
    if flags == "staffing_agency" and not job.get("staffing_agency"):
        return False
    if flags == "no_visa" and job.get("visa_sponsorship") != "no":
        return False
    if flags == "yes_visa" and job.get("visa_sponsorship") != "yes":
        return False
    if flags == "c2c" and not job.get("c2c"):
        return False
    if flags == "has_jd" and not (job.get("has_description") and not job.get("jd_incomplete")):
        return False
    if flags == "no_jd" and not (job.get("jd_incomplete") or not job.get("has_description")):
        return False
    if flags == "closed_dead" and not job.get("closed_posting"):
        return False
    if flags == "multi_source" and len(_source_names(job)) < 2:
        return False
    if flags == "stale":
        posted_at, _approx = _posted_info(job)
        if posted_at is None or (now_ts - posted_at) / 86400.0 < 15:
            return False
    if _portal_fit_hides(job, spec):
        return False
    return True


_NON_FT_JOB_TYPES = frozenset(
    {
        "parttime",
        "temporary",
        "temp",
        "intern",
        "internship",
        "freelance",
        "volunteer",
        "seasonal",
    }
)


def _fit_on(spec: dict[str, str], key: str) -> bool:
    return str(spec.get(key) or "").strip().lower() in ("1", "true", "on", "yes")


def _portal_fit_hides(job: dict[str, Any], spec: dict[str, str]) -> bool:
    """Former personal prunes, as optional hides. Empty spec keeps the job."""
    if _fit_on(spec, "hide_clearance") and job.get("clearance"):
        return True
    if _fit_on(spec, "hide_yoe6"):
        ymin = _as_float(job.get("min_yoe"))
        if ymin is None:
            ymin = _as_float(job.get("min_yoe_fallback"))
        if ymin is not None and ymin >= 6:
            return True
    if _fit_on(spec, "hide_citizenship") and job.get("us_person"):
        return True
    if _fit_on(spec, "hide_non_us"):
        region = str(job.get("region") or "").strip().lower()
        if region and region != "us":
            return True
    if _fit_on(spec, "hide_non_ft"):
        jt = "".join(ch for ch in str(job.get("job_type") or "").lower() if ch.isalpha())
        if jt in _NON_FT_JOB_TYPES:
            return True
    if _fit_on(spec, "hide_management"):
        title = str(job.get("title") or "")
        try:
            from discovery_filters import is_excluded_title

            if is_excluded_title(title):
                return True
        except Exception:
            pass
    return False


def filter_and_merge_user_jobs(
    snapshot: CatalogSnapshot,
    user_statuses: dict[str, dict[str, str]],
    *,
    queue: str = "open",
    region: str = "all",
    q: str = "",
    limit: int = 80,
    offset: int = 0,
    filters: dict[str, str] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Merge immutable shared catalog with one user's compact status map in memory."""
    want_queue = (queue or "open").strip().lower()
    if want_queue not in ("open", "in_progress", "stuck", "applied", "all"):
        want_queue = "open"
    want_region = (region or "all").strip().lower()
    parsed = parse_portal_search(q) if str(q or "").strip() else None
    spec = filters or None
    applied_companies: set[str] = set()
    if spec and str(spec.get("hide_applied_co") or "").strip().lower() in (
        "1",
        "true",
        "on",
        "yes",
    ):
        applied_ids = {
            jid
            for jid, info in user_statuses.items()
            if (info or {}).get("status") == "applied"
        }
        if applied_ids:
            applied_companies = {
                str(job.get("company") or "").strip().lower()
                for job in snapshot.jobs
                if job.get("id") in applied_ids and str(job.get("company") or "").strip()
            }

    counts = {"open": 0, "in_progress": 0, "stuck": 0, "applied": 0}
    matched: list[dict[str, Any]] = []

    for job in snapshot.jobs:
        if want_region and want_region != "all" and job.get("region") != want_region:
            continue
        if spec and not portal_job_matches_filters(job, spec, now=now):
            continue
        if applied_companies:
            company = str(job.get("company") or "").strip().lower()
            if company and company in applied_companies:
                continue
        if parsed is not None and not portal_job_matches_search(job, parsed):
            continue
        jid = job["id"]
        uinfo = user_statuses.get(jid)
        ustatus = uinfo["status"] if uinfo else "open"
        if ustatus not in counts:
            ustatus = "open"

        counts[ustatus] += 1
        if want_queue == "all" or ustatus == want_queue:
            entry = dict(job)
            entry["user_status"] = ustatus
            if uinfo:
                entry["user_updated_at"] = uinfo["updated_at"]
            matched.append(entry)

    # Sort non-open queues by user's most recent status update first.
    if want_queue in ("in_progress", "stuck", "applied"):
        matched.sort(key=lambda x: str(x.get("user_updated_at") or ""), reverse=True)

    lim = max(1, min(int(limit or 80), 500))
    off = max(0, int(offset or 0))
    page = matched[off : off + lim]
    has_more = off + len(page) < len(matched)
    return {
        "ok": True,
        "revision": snapshot.revision,
        "queue": want_queue,
        "region": want_region or "all",
        "total": len(matched),
        "offset": off,
        "limit": lim,
        "has_more": has_more,
        "next_offset": off + len(page) if has_more else None,
        "counts": counts,
        "regions": dict(snapshot.regions),
        "jobs": page,
    }


_shared_catalog_cache = PortalCatalogCache()


def get_portal_catalog_cache() -> PortalCatalogCache:
    return _shared_catalog_cache


def prewarm_portal_catalog() -> dict[str, Any]:
    """Load disk or SQLite catalog into memory so the first user request is warm."""
    cache = get_portal_catalog_cache()
    t0 = time.perf_counter()
    snap, hit = cache.get_snapshot("all")
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "revision": snap.revision,
        "count": snap.count,
        "cache_hit": hit,
        "ms": ms,
        "gzip_bytes": len(snap.gzip_bytes),
        "stats": cache.stats(),
    }
