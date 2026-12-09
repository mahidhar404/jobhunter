"""Subprocess helpers. No pkill/pgrep — callers pass PIDs."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import Any

# Win32: hide console-subsystem children (python.exe, powershell.exe, cmd).
# GUI apps (chrome.exe) still show their windows.
_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_STARTF_USESHOWWINDOW = 0x00000001
_SW_HIDE = 0


def hidden_child_kwargs(*, start_new_session: bool = True) -> dict[str, Any]:
    """Kwargs so Windows children do not flash a console.

    POSIX: ``start_new_session`` (own process group). Windows: ``CREATE_NO_WINDOW``
    + ``STARTF_USESHOWWINDOW`` / ``SW_HIDE``. ``start_new_session=True`` is still
    passed on Windows (ignored by CPython) so existing call-site tests keep working.
    """
    kwargs: dict[str, Any] = {}
    if start_new_session:
        kwargs["start_new_session"] = True
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW)
        if start_new_session:
            flags |= getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", _CREATE_NEW_PROCESS_GROUP
            )
        kwargs["creationflags"] = flags
        startup_info_cls = getattr(subprocess, "STARTUPINFO", None)
        if startup_info_cls is not None:
            si = startup_info_cls()
            si.dwFlags |= getattr(
                subprocess, "STARTF_USESHOWWINDOW", _STARTF_USESHOWWINDOW
            )
            si.wShowWindow = _SW_HIDE
            kwargs["startupinfo"] = si
    return kwargs


def powershell_hidden_prefix() -> list[str]:
    """powershell.exe argv prefix that does not flash a console."""
    return [
        "powershell.exe",
        "-NoProfile",
        "-WindowStyle",
        "Hidden",
        "-ExecutionPolicy",
        "Bypass",
    ]


def release_captured_output_heap() -> None:
    """Return buffered subprocess stdout/stderr to the OS (glibc high-water RSS)."""
    try:
        import gc

        gc.collect()
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        return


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
        **hidden_child_kwargs(start_new_session=False),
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
                **hidden_child_kwargs(start_new_session=False),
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
