"""Shared helpers for poll metrics analyze scripts."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts"
LOGS = ROOT / "logs"
DAILY_SUMMARY_FILE = LOGS / "poll_daily_summary.json"
JOBS_DB_CANDIDATES = (ROOT / "data" / "jobs.db", ROOT / "jobs.db")

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from poll_log import METRICS_FILE, QUOTA_FILE, read_tail  # noqa: E402

SCHEMA_VERSION = 1
COMMON_KEYS = frozenset({"schema_version", "ts", "type"})

REQUIRED_BY_TYPE: dict[str, frozenset[str]] = {
    "request": frozenset({
        "url_redacted", "host", "status", "bytes_wire", "bytes_plain",
        "was_304", "validator_sent", "error_type",
    }),
    "tick": frozenset({
        "tick_ms", "units_planned", "units_run", "units_deferred_bucket",
    }),
    "board": frozenset({
        "platform", "unit_id", "outcome", "last_change_at", "relevant_new",
    }),
    "yield": frozenset({
        "source_id", "relevant_new", "urls_seen",
    }),
    "scheduler_decision": frozenset({
        "unit_id", "source_id", "action",
    }),
    "circuit": frozenset({
        "host", "tripped",
    }),
    "quota": frozenset({
        "provider", "term", "calls_today",
    }),
    "backoff": frozenset({
        "kind", "failures", "interval_s",
    }),
    "probe": frozenset({
        "source_id", "outcome", "relevant_new", "was_304",
        "coverage_slot", "watchdog", "night_quiet",
    }),
    "daily_rollup": frozenset({
        "day", "tz", "sources", "totals",
    }),
    "network_throttle": frozenset({
        "units_per_tick", "reason", "stressed",
    }),
    "coverage_adaptation": frozenset({
        "coverage_slots", "level", "reason",
    }),
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_jsonl(path: Path, *, max_lines: int = 0) -> list[dict[str, Any]]:
    """Read JSONL; max_lines=0 means entire file."""
    if max_lines:
        return read_tail(path, max_lines=max_lines)
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    try:
        for ln in path.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                row = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                out.append(row)
    except OSError:
        return []
    return out


def load_metrics(*, max_lines: int = 0) -> list[dict[str, Any]]:
    return read_jsonl(METRICS_FILE, max_lines=max_lines)


def load_quota(*, max_lines: int = 0) -> list[dict[str, Any]]:
    return read_jsonl(QUOTA_FILE, max_lines=max_lines)


def jobs_db_path() -> Path | None:
    for p in JOBS_DB_CANDIDATES:
        if p.is_file():
            return p
    return None


def validate_record(row: dict[str, Any], line_no: int) -> list[str]:
    errs: list[str] = []
    missing_common = COMMON_KEYS - row.keys()
    if missing_common:
        errs.append(f"line {line_no}: missing common keys {sorted(missing_common)}")
    if row.get("schema_version") != SCHEMA_VERSION:
        errs.append(
            f"line {line_no}: schema_version={row.get('schema_version')!r}, "
            f"expected {SCHEMA_VERSION}"
        )
    rtype = row.get("type")
    if not rtype:
        return errs
    required = REQUIRED_BY_TYPE.get(str(rtype))
    if required is None:
        errs.append(f"line {line_no}: unknown type {rtype!r}")
        return errs
    missing = required - row.keys()
    if missing:
        errs.append(f"line {line_no}: type={rtype} missing {sorted(missing)}")
    return errs


def print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))
