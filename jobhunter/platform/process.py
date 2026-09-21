"""Portable process / port / CDP probes. pgrep lives here only."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


# Windows CIM without WMIC is multi-second and used to herd under UI polls.
# Keep the PowerShell fallback short; prefer psutil / Toolhelp+NtQuery.
_WIN_CIM_TIMEOUT_S = 1.5
_PROCESS_SNAPSHOT_TTL_S = 15.0

_snap_lock = threading.Lock()
_snap_done = threading.Event()
_snap_fetching = False
_snap_rows: list[tuple[int, str]] | None = None
_snap_at: float | None = None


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
    """True only while the process is still running (exit code STILL_ACTIVE).

    ``OpenProcess`` can succeed after taskkill until the kernel drops the
    object; ``GetExitCodeProcess`` distinguishes that from a live PID.
    """
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, int(pid))
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return int(code.value) == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def invalidate_process_snapshot() -> None:
    """Drop the shared cmdline snapshot (tests / fill start-stop)."""
    global _snap_rows, _snap_at, _snap_fetching
    with _snap_lock:
        _snap_rows = None
        _snap_at = None
        _snap_fetching = False
        _snap_done.set()


def process_snapshot(*, fresh: bool = False) -> list[tuple[int, str]]:
    """One OS process listing, single-flight, reused for ~15s.

    Concurrent callers wait on the in-flight fetch instead of forking
    another PowerShell CIM. Stamp the TTL *after* the scan completes so a
    slow CIM cannot expire the cache before waiters read it.
    """
    global _snap_rows, _snap_at, _snap_fetching, _snap_done
    now = time.monotonic()
    waiter: threading.Event | None = None
    with _snap_lock:
        if (
            not fresh
            and _snap_rows is not None
            and _snap_at is not None
            and (now - _snap_at) < _PROCESS_SNAPSHOT_TTL_S
        ):
            return list(_snap_rows)
        if _snap_fetching:
            waiter = _snap_done
        else:
            _snap_fetching = True
            _snap_done = threading.Event()
    if waiter is not None:
        waiter.wait(timeout=_WIN_CIM_TIMEOUT_S + 1.0)
        with _snap_lock:
            return list(_snap_rows or [])
    rows: list[tuple[int, str]] = []
    try:
        rows = _scan_all_cmdlines()
    finally:
        with _snap_lock:
            _snap_rows = rows
            _snap_at = time.monotonic()
            _snap_fetching = False
            _snap_done.set()
    return list(rows)


def cmdlines_matching(pattern: str, *, fresh: bool = False) -> list[tuple[int, str]]:
    """Return ``(pid, cmdline)`` pairs whose command line contains ``pattern``."""
    if not pattern:
        if os.name == "nt":
            return _win_cmdlines_matching("")
        return []
    return [(pid, cmd) for pid, cmd in process_snapshot(fresh=fresh) if pattern in cmd]


def pids_matching(pattern: str, *, fresh: bool = False) -> list[int]:
    """Return PIDs whose command line contains ``pattern``.

    POSIX: prefer ``/proc`` walk, then ``pgrep -f --``. Windows: psutil /
    Toolhelp, then short-timeout CIM (WMIC is often absent).
    Business logic must call this instead of shelling pgrep/pkill.
    """
    return [pid for pid, _cmd in cmdlines_matching(pattern, fresh=fresh)]


def _scan_all_cmdlines() -> list[tuple[int, str]]:
    if os.name == "nt":
        return _win_scan_all_cmdlines()
    found = _proc_all_cmdlines()
    if found:
        return found
    return _pgrep_all_cmdlines()


def _proc_all_cmdlines() -> list[tuple[int, str]]:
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
        found.append((int(name), cmd))
    return found


def _proc_cmdlines_matching(pattern: str) -> list[tuple[int, str]]:
    return [(pid, cmd) for pid, cmd in _proc_all_cmdlines() if pattern in cmd]


def _pgrep_all_cmdlines() -> list[tuple[int, str]]:
    pgrep = Path("/usr/bin/pgrep")
    exe = str(pgrep) if pgrep.is_file() else "pgrep"
    try:
        out = subprocess.check_output(
            [exe, "-lf", "--", "."],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError, subprocess.TimeoutExpired):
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


def _pgrep_cmdlines(pattern: str) -> list[tuple[int, str]]:
    pgrep = Path("/usr/bin/pgrep")
    exe = str(pgrep) if pgrep.is_file() else "pgrep"
    try:
        out = subprocess.check_output(
            [exe, "-lf", "--", pattern],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, OSError, subprocess.TimeoutExpired):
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
            if pid_s.isdigit() and (not pattern or pattern in current_cmd):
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
        if pid_s.isdigit() and (not pattern or pattern in cmd):
            found.append((int(pid_s), cmd))
    return found


def _psutil_all_cmdlines() -> list[tuple[int, str]] | None:
    try:
        import psutil  # type: ignore[import-not-found]
    except ImportError:
        return None
    rows: list[tuple[int, str]] = []
    try:
        for proc in psutil.process_iter(["pid", "cmdline"]):
            try:
                info = proc.info
                argv = info.get("cmdline") or []
                rows.append((int(info["pid"]), " ".join(str(x) for x in argv)))
            except (psutil.Error, TypeError, ValueError, KeyError):
                continue
    except Exception:
        return None
    return rows


def _win_nt_all_cmdlines() -> list[tuple[int, str]] | None:
    """Enumerate via Toolhelp + NtQueryInformationProcess (no PowerShell)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll", use_last_error=True)

    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ProcessCommandLineInformation = 60
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    class UNICODE_STRING(ctypes.Structure):
        _fields_ = [
            ("Length", wintypes.USHORT),
            ("MaximumLength", wintypes.USHORT),
            ("Buffer", wintypes.LPWSTR),
        ]

    CreateToolhelp32Snapshot = kernel32.CreateToolhelp32Snapshot
    CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    Process32FirstW = kernel32.Process32FirstW
    Process32NextW = kernel32.Process32NextW
    OpenProcess = kernel32.OpenProcess
    OpenProcess.restype = wintypes.HANDLE
    CloseHandle = kernel32.CloseHandle
    NtQueryInformationProcess = ntdll.NtQueryInformationProcess

    snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    rows: list[tuple[int, str]] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not Process32FirstW(snap, ctypes.byref(entry)):
            return None
        while True:
            pid = int(entry.th32ProcessID)
            cmd = _win_nt_cmdline_for_pid(
                pid,
                OpenProcess,
                CloseHandle,
                NtQueryInformationProcess,
                PROCESS_QUERY_LIMITED_INFORMATION,
                ProcessCommandLineInformation,
                UNICODE_STRING,
                ctypes,
                wintypes,
            )
            if not cmd:
                cmd = entry.szExeFile or ""
            rows.append((pid, cmd))
            if not Process32NextW(snap, ctypes.byref(entry)):
                break
    except Exception:
        return None
    finally:
        CloseHandle(snap)
    return rows if rows else None


def _win_nt_cmdline_for_pid(
    pid: int,
    OpenProcess,
    CloseHandle,
    NtQueryInformationProcess,
    access: int,
    info_class: int,
    unicode_string_cls,
    ctypes,
    wintypes,
) -> str:
    if pid <= 0:
        return ""
    handle = OpenProcess(access, False, pid)
    if not handle:
        return ""
    try:
        needed = wintypes.ULONG(0)
        NtQueryInformationProcess(handle, info_class, None, 0, ctypes.byref(needed))
        buflen = int(needed.value) or 4096
        buf = ctypes.create_string_buffer(buflen)
        status = NtQueryInformationProcess(
            handle, info_class, buf, buflen, ctypes.byref(needed)
        )
        if status != 0:
            return ""
        us = unicode_string_cls.from_buffer_copy(buf)
        n_chars = int(us.Length) // 2
        if n_chars <= 0 or not us.Buffer:
            return ""
        return ctypes.wstring_at(us.Buffer, n_chars)
    except Exception:
        return ""
    finally:
        CloseHandle(handle)


def _win_wmic_all_cmdlines() -> list[tuple[int, str]]:
    try:
        out = subprocess.check_output(
            ["wmic", "process", "get", "ProcessId,CommandLine", "/FORMAT:LIST"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_WIN_CIM_TIMEOUT_S,
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        OSError,
        subprocess.TimeoutExpired,
    ):
        return []
    return _parse_wmic_cmdlines(out, "")


def _win_cim_all_cmdlines() -> list[tuple[int, str]]:
    # [char]9 = tab. Single-quoted '{0}`t{1}' is literal backtick-t on Windows.
    ps = (
        "Get-CimInstance Win32_Process | "
        "ForEach-Object { '{0}{1}{2}' -f $_.ProcessId, [char]9, $_.CommandLine }"
    )
    try:
        out = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_WIN_CIM_TIMEOUT_S,
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        OSError,
        subprocess.TimeoutExpired,
    ):
        return []
    return _parse_cim_cmdlines(out, "")


def _win_scan_all_cmdlines() -> list[tuple[int, str]]:
    """Prefer in-process enumeration; CIM is last resort (WMIC often missing)."""
    rows = _psutil_all_cmdlines()
    if rows:
        return rows
    rows = _win_nt_all_cmdlines()
    if rows:
        return rows
    rows = _win_wmic_all_cmdlines()
    if rows:
        return rows
    return _win_cim_all_cmdlines()


def _win_cim_cmdlines(pattern: str) -> list[tuple[int, str]]:
    return [(pid, cmd) for pid, cmd in _win_cim_all_cmdlines() if pattern in cmd]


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
    """Legacy one-shot matcher (tests). Prefer ``cmdlines_matching``."""
    rows = process_snapshot()
    if not pattern:
        return list(rows)
    return [(pid, cmd) for pid, cmd in rows if pattern in cmd]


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
