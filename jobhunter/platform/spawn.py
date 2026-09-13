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


def terminate_process_group(pid: int, *, force: bool = False) -> bool:
    """Kill ``pid`` and its process group. Windows uses ``taskkill /T``.

    Never calls ``os.killpg`` / ``os.getpgid`` on Windows (those attributes
    are missing and raise ``AttributeError``, which is not a subclass of
    ``OSError``).
    """
    if pid <= 0:
        return False
    if os.name == "nt":
        return terminate_pid(pid, graceful_s=0.5 if force else 8.0)
    sig = signal.SIGKILL if force else signal.SIGTERM
    try:
        os.killpg(os.getpgid(pid), sig)
        return True
    except AttributeError:
        return terminate_pid(pid, graceful_s=0.5 if force else 8.0)
    except ProcessLookupError:
        return False
    except OSError:
        try:
            os.kill(pid, sig)
            return True
        except (ProcessLookupError, OSError):
            return False


def kill_process_tree(proc: subprocess.Popen | None, *, wait_s: float = 8.0) -> None:
    """SIGTERM then SIGKILL a tracked child — prefer its process group.

    Discovery/fill children are started with ``start_new_session=True`` so
    POSIX ``killpg`` only hits that tree. Windows has no ``killpg``; use
    ``taskkill /T`` then ``Popen.kill``.
    """
    if proc is None or proc.poll() is not None:
        return
    pid = int(proc.pid or 0)
    if pid <= 0:
        return
    if os.name == "nt":
        terminate_pid(pid, graceful_s=wait_s)
        try:
            proc.wait(timeout=max(1.0, float(wait_s)))
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError, AttributeError):
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=max(1.0, float(wait_s)))
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError, AttributeError):
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=3)
    except Exception:
        pass
