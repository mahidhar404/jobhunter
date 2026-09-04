"""Subprocess helpers. No pkill/pgrep — callers pass PIDs."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path


def run_cmd(
    argv: list[str],
    *,
    cwd: Path | str | None = None,
    timeout_s: float | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=str(cwd) if cwd is not None else None,
        timeout=timeout_s,
        env=env,
        text=True,
        capture_output=True,
    )


def terminate_pid(pid: int, *, graceful_s: float = 8.0) -> bool:
    """SIGTERM then SIGKILL (POSIX) / terminate (Windows). Never pkill -f."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=graceful_s + 2,
            )
            return True
        except (OSError, subprocess.TimeoutExpired):
            return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    return True
