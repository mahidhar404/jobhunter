"""Portable process / port / CDP probes. pgrep lives here only."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        return _win_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _win_pid_alive(pid: int) -> bool:
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, int(pid))
        if handle:
            kernel32.CloseHandle(handle)
            return True
    except Exception:
        return False
    return False


def cmdlines_matching(pattern: str) -> list[tuple[int, str]]:
    """Return ``(pid, cmdline)`` pairs whose command line contains ``pattern``.

    On Windows, ``pattern=""`` returns the cached full process list so callers
    can filter multiple needles without re-forking PowerShell CIM.
    """
    if not pattern:
        if os.name == "nt":
            return _win_cmdlines_matching("")
        return []
    if os.name == "nt":
        return _win_cmdlines_matching(pattern)
    found = _proc_cmdlines_matching(pattern)
    if found:
        return found
    return _pgrep_cmdlines(pattern)


def pids_matching(pattern: str) -> list[int]:
    """Return PIDs whose command line contains ``pattern``.

    POSIX: prefer ``/proc`` walk, then ``pgrep -f --``. Windows: WMIC/CIM.
    Business logic must call this instead of shelling pgrep/pkill.
    """
    return [pid for pid, _cmd in cmdlines_matching(pattern)]


def _proc_cmdlines_matching(pattern: str) -> list[tuple[int, str]]:
    proc = Path("/proc")
    if not proc.is_dir():
        return []
    found: list[tuple[int, str]] = []
    try:
        entries = list(proc.iterdir())
    except OSError:
        return []
    for entry in entries:
        name = entry.name
        if not name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        cmd = raw.replace(b"\x00", b" ").decode("utf-8", errors="replace")
        if pattern in cmd:
            found.append((int(name), cmd))
    return found


def _pgrep_cmdlines(pattern: str) -> list[tuple[int, str]]:
    pgrep = Path("/usr/bin/pgrep")
    exe = str(pgrep) if pgrep.is_file() else "pgrep"
    try:
        out = subprocess.check_output(
            [exe, "-lf", "--", pattern],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return []
    found: list[tuple[int, str]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if not parts[0].isdigit():
            continue
        found.append((int(parts[0]), parts[1] if len(parts) > 1 else ""))
    return found


def _parse_wmic_cmdlines(text: str, pattern: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    current_cmd = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("CommandLine="):
            current_cmd = line.split("=", 1)[1]
        elif line.startswith("ProcessId="):
            pid_s = line.split("=", 1)[1].strip()
            if pid_s.isdigit() and pattern in current_cmd:
                found.append((int(pid_s), current_cmd))
            current_cmd = ""
    return found


def _parse_cim_cmdlines(text: str, pattern: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        sep = "\t" if "\t" in line else ("|" if "|" in line else "")
        if not sep:
            continue
        pid_s, cmd = line.split(sep, 1)
        if pid_s.isdigit() and pattern in cmd:
            found.append((int(pid_s), cmd))
    return found


def _win_cim_cmdlines(pattern: str) -> list[tuple[int, str]]:
    # [char]9 = tab. Single-quoted '{0}`t{1}' is literal backtick-t on Windows.
    ps = (
        "Get-CimInstance Win32_Process | "
        "ForEach-Object { if ($_.CommandLine) { '{0}{1}{2}' -f $_.ProcessId, [char]9, $_.CommandLine } }"
    )
    try:
        out = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-Command", ps],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        OSError,
        subprocess.TimeoutExpired,
    ):
        return []
    return _parse_cim_cmdlines(out, pattern)


# Short-lived snapshot so fill-hold's 5 pattern scans do not each fork
# PowerShell Get-CimInstance (~1s/call on Windows prod).
_win_proc_cache_lock = __import__("threading").Lock()
_win_proc_cache_at = 0.0
_win_proc_cache: list[tuple[int, str]] | None = None
_WIN_PROC_CACHE_S = 2.5
_win_prefer_cim = False


def _win_fetch_all_cmdlines() -> list[tuple[int, str]]:
    """One full process cmdline list (WMIC or CIM)."""
    global _win_prefer_cim
    if not _win_prefer_cim:
        try:
            out = subprocess.check_output(
                ["wmic", "process", "get", "ProcessId,CommandLine", "/FORMAT:LIST"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
            # Empty pattern → keep every row with a command line.
            found = _parse_wmic_cmdlines(out, "")
            if found:
                return found
        except FileNotFoundError:
            _win_prefer_cim = True
        except (
            subprocess.CalledProcessError,
            OSError,
            subprocess.TimeoutExpired,
        ):
            pass
    return _win_cim_cmdlines("")


def _win_process_cmdlines() -> list[tuple[int, str]]:
    """Cached Windows process cmdlines for process-scan bursts."""
    global _win_proc_cache_at, _win_proc_cache
    now = __import__("time").monotonic()
    with _win_proc_cache_lock:
        if _win_proc_cache is not None and (now - _win_proc_cache_at) < _WIN_PROC_CACHE_S:
            return _win_proc_cache
    rows = _win_fetch_all_cmdlines()
    with _win_proc_cache_lock:
        _win_proc_cache = rows
        _win_proc_cache_at = __import__("time").monotonic()
        return _win_proc_cache


def _win_cmdlines_matching(pattern: str) -> list[tuple[int, str]]:
    if not pattern:
        return list(_win_process_cmdlines())
    return [(pid, cmd) for pid, cmd in _win_process_cmdlines() if pattern in cmd]


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    try:
        port_i = int(port)
    except (TypeError, ValueError):
        return False
    if port_i <= 0:
        return False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.4)
            return sock.connect_ex((host, port_i)) == 0
    except OSError:
        return False


def cdp_reachable(url: str | None = None, timeout_s: float = 1.5) -> bool:
    """True if Chrome DevTools HTTP endpoint answers. Never kills Chrome."""
    target = (url or "").strip() or _default_cdp_url()
    if not target.startswith("http"):
        target = f"http://{target}"
    target = target.rstrip("/")
    probe = target + "/json/version"
    try:
        req = urllib.request.Request(probe, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= int(resp.status) < 300
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _default_cdp_url() -> str:
    env = (
        os.environ.get("JOB_HUNTER_LINKEDIN_RESOLVE_CDP_URL")
        or os.environ.get("JOBHUNTER_LINKEDIN_CDP_URL")
        or ""
    ).strip()
    if env:
        return env
    raw = (os.environ.get("JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT") or "18801").strip()
    try:
        port = int(raw)
    except ValueError:
        port = 18801
    return f"http://127.0.0.1:{port}"


# Keep sys imported for Windows exe detection in tests.
_ = sys
