#!/usr/bin/env python3
"""Known job URL keys for discovery scrapers — skip re-fetch / re-write.

Collects normalized URL keys (and ``posting:<key>`` tokens) from the active
jobs store (SQLite when ``JOBS_STORE=auto|sqlite`` and DB is populated,
else ``jobs.json``), blocked_urls tombstones, and optional listing JSON
files already on disk. Scrapers use these to avoid detail-page fetches and
duplicate listing rows for postings we already have.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from apply_urls import normalize_url  # noqa: E402
from blocked_urls import block_keys_for_url, load_blocked_url_set  # noqa: E402

JOBS_FILE = ROOT / "jobs.json"


def add_url_keys(keys: set[str], url: str | None) -> None:
    if not url:
        return
    for k in block_keys_for_url(url):
        if k:
            keys.add(k)
    n = normalize_url(url) or str(url).strip()
    if n:
        keys.add(n)


def _add_posting_key_token(keys: set[str], posting: str | None) -> None:
    pk = str(posting or "").strip().lower()
    if not pk:
        return
    if pk.startswith("posting:"):
        keys.add(pk)
    else:
        keys.add(f"posting:{pk}")


def _keys_from_jobs(jobs: list) -> set[str]:
    keys: set[str] = set()
    try:
        from posting_identity import owned_job_urls, posting_key
    except Exception:
        owned_job_urls = None  # type: ignore[assignment]
        posting_key = None  # type: ignore[assignment]
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        # Always index this job's own URL columns (listing + apply). owned_job_urls
        # may drop aggregator listing URLs when an ATS apply URL exists — that
        # made skip-URL miss Indeed/Built In/Expresskaam rows after incremental
        # ingest (reingest / detail re-fetch).
        for f in ("job_url", "apply_url", "source_url"):
            add_url_keys(keys, job.get(f))
        for u in job.get("alternate_urls") or []:
            add_url_keys(keys, u)
        urls = owned_job_urls(job) if owned_job_urls else []
        for u in urls:
            add_url_keys(keys, u)
        if posting_key:
            _add_posting_key_token(keys, posting_key(job))
        else:
            _add_posting_key_token(keys, job.get("posting_key"))
    return keys


def _load_jobs_via_store(*, readonly: bool = False) -> list | None:
    """Return jobs list from SQLite/locked read when that store is active.

    ``readonly=True`` snapshots via ``jobs_db.load_all_as_dict(readonly=True)``
    so poll feeds never take ``write_serial`` or a write-capable handle.
    """
    try:
        from jobs_lock import locked_jobs_for_read, use_jobs_db
    except ImportError:
        return None
    if not use_jobs_db():
        return None
    try:
        if readonly:
            import jobs_db

            data = jobs_db.load_all_as_dict(readonly=True)
            jobs = data.get("jobs") if isinstance(data, dict) else None
            return list(jobs) if isinstance(jobs, list) else []
        with locked_jobs_for_read() as data:
            jobs = data.get("jobs") if isinstance(data, dict) else None
            return list(jobs) if isinstance(jobs, list) else []
    except Exception:
        return None


def _load_url_keys_from_sqlite(*, readonly: bool = False) -> set[str] | None:
    """All keys in ``url_keys`` table, or None when JSON store is active."""
    try:
        import jobs_db
        from jobs_lock import use_jobs_db
    except ImportError:
        return None
    if not use_jobs_db():
        return None
    if jobs_db.url_keys_count(readonly=readonly) <= 0:
        # Readonly poll/feed paths must not take a write lock to rebuild.
        if readonly:
            return set()
        rebuild_store_url_keys(include_blocked=False, force=False)
        if jobs_db.url_keys_count(readonly=readonly) <= 0:
            rebuild_store_url_keys(include_blocked=False, force=True)
    keys: set[str] = set()
    p = jobs_db.get_db_path()
    if not jobs_db.db_file_exists(p):
        return keys
    opener = jobs_db.connect_readonly if readonly else jobs_db.connect
    try:
        with opener(p) as conn:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='url_keys'"
            ).fetchone()
            if row is None:
                return keys
            for r in conn.execute("SELECT key FROM url_keys"):
                k = r["key"] if r["key"] else None
                if k:
                    keys.add(str(k))
    except Exception:
        if readonly:
            raise RuntimeError("readonly jobs.db skip-keys unavailable")
        return keys
    return keys


def load_jobs_url_keys(
    jobs_path: Path | None = None,
    *,
    readonly: bool = False,
) -> set[str]:
    """URL/posting keys from the jobs store.

    When ``jobs_path`` is omitted and SQLite is the active store, reads the
    ``url_keys`` index (maintained on upsert / rebuild) — never
    ``load_all_as_dict``. Explicit ``jobs_path`` always reads that JSON
    (tests / offline fixtures). ``readonly=True`` uses sqlite ``mode=ro``
    and never takes ``write_serial``.
    """
    if jobs_path is None:
        sql_keys = _load_url_keys_from_sqlite(readonly=readonly)
        if sql_keys is not None:
            return sql_keys
        if readonly:
            try:
                from jobs_lock import use_jobs_db

                if use_jobs_db():
                    raise RuntimeError("readonly jobs.db skip-keys unavailable")
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError("readonly jobs.db skip-keys unavailable")
    path = jobs_path or JOBS_FILE
    keys: set[str] = set()
    if not path.exists():
        return keys
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return keys
    return _keys_from_jobs(data.get("jobs") or [])


def load_listing_url_keys(*listing_paths: Path) -> set[str]:
    keys: set[str] = set()
    for path in listing_paths:
        if not path or not path.exists():
            continue
        try:
            rows = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            for f in ("job_url", "job_url_direct", "apply_url", "source_url"):
                add_url_keys(keys, item.get(f))
            for u in item.get("alternate_urls") or []:
                add_url_keys(keys, u)
    return keys


def load_known_url_keys(
    *,
    jobs_path: Path | None = None,
    extra_listing_paths: list[Path] | None = None,
    include_blocked: bool = True,
    readonly: bool = False,
) -> set[str]:
    keys = load_jobs_url_keys(jobs_path, readonly=readonly)
    if include_blocked:
        keys |= load_blocked_url_set()
    if extra_listing_paths:
        keys |= load_listing_url_keys(*extra_listing_paths)
    return keys


def _keys_from_url_row(row: dict) -> set[str]:
    keys: set[str] = set()
    add_url_keys(keys, row.get("job_url"))
    add_url_keys(keys, row.get("apply_url"))
    add_url_keys(keys, row.get("source_url"))
    for u in row.get("alternate_urls") or []:
        add_url_keys(keys, u)
    _add_posting_key_token(keys, row.get("posting_key"))
    return keys


def rebuild_store_url_keys(
    *,
    path=None,
    include_blocked: bool = True,
    force: bool = False,
) -> int:
    """Stream skip keys from URL columns into ``url_keys``. Never hydrates jobs."""
    try:
        import jobs_db
        from jobs_lock import use_jobs_db
    except ImportError:
        return 0
    if not use_jobs_db():
        return 0
    if not force and jobs_db.url_keys_fresh(path=path):
        return jobs_db.url_keys_count(path=path, readonly=True)
    jobs_db.ensure_url_keys_schema(path=path)

    def _desired_keys():
        for row in jobs_db.iter_job_url_columns(path=path, readonly=True):
            yield from _keys_from_url_row(row)
        if include_blocked:
            yield from load_blocked_url_set()

    # Diff-only swap: a clear + full reinsert rewrote ~10x the table on SD.
    jobs_db.replace_url_keys(_desired_keys(), path=path)
    jobs_db.mark_url_keys_built(path=path)
    return jobs_db.url_keys_count(path=path, readonly=True)


def store_url_is_known(
    url: str | None,
    *,
    path=None,
    readonly: bool = True,
    include_blocked: bool = True,
) -> bool:
    """Skip-URL membership via SQLite ``url_keys`` — no full store load."""
    if not url:
        return False
    keys: set[str] = set()
    add_url_keys(keys, url)
    if not keys:
        return False
    try:
        import jobs_db
        from jobs_lock import use_jobs_db
    except ImportError:
        return False
    if not use_jobs_db():
        return False
    if jobs_db.url_keys_count(path=path, readonly=readonly) <= 0:
        if readonly:
            return include_blocked and url_is_known(url, load_blocked_url_set())
        rebuild_store_url_keys(include_blocked=False, force=False, path=path)
    if jobs_db.has_any_url_key(keys, path=path, readonly=readonly):
        return True
    if include_blocked and url_is_known(url, load_blocked_url_set()):
        return True
    return False


def store_listing_is_known(
    item: dict | None,
    *,
    path=None,
    readonly: bool = True,
) -> bool:
    if not item or not isinstance(item, dict):
        return False
    for f in ("job_url", "job_url_direct", "apply_url", "source_url"):
        if store_url_is_known(item.get(f), path=path, readonly=readonly):
            return True
    for u in item.get("alternate_urls") or []:
        if store_url_is_known(u, path=path, readonly=readonly):
            return True
    pk = str(item.get("posting_key") or "").strip().lower()
    if pk:
        try:
            import jobs_db
        except ImportError:
            return False
        candidates = [pk, f"posting:{pk}"]
        if jobs_db.has_any_url_key(candidates, path=path, readonly=readonly):
            return True
    return False


def skip_build_stamp_path(path: Path) -> Path:
    return path.with_name(path.name + ".stamp")


def _read_db_url_keys_stamp(*, readonly: bool = True, path=None) -> tuple[int, str] | None:
    """Current url_keys row count and build revision stamp from jobs.db."""
    try:
        import jobs_db
    except ImportError:
        return None
    p = Path(path) if path is not None else jobs_db.get_db_path()
    count = jobs_db.url_keys_count(path=p, readonly=readonly)
    if count <= 0:
        return None
    opener = jobs_db.connect_readonly if readonly else jobs_db.connect
    try:
        with opener(p) as conn:
            rev = jobs_db.get_meta(conn, "url_keys_rev", "")
            if not rev:
                rev = jobs_db.get_meta(conn, "revision", "0")
    except Exception:
        return None
    return (count, str(rev))


def _read_skip_build_stamp(path: Path) -> tuple[int, str] | None:
    stamp_path = skip_build_stamp_path(path)
    if not stamp_path.is_file():
        return None
    try:
        raw = json.loads(stamp_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(raw, dict):
        return None
    try:
        return (int(raw["count"]), str(raw["rev"]))
    except (KeyError, TypeError, ValueError):
        return None


def _write_skip_build_stamp(path: Path, stamp: tuple[int, str]) -> None:
    stamp_path = skip_build_stamp_path(path)
    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = stamp_path.with_suffix(stamp_path.suffix + ".tmp")
    payload = {"count": int(stamp[0]), "rev": str(stamp[1])}
    tmp.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    os.replace(tmp, stamp_path)


def refresh_skip_url_cache(
    dest,
    *,
    readonly: bool = False,
    allow_write: bool = True,
    include_blocked: bool = True,
) -> None:
    """Optional skip-url file from ``url_keys``. Never calls ``load_all_as_dict``."""
    try:
        import jobs_db
        from jobs_lock import use_jobs_db
    except ImportError:
        return
    if not use_jobs_db():
        return
    dest = Path(dest)
    if dest.is_file():
        db_stamp = _read_db_url_keys_stamp(readonly=True)
        file_stamp = _read_skip_build_stamp(dest)
        if db_stamp and file_stamp and db_stamp == file_stamp:
            return
    if allow_write and not readonly:
        rebuild_store_url_keys(include_blocked=include_blocked, force=False)
    elif jobs_db.url_keys_count(readonly=True) <= 0:
        return
    if dest.is_file():
        db_stamp = _read_db_url_keys_stamp(readonly=True)
        file_stamp = _read_skip_build_stamp(dest)
        if db_stamp and file_stamp and db_stamp == file_stamp:
            return
    # Stream keys to the optional cache file without a full job hydrate.
    keys: list[str] = []
    p = jobs_db.get_db_path()
    if not jobs_db.db_file_exists(p):
        return
    try:
        with jobs_db.connect_readonly(p) as conn:
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='url_keys'"
            ).fetchone()
            if row is None:
                return
            for r in conn.execute("SELECT key FROM url_keys"):
                k = r["key"] if r["key"] else None
                if k:
                    keys.append(str(k))
    except Exception:
        return
    if include_blocked:
        keys.extend(load_blocked_url_set())
    write_skip_urls_file(dest, keys)


def url_is_known(url: str | None, known: set[str]) -> bool:
    if not url or not known:
        return False
    for k in block_keys_for_url(url):
        if k in known:
            return True
    n = normalize_url(url) or str(url).strip()
    return bool(n and n in known)


def listing_is_known(item: dict | None, known: set[str]) -> bool:
    """True when any URL / posting_key on the listing is already known."""
    if not item or not known or not isinstance(item, dict):
        return False
    for f in ("job_url", "job_url_direct", "apply_url", "source_url"):
        if url_is_known(item.get(f), known):
            return True
    for u in item.get("alternate_urls") or []:
        if url_is_known(u, known):
            return True
    pk = str(item.get("posting_key") or "").strip().lower()
    if pk and (pk in known or f"posting:{pk}" in known):
        return True
    return False


def filter_out_known_listings(
    listings: list[dict], known: set[str],
) -> tuple[list[dict], int]:
    """Drop rows already in the known set. Returns (kept, skipped_count)."""
    if not known:
        return list(listings or []), 0
    kept: list[dict] = []
    skipped = 0
    for item in listings or []:
        if listing_is_known(item, known):
            skipped += 1
            continue
        kept.append(item)
    return kept, skipped


# Append-only sibling of the skip JSON. A full rewrite of the base file
# happens only when this delta would pass the cap (or a caller replaces the set).
SKIP_DELTA_COMPACT_BYTES = 256 * 1024


def skip_delta_path(path: Path) -> Path:
    return path.with_name(path.name + ".delta")


def write_skip_urls_file(path: Path, keys: set[str] | list[str]) -> Path:
    """Atomically replace the base skip file and drop any delta.

    ``os.replace`` publishes a complete JSON document. A reader never sees a
    truncated array (that used to parse as empty and re-fetch known URLs).
    """
    clear_skip_urls_file_cache()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = sorted({k for k in keys if k})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    delta = skip_delta_path(path)
    try:
        delta.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass
    db_stamp = _read_db_url_keys_stamp(readonly=True)
    if db_stamp is not None:
        _write_skip_build_stamp(path, db_stamp)
    return path


def _read_skip_delta(path: Path) -> set[str]:
    delta = skip_delta_path(path)
    if not delta.is_file():
        return set()
    try:
        text = delta.read_text(encoding="utf-8")
    except OSError:
        return set()
    return {line.strip() for line in text.splitlines() if line.strip()}


_SKIP_FILE_CACHE: tuple[str, float, float, set[str]] | None = None


def _skip_file_stamp(path: Path) -> tuple[float, float]:
    try:
        base_mtime = path.stat().st_mtime
    except OSError:
        return (-1.0, -1.0)
    delta = skip_delta_path(path)
    try:
        delta_mtime = delta.stat().st_mtime if delta.is_file() else 0.0
    except OSError:
        delta_mtime = 0.0
    return (base_mtime, delta_mtime)


def clear_skip_urls_file_cache() -> None:
    global _SKIP_FILE_CACHE
    _SKIP_FILE_CACHE = None


def load_skip_urls_file(path: Path | None) -> set[str]:
    global _SKIP_FILE_CACHE
    if not path or not path.exists():
        return set()
    stamp = _skip_file_stamp(path)
    cache_key = str(path.resolve())
    if (
        _SKIP_FILE_CACHE is not None
        and _SKIP_FILE_CACHE[0] == cache_key
        and _SKIP_FILE_CACHE[1] == stamp[0]
        and _SKIP_FILE_CACHE[2] == stamp[1]
    ):
        return _SKIP_FILE_CACHE[3]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return set()
    if isinstance(raw, list):
        keys = {str(x) for x in raw if x}
    elif isinstance(raw, dict):
        urls = raw.get("urls") or []
        keys = {str(x) for x in urls if x}
    else:
        keys = set()
    keys |= _read_skip_delta(path)
    _SKIP_FILE_CACHE = (cache_key, stamp[0], stamp[1], keys)
    return keys


def append_skip_urls_from_job_ids(
    path: Path,
    job_ids: list[str],
    *,
    skip_if_locked: bool = True,
    compact_at_bytes: int | None = None,
) -> int:
    """Merge skip keys for freshly inserted jobs into an existing cache file.

    Only appends keys (never removes). Returns the number of keys newly added,
    ``0`` when the file already contained every key, or ``-1`` when the sidecar
    lock is held (another process is rebuilding) or hydration failed.
    """
    ids = [str(x) for x in (job_ids or []) if x]
    if not ids:
        return 0
    path = Path(path)
    if not path.is_file():
        return -1
    try:
        import jobs_db
    except ImportError:
        return -1
    try:
        jobs = jobs_db.get_jobs_by_ids(
            ids,
            readonly=True,
            fast=True,
            omit_job_description=True,
        )
    except jobs_db.JobsDbBusy:
        return -1
    except Exception:
        return -1
    new_keys = _keys_from_jobs(jobs)
    if not new_keys:
        return 0
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch(exist_ok=True)
    try:
        from jobhunter.platform.lock import LOCK_EX, LOCK_UN, flock, try_flock
    except ImportError:
        return -1
    try:
        with open(lock, "r+") as lockfile:
            if skip_if_locked and not try_flock(lockfile, exclusive=True):
                return -1
            if not skip_if_locked:
                flock(lockfile, LOCK_EX)
            try:
                known = load_skip_urls_file(path)
                added_keys = new_keys - known
                if not added_keys:
                    return 0
                delta = skip_delta_path(path)
                try:
                    delta_bytes = delta.stat().st_size
                except OSError:
                    delta_bytes = 0
                incoming = sum(len(key) + 1 for key in added_keys)
                limit = (
                    SKIP_DELTA_COMPACT_BYTES
                    if compact_at_bytes is None
                    else max(0, int(compact_at_bytes))
                )
                if delta_bytes + incoming > limit:
                    write_skip_urls_file(path, known | added_keys)
                else:
                    delta.parent.mkdir(parents=True, exist_ok=True)
                    with delta.open("a", encoding="utf-8") as fh:
                        for key in sorted(added_keys):
                            fh.write(key + "\n")
                        fh.flush()
                        os.fsync(fh.fileno())
                return len(added_keys)
            finally:
                flock(lockfile, LOCK_UN)
    except OSError:
        return -1


if __name__ == "__main__":
    keys = load_known_url_keys()
    print(f"known url keys: {len(keys)}")
