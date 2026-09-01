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
KEEP_ROTATED = 5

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


def read_tail(path: Path, *, max_lines: int = 500) -> list[dict[str, Any]]:
    """Read last N JSONL lines (for --status / analyze)."""
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = [ln for ln in text.splitlines() if ln.strip()]
    out: list[dict[str, Any]] = []
    for ln in lines[-max_lines:]:
        try:
            row = json.loads(ln)
            if isinstance(row, dict):
                out.append(row)
        except json.JSONDecodeError:
            continue
    return out


def classify_http_error(exc: BaseException, *, status: int | None = None) -> str:
    """Map exception/status to poll log error_type enum."""
    if status == 404:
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
        if code == 404:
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
