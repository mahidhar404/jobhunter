"""Jobs store helpers (read/write/JD/timeline/prune). Adopted into server.py.

Shared by HTTP jobs routes and fill/discovery. Never hand-edit jobs.json;
writes go through jobs_lock. No fcntl at import.
"""
from __future__ import annotations

def _parse_jobs_payload(raw: str) -> dict:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise json.JSONDecodeError("jobs root must be object", raw, 0)
    if not isinstance(data.get("jobs"), list):
        data["jobs"] = []
    return data


def _recover_jobs_json_from_backup() -> dict | None:
    """Best-effort restore from jobs.json.bak* when the live file is corrupt."""
    backups = sorted(
        JOBS_FILE.parent.glob("jobs.json.bak*"),
        key=lambda p: p.stat().st_mtime if p.is_file() else 0,
        reverse=True,
    )
    for bak in backups:
        try:
            data = _parse_jobs_payload(bak.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            continue
        try:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            corrupt_path = JOBS_FILE.with_name(f"jobs.json.corrupt-{ts}")
            if JOBS_FILE.exists():
                JOBS_FILE.rename(corrupt_path)
            JOBS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(f"warn: restored jobs.json from {bak.name} (corrupt copy → {corrupt_path.name})")
            return data
        except OSError as e:
            print(f"warn: could not restore jobs.json from {bak.name}: {e}")
    return None


def read_jobs() -> dict:
    # Prefer SQLite when enabled/populated (JOBS_STORE=auto|sqlite).
    if _jl_use_jobs_db():
        data = _jobs_db_mod.load_all_as_dict()
        _remember_read_jobs_snapshot(data)
        return data
    if not JOBS_FILE.exists():
        return {"jobs": []}
    JOBS_LOCK_FILE.touch(exist_ok=True)
    with open(JOBS_LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_SH)
        try:
            try:
                data = _parse_jobs_payload(JOBS_FILE.read_text(encoding="utf-8"))
                _remember_read_jobs_snapshot(data)
                return data
            except json.JSONDecodeError as e:
                print(f"warn: jobs.json corrupt ({e})")
        finally:
            flock(lockfile, LOCK_UN)
    recovered = _recover_jobs_json_from_backup()
    if recovered is not None:
        return recovered
    try:
        if JOBS_FILE.exists():
            ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            JOBS_FILE.rename(JOBS_FILE.with_name(f"jobs.json.corrupt-{ts}"))
    except OSError as e:
        print(f"warn: could not quarantine corrupt jobs.json: {e}")
    print("warn: jobs.json unreadable — using empty job list")
    return {"jobs": []}


def _remember_read_jobs_snapshot(data: dict) -> None:
    try:
        mtime_ns = jobs_cache_stamp_path().stat().st_mtime_ns
    except OSError:
        mtime_ns = None
    jobs = data.get("jobs") if isinstance(data, dict) else None
    n = len(jobs) if isinstance(jobs, list) else 0
    # Inline ceiling (not a module global): jobs_store is adopted into
    # server.py which only copies functions, not constants.
    pin_max = 250
    with _jobs_snapshot_lock:
        _jobs_snapshot["mtime_ns"] = mtime_ns
        _jobs_snapshot["revision"] = int(data.get("revision") or 0)
        # Same-tick busy fallbacks for small stores only. Pinning 5.7k jobs
        # left the web role at ~1–2GB WS until recycle (Discover RMW residual).
        _jobs_snapshot["data"] = data if n <= pin_max else None


def _drop_jobs_snapshot(*, collect: bool = True) -> None:
    """Release a full-store hydrate so idle dashboard RAM can fall back."""
    with _jobs_snapshot_lock:
        _jobs_snapshot["data"] = None
    if collect:
        try:
            import gc

            gc.collect()
            import ctypes

            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def _jobs_for_statuses(statuses) -> list:
    """Rows for a small status set. SQLite: never hydrate the full store."""
    wanted = {str(s) for s in (statuses or ()) if s}
    if not wanted:
        return []
    if _jl_use_jobs_db():
        try:
            rows = _jobs_db_mod.list_stamps(
                statuses=sorted(wanted),
                readonly=True,
                fast=True,
            )
            return [j for j in (rows or []) if isinstance(j, dict)]
        except Exception as exc:
            if type(exc).__name__ == "JobsDbBusy":
                return []
            print(f"warn: status-scoped jobs read failed: {exc}")
    data = read_jobs()
    return [
        j
        for j in (data.get("jobs") or [])
        if isinstance(j, dict) and j.get("status") in wanted
    ]


def read_jobs_cached() -> dict:
    """Return the last parsed jobs store without re-reading when unchanged.

    Falls back to a plain ``read_jobs()`` when the stamp mtime changed (or the
    stat fails / nothing is cached yet), so abort/hold decisions still see
    fresh status within one loop tick. Writers bump SQLite/JSON mtime, so no
    explicit invalidation hook is needed.
    """
    try:
        mtime_ns = jobs_cache_stamp_path().stat().st_mtime_ns
    except OSError:
        mtime_ns = None
    if _jl_use_jobs_db():
        try:
            rev = int(_jobs_db_mod.get_revision() or 0)
        except Exception as exc:
            if type(exc).__name__ == "JobsDbBusy":
                with _jobs_snapshot_lock:
                    cached_data = _jobs_snapshot["data"]
                if cached_data is not None:
                    return cached_data
                rev = None
            else:
                rev = None
        if rev is not None:
            with _jobs_snapshot_lock:
                cached_data = _jobs_snapshot["data"]
                if (
                    cached_data is not None
                    and _jobs_snapshot.get("revision") == rev
                ):
                    return cached_data
            data = read_jobs()
            _remember_read_jobs_snapshot(data)
            return data
    if mtime_ns is not None:
        with _jobs_snapshot_lock:
            cached_data = _jobs_snapshot["data"]
            if (
                cached_data is not None
                and _jobs_snapshot["mtime_ns"] == mtime_ns
            ):
                return cached_data
    data = read_jobs()
    # read_jobs already recorded the snapshot on success; record here too so
    # callers that patch JOBS_FILE mid-test still converge on one cache.
    _remember_read_jobs_snapshot(data)
    return data


def _maybe_fix_mojibake(text: str) -> str:
    """If UTF-8 was decoded as Latin-1/cp1252, recover the original UTF-8."""
    if not any(marker in text for marker in ("Ã", "Â", "â", "ð")):
        return text
    bad = lambda s: s.count("Ã") + s.count("Â") + s.count("â") + s.count("\ufffd")
    for enc in ("cp1252", "latin-1"):
        try:
            fixed = text.encode(enc).decode("utf-8")
        except UnicodeError:
            continue
        if bad(fixed) < bad(text):
            return fixed
    return text


def sanitize_job_description_for_display(text: str) -> str:
    """Clean JD text for safe dashboard display (never execute HTML/JS).

    Handles double-encoded entities (&lt;p&gt;…), leftover HTML tags,
    markdown backslash escapes (\\-, \\&), control/NUL bytes, classic
    mojibake, and the jobs.json preview suffix that points at jd_full.txt.
    """
    if not text:
        return ""
    if text.lstrip().startswith("%PDF") or "/Type /Page" in text[:4000]:
        return "[Job description looks like binary/PDF data and cannot be shown as text.]"

    text = _maybe_fix_mojibake(text)
    # Unescape repeatedly for double-encoded Greenhouse-style markup.
    for _ in range(3):
        nxt = html.unescape(text)
        if nxt == text:
            break
        text = nxt

    if "<" in text and ">" in text:
        parser = _StripHtmlTags()
        try:
            parser.feed(text)
            parser.close()
            stripped = parser.get_text()
            if stripped.strip():
                text = stripped
        except Exception:
            text = re.sub(r"<[^>]+>", "", text)

    text = _JD_CONTROL_RE.sub("", text)
    text = _JD_PREVIEW_SUFFIX_RE.sub("", text)
    text = _JD_MD_ESCAPE_RE.sub(r"\1", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_raw_job_description(job: dict) -> tuple[str, str]:
    """Prefer resumes/<id>/jd_full.txt; fall back to jobs.json preview field.

    Returns (raw_text, source) where source is jd_full.txt | jobs.json | none.
    """
    job_id = job.get("id") or ""
    full_path = RESUMES_DIR / job_id / "jd_full.txt"
    if job_id and full_path.is_file():
        try:
            return full_path.read_text(encoding="utf-8", errors="replace"), "jd_full.txt"
        except OSError:
            pass
    preview = job.get("job_description") or ""
    if isinstance(preview, str) and preview.strip():
        return preview, "jobs.json"
    return "", "none"


def fetch_job_description_for_api(job_id: str) -> tuple[str | None, str]:
    """Cheap JD payload for GET /api/jobs/<id>/description.

    Prefer ``resumes/<id>/jd_full.txt`` with no jobs.json parse and no ``_lock``.
    When the file is missing, fall back to one row (``_http_load_job_stamp`` /
    ``get_job``) — never ``read_jobs()`` of the full store.

    Returns ``(text, source)``. ``text is None`` means unknown job id (404).
    Empty string means the job exists but has no JD body.
    """
    if not job_id:
        return None, "none"
    full_path = RESUMES_DIR / job_id / "jd_full.txt"
    if full_path.is_file():
        try:
            return (
                full_path.read_text(encoding="utf-8", errors="replace"),
                "jd_full.txt",
            )
        except OSError:
            pass
    job = _http_load_job_stamp(job_id)
    if not job:
        return None, "none"
    preview = job.get("job_description") or ""
    if isinstance(preview, str) and preview.strip():
        return preview, "jobs.json"
    return "", "none"


def fetch_job_description_html(job_id: str) -> str:
    """Sanitized HTML sidecar (``resumes/<id>/jd_html.txt``), or empty.

    Re-sanitized on read. Missing file is normal for older jobs.
    """
    if not job_id or "/" in job_id or "\\" in job_id or ".." in job_id:
        return ""
    path = RESUMES_DIR / job_id / "jd_html.txt"
    if not path.is_file():
        return ""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    try:
        from jd_html import description_html_or_blank
    except ImportError:
        return ""
    return description_html_or_blank(raw)


def _jd_search_tokens(tokens: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in tokens or []:
        for part in re.split(r"[\s,]+", str(raw or "").lower()):
            part = part.strip()
            if part and part not in cleaned:
                cleaned.append(part)
            if len(cleaned) >= 16:
                break
        if len(cleaned) >= 16:
            break
    return cleaned


def _search_jobs_jd_tokens_sqlite(
    tokens: list[str],
    *,
    timeout_s: float,
    limit: int,
) -> dict[str, list[str]]:
    """Stream title/company/preview from jobs.db. Never load_all_as_dict.

    Stops at ``timeout_s`` so a 30k-row store cannot pin the web thread
    on a full hydrate or a BM25 rebuild.
    """
    cleaned = _jd_search_tokens(tokens)
    hits: dict[str, list[str]] = {t: [] for t in cleaned}
    if not cleaned:
        return hits
    try:
        timeout = float(timeout_s)
    except (TypeError, ValueError):
        timeout = 2.5
    if timeout <= 0:
        timeout = 2.5
    timeout = min(timeout, 5.0)
    try:
        max_scan = max(1, int(limit))
    except (TypeError, ValueError):
        max_scan = 8000
    try:
        search_indexed = getattr(_jobs_db_mod, "search_preview_tokens", None)
        if callable(search_indexed):
            indexed = search_indexed(cleaned, timeout_s=timeout, limit=max_scan)
            if isinstance(indexed, dict):
                return indexed
    except Exception:
        pass
    try:
        kick = getattr(_jobs_db_mod, "kick_search_index_backfill", None)
        if callable(kick):
            kick()
    except Exception:
        pass
    deadline = time.monotonic() + timeout
    scanned = 0
    try:
        conn = _jobs_db_mod.connect_readonly_hot()
    except Exception:
        return hits
    try:
        cur = conn.execute(
            "SELECT id, title, company, "
            "substr(COALESCE(json_extract(payload_json, '$.job_description'), ''), 1, 2500) "
            "FROM jobs"
        )
        for row in cur:
            if scanned >= max_scan or time.monotonic() >= deadline:
                break
            scanned += 1
            jid = str(row[0] or "").strip()
            if not jid:
                continue
            text = f"{row[1] or ''} {row[2] or ''} {row[3] or ''}".lower()
            for tok in cleaned:
                if tok in text:
                    hits[tok].append(jid)
    except Exception:
        return hits
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return hits


def search_jobs_jd_tokens(
    tokens: list[str],
    *,
    jobs: list[dict] | None = None,
    timeout_s: float = 2.5,
    limit: int = 8000,
) -> dict[str, list[str]]:
    """Grep JD text for tokens — one pass, timed.

    SQLite (jobs is None): stream id/title/company/preview and return by
    ``timeout_s``. Does not call ``load_all_as_dict`` or rebuild BM25.
    In-memory ``jobs=`` (tests, JSON store): jd_full with preview fallback.

    Returns ``{token: [job_id, ...]}``. Used by GET /api/jobs/search only —
    never called from the slim /api/jobs list path.
    """
    if jobs is None and _jl_use_jobs_db():
        return _search_jobs_jd_tokens_sqlite(
            tokens, timeout_s=timeout_s, limit=limit
        )
    return _search_jobs_jd_tokens_impl(
        tokens,
        jobs=jobs,
        load_jobs=read_jobs,
        load_raw_description=load_raw_job_description,
        timeout_s=timeout_s,
        limit=limit,
    )


def _trim_job_description_preview(full_text: str) -> str:
    """Short jobs.json preview; full text lives in resumes/<id>/jd_full.txt."""
    if len(full_text) <= _JD_PREVIEW_CHARS:
        return full_text
    cut = full_text.rfind(" ", 0, _JD_PREVIEW_CHARS)
    if cut == -1:
        cut = _JD_PREVIEW_CHARS
    return full_text[:cut] + " … [full text in resumes/<id>/jd_full.txt]"


def _validated_job_description(payload: dict) -> str:
    """Accept job_description (preferred) or description from a JD save payload."""
    if not isinstance(payload, dict):
        raise ValueError("job_description is required")
    if "job_description" in payload:
        text = payload.get("job_description")
    elif "description" in payload:
        text = payload.get("description")
    else:
        raise ValueError("job_description is required")
    if not isinstance(text, str):
        raise ValueError("job_description must be a string")
    if len(text) > _JD_MAX_CHARS:
        raise ValueError("job_description is too long")
    return text


def _resolve_work_mode_for_list(
    *,
    title: str,
    location: str,
    description: str,
    fallback: bool = False,
) -> str:
    """Pick remote|hybrid|onsite|unknown for list chips.

    Combined title+location+JD first. If unknown, prefer JD body over a
    conflicting aggregator location (location \"Remote\" vs onsite JD, or
    city location vs ``Location: Remote`` in the body).
    """
    try:
        from discovery_filters import detect_work_mode, detect_work_mode_fallback
    except Exception:
        return "unknown"
    detect = detect_work_mode_fallback if fallback else detect_work_mode
    ok = ("remote", "hybrid", "onsite")
    combined = detect(title=title, location=location, description=description)
    if combined in ok:
        return combined
    if (description or "").strip():
        body = detect(title=title, location="", description=description)
        if body in ok:
            return body
    if (location or "").strip():
        loc_only = detect(title=title, location=location, description="")
        if loc_only in ok:
            return loc_only
    return "unknown"


def apply_list_tag_stamps_from_jd(out: dict, description: str) -> None:
    """Fill missing list-chip stamps from canonical JD (jd_full preferred).

    Mutates the slim payload only — never the jobs.json record. Display
    chips otherwise come from truncated preview stamps or stay empty until
    the client caches jd_full.txt.
    """
    if not (description or "").strip():
        return
    # jd_full often contains markdown escapes (e.g., "5\\+ years"). Reuse the
    # same cleanup as dossier view so list extraction sees canonical text.
    normalized_description = sanitize_job_description_for_display(description)
    if not normalized_description:
        return
    try:
        from discovery_filters import (
            extract_min_required_yoe,
            extract_min_required_yoe_fallback,
            extract_salary,
            extract_salary_fallback,
            stamp_clearance_us_person_tags,
        )
    except Exception:
        return
    title = out.get("title") or ""
    location = out.get("location") or ""
    company = out.get("company") or ""
    url = out.get("apply_url") or out.get("job_url") or ""
    if out.get("salary_min") is None:
        sal = extract_salary(title=title, description=normalized_description)
        if sal:
            out["salary_min"] = sal.get("min")
            if out.get("salary_max") is None:
                out["salary_max"] = sal.get("max")
        elif out.get("salary_min_fallback") is None:
            sal_fb = extract_salary_fallback(
                title=title, description=normalized_description
            )
            if sal_fb:
                out["salary_min_fallback"] = sal_fb.get("min")
                if out.get("salary_max_fallback") is None:
                    out["salary_max_fallback"] = sal_fb.get("max")
    if out.get("min_yoe") is None:
        yoe = extract_min_required_yoe(title=title, description=normalized_description)
        if yoe is not None:
            out["min_yoe"] = yoe
        elif out.get("min_yoe_fallback") is None:
            yoe_fb = extract_min_required_yoe_fallback(
                title=title, description=normalized_description
            )
            if yoe_fb is not None:
                out["min_yoe_fallback"] = yoe_fb
    mode = out.get("work_mode")
    if mode not in ("remote", "hybrid", "onsite"):
        wm = _resolve_work_mode_for_list(
            title=title, location=location, description=normalized_description
        )
        if wm in ("remote", "hybrid", "onsite"):
            out["work_mode"] = wm
        elif out.get("work_mode_fallback") not in ("remote", "hybrid", "onsite"):
            wm_fb = _resolve_work_mode_for_list(
                title=title,
                location=location,
                description=normalized_description,
                fallback=True,
            )
            if wm_fb in ("remote", "hybrid", "onsite"):
                out["work_mode_fallback"] = wm_fb
    tags = stamp_clearance_us_person_tags(
        title=title,
        company=company,
        location=location,
        description=normalized_description,
        url=url,
        job_type=out.get("job_type"),
    )
    # Full JD is chip source of truth (preview often drops ITAR / TS).
    out["clearance"] = bool(tags["clearance"])
    out["us_person"] = bool(tags["us_person"])
    out["staffing_agency"] = bool(tags["staffing_agency"])
    out["c2c"] = bool(tags["c2c"])


def persist_job_description(job: dict, description: str) -> Path:
    """Write jd_full.txt and a jobs.json preview. Local files only — never submits."""
    job_id = str(job.get("id") or "").strip()
    if not job_id or job_id in (".", "..") or "/" in job_id or "\\" in job_id:
        raise ValueError("invalid job id")
    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    full_path = job_dir / "jd_full.txt"
    full_path.write_text(description, encoding="utf-8")
    job["job_description"] = _trim_job_description_preview(description)
    # Stamp list chips + incompleteness onto the jobs.json record so
    # /api/jobs never has to re-parse jd_full.txt for every row.
    job["jd_incomplete"] = looks_truncated_jd(description)
    apply_list_tag_stamps_from_jd(job, description)
    # Slim list stamps read jd_full; drop cached /api/jobs body so chips
    # refresh without requiring a jobs.json mtime bump.
    _invalidate_jobs_list_cache()
    return full_path


def _list_tags_need_jd_parse(job: dict) -> bool:
    """Always False on the list hot path (stamp-only contract).

    Legacy rows missing stamp keys are enriched by background backfill /
    persist_job_description — never by GET /api/jobs.
    """
    return False


def slim_job_for_list(job: dict) -> dict:
    """List payloads omit JD bodies — stamp-only, no jd_full I/O.

    Contract: GET /api/jobs never opens resumes/<id>/jd_full.txt and never
    re-parses salary/YOE/work_mode/clearance from JD text. Background
    backfill + persist_job_description stamp jobs.json; detail/search
    paths may still read jd_full.
    """
    return _slim_job_for_list_impl(
        job,
        resolve_resume_file=resolve_job_resume_file,
        conventional_resume_filename=conventional_resume_filename,
        root=ROOT,
    )


def _remember_runtime_job(job: dict) -> None:
    session_key = job.get("session_key")
    if not session_key:
        job_id = job.get("id")
        if not job_id:
            return
        session_key = f"agent:job-hunter:job-{job_id}"
    if len(_runtime_job_snapshots) >= _RUNTIME_JOB_SNAPSHOT_MAX:
        try:
            _runtime_job_snapshots.pop(next(iter(_runtime_job_snapshots)))
        except StopIteration:
            pass
    _runtime_job_snapshots[session_key] = {
        "id": job.get("id") or session_key.rsplit("job-", 1)[-1],
        "company": job.get("company") or "",
        "title": job.get("title") or "",
        "status": job.get("status") or "",
    }


def jobs_list_response(
    data: dict,
    *,
    fill_hold: bool | None = None,
    limit: int | None = None,
    offset: int = 0,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> dict:
    # UI-008: multi-job busy gate needs hold signal without gateway round-trip.
    hold = _fill_hold_browser_active() if fill_hold is None else bool(fill_hold)
    return _jobs_list_response_impl(
        data,
        fill_hold=hold,
        remember_runtime=_remember_runtime_job,
        slim=slim_job_for_list,
        limit=limit,
        offset=offset,
        queue=queue,
        filters=filters,
    )


def _invalidate_jobs_list_cache() -> None:
    _invalidate_jobs_list_cache_impl(cache=_jobs_list_cache, lock=_jobs_list_cache_lock)
    with _jobs_snapshot_lock:
        _jobs_snapshot["mtime_ns"] = None
        _jobs_snapshot["data"] = None
        _jobs_snapshot["revision"] = None


_COUNT_KEYS = ("open", "ready", "stuck", "progress", "applied", "deleted")


def _active_list_filters(filters: dict | None) -> dict[str, str]:
    """Drop blank list-filter values. Empty means the fast unfiltered page."""
    out: dict[str, str] = {}
    if not isinstance(filters, dict):
        return out
    for key, val in filters.items():
        if val is None:
            continue
        text = str(val).strip()
        if text:
            out[str(key)] = text
    return out


def _filtered_stamp_matches(
    *,
    queue: str | None,
    filters: dict[str, str],
    revision: int,
) -> list:
    """All chip rows in this queue that match list filters, in stamp order.

    One scan per (revision, queue, filters). Callers slice a page off it.
    Unfiltered GETs do not call this — they stay on the limit/offset query.
    """
    from jobs_list import filters_cache_key, jobs_matching_list_filters

    key = (int(revision), str(queue or ""), filters_cache_key(filters))
    if globals().get("_filtered_stamp_memo_lock") is None:
        globals()["_filtered_stamp_memo_lock"] = threading.Lock()
    lock = globals()["_filtered_stamp_memo_lock"]
    with lock:
        memo = globals().get("_filtered_stamp_memo")
        if not isinstance(memo, dict):
            memo = {}
            globals()["_filtered_stamp_memo"] = memo
        hit = memo.get(key)
        if hit is not None:
            return hit
        # Stay under the 5s hot-query deadline. 4k chips is ~0.5s on the Pi.
        batch = 4000
        off = 0
        matched: list = []
        while True:
            chunk = _jobs_db_mod.list_stamps(
                queue=queue,
                limit=batch,
                offset=off,
                readonly=True,
                fast=True,
                live_first=not queue,
                chips_only=True,
            )
            if not chunk:
                break
            matched.extend(jobs_matching_list_filters(chunk, filters))
            off += len(chunk)
            if len(chunk) < batch:
                break
        rev = int(revision)
        for old in [k for k in memo if not k or k[0] != rev]:
            memo.pop(old, None)
        memo[key] = matched
        if len(memo) > 4:
            for old in list(memo)[:-4]:
                memo.pop(old, None)
        return matched


def stamp_queue_counts_snapshot() -> dict[str, int] | None:
    """Latest SQL sidebar counts when the memo is warm (stamp / cache inject)."""
    memo = globals().get("_stamp_queue_counts_memo")
    if not isinstance(memo, dict) or not memo:
        return None
    return {k: int(memo.get(k) or 0) for k in _COUNT_KEYS}


def merge_store_counts_into_payload(payload: dict) -> dict:
    """Patch list JSON so cached pages do not serve stale all-zero tab badges."""
    snap = stamp_queue_counts_snapshot()
    if snap:
        payload["counts"] = dict(snap)
    return payload


def _region_only_filters(filters: dict[str, str]) -> bool:
    """True when the only list filter is a non-empty region."""
    return set(filters) == {"region"} and bool(str(filters.get("region") or "").strip())


def _jobs_db_busy(exc: BaseException) -> bool:
    if type(exc).__name__ == "JobsDbBusy":
        return True
    try:
        return bool(_jobs_db_mod.is_sqlite_busy(exc))
    except Exception:
        return False


def _open_region_match_ids(*, filters: dict[str, str], revision: int) -> list[str]:
    """Memoized Open ids for one region. Chips are loaded only for the page."""
    from jobs_list import filter_ids_for_region, filters_cache_key, load_region_keys

    key = (int(revision), "open", filters_cache_key(filters))
    if globals().get("_region_id_memo_lock") is None:
        globals()["_region_id_memo_lock"] = threading.Lock()
    lock = globals()["_region_id_memo_lock"]
    with lock:
        memo = globals().get("_region_id_memo")
        if not isinstance(memo, dict):
            memo = {}
            globals()["_region_id_memo"] = memo
        hit = memo.get(key)
        if hit is not None:
            return hit
        ids = filter_ids_for_region(
            load_region_keys("open"),
            str(filters.get("region") or ""),
        )
        rev = int(revision)
        for old in [item for item in list(memo) if not item or item[0] != rev]:
            memo.pop(old, None)
        memo[key] = ids
        while len(memo) > 4:
            memo.pop(next(iter(memo)))
        return ids


def _stamp_jobs_list_page(
    *,
    limit: int | None,
    offset: int,
    queue: str | None,
    filters: dict[str, str] | None,
) -> dict:
    """Paged list miss: list_stamps + SQL counts. Never load_all_as_dict."""
    revision = int(
        _jobs_db_mod.get_revision(readonly=True, fast=True) or 0
    )
    # GROUP BY on ~19k fat rows can take >10s and starves first paint.
    # Store-wide sidebar counts — every tab badge must match SQL, not page length.
    counts = {
        "open": 0,
        "ready": 0,
        "stuck": 0,
        "progress": 0,
        "applied": 0,
        "deleted": 0,
    }
    memo = globals().get("_stamp_queue_counts_memo")
    if not (isinstance(memo, dict) and memo):
        try:
            got = _jobs_db_mod.count_jobs_by_queue(readonly=True, fast=True)
            if isinstance(got, dict) and got:
                memo = dict(got)
                globals()["_stamp_queue_counts_memo"] = memo
                globals()["_stamp_queue_counts_generation"] = int(
                    globals().get("_stamp_queue_counts_generation") or 0
                ) + 1
        except Exception:
            memo = None
    if isinstance(memo, dict) and memo:
        counts.update({k: int(memo.get(k) or 0) for k in counts})
    reason_counts = None
    if str(queue or "") == "deleted":
        cdr = getattr(_jobs_db_mod, "count_deleted_reason_raw", None)
        if callable(cdr):
            try:
                from discovery_complete import rollup_deleted_reason_counts

                reason_counts = rollup_deleted_reason_counts(
                    cdr(readonly=True, fast=True)
                )
            except Exception:
                reason_counts = None
    # Unfiltered GETs page with LIMIT/OFFSET. Region-only Open reads
    # id/location/region and hydrates the page slice. A full chip scan made
    # the first region page multi-second. Other filters still scan chips.
    # The page and `total` stay the matches, not the unfiltered queue.
    try:
        page_limit = int(_JOBS_LIST_QUEUE_PAGE_SIZE)
    except NameError:
        page_limit = 80
    if limit is not None:
        page_limit = int(limit)
    page_offset = max(0, int(offset or 0))
    active_filters = _active_list_filters(filters)
    region_ids = None
    if (
        active_filters
        and str(queue or "") == "open"
        and _region_only_filters(active_filters)
    ):
        try:
            region_ids = _open_region_match_ids(
                filters=active_filters,
                revision=revision,
            )
        except Exception as exc:
            if _jobs_db_busy(exc):
                raise
            region_ids = None
    if region_ids is not None:
        from jobs_list import load_chips_for_ids

        stamps = load_chips_for_ids(
            region_ids[page_offset : page_offset + page_limit]
        )
        total = len(region_ids)
    elif active_filters:
        matched = _filtered_stamp_matches(
            queue=queue,
            filters=active_filters,
            revision=revision,
        )
        stamps = matched[page_offset : page_offset + page_limit]
        total = len(matched)
    else:
        stamps = _jobs_db_mod.list_stamps(
            queue=queue,
            limit=page_limit,
            offset=page_offset,
            readonly=True,
            fast=True,
            live_first=not queue,
            chips_only=True,
        )
        qkey = str(queue or "open")
        memo_total = (memo or {}).get(qkey) if isinstance(memo, dict) else None
        if memo_total is not None:
            total = int(memo_total)
        else:
            total = page_offset + len(stamps)
            if len(stamps) >= page_limit:
                total += 1
    if not globals().get("_stamp_queue_counts_kicked"):
        globals()["_stamp_queue_counts_kicked"] = True

        def _refresh_stamp_counts() -> None:
            try:
                got = _jobs_db_mod.count_jobs_by_queue(readonly=True, fast=True)
                globals()["_stamp_queue_counts_memo"] = dict(got)
                globals()["_stamp_queue_counts_generation"] = int(
                    globals().get("_stamp_queue_counts_generation") or 0
                ) + 1
                # The GET that started this thread already cached zeros.
                _invalidate_jobs_list_cache()
            except Exception:
                globals()["_stamp_queue_counts_kicked"] = False

        threading.Thread(
            target=_refresh_stamp_counts,
            daemon=True,
            name="stamp-queue-counts",
        ).start()
    out = {
        "jobs": stamps,
        "revision": revision,
        "counts": counts,
        "page_already_sliced": True,
        "page_total": total,
    }
    if reason_counts is not None:
        out["deleted_reason_counts"] = dict(reason_counts)
    return out


def _read_jobs_for_list_page(
    *,
    limit: int | None,
    offset: int,
    queue: str | None,
    filters: dict[str, str] | None,
) -> dict:
    if _jl_use_jobs_db():
        return _stamp_jobs_list_page(
            limit=limit,
            offset=offset,
            queue=queue,
            filters=filters,
        )
    return read_jobs()


def _post_stamp_list_build(data: dict) -> None:
    """Drop any stray full-store snapshot after a stamp-only list build."""
    if not isinstance(data, dict) or not data.get("page_already_sliced"):
        return
    try:
        _drop_jobs_snapshot(collect=True)
    except Exception:
        pass


def _cached_jobs_list_response(
    *,
    limit: int | None = None,
    offset: int = 0,
    since_rev: int | None = None,
    queue: str | None = None,
    filters: dict[str, str] | None = None,
) -> tuple[bytes, str]:
    """Build or reuse the slim /api/jobs body. Never takes ``_lock``.

    Delegates to ``jobs_list`` helpers; holds only ``_jobs_list_cache_lock``
    around cache get/set so JD backfill threads that hold ``_lock`` cannot
    block first paint. Paged callers pass ``limit``/``offset``; unpaged
    full dumps are not retained when they exceed the in-memory cap.
    First GET kicks deferred jd_incomplete stamp — boot stays snappy.

    SQLite miss path uses ``list_stamps`` + SQL counts (readonly/fast) —
    never ``load_all_as_dict`` of the full store.

    Boot-ready is set *after* this returns so nest/YOE backfills cannot
    ``locked_jobs_for_write`` the full store during first paint.
    """
    _kick_deferred_jobs_list_prewarm()
    get_revision = None
    read_for_list = read_jobs
    if _jl_use_jobs_db():
        get_revision = lambda: int(
            _jobs_db_mod.get_revision(readonly=True, fast=True) or 0
        )
    counts_gen = int(globals().get("_stamp_queue_counts_generation") or 0)
    result = _cached_jobs_list_response_impl(
        jobs_file=jobs_cache_stamp_path(),
        read_jobs=lambda: _read_jobs_for_list_page(
            limit=limit,
            offset=offset,
            queue=queue,
            filters=filters,
        ),
        fill_hold_active=_fill_hold_browser_active,
        build_response=lambda data, hold: jobs_list_response(
            data,
            fill_hold=hold,
            limit=limit,
            offset=offset,
            queue=queue,
            filters=filters,
        ),
        cache=_jobs_list_cache,
        lock=_jobs_list_cache_lock,
        get_revision=get_revision,
        limit=limit,
        offset=offset,
        since_rev=since_rev,
        queue=queue,
        filters=filters,
        post_build=_post_stamp_list_build,
    )
    try:
        if not globals().get("_jobs_list_boot_release_kicked"):
            globals()["_jobs_list_boot_release_kicked"] = True

            def _release_boot_ready() -> None:
                time.sleep(20)
                try:
                    _jobs_list_boot_ready.set()
                except NameError:
                    pass

            threading.Thread(
                target=_release_boot_ready,
                daemon=True,
                name="jobs-list-boot-ready",
            ).start()
    except Exception:
        pass
    # Count finished while this GET was still storing the zero body.
    if int(globals().get("_stamp_queue_counts_generation") or 0) != counts_gen:
        _invalidate_jobs_list_cache()
    return result


def _http_read_job_list_for_search() -> list:
    """Unlocked job list for JD grep. Never builds the slim stamp response."""
    try:
        data = read_jobs()
        return data.get("jobs", [])
    except Exception:
        return []


def _http_load_job_dict(handler, job_id: str) -> dict | None:
    """One-row snapshot for GET /api/jobs/<id>, copy-kit, and resume check.

    Uses ``_http_load_job_stamp`` / ``get_job``. Repairs a stale
    ``resume_on_disk`` / ``resume_path`` via ``locked_job_for_write`` so
    dossier open does not ``read_jobs()`` the full store.
    """
    del handler  # one-row lookup; full-store ``handler._job`` is not used
    snap = _http_load_job_stamp(job_id)
    if not snap:
        return None

    stamped = bool(snap.get("resume_on_disk"))
    disk = resolve_job_resume_file(snap)
    on_disk = disk is not None
    needs_repair = stamped != on_disk or (on_disk and not (snap.get("resume_path") or "").strip())
    if not needs_repair:
        return snap

    from jobs_lock import locked_job_for_write

    with locked_job_for_write(job_id) as job_w:
        if job_w is None:
            return None
        sync_job_resume_on_disk(job_w)
        return dict(job_w)


def _http_load_job_stamp(job_id: str) -> dict | None:
    """Single-row / stamp lookup — no exclusive lock, no full-store load."""
    jid = str(job_id or "").strip()
    if not jid:
        return None
    if _jl_use_jobs_db():
        try:
            job = _jobs_db_mod.get_job(jid, readonly=True, fast=True)
        except Exception:
            job = None
        if job:
            return dict(job)
        return None
    try:
        data = read_jobs_cached()
    except Exception:
        return None
    job = next(
        (j for j in (data.get("jobs") or []) if str(j.get("id")) == jid),
        None,
    )
    return dict(job) if job else None


def write_jobs(data: dict, *, allow_purge: bool = False) -> None:
    """Write jobs store under exclusive lock with collapse protection.

    Prefer ``locked_jobs_for_write()`` for read-modify-write so discovery
    adds cannot be wiped by a stale snapshot. This helper remains for
    callers that already hold a fresh locked dict; it still refuses empty
    or dramatic collapses unless ``allow_purge=True`` (empty-deleted).
    """
    if _jl_use_jobs_db():
        new_jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
        with locked_jobs_for_write(allow_purge=allow_purge) as locked:
            locked["jobs"][:] = new_jobs
        return
    JOBS_LOCK_FILE.touch(exist_ok=True)
    with open(JOBS_LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_EX)
        try:
            on_disk_n = 0
            if JOBS_FILE.exists():
                try:
                    on_disk_n = jobs_list_count(
                        _parse_jobs_payload(JOBS_FILE.read_text(encoding="utf-8"))
                    )
                except json.JSONDecodeError as e:
                    raise JobsWriteRefused(
                        f"refusing to write over unreadable jobs.json ({e})"
                    ) from e
            refuse_jobs_collapse(
                on_disk_n, jobs_list_count(data), allow_purge=allow_purge
            )
            backup_jobs_file()
            data["revision"] = int(data.get("revision") or 0) + 1
            JOBS_FILE.write_text(
                json.dumps(data, separators=(",", ":")), encoding="utf-8"
            )
            _invalidate_jobs_list_cache()
        finally:
            flock(lockfile, LOCK_UN)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_orphan_stuck_job(job: dict) -> bool:
    """True when reconcile marked a local pipeline orphan (not agent-blocked)."""
    if (job.get("status") or "") != "stuck":
        return False
    return _ORPHAN_STUCK_DETAIL_MARKER in str(job.get("status_detail") or "")


def submit_job_answer(job_id: str, answer: str):
    """Persist a stuck-job answer. Does not start fill Threads.

    Shared by the dashboard's own Send-answer button and the desktop
    answer dialog (see _send_answer_dialog).

    Normal stuck jobs resume the agent turn with the answer. Orphan stuck
    jobs (no live fill/tailor proc after restart/crash) Retry → return a
    ``retry_fill`` command; Skip → Open. HTTP owns Threads via
    ``_run_submit_followup``.

    Returns ``(ok, followup)`` — ``ok`` is False if the job doesn't exist.
    """
    answer_l = (answer or "").strip().lower()
    retry_kwargs: dict | None = None
    session_key: str | None = None
    orphan_skip = False

    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return False, None
            job.setdefault("qa_log", []).append(
                {"question": job.get("question"), "answer": answer, "ts": now_iso()}
            )
            job["question"] = None
            job["updated_at"] = now_iso()

            if _is_orphan_stuck_job(job):
                if answer_l in ("skip", "cancel"):
                    job["status"] = "discovered"
                    job["status_detail"] = "Open"
                    orphan_skip = True
                elif answer_l == "retry":
                    opts = dict(job.get("last_start_options") or {})
                    test_mode = bool(opts.get("test_mode", True))
                    resume_only = bool(opts.get("resume_only", False))
                    force_partyrock = bool(opts.get("force_partyrock", False))
                    skip_partyrock = bool(opts.get("skip_partyrock", False))
                    fill_options = dict(opts)

                    job_dir = RESUMES_DIR / job_id
                    tex_path = job_dir / "resume.tex"
                    pdf_path = job_dir / "resume.pdf"
                    if tex_path.is_file() and not pdf_path.is_file():
                        force_partyrock = False
                        skip_partyrock = False
                        fill_options["compile_only"] = True

                    prior_restore = _dummy_restore_status("discovered")
                    fill_run_gen = _bump_job_fill_gen_locked(job)

                    if fill_options.get("compile_only"):
                        job["status"] = "tailoring"
                        job["status_detail"] = (
                            f"{_fill_mode_prefix(test_mode)} Orphan retry — "
                            "compiling resume.tex (PartyRock skipped)."
                        )
                    elif skip_partyrock:
                        job["status"] = "navigating"
                        job["status_detail"] = (
                            f"{_fill_mode_prefix(test_mode)} Orphan retry — "
                            "PartyRock skipped; resuming pipeline."
                        )
                    else:
                        job["status"] = "tailoring"
                        job["status_detail"] = (
                            "Orphan retry — generate resume only (no fill)."
                            if resume_only
                            else "Orphan retry — resuming tailor/fill pipeline."
                        )

                    retry_kwargs = {
                        "test_mode": test_mode,
                        "skip_partyrock": skip_partyrock,
                        "force_partyrock": force_partyrock,
                        "restore_status": prior_restore,
                        "fill_options": fill_options,
                        "fill_run_gen": fill_run_gen,
                        "resume_only": resume_only,
                    }
                else:
                    job["status"] = "resuming"
                    session_key = job.get("session_key")
            else:
                job["status"] = "resuming"
                session_key = job.get("session_key")

    if orphan_skip:
        return True, None
    if retry_kwargs is not None:
        clear_fill_activity(job_id)
        append_fill_activity(
            job_id,
            event="start",
            detail="Orphan retry — re-queued tailor/fill pipeline.",
            persist=True,
        )
        return True, {
            "action": "retry_fill",
            "job_id": job_id,
            "kwargs": retry_kwargs,
        }
    if session_key:
        return True, {
            "action": "agent_message",
            "session_key": session_key,
            "answer": answer,
        }
    return True, None


def _ensure_job_hunter_ask_off() -> None:
    """Keep job-hunter on ask=off so its exec flow never hangs on an
    unattended approval prompt. Backed by the local approvals store
    (``approvals_store``) — no ``openclaw approvals`` involvement."""
    try:
        approvals_store.ensure_ask_off("job-hunter", path=EXEC_APPROVALS_FILE)
    except Exception as e:
        print(f"warn: could not repair exec-approvals ask field: {e}")


def _log_timing(step: str, duration_s: float, detail: str = "") -> None:
    """One line per pipeline step in a single shared file - the point isn't
    any one step's number, it's being able to scan a whole run's timeline
    at a glance and see which step actually ate the time, instead of
    reconstructing it after the fact from scattered per-step logs."""
    ROOT.joinpath("logs").mkdir(exist_ok=True)
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {step}: {duration_s:.1f}s"
    if detail:
        line += f" ({detail})"
    with open(TIMING_LOG, "a") as f:
        f.write(line + "\n")


def _try_extract_manual_job_details(job_id: str, url: str) -> None:
    """Best-effort: try to scrape company/title/location/description
    programmatically right away (see scripts/extract_job_posting.py),
    instead of leaving a manually-added job blank until the agent's own
    turn eventually visits the page at Start time. Runs in its own thread
    so a slow or hanging fetch never blocks the dashboard's response to
    the Add click. If nothing usable comes back (an unreachable platform
    like Workday/iCIMS/LinkedIn, a JS-heavy page, a network hiccup), the
    job is left exactly as _handle_add_job created it - the agent's own
    Start-time fallback (run_tailor_then_fill's manually-added-job
    branch) still applies unchanged."""
    try:
        proc = subprocess.run(
            [PYTHON_BIN, "-u", str(ROOT / "scripts" / "extract_job_posting.py"), url],
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return
    if proc.returncode != 0:
        return
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return

    description = (result.get("description") or "").strip()
    if not description:
        return  # nothing worth saving - leave the job for the agent to fetch at Start time

    job_dir = RESUMES_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "jd_full.txt").write_text(description)
    # Matches write_discovered_jobs.py's own trim_description reasoning -
    # jobs.json only ever needs a short preview; the full text lives in
    # jd_full.txt, which run_tailor_then_fill already prefers when present.
    preview = description if len(description) <= 500 else (
        description[:description.rfind(" ", 0, 500)] + " … [full text in resumes/<id>/jd_full.txt]")

    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            if result.get("company"):
                job["company"] = result["company"].strip()
                stamp_company_key(job)
            if result.get("title"):
                job["title"] = result["title"].strip()
            if result.get("location"):
                job["location"] = result["location"].strip()
            job["job_description"] = preview
            title = job.get("title") or ""
            location = job.get("location") or ""
            try:
                from discovery_filters import (
                    detect_work_mode,
                    detect_work_mode_fallback,
                    extract_salary,
                    extract_salary_fallback,
                    region_for_job,
                )

                work_mode = detect_work_mode(
                    title=title, location=location, description=description
                )
                wm_fb = detect_work_mode_fallback(
                    title=title, location=location, description=description
                )
                sal = extract_salary(title=title, description=description)
                sal_fb = extract_salary_fallback(title=title, description=description)
                job["region"] = region_for_job(
                    title=title, location=location, description=description
                )
                job["work_mode"] = work_mode
                job["work_mode_fallback"] = (
                    wm_fb if work_mode == "unknown" and wm_fb != "unknown" else None
                )
                job["salary_min"] = (sal or {}).get("min")
                job["salary_max"] = (sal or {}).get("max")
                job["salary_min_fallback"] = (sal_fb or {}).get("min")
                job["salary_max_fallback"] = (sal_fb or {}).get("max")
            except Exception as e:
                print(f"warn: tag stamp failed for manual job {job_id}: {e}")
            try:
                from multi_opening import detect_multi_opening

                job["multi_opening"] = detect_multi_opening(
                    title=job.get("title") or "",
                    description=description,
                )
            except Exception as e:
                print(f"warn: multi_opening detect failed for manual job {job_id}: {e}")
            # Prefer company/ATS apply_url from extract; keep pasted aggregator as
            # job_url / source_url. On failure to resolve, leave aggregator apply.
            try:
                from apply_urls import enrich_listing_urls, is_aggregator_url, prefer_apply_url

                enriched = enrich_listing_urls({
                    "job_url": url,
                    "apply_url": result.get("apply_url") or url,
                    "description": description,
                    "alternate_urls": job.get("alternate_urls") or [],
                })
                best = prefer_apply_url(job.get("apply_url"), enriched.get("apply_url"), result.get("apply_url"))
                if best:
                    if is_aggregator_url(url) and not is_aggregator_url(best):
                        job["source_url"] = job.get("source_url") or url
                        job["job_url"] = url
                    job["apply_url"] = best
                if enriched.get("alternate_urls"):
                    job["alternate_urls"] = enriched["alternate_urls"]
            except Exception as e:
                print(f"warn: apply_url enrich failed for manual job {job_id}: {e}")
            job["status_detail"] = "Added manually via dashboard - details fetched automatically."
            job["updated_at"] = now_iso()


def _activity_clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _timeline_clock_from_iso(iso_s: str | None) -> str:
    """HH:MM:SS for dossier rail; empty if unparseable (never invent a clock)."""
    if not iso_s:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_s).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%H:%M:%S")
    except Exception:
        s = str(iso_s)
        return s[11:19] if len(s) >= 19 and s[10:11] == "T" else ""


def _timeline_entry(
    *,
    event: str,
    detail: str = "",
    at: str | None = None,
    time_s: str | None = None,
    reconstructed: bool = False,
) -> dict:
    at_iso = at or now_iso()
    entry = {
        "at": at_iso,
        "time": time_s or _timeline_clock_from_iso(at_iso) or _activity_clock(),
        "event": (event or "event")[:48],
        "detail": (detail or "")[:500],
    }
    if reconstructed:
        entry["reconstructed"] = True
    return entry


def _append_timeline_locked(job: dict, entry: dict) -> None:
    """Append a durable timeline event. Caller must hold _lock."""
    tl = job.setdefault("timeline", [])
    if not isinstance(tl, list):
        tl = []
        job["timeline"] = tl
    # Skip exact consecutive duplicates (status+milestone double-fire).
    if tl:
        prev = tl[-1]
        if (
            prev.get("event") == entry.get("event")
            and (prev.get("detail") or "") == (entry.get("detail") or "")
        ):
            return
    tl.append(entry)
    if len(tl) > _TIMELINE_MAX:
        del tl[: len(tl) - _TIMELINE_MAX]


def append_job_timeline(
    job_id: str,
    *,
    event: str,
    detail: str = "",
    at: str | None = None,
    time_s: str | None = None,
) -> None:
    """Persist one lifecycle event onto jobs.json timeline."""
    entry = _timeline_entry(
        event=event, detail=detail, at=at, time_s=time_s
    )
    with _lock:
        with locked_jobs_for_write() as data:
            job = next((j for j in data["jobs"] if j["id"] == job_id), None)
            if job is None:
                return
            _append_timeline_locked(job, entry)


def synthesize_job_timeline(job: dict) -> list[dict]:
    """Honest lifecycle reconstruction when no persisted timeline exists.

    Uses real timestamps from the job record only. Intermediate steps without
    stored times are labeled reconstructed and do not invent clocks.
    """
    events: list[dict] = []
    created = job.get("created_at") or ""
    updated = job.get("updated_at") or ""
    status = (job.get("status") or "").strip()
    detail = (job.get("status_detail") or "").strip()
    source = (job.get("source") or "").strip()
    resume = (job.get("resume_path") or "").strip()

    def add(at: str, event: str, det: str) -> None:
        if not event:
            return
        events.append(
            _timeline_entry(
                event=event,
                detail=det,
                at=at or None,
                time_s=_timeline_clock_from_iso(at) or "—",
                reconstructed=True,
            )
        )

    if created:
        if source == "manual":
            add(created, "added", "Added manually via dashboard.")
        else:
            src_bit = f" via {source}" if source else ""
            add(created, "discovered", f"Discovered{src_bit}.")

    # Resume on file without a dedicated timestamp — do not fake a clock.
    if resume and status in (
        "ready_for_review",
        "applied",
        "filling",
        "navigating",
        "tailoring",
        "stuck",
        "blocked_captcha",
    ):
        events.append(
            {
                "at": "",
                "time": "—",
                "event": "resume",
                "detail": (
                    "Resume on file (reconstructed — exact ready/fill "
                    "start time was not stored)."
                ),
                "reconstructed": True,
            }
        )

    # Terminal / current status at updated_at when it differs from discovered.
    if status and status not in ("discovered",) and updated:
        label = status
        det = detail
        if status == "ready_for_review":
            label = "ready_for_review"
            det = detail or "Ready for review (never submitted)."
        elif status == "applied":
            label = "applied"
            det = detail or "Marked as applied."
        elif not det:
            det = f"Status → {status}"
        if not (
            len(events) == 1
            and events[0].get("event") == status
            and (events[0].get("detail") or "") == det
        ):
            add(updated, label, det)
    elif detail and updated and status == "discovered":
        if events:
            events[0]["detail"] = detail
        else:
            add(updated, "discovered", detail)

    return events


def _patch_job(job_id: str, **fields) -> None:
    """Update selected fields on a job and bump updated_at.

    Refuses to overwrite FILL_ABORT_STATUSES via status=… so Cancel / Delete /
    Mark-as-applied / Skip win over a still-running Start/fill daemon.
    SQLite: single-row mutate (no full-store hydrate). JSON: EX flock RMW.
    """
    if _fill_run_stale(job_id):
        return
    close_pr = False

    def _apply(job: dict) -> bool:
        nonlocal close_pr
        if job is None:
            return False
        old_status = job.get("status")
        if old_status in FILL_ABORT_STATUSES:
            if "status" in fields and fields.get("status") != old_status:
                # Pipeline / fill-end must never undelete or un-cancel.
                return False
            if "status" not in fields and fields:
                # Hold/pause stdout must not clobber applied/cancelled detail.
                return False
        job.update(fields)
        if "resume_path" in fields:
            if fields.get("resume_path"):
                sync_job_resume_on_disk(job)
            else:
                job["resume_on_disk"] = False
        _remember_runtime_job(job)
        job["updated_at"] = now_iso()
        new_status = job.get("status")
        # Leaving Ready re-arms the spoken announcement, so a genuinely new
        # ready_for_review event announces again (once) on the next run.
        if (
            "status" in fields
            and new_status != "ready_for_review"
            and job.get("ready_announced")
        ):
            job.pop("ready_announced", None)
        if (
            "status" in fields
            and new_status
            and new_status != old_status
        ):
            det = (
                fields.get("status_detail")
                if fields.get("status_detail") is not None
                else job.get("status_detail")
            ) or f"Status → {new_status}"
            _append_timeline_locked(
                job,
                _timeline_entry(
                    event=str(new_status),
                    detail=str(det)[:500],
                    at=job["updated_at"],
                ),
            )
        close_pr = new_status == "stuck"
        return True

    with _lock:
        if _jl_use_jobs_db():
            from jobs_lock import locked_job_for_write

            with locked_job_for_write(job_id) as job:
                if job is not None:
                    _apply(job)
        else:
            with locked_jobs_for_write() as data:
                job = next((j for j in data["jobs"] if j["id"] == job_id), None)
                if job is not None:
                    _apply(job)
    if close_pr:
        try:
            close_job_partyrock_tab(job_id, RESUMES_DIR / job_id)
        except Exception as e:
            print(f"warn: PartyRock tab close on stuck for {job_id}: {e}")


def _validated_apply_url(value: str) -> str:
    """Normalize and validate a user-edited apply URL."""
    url = str(value or "").strip()
    if not url:
        raise ValueError("apply_url is required")
    if len(url) > 4000:
        raise ValueError("apply_url is too long")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("apply_url must be an http(s) URL")
    return url


def _apply_manual_apply_url(job: dict, apply_url: str) -> None:
    """Persist user-edited apply_url; protect from automatic enrichment."""
    job["apply_url"] = apply_url
    job["apply_url_manual"] = True
    if apply_url and not is_aggregator_url(apply_url):
        job["job_url_direct"] = apply_url


def _validated_applied_edit(payload: dict) -> dict:
    """Return only user-editable Applied fields, normalized for jobs.json."""
    limits = {
        "title": 500,
        "company": 500,
        "location": 500,
        "applied_address": 1000,
        "applied_notes": 8000,
        "status_detail": 2000,
        "apply_url": 4000,
        "source": 200,
    }
    fields = {}
    for key, limit in limits.items():
        if key not in payload:
            continue
        value = str(payload.get(key) or "").strip()
        if len(value) > limit:
            raise ValueError(f"{key} is too long")
        if key == "apply_url" and value:
            parsed = urlparse(value)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError("apply_url must be an http(s) URL")
        fields[key] = value
    if "applied_date" in payload:
        applied_date = str(payload.get("applied_date") or "").strip()
        if applied_date:
            try:
                datetime.strptime(applied_date, "%Y-%m-%d")
            except ValueError as e:
                raise ValueError("applied_date must be a valid YYYY-MM-DD date") from e
        fields["applied_at"] = applied_date
    return fields


def _job_fingerprint(job: dict) -> str:
    return f"{job.get('status')}|{job.get('question') or ''}|{job.get('status_detail') or ''}"


def now_dt():
    return datetime.now(timezone.utc)


def _append_deleted_timeline(job: dict, *, detail: str, at: str | None = None) -> None:
    """Caller must already hold ``_lock`` (uses ``_append_timeline_locked``)."""
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="deleted",
            detail=detail,
            at=at or job.get("updated_at") or now_iso(),
        ),
    )


def _mark_job_soft_deleted(
    job: dict,
    *,
    deleted_reason: str,
    status_detail: str,
    duplicate_of: str | None = None,
) -> None:
    """In-lock soft-delete fields (Deleted trash). Caller must hold ``_lock``."""
    now = now_iso()
    job["status"] = "deleted"
    job["deleted_at"] = now
    job["deleted_reason"] = deleted_reason
    job["status_detail"] = status_detail
    job["updated_at"] = now
    if duplicate_of:
        job["duplicate_of"] = duplicate_of
    _append_deleted_timeline(job, detail=status_detail, at=now)


def _clear_job_run_markers_locked(job: dict) -> None:
    """Drop live-run fields; keep resume_path. Caller must hold ``_lock``."""
    job["question"] = None
    job["pending_command"] = None
    job.pop("ready_announced", None)


def _park_job_after_cancel(job: dict, *, origin_status: str | None = None) -> None:
    """Abort the run and park the job in the correct OmniDex queue bucket.

    In Progress / Stuck / CAPTCHA → Open (``discovered``) so Fill can retry.
    Ready → stay ``ready_for_review``.

    Caller must already hold ``_lock``.
    """
    origin = (origin_status or job.get("status") or "").strip()
    if origin in _CANCEL_TO_OPEN_ORIGINS:
        _reset_job_to_open_after_cancel(job)
        return
    resume_path = job.get("resume_path")
    now = now_iso()
    if origin in _READY_CANCEL_ORIGINS:
        job["status"] = "ready_for_review"
        job["status_detail"] = "Run cancelled by user — still Ready for review."
    else:
        job["status_detail"] = "Cancelled by user — run stopped."
    job["updated_at"] = now
    _clear_job_run_markers_locked(job)
    if resume_path:
        job["resume_path"] = resume_path
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="cancelled",
            detail=job["status_detail"],
            at=now,
        ),
    )


def _reset_job_to_open_after_cancel(job: dict) -> None:
    """Move a job to Open (``discovered``) after Cancel or legacy migration.

    Keeps resume_path / disk resume. Caller must already hold ``_lock``.
    """
    resume_path = job.get("resume_path")
    now = now_iso()
    job["status"] = "discovered"
    job["status_detail"] = "Cancelled by user — returned to Open."
    job["updated_at"] = now
    _clear_job_run_markers_locked(job)
    if resume_path:
        job["resume_path"] = resume_path
    _append_timeline_locked(
        job,
        _timeline_entry(
            event="cancelled_reset",
            detail=job["status_detail"],
            at=now,
        ),
    )


def _find_duplicate_merge_pair(
    jobs: list, job: dict, preferred_id: str | None = None
) -> tuple[dict, dict] | None:
    """Return (winner, loser) for a duplicate skip/merge, or None if no partner."""
    try:
        from dedup_jobs import pick_winner, should_merge
    except Exception as e:
        print(f"warn: dedup_jobs import for merge failed: {e}")
        return None
    inactive = {"deleted", "applied"} | set(LEGACY_SKIP_STATUSES)
    by_id = {j.get("id"): j for j in jobs if j.get("id")}
    candidates: list[dict] = []
    if preferred_id and preferred_id in by_id and preferred_id != job.get("id"):
        other = by_id[preferred_id]
        if other.get("status") not in inactive:
            candidates.append(other)
    if not candidates:
        for other in jobs:
            if other is job or other.get("id") == job.get("id"):
                continue
            if other.get("status") in inactive:
                continue
            try:
                if should_merge(job, other):
                    candidates.append(other)
            except Exception:
                continue
    if not candidates:
        return None
    partner = candidates[0]
    for other in candidates[1:]:
        partner, _ = pick_winner(partner, other)
    return pick_winner(job, partner)


def _easy_apply_keep(job: dict | None) -> bool:
    """True when the row is Easy Apply and must stay in Open.

    Same predicate as ``apply_urls.is_easy_apply_job``. Does not invent
    Direct Apply.
    """
    if not isinstance(job, dict):
        return False
    try:
        from apply_urls import is_easy_apply_job
    except Exception:
        return False
    return bool(is_easy_apply_job(job))


def _ensure_easy_apply_tag(job: dict, now: str) -> None:
    """Stamp Easy Apply. Leave the row alone when the tag is already set."""
    if job.get("easy_apply") is True and str(job.get("apply_kind") or "") == "easy_apply":
        return
    job["easy_apply"] = True
    job["apply_kind"] = "easy_apply"
    job["updated_at"] = now


def migrate_triage_holding_pen_once() -> dict:
    """Map legacy Skipped holding pen → Deleted; cancelled → Open (retry).

    Choice (documented): skipped_* → deleted with reason preserved in
    deleted_reason / status_detail; cancelled → discovered so Fill can retry
    (resume_path kept). ``skipped_easy_apply`` is kept in Open and tagged
    Easy Apply — that reason is not a delete. Idempotent.
    """
    counts = {"skipped_to_deleted": 0, "cancelled_to_open": 0, "easy_apply_kept": 0}
    reason_map = {
        "skipped_manual": "skipped_manual",
        "skipped_duplicate": "duplicate",
        "skipped_contract": "contract",
    }
    to_block: list[dict] = []
    with _lock:
        with locked_jobs_for_write() as data:
            for job in data.get("jobs") or []:
                st = job.get("status")
                if st == "skipped_easy_apply":
                    job["status"] = "discovered"
                    job.pop("deleted_reason", None)
                    job.pop("deleted_at", None)
                    _ensure_easy_apply_tag(
                        job, datetime.now(timezone.utc).isoformat()
                    )
                    detail = str(job.get("status_detail") or "").strip().lower()
                    if not detail or detail.startswith("skipped"):
                        job["status_detail"] = "Easy Apply — kept in Open."
                    counts["easy_apply_kept"] += 1
                    continue
                if st in LEGACY_SKIP_STATUSES:
                    detail = (job.get("status_detail") or "").strip() or (
                        f"Migrated from {st} (Skipped holding pen removed)."
                    )
                    _mark_job_soft_deleted(
                        job,
                        deleted_reason=reason_map.get(st, "skipped_manual"),
                        status_detail=detail,
                        duplicate_of=job.get("duplicate_of"),
                    )
                    counts["skipped_to_deleted"] += 1
                    if st != "skipped_duplicate":
                        to_block.append(dict(job))
                elif st == "cancelled":
                    _reset_job_to_open_after_cancel(job)
                    # Migration copy: clarify backlog reset (not a fresh Cancel click).
                    job["status_detail"] = (
                        "Migrated from cancelled — returned to Open for retry."
                    )
                    counts["cancelled_to_open"] += 1
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                print(f"warn: block on triage migrate {snap.get('id')}: {e}")
        except Exception as e:
            print(f"warn: block on triage migrate {snap.get('id')}: {e}")
    return counts


def is_permanent_prune_tombstone(job: dict | None) -> bool:
    """True when the row must stay in jobs.db as a permanent-prune identity.

    Only Deleted-UI-hidden always-on reasons (management / non-US / stale).
    ``excessive_yoe`` is always-on prune but visible and Empty-able; URL
    tombstones still persist via blocked_urls.
    """
    return is_hidden_from_deleted_ui(job)


def is_hidden_from_deleted_ui(job: dict | None) -> bool:
    """True when a deleted permanent-prune row should not appear in Deleted UI.

    Rematch identity (blocked_urls / org+title tombstone) still applies;
    Empty Deleted also keeps these rows via ``is_permanent_prune_tombstone``.
    """
    if not job or str(job.get("status") or "").strip().lower() != "deleted":
        return False
    reason = str(job.get("deleted_reason") or "").strip()
    reason = _DELETED_REASON_ALIASES.get(reason, reason)
    # Prefer shared constant when adopted into server; fall back to literal set.
    hidden = globals().get("HIDDEN_FROM_DELETED_UI_REASONS")
    if not hidden:
        hidden = frozenset(
            {"management_track", "non_us_location", "stale_listing"}
        )
    return reason in hidden


def is_kept_on_empty_deleted(job: dict | None) -> bool:
    """Bulk Empty Deleted must not wipe hidden always-on rows or excessive_yoe.

    Excessive YOE stays visible in Deleted; the per-reason Empty still
    purges those rows (URL tombstones persist via blocked_urls).
    """
    if is_permanent_prune_tombstone(job):
        return True
    if not job or str(job.get("status") or "").strip().lower() != "deleted":
        return False
    reason = str(job.get("deleted_reason") or "").strip()
    reason = _DELETED_REASON_ALIASES.get(reason, reason)
    return reason == "excessive_yoe"


def _normalize_prune_reasons(raw) -> list[str]:
    if raw is None:
        return list(DEFAULT_PRUNE_REASONS)
    if not isinstance(raw, (list, tuple, set)):
        raise ValueError("reasons must be a list")
    requested = set()
    for reason in raw:
        key = str(reason).strip()
        key = _PRUNE_REASON_ALIASES.get(key, key)
        requested.add(key)
    unknown = requested.difference(PRUNE_REASON_CODES) - _LEGACY_PRUNE_REASON_CODES
    if unknown:
        raise ValueError(f"unknown prune reason: {sorted(unknown)[0]}")
    # Drop legacy codes (staffing/contract/c2c) silently; keep known order.
    # Always-on permanent reasons cannot be unchecked.
    requested |= set(ALWAYS_ON_PRUNE_REASONS)
    return [reason for reason in PRUNE_REASON_CODES if reason in requested]


def _normalize_deleted_reason_code(code) -> str:
    """Normalize deleted-reason aliases to the UI group primary code."""
    key = str(code or "").strip().lower()
    if not key:
        return ""
    return _DELETED_REASON_ALIASES.get(key, key)


def _is_closed_posting_reason_key(key) -> bool:
    """True for closed_posting umbrella and concrete dead/* / closed/* stamps."""
    k = str(key or "").strip().lower()
    if not k:
        return False
    if k in ("closed_posting", "dead_apply_url", "dead_link"):
        return True
    return bool(re.match(r"^(dead|closed)/", k))


def _job_deleted_reason_codes(job: dict | None) -> list[str]:
    """Normalized deleted_reason / deleted_reasons list (deduped, order kept)."""
    if not job:
        return []
    raw = job.get("deleted_reason", job.get("deleted_reasons"))
    if raw is None or raw == "":
        return []
    if isinstance(raw, (list, tuple)):
        parts = [str(c).strip() for c in raw if str(c).strip()]
    else:
        parts = [
            s.strip()
            for s in re.split(r"[,|;]+", str(raw))
            if s.strip()
        ]
    seen: set[str] = set()
    out: list[str] = []
    for part in parts:
        n = _normalize_deleted_reason_code(part)
        if not n or n in seen:
            continue
        seen.add(n)
        out.append(n)
    return out


def _job_deleted_reason_group_key(job: dict | None) -> str:
    """Deleted sidebar group key — mirrors app.js deletedReasonGroupKey."""
    codes = _job_deleted_reason_codes(job)
    if codes:
        first = codes[0]
        if _is_closed_posting_reason_key(first):
            return "closed_posting"
        return first
    if job and job.get("closed_posting"):
        return "closed_posting"
    return ""


def _job_matches_empty_deleted_reason(job: dict | None, reason) -> bool:
    """True when a deleted job belongs to the Empty-category reason group.

    Uses the status on the dict. Callers that read SQLite must pass the
    hot column status (list API overlay), not a stale body ``discovered``.
    Legacy skipped_* statuses still sit in the Deleted queue.
    """
    if not job:
        return False
    status = str(job.get("status") or "").strip().lower()
    # Inline (not a module global): adoption copies functions only.
    if status not in (
        "deleted",
        "skipped_manual",
        "skipped_duplicate",
        "skipped_contract",
        "skipped_easy_apply",
    ):
        return False
    want = _normalize_deleted_reason_code(reason)
    return _job_deleted_reason_group_key(job) == want


def _sqlite_empty_deleted() -> bool:
    """True when Empty must use the slim SQLite path (never full-store RMW)."""
    try:
        return bool(_jl_use_jobs_db())
    except NameError:
        return False


def _block_purged_deleted_jobs(jobs: list) -> int:
    """URL/id tombstones before rows are removed. One batch write."""
    if not jobs:
        return 0
    try:
        keys = block_deleted_jobs_batch(jobs, keep_tombstone=True)
        return len(keys or [])
    except TypeError:
        blocked_n = 0
        for j in jobs:
            try:
                blocked_n += len(block_deleted_job(j, keep_tombstone=True) or [])
            except TypeError:
                blocked_n += len(block_deleted_job(j) or [])
            except Exception as e:
                print(f"warn: empty-deleted block failed for {j.get('id')}: {e}")
        return blocked_n
    except Exception as e:
        print(f"warn: empty-deleted batch block failed: {e}")
        return 0


def _finish_sqlite_purge(job_ids) -> int:
    """Delete by id (column + body gone together). No payload hydrate."""
    n = int(_jobs_db_mod.delete_jobs_by_ids(job_ids) or 0)
    try:
        _invalidate_jobs_list_cache()
    except Exception as e:
        print(f"warn: empty-deleted cache invalidate failed: {e}")
    try:
        _drop_jobs_snapshot(collect=False)
    except Exception:
        pass
    return n


def load_prune_settings() -> dict:
    defaults = {
        "interval_s": AUTO_DELETE_SWEEP_INTERVAL_S,
        "reasons": list(DEFAULT_PRUNE_REASONS),
    }
    with _prune_settings_lock:
        try:
            raw = json.loads(PRUNE_SETTINGS_FILE.read_text())
        except (OSError, json.JSONDecodeError, TypeError):
            return defaults
    try:
        interval_s = int(raw.get("interval_s", defaults["interval_s"]))
        if interval_s not in PRUNE_INTERVALS_S:
            interval_s = defaults["interval_s"]
        if "reasons" not in raw or raw.get("reasons") is None:
            reasons = list(DEFAULT_PRUNE_REASONS)
        else:
            # Soft-load: drop legacy/unknown quietly so old staffing settings
            # don't wipe the whole file back to defaults.
            requested = set()
            for reason in raw.get("reasons") or []:
                key = str(reason).strip()
                key = _PRUNE_REASON_ALIASES.get(key, key)
                if key in PRUNE_REASON_CODES:
                    requested.add(key)
            # One-shot: enable new default ``not_relevant`` when the saved file
            # still looks like the previous full default set (not a custom
            # subset). User can uncheck afterward; ``migrated_not_relevant``
            # prevents re-adding.
            _prior_defaults = frozenset(DEFAULT_PRUNE_REASONS) - {"not_relevant"}
            if (
                "not_relevant" in DEFAULT_PRUNE_REASONS
                and "not_relevant" not in requested
                and not raw.get("migrated_not_relevant")
                and _prior_defaults
                and _prior_defaults.issubset(requested)
            ):
                requested.add("not_relevant")
                try:
                    raw["reasons"] = [
                        code for code in PRUNE_REASON_CODES if code in requested
                    ]
                    raw["migrated_not_relevant"] = True
                    PRUNE_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
                    tmp = PRUNE_SETTINGS_FILE.with_suffix(
                        PRUNE_SETTINGS_FILE.suffix + ".tmp"
                    )
                    tmp.write_text(json.dumps(raw, indent=2) + "\n")
                    tmp.replace(PRUNE_SETTINGS_FILE)
                except OSError:
                    pass
            requested |= set(ALWAYS_ON_PRUNE_REASONS)
            reasons = [code for code in PRUNE_REASON_CODES if code in requested]
    except (AttributeError, TypeError, ValueError):
        return defaults
    return {"interval_s": interval_s, "reasons": reasons}


def save_prune_settings(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object")
    try:
        interval_s = int(payload.get("interval_s"))
    except (TypeError, ValueError):
        raise ValueError("interval_s must be one of the supported intervals")
    if interval_s not in PRUNE_INTERVALS_S:
        raise ValueError("interval_s must be one of 0, 300, 900, 3600, 86400")
    reasons = _normalize_prune_reasons(payload.get("reasons"))
    settings = {"interval_s": interval_s, "reasons": reasons}
    with _prune_settings_lock:
        PRUNE_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PRUNE_SETTINGS_FILE.with_suffix(PRUNE_SETTINGS_FILE.suffix + ".tmp")
        tmp.write_text(json.dumps(settings, indent=2) + "\n")
        tmp.replace(PRUNE_SETTINGS_FILE)
    _prune_schedule_wakeup.set()
    return settings


def _auto_delete_sweep_once(
    reasons: set[str] | None = None,
    *,
    honor_discovery_abort: bool = True,
    force_always_on: bool = True,
) -> tuple[int, dict[str, int]]:
    """Move untouched discovered jobs that match prune rules into Deleted.

    Retries a few times on jobs RMW conflicts so Nest daily sweeps do not
    silently no-op while poll/heal writers are active.

    ``honor_discovery_abort=False`` for Nest / manual prune so a sticky
    Discover abort cannot no-op always-on stale_listing at row 0.

    ``force_always_on=False`` for soft Nest / post-ingest event paths so we
    do not re-union title/location/stale into an Open rescan that ingest
    and the daily stale sweep already cover.
    """
    enabled_reasons = set(PRUNE_REASON_CODES if reasons is None else reasons)
    if force_always_on:
        enabled_reasons |= set(ALWAYS_ON_PRUNE_REASONS)
    if not enabled_reasons:
        return 0, {}
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            return _auto_delete_sweep_once_unlocked(
                enabled_reasons,
                honor_discovery_abort=honor_discovery_abort,
            )
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "rmw conflict" in msg or "concurrent writer" in msg:
                print(
                    f"warn: auto-delete sweep RMW conflict "
                    f"(attempt {attempt}/3); retrying"
                )
                time.sleep(min(2 * attempt, 5))
                continue
            print(f"warn: auto-delete sweep failed: {e}")
            return 0, {}
    print(f"warn: auto-delete sweep failed after retries: {last_err}")
    return 0, {}


def _auto_delete_sweep_once_unlocked(
    enabled_reasons: set[str],
    *,
    honor_discovery_abort: bool = True,
) -> tuple[int, dict[str, int]]:
    """Single Nest sweep attempt (caller handles RMW retries)."""
    try:
        from discovery_complete import awaiting_auto_enrich
        from discovery_filters import (
            PERSONAL_FIT_PRUNE_REASONS,
            hard_catalog_prune_reason,
            has_plain_job_description,
            not_relevant_prune_reason,
            stamp_clearance_us_person_tags,
        )
    except Exception as e:
        print(f"warn: auto_delete_reason import failed: {e}")
        return 0, {}
    enabled_reasons = {
        str(r) for r in enabled_reasons if str(r) not in PERSONAL_FIT_PRUNE_REASONS
    }
    should_prune_unresolved = None
    tombstone_unresolved = None
    if "unresolved_apply_url" in enabled_reasons:
        try:
            from resolve_apply_urls import (
                should_prune_unresolved_apply_url,
                tombstone_unresolved_apply_url,
            )

            should_prune_unresolved = should_prune_unresolved_apply_url
            tombstone_unresolved = tombstone_unresolved_apply_url
        except Exception as e:
            print(f"warn: unresolved_apply_url prune import failed: {e}")
    moved = 0
    by_reason: dict[str, int] = {}
    to_block: list[dict] = []
    with _lock:
        with locked_jobs_for_write() as data:
            now_dt = datetime.now(timezone.utc)
            now = now_dt.isoformat()
            for i, job in enumerate(data.get("jobs") or []):
                # Cooperative abort: Discover Abort mid-prune must not spin
                # forever on a large store. Nest / manual pass honor_discovery_abort=False
                # so a sticky abort cannot skip the whole Open queue (row 0 break).
                if (
                    honor_discovery_abort
                    and i % 25 == 0
                    and _discovery_abort_requested()
                ):
                    print(
                        f"auto-delete sweep: abort requested after {i} job(s) "
                        f"— stopping early (moved={moved})"
                    )
                    break
                if (
                    str(job.get("status") or "") == "deleted"
                    and str(job.get("deleted_reason") or "").strip() == "missing_jd"
                    and awaiting_auto_enrich(job)
                ):
                    # Prune used to run before LinkedIn/Adzuna enrich and
                    # tombstone the shell. Put it back in Open; enrich still
                    # owns the JD fetch. Do not re-block the URL.
                    job["status"] = "discovered"
                    job.pop("deleted_reason", None)
                    job.pop("deleted_at", None)
                    job["updated_at"] = now
                    job["status_detail"] = (
                        "Restored: missing JD while auto-enrich is still pending."
                    )
                    moved += 1
                    by_reason["restored_pending_jd"] = (
                        by_reason.get("restored_pending_jd", 0) + 1
                    )
                    continue
                if job.get("status") != "discovered":
                    continue
                # Age and missing URL do not need the JD file. Missing JD and
                # not_relevant read jd_full only when those reasons are on.
                # Pending auto-enrich rows stay Open until that stage runs.
                check_url = "missing_url" in enabled_reasons
                reason = hard_catalog_prune_reason(
                    date_posted=job.get("date_posted"),
                    date_posted_fallback=job.get("date_posted_fallback"),
                    urls=(
                        job.get("apply_url"),
                        job.get("job_url"),
                        job.get("job_url_direct"),
                        job.get("source_url"),
                    ),
                    source=job.get("source"),
                    source_names=job.get("source_names"),
                    check_url=check_url,
                    check_jd=False,
                    now=now_dt,
                )
                desc = ""
                if (
                    not reason
                    and "missing_jd" in enabled_reasons
                    and not awaiting_auto_enrich(job)
                    and not _easy_apply_keep(job)
                ):
                    desc = _job_desc_for_backfill(job)
                    if not has_plain_job_description(desc):
                        reason = "missing_jd"
                if not reason and "not_relevant" in enabled_reasons:
                    if not desc:
                        desc = _job_desc_for_backfill(job)
                    if has_plain_job_description(desc):
                        reason = not_relevant_prune_reason(
                            title=job.get("title"),
                            description=desc,
                        )
                if reason not in enabled_reasons:
                    reason = None
                if not reason and "stale_listing" in enabled_reasons:
                    # Exact date, else ~ fallback. Never created_at.
                    if hard_catalog_prune_reason(
                        date_posted=job.get("date_posted"),
                        date_posted_fallback=job.get("date_posted_fallback"),
                        urls=(
                            job.get("apply_url"),
                            job.get("job_url"),
                            job.get("job_url_direct"),
                            job.get("source_url"),
                        ),
                        source=job.get("source"),
                        source_names=job.get("source_names"),
                        now=now_dt,
                    ) == "stale_listing":
                        reason = "stale_listing"
                if not reason and _easy_apply_keep(job):
                    # Easy Apply stays in Open for every source. The unresolved
                    # checkbox must not tombstone it.
                    _ensure_easy_apply_tag(job, now)
                elif (
                    not reason
                    and tombstone_unresolved is not None
                    and should_prune_unresolved is not None
                    and should_prune_unresolved(job)
                ):
                    # Sets deleted_reason / chip / status_detail (sanitized).
                    tombstone_unresolved(job)
                    reason = "unresolved_apply_url"
                # Stamp chips only after a JD read (or on delete). Never rewrite
                # every Open keeper during a cheap stale/management pass — that
                # used to make the RMW so large poll writers aborted the sweep.
                if desc or reason:
                    tags = stamp_clearance_us_person_tags(
                        title=job.get("title"),
                        company=job.get("company"),
                        location=job.get("location"),
                        description=desc,
                        url=job.get("apply_url") or job.get("job_url"),
                        job_type=job.get("job_type"),
                    )
                    job["clearance"] = tags["clearance"]
                    job["us_person"] = tags["us_person"]
                    job["staffing_agency"] = tags["staffing_agency"]
                    job["c2c"] = tags["c2c"]
                    job["visa_sponsorship"] = tags.get("visa_sponsorship")
                if not reason:
                    continue
                if reason != "unresolved_apply_url":
                    job["status"] = "deleted"
                    job["deleted_at"] = now
                    job["deleted_reason"] = reason
                    job["updated_at"] = now
                moved += 1
                by_reason[str(reason or "unknown")] = (
                    by_reason.get(str(reason or "unknown"), 0) + 1
                )
                # Snapshot for tombstones AFTER releasing _lock + jobs EX
                # flock — block_deleted_job takes its own blocked_urls flock
                # and must not run while we hold the jobs write lock.
                to_block.append({
                    "id": job.get("id"),
                    "apply_url": job.get("apply_url"),
                    "job_url": job.get("job_url"),
                    "alternate_urls": list(job.get("alternate_urls") or []),
                })
    for snap in to_block:
        try:
            block_deleted_job(snap, keep_tombstone=True)
        except TypeError:
            try:
                block_deleted_job(snap)
            except Exception as e:
                print(f"warn: block on auto-delete {snap.get('id')}: {e}")
        except Exception as e:
            print(f"warn: block on auto-delete {snap.get('id')}: {e}")
    if moved:
        print(
            f"auto-delete sweep: moved={moved} "
            f"by_reason={by_reason or {}}"
        )
    return moved, by_reason


def _run_closed_posting_liveness_once(
    *,
    limit: int | None = None,
    manual: bool = False,
) -> tuple[int, dict | None]:
    """HTTP-check oldest Open ATS/company URLs; prune clear 404/closed only.

    Mixed ATS + company careers (skips pure LinkedIn/aggregators). Soft failures
    never prune. Concrete deleted_reason: dead/404, closed/lever, closed/greenhouse, …
    """
    try:
        from link_liveness import sweep_closed_postings
    except Exception as e:
        print(f"warn: link_liveness import failed: {e}")
        return 0, None
    batch_limit = CLOSED_POSTING_PRUNE_LIMIT if limit is None else limit
    skip_recent_s = None if manual else 6 * 3600
    try:
        merged: dict = {
            "considered": 0,
            "checked": 0,
            "dead": 0,
            "alive": 0,
            "soft_fail": 0,
            "pruned": 0,
            "pruned_by_reason": {},
            "pruned_by_host": {},
            "checked_by_host": {},
        }
        max_passes = 500 if manual else CLOSED_POSTING_PRUNE_BATCHES
        for _ in range(max(1, int(max_passes))):
            summary = sweep_closed_postings(
                write=True,
                limit=batch_limit,
                batches=1,
                concurrency=CLOSED_POSTING_PRUNE_CONCURRENCY,
                timeout_s=CLOSED_POSTING_PRUNE_TIMEOUT_S,
                skip_recently_checked_s=skip_recent_s,
            )
            for key in (
                "considered",
                "checked",
                "dead",
                "alive",
                "soft_fail",
                "pruned",
            ):
                merged[key] = int(merged.get(key) or 0) + int(summary.get(key) or 0)
            for counter_key in (
                "pruned_by_reason",
                "pruned_by_host",
                "checked_by_host",
            ):
                bucket = merged[counter_key]
                for k, v in (summary.get(counter_key) or {}).items():
                    bucket[str(k)] = int(bucket.get(str(k), 0)) + int(v or 0)
            if not manual:
                break
            checked = int(summary.get("checked") or 0)
            if checked == 0 or checked < batch_limit:
                break
        pruned = int(merged.get("pruned") or 0)
        checked = int(merged.get("checked") or 0)
        if checked:
            print(
                f"closed_posting liveness: manual={manual} checked={checked} "
                f"dead={merged.get('dead')} soft_fail={merged.get('soft_fail')} "
                f"pruned={pruned} reasons={sorted((merged.get('pruned_by_reason') or {}).keys())} "
                f"by_reason={merged.get('pruned_by_reason') or {}} "
                f"by_host={merged.get('pruned_by_host') or {}}"
            )
        if pruned:
            _invalidate_jobs_list_cache()
        return pruned, merged if checked else None
    except Exception as e:
        print(f"warn: closed_posting liveness failed: {e}")
        return 0, None


def _run_prune_once(
    settings: dict,
    *,
    manual: bool = False,
    force_always_on: bool | None = None,
    strip_ingest_static: bool = False,
) -> dict:
    """Run one prune pass with the persisted rule selection.

    ``manual=True`` (Prune button): full closed_posting HTTP sweep (all ATS)
    and force always-on policy reasons.
    Soft Nest (``manual=False``, ``strip_ingest_static=True``): optional
    checkbox reasons only — no redundant title/location/stale Open rescans.
    Returns moved count plus per-reason breakdown for UI feedback.
    """
    if force_always_on is None:
        force_always_on = bool(manual) or not strip_ingest_static
    reasons = set(settings.get("reasons") or [])
    if force_always_on:
        reasons = with_always_on_prune_reasons(reasons)
    if strip_ingest_static:
        reasons = soft_nest_prune_reasons(reasons)
    local_reasons = reasons - {"closed_posting"}
    by_reason: dict[str, int] = {}
    moved = 0
    closed_posting: dict | None = None
    if local_reasons:
        local_moved, local_by = _auto_delete_sweep_once(
            local_reasons,
            honor_discovery_abort=False,
            force_always_on=force_always_on,
        )
        moved += local_moved
        by_reason.update(local_by)
    if "closed_posting" in reasons:
        closed_moved, closed_posting = _run_closed_posting_liveness_once(
            manual=manual
        )
        moved += closed_moved
        for k, v in (closed_posting or {}).get("pruned_by_reason", {}).items():
            by_reason[str(k)] = int(by_reason.get(str(k), 0)) + int(v or 0)
    return {
        "moved": moved,
        "by_reason": by_reason,
        "closed_posting": closed_posting,
    }


def _run_daily_stale_prune_once() -> dict:
    """Daily midnight ET / boot catchup for hard catalog prunes.

    Age (exact and ~ fallback), missing URL, and missing JD. Personal-fit
    reasons are not included. Status becomes ``deleted``; rows stay in the DB.
    """
    moved, by_reason = _auto_delete_sweep_once(
        set(ALWAYS_ON_PRUNE_REASONS),
        honor_discovery_abort=False,
        force_always_on=False,
    )
    return {"moved": moved, "by_reason": by_reason}


def _run_scheduled_prune_once(settings: dict) -> int:
    """Soft Nest wrapper - strips ingest-static / stale / YOE Open rescans."""
    return int(
        _run_prune_once(
            settings, manual=False, strip_ingest_static=True
        ).get("moved")
        or 0
    )



def _wait_jobs_list_boot(timeout: float = 120.0) -> None:
    """Heavy JD backfills wait so cold /api/jobs wins the disk/GIL first."""
    if not _jobs_list_boot_ready.wait(timeout=timeout):
        print("warn: jobs list boot ready timed out; continuing backfill")


_jobs_list_prewarm_kicked = False


def _kick_deferred_jobs_list_prewarm() -> None:
    """First /api/jobs (or queue page) starts background stamp; boot does not.

    Uses ``globals().get`` so adopted copies in ``server.py`` (LOAD_GLOBAL on
    server's dict) self-heal if the scalar was never synced after adopt.
    """
    global _jobs_list_prewarm_kicked
    if globals().get("_jobs_list_prewarm_kicked"):
        return
    _jobs_list_prewarm_kicked = True
    threading.Thread(
        target=_deferred_jobs_list_prewarm,
        daemon=True,
        name="jobs-list-prewarm",
    ).start()


def _deferred_jobs_list_prewarm() -> None:
    """Let the in-flight list GET win disk, then stamp jd_incomplete.

    SQLite first paint is stamp/SQL. ``_stamp_jd_incomplete_into_jobs`` still
    ``read_jobs()`` / ``load_all_as_dict`` of the full store — that wedges
    :8787 (GIL + 60s writer wait) so OmniDex stays on Loading jobs….
    """
    try:
        time.sleep(0.05)
        try:
            use_db = False
            try:
                use_db = bool(_jl_use_jobs_db())
            except NameError:
                use_db = False
            if use_db:
                return
            n = _stamp_jd_incomplete_into_jobs()
            if n:
                print(f"jd_incomplete stamp: changed={n}")
        except Exception as e:
            print(f"warn: jd_incomplete stamp failed: {e}")
    finally:
        # JSON-mode only: sqlite boot-ready is set after the first list GET.
        try:
            if not bool(_jl_use_jobs_db()):
                _jobs_list_boot_ready.set()
        except NameError:
            _jobs_list_boot_ready.set()


def _prewarm_jobs_list_cache() -> None:
    """Stamp incompleteness then build /api/jobs so first paint stays fast.

    Kept for tests / explicit callers. Production boot does not start this;
    ``_kick_deferred_jobs_list_prewarm`` runs on the first list GET instead.
    """
    try:
        try:
            n = _stamp_jd_incomplete_into_jobs()
            if n:
                print(f"jd_incomplete stamp: changed={n}")
        except Exception as e:
            print(f"warn: jd_incomplete stamp failed: {e}")
        try:
            t0 = time.perf_counter()
            body, _etag = _cached_jobs_list_response(
                limit=_JOBS_LIST_QUEUE_PAGE_SIZE, offset=0, queue="open"
            )
            print(
                f"jobs list prewarm: {len(body)} bytes in "
                f"{time.perf_counter() - t0:.2f}s (open page 0)"
            )
        except Exception as e:
            print(f"warn: jobs list prewarm failed: {e}")
    finally:
        _jobs_list_boot_ready.set()

