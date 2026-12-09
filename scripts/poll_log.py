#!/usr/bin/env python3
"""Structured JSONL logging for continuous poll (metrics + quota).

Never raises into scrapers — all public helpers swallow errors.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
METRICS_FILE = LOGS / "poll_metrics.jsonl"
QUOTA_FILE = LOGS / "poll_quota.jsonl"

SCHEMA_VERSION = 1
MAX_BYTES = 10 * 1024 * 1024  # 10 MB
KEEP_ROTATED = 4


def prune_excess_rotated_metrics(
    logs_dir: Path | None = None,
    *,
    keep: int | None = None,
) -> dict[str, Any]:
    """Unlink ``poll_metrics.jsonl.N`` when N > keep (default ``KEEP_ROTATED``).

    One idle retention pass — does not touch the active file or shards ≤ keep.
    """
    cap = KEEP_ROTATED if keep is None else max(1, int(keep))
    base = logs_dir or LOGS
    deleted = 0
    bytes_freed = 0
    for path in sorted(base.glob("poll_metrics.jsonl.*")):
        name = path.name
        if not name.startswith("poll_metrics.jsonl."):
            continue
        suffix = name[len("poll_metrics.jsonl.") :]
        if not suffix.isdigit():
            continue
        if int(suffix) <= cap:
            continue
        try:
            sz = int(path.stat().st_size)
        except OSError:
            sz = 0
        try:
            path.unlink()
            deleted += 1
            bytes_freed += sz
        except OSError:
            continue
    return {"deleted": deleted, "bytes": bytes_freed, "keep": cap}
DAILY_SUMMARY_JSONL = LOGS / "poll_daily_summary.jsonl"
DAILY_ROLLUP_STATE = LOGS / "poll_daily_rollup_state.json"
PROBE_OUTCOMES = frozenset({
    "changed", "unchanged", "failed", "skipped_304", "hash_skip", "http_404",
})

_SECRET_QUERY_KEYS = frozenset({
    "app_id", "app_key", "api_key", "key", "token", "secret",
})


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_url(url: str) -> str:
    """Strip secrets from query strings (Adzuna app_id/app_key, etc.)."""
    if not url:
        return url
    try:
        parsed = urlparse(url)
        qs = parse_qs(parsed.query, keep_blank_values=True)
        changed = False
        for key in list(qs.keys()):
            if key.lower() in _SECRET_QUERY_KEYS:
                qs[key] = ["REDACTED"]
                changed = True
        if not changed:
            return url
        flat: list[tuple[str, str]] = []
        for k, vals in qs.items():
            for v in vals:
                flat.append((k, v))
        new_query = urlencode(flat)
        return urlunparse(parsed._replace(query=new_query))
    except Exception:
        return url


def _rotate_if_needed(path: Path) -> None:
    try:
        if not path.is_file() or path.stat().st_size < MAX_BYTES:
            return
        for i in range(KEEP_ROTATED - 1, 0, -1):
            src = path.with_suffix(path.suffix + f".{i}")
            dst = path.with_suffix(path.suffix + f".{i + 1}")
            if src.is_file():
                if dst.is_file():
                    dst.unlink()
                src.rename(dst)
        first = path.with_suffix(path.suffix + ".1")
        if first.is_file():
            first.unlink()
        path.rename(first)
    except OSError:
        pass


def _append_line(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _rotate_if_needed(path)
    line = json.dumps(record, default=str, separators=(",", ":")) + "\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)


def _prepare(record: dict[str, Any]) -> dict[str, Any]:
    out = dict(record)
    out.setdefault("schema_version", SCHEMA_VERSION)
    out.setdefault("ts", _now_iso())
    if "url" in out and "url_redacted" not in out:
        out["url_redacted"] = redact_url(str(out.pop("url")))
    elif "url_redacted" in out:
        out["url_redacted"] = redact_url(str(out["url_redacted"]))
    return out


def emit_metrics(record: dict[str, Any], *, path: Path | None = None) -> None:
    """Append one line to poll_metrics.jsonl."""
    try:
        _append_line(path or METRICS_FILE, _prepare(record))
    except Exception:
        pass


def emit_quota(record: dict[str, Any], *, path: Path | None = None) -> None:
    """Append one line to poll_quota.jsonl."""
    try:
        rec = _prepare(record)
        rec.setdefault("type", "quota")
        _append_line(path or QUOTA_FILE, rec)
    except Exception:
        pass


def emit(record: dict[str, Any], *, path: Path | None = None) -> None:
    """Route to metrics or quota based on type."""
    rtype = record.get("type")
    if rtype == "quota":
        emit_quota(record, path=path or QUOTA_FILE)
    else:
        emit_metrics(record, path=path or METRICS_FILE)


def _safe_int(value: Any, default: int | None = None) -> int | None:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def emit_probe(
    *,
    family: str | None = None,
    source_id: str | None = None,
    unit_id: str | None = None,
    outcome: str | None = None,
    relevant_new: int = 0,
    tick_ms: int | None = None,
    latency_ms: int | None = None,
    was_304: bool = False,
    interval_s: int | None = None,
    mean_s: int | None = None,
    t_max_s: int | None = None,
    jitter_s: int | None = None,
    anchor: str | None = None,
    coverage_slot: bool = False,
    watchdog: bool = False,
    night_quiet: bool = False,
    merge_queued: bool | None = None,
    merge_ok: bool | None = None,
    path: Path | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Durable per-probe row for later analysis. No URLs, tokens, or listing bodies."""
    oc = str(outcome or "unknown")
    if oc not in PROBE_OUTCOMES and oc != "unknown":
        oc = "unknown"
    row: dict[str, Any] = {
        "type": "probe",
        "family": family,
        "source_id": source_id,
        "unit_id": unit_id,
        "outcome": oc,
        "relevant_new": int(relevant_new or 0),
        "was_304": bool(was_304),
        "coverage_slot": bool(coverage_slot),
        "watchdog": bool(watchdog),
        "night_quiet": bool(night_quiet),
        "anchor": anchor,
    }
    if tick_ms is not None:
        row["tick_ms"] = _safe_int(tick_ms)
    if latency_ms is not None:
        row["latency_ms"] = _safe_int(latency_ms)
    if interval_s is not None:
        row["interval_s"] = _safe_int(interval_s)
    if mean_s is not None:
        row["mean_s"] = _safe_int(mean_s)
    if t_max_s is not None:
        row["t_max_s"] = _safe_int(t_max_s)
    if jitter_s is not None:
        row["jitter_s"] = _safe_int(jitter_s)
    if merge_queued is not None:
        row["merge_queued"] = bool(merge_queued)
    if merge_ok is not None:
        row["merge_ok"] = bool(merge_ok)
    if extra:
        for key, val in extra.items():
            if key in ("url", "password", "token", "secret", "listing", "html", "body"):
                continue
            row[key] = val
    emit_metrics(row, path=path)
    return row


def et_calendar_day(now: datetime | None = None) -> str:
    from zoneinfo import ZoneInfo

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(ZoneInfo("America/New_York")).date().isoformat()


def daily_rollup_path(day_iso: str, *, logs_dir: Path | None = None) -> Path:
    return (logs_dir or LOGS) / f"poll_daily_{day_iso}.json"


def build_daily_rollup(day_iso: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-source counts for one America/New_York calendar day."""
    sources: dict[str, dict[str, Any]] = {}
    totals = {
        "probes": 0,
        "changed": 0,
        "unchanged": 0,
        "hash_skip": 0,
        "skipped_304": 0,
        "failed": 0,
        "relevant_new": 0,
        "watchdog": 0,
        "anchor": 0,
        "coverage_slot": 0,
        "merge_ok": 0,
        "merge_queued": 0,
    }

    def bucket(sid: str) -> dict[str, Any]:
        rec = sources.get(sid)
        if rec is None:
            rec = {
                "probes": 0,
                "changed": 0,
                "unchanged": 0,
                "hash_skip": 0,
                "skipped_304": 0,
                "failed": 0,
                "relevant_new": 0,
                "watchdog": 0,
                "anchor": 0,
                "coverage_slot": 0,
                "merge_ok": 0,
                "merge_queued": 0,
            }
            sources[sid] = rec
        return rec

    for row in rows:
        if not isinstance(row, dict):
            continue
        rtype = str(row.get("type") or "")
        if rtype not in ("probe", "board"):
            continue
        ts = str(row.get("ts") or "")
        if ts:
            row_day = None
            try:
                parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                row_day = et_calendar_day(parsed)
            except ValueError:
                row_day = ts[:10] if len(ts) >= 10 else None
            if row_day and row_day != day_iso:
                continue
        sid = str(row.get("source_id") or row.get("platform") or "unknown")
        rec = bucket(sid)
        rec["probes"] += 1
        totals["probes"] += 1
        oc = str(row.get("outcome") or "unknown")
        if oc in rec:
            rec[oc] += 1
        if oc in totals:
            totals[oc] += 1
        n = int(row.get("relevant_new") or 0)
        rec["relevant_new"] += n
        totals["relevant_new"] += n
        if row.get("watchdog"):
            rec["watchdog"] += 1
            totals["watchdog"] += 1
        if row.get("anchor"):
            rec["anchor"] += 1
            totals["anchor"] += 1
        if row.get("coverage_slot"):
            rec["coverage_slot"] += 1
            totals["coverage_slot"] += 1
        if row.get("merge_ok"):
            rec["merge_ok"] += 1
            totals["merge_ok"] += 1
        if row.get("merge_queued"):
            rec["merge_queued"] += 1
            totals["merge_queued"] += 1

    return {
        "schema_version": SCHEMA_VERSION,
        "type": "daily_rollup",
        "day": day_iso,
        "tz": "America/New_York",
        "sources": sources,
        "totals": totals,
    }


def write_daily_rollup(
    day_iso: str,
    rows: list[dict[str, Any]],
    *,
    logs_dir: Path | None = None,
    jsonl_path: Path | None = None,
) -> Path:
    payload = build_daily_rollup(day_iso, rows)
    out = daily_rollup_path(day_iso, logs_dir=logs_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    line_path = jsonl_path or DAILY_SUMMARY_JSONL
    try:
        _append_line(line_path, payload)
    except Exception:
        pass
    return out


def maybe_write_daily_rollup(
    now: datetime | None = None,
    *,
    metrics_path: Path | None = None,
    state_path: Path | None = None,
    logs_dir: Path | None = None,
    jsonl_path: Path | None = None,
    force: bool = False,
) -> Path | None:
    """On first tick after ET midnight, persist yesterday's per-source counts."""
    try:
        today = et_calendar_day(now)
        state_file = state_path or DAILY_ROLLUP_STATE
        last = None
        if state_file.is_file():
            try:
                raw = json.loads(state_file.read_text(encoding="utf-8"))
                last = (raw or {}).get("last_rolled_et_day")
            except (OSError, json.JSONDecodeError, TypeError):
                last = None
        if last == today and not force:
            return None
        if last is None and not force:
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(
                json.dumps({"last_rolled_et_day": today}) + "\n", encoding="utf-8",
            )
            return None
        day = last if last and last != today else today
        if last and last != today:
            day = last
        rows = read_rotated_metrics(metrics_path or METRICS_FILE)
        written = write_daily_rollup(
            day, rows, logs_dir=logs_dir, jsonl_path=jsonl_path,
        )
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(
            json.dumps({"last_rolled_et_day": today, "wrote": day}) + "\n",
            encoding="utf-8",
        )
        return written
    except Exception:
        return None


def read_jsonl_file(path: Path, *, max_lines: int | None = None) -> list[dict[str, Any]]:
    """Read JSONL rows from one file (oldest first). ``max_lines`` keeps the tail."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if max_lines is not None:
        lines = lines[-max(0, int(max_lines)):]
    out: list[dict[str, Any]] = []
    for ln in lines:
        try:
            row = json.loads(ln)
            if isinstance(row, dict):
                out.append(row)
        except json.JSONDecodeError:
            continue
    return out


def rotated_metrics_paths(metrics_path: Path | None = None) -> list[Path]:
    """Oldest→newest: ``poll_metrics.jsonl.N`` … ``.1`` then the live file."""
    path = metrics_path or METRICS_FILE
    out: list[Path] = []
    for i in range(KEEP_ROTATED, 0, -1):
        rotated = path.with_suffix(path.suffix + f".{i}")
        if rotated.is_file():
            out.append(rotated)
    if path.is_file():
        out.append(path)
    return out


_rotated_metrics_cache: dict[str, Any] = {"key": None, "rows": None}


def read_rotated_metrics(metrics_path: Path | None = None) -> list[dict[str, Any]]:
    """Load live ``poll_metrics.jsonl`` plus rotated ``.1``/``.2``/… siblings.

    Concatenated oldest-first so reversed day-window scans still stop at
    yesterday. Cached while file mtimes are unchanged.
    """
    paths = rotated_metrics_paths(metrics_path)
    key_parts: list[str] = []
    for p in paths:
        try:
            st = p.stat()
            key_parts.append(f"{p}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            key_parts.append(f"{p}:missing")
    cache_key = "|".join(key_parts)
    if _rotated_metrics_cache.get("key") == cache_key and _rotated_metrics_cache.get("rows") is not None:
        return list(_rotated_metrics_cache["rows"])
    rows: list[dict[str, Any]] = []
    for p in paths:
        rows.extend(read_jsonl_file(p))
    _rotated_metrics_cache["key"] = cache_key
    _rotated_metrics_cache["rows"] = rows
    return list(rows)


def read_tail(path: Path, *, max_lines: int = 500) -> list[dict[str, Any]]:
    """Read last N JSONL lines (for --status / analyze)."""
    return read_jsonl_file(path, max_lines=max_lines)


def classify_http_error(exc: BaseException, *, status: int | None = None) -> str:
    """Map exception/status to poll log error_type enum."""
    if status == 404 or status == 410:
        return "http_404"
    if status == 429:
        return "http_429"
    if status is not None and 500 <= status < 600:
        return "http_5xx"
    name = type(exc).__name__
    if isinstance(exc, TimeoutError) or "Timeout" in name:
        return "timeout"
    from urllib.error import HTTPError

    if isinstance(exc, HTTPError):
        code = exc.code
        if code == 404 or code == 410:
            return "http_404"
        if code == 429:
            return "http_429"
        if 500 <= code < 600:
            return "http_5xx"
        return "other"
    if isinstance(exc, json.JSONDecodeError):
        return "parse"
    return "other"


def log_fetch_error(
    url: str,
    exc: BaseException,
    *,
    status: int | None = None,
    url_class: str = "detail",
    source_id: str | None = None,
    platform: str | None = None,
) -> None:
    """Log error_type for a failed fetch without changing caller return values."""
    if not os.environ.get("JOBHUNTER_POLL_LOG", "1").strip().lower() in (
        "1", "true", "yes", "on",
    ):
        return
    try:
        parsed = urlparse(url)
        emit_metrics({
            "type": "request",
            "url_redacted": redact_url(url),
            "host": parsed.hostname or "",
            "url_class": url_class,
            "source_id": source_id,
            "platform": platform,
            "status": status or 0,
            "bytes_wire": 0,
            "bytes_plain": 0,
            "was_304": False,
            "validator_sent": False,
            "error_type": classify_http_error(exc, status=status),
        })
    except Exception:
        pass


def adzuna_calls_today(path: Path | None = None) -> int:
    """Count Adzuna quota lines for today (UTC)."""
    quota_path = path or QUOTA_FILE
    today = datetime.now(timezone.utc).date().isoformat()
    count = 0
    for row in read_tail(quota_path, max_lines=5000):
        ts = row.get("ts") or ""
        if not str(ts).startswith(today):
            continue
        if row.get("provider") == "adzuna" or row.get("type") == "quota":
            count += 1
    return count
