#!/usr/bin/env python3
"""Cross-process slot + nice/ionice for heavy maintenance children.

Same work, one at a time, below poll and the dashboard. Opt out with
``JOBHUNTER_MAINTENANCE_LOCK=0`` or ``JOBHUNTER_MAINTENANCE_NICE=0``.
Never skips a command — callers still run it after the slot is free.
"""
from __future__ import annotations

import json
import os
import shutil
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK_PATH = ROOT / "logs" / "maintenance_cpu.lock"
PAUSE_PATH = ROOT / "logs" / "continuous_poll_discovery_pause.json"


def _flag_off(name: str) -> bool:
    return (os.environ.get(name) or "1").strip().lower() in ("0", "false", "no", "off")


def renice_self(level: int = 10) -> None:
    """Drop this process below poll and the dashboard. No-op if already lower.

    Process-wide, so only call from a maintenance child (backfill, enrich),
    never from the poll or web process.
    """
    if _flag_off("JOBHUNTER_MAINTENANCE_NICE"):
        return
    if os.name == "nt":
        return
    try:
        current = os.nice(0)
    except OSError:
        return
    if current >= level:
        return
    try:
        os.nice(level - current)
    except OSError:
        pass


def nice_prefix(argv: list[str]) -> list[str]:
    """Prepend ``nice -n 10`` and ``ionice -c 3`` when those tools exist.

    The original argv is unchanged when nice is disabled or missing.
    Windows has no nice/ionice; the argv is returned as-is.
    """
    out = list(argv)
    if not out or _flag_off("JOBHUNTER_MAINTENANCE_NICE"):
        return out
    if os.name == "nt":
        return out
    if shutil.which("ionice"):
        out = ["ionice", "-c", "3", *out]
    if shutil.which("nice"):
        out = ["nice", "-n", "10", *out]
    return out


def discovery_pause_active(pause_path: Path | None = None) -> bool:
    """True when Discover currently owns the pipeline (poll is yielded)."""
    path = pause_path or PAUSE_PATH
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, UnicodeError):
        return False
    return bool(isinstance(raw, dict) and raw.get("active"))


@contextmanager
def maintenance_slot(name: str = "maintenance"):
    """Exclusive flock so dedup / write / JD backfill do not run together.

    ``name`` is recorded for debugging only. The lock is process-wide across
    poll, worker, and Discover children.
    """
    if _flag_off("JOBHUNTER_MAINTENANCE_LOCK"):
        yield
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK_PATH, "a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            fh.seek(0)
            fh.truncate()
            fh.write(str(name or "maintenance"))
            fh.flush()
        except OSError:
            pass
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()
