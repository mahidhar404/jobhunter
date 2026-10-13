"""Process-lifetime singleton for one continuous_poll per install / jobs.db.

The per-tick flock on ``logs/continuous_poll_state.json.lock`` only serializes
state RMW. It does not stop a second poll process (or Recover/supervisor spawn)
from running. This module holds an exclusive lock for the life of the poll
process.

Checked:
  * at ``scripts/continuous_poll.py`` entry (second instance exits 0)
  * before supervisor / Recover spawn (skip if a live holder exists)

Stale pid/lock from a dead process is reclaimable: flock and the optional
Windows named mutex are released on process exit.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any

from jobhunter.platform.lock import LOCK_UN, _ensure_lock_byte, flock, try_flock
from jobhunter.platform.paths import jobs_db_path, logs_dir
from jobhunter.platform.process import cmdlines_matching, pid_alive

LOCK_FILENAME = "continuous_poll.lock"
PID_FILENAME = "continuous_poll.pid"
# Dashboard / bash helper pid. NativeStart does not rewrite it, so a dead
# PID here makes health checks that trust the file report poll down.
SUPERVISED_PID_FILENAME = "continuous_poll_supervised.pid"
# Pre-NativeStart leftover. Nothing current writes or health-reads this file.
LEGACY_PID_FILENAME = "continuous_poll_pid.txt"
POLL_CMDLINE_MARKERS = (
    "scripts/continuous_poll.py",
    "scripts\\continuous_poll.py",
)
_TEST_CMDLINE_NEEDLES = (
    "test_continuous_poll",
    "test_poll_singleton",
)

_held: "PollSingleton | None" = None
_atexit_registered = False


class PollSingleton:
    """Owned exclusive poll lock. ``release()`` is idempotent."""

    def __init__(
        self,
        fh: IO,
        lock_path: Path,
        pid_path: Path,
        *,
        mutex_handle: int | None = None,
    ) -> None:
        self._fh: IO | None = fh
        self.lock_path = lock_path
        self.pid_path = pid_path
        self.supervised_pid_path = lock_path.parent.parent / SUPERVISED_PID_FILENAME
        self._mutex_handle = mutex_handle
        self.pid = os.getpid()
        self._released = False

    def release(self) -> None:
        global _held
        if self._released:
            return
        self._released = True
        if _held is self:
            _held = None
        if self._fh is not None:
            try:
                flock(self._fh, LOCK_UN)
            except OSError:
                pass
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
        _release_win_mutex(self._mutex_handle)
        self._mutex_handle = None
        try:
            if self.pid_path.is_file():
                raw = self.pid_path.read_text(encoding="utf-8").strip()
                if raw.split()[0] == str(self.pid):
                    self.pid_path.unlink()
        except (OSError, ValueError, IndexError):
            pass
        _clear_supervised_pidfile_if_self(self.supervised_pid_path, self.pid)

    def __enter__(self) -> "PollSingleton":
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def poll_lock_paths(
    logs: Path | None = None,
    jobs_db: Path | None = None,
) -> tuple[Path, Path]:
    """Return ``(lock_path, pid_path)`` under ``logs/run_locks``."""
    del jobs_db  # identity is recorded inside the lock payload / mutex name
    base = Path(logs) if logs is not None else logs_dir()
    d = base / "run_locks"
    d.mkdir(parents=True, exist_ok=True)
    return d / LOCK_FILENAME, d / PID_FILENAME


def mutex_name(jobs_db: Path | None = None) -> str:
    """Windows named-mutex name scoped to the resolved jobs.db path."""
    db = Path(jobs_db) if jobs_db is not None else jobs_db_path()
    try:
        key = str(db.resolve())
    except OSError:
        key = str(db)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return f"Local\\JobHunterContinuousPoll-{digest}"


def _self_pids() -> set[int]:
    pids = {int(os.getpid())}
    try:
        ppid = int(os.getppid())
    except (OSError, TypeError, ValueError):
        ppid = 0
    if ppid > 0:
        pids.add(ppid)
    return pids


def _read_pid_file(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    if not raw:
        return None
    if raw[:1] == "{":
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            try:
                pid = int(data.get("pid") or 0)
            except (TypeError, ValueError):
                pid = 0
            return pid if pid > 0 else None
    try:
        return int(raw.split()[0])
    except (ValueError, IndexError):
        return None


def _is_poll_cmdline(cmd: str) -> bool:
    if not cmd:
        return False
    if any(needle in cmd for needle in _TEST_CMDLINE_NEEDLES):
        return False
    # Match an argv token, not a bash -c blob that merely mentions the path.
    parts = cmd.replace("\\", "/").split()
    return any(
        part.endswith("scripts/continuous_poll.py")
        or part.endswith("/continuous_poll.py")
        for part in parts
    )


def supervised_pid_path(logs: Path | None = None) -> Path:
    base = Path(logs) if logs is not None else logs_dir()
    return base / SUPERVISED_PID_FILENAME


def refresh_stale_supervised_pidfile(
    logs: Path | None = None,
    pid: int | None = None,
) -> bool:
    """Write ``logs/continuous_poll_supervised.pid`` when it is missing or dead.

    A different live PID is left alone so a real supervisor owner is not
    overwritten. Returns True when this process wrote the file.
    """
    path = supervised_pid_path(logs)
    me = int(pid if pid is not None else os.getpid())
    existing = _read_pid_file(path)
    if existing and existing != me and pid_alive(existing):
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{me}\n", encoding="utf-8")
    except OSError:
        return False
    return True


def _clear_supervised_pidfile_if_self(path: Path, pid: int) -> None:
    try:
        if not path.is_file():
            return
        existing = _read_pid_file(path)
        if existing == int(pid):
            path.unlink()
    except OSError:
        pass


def clear_stale_legacy_poll_pidfile(logs: Path | None = None) -> bool:
    """Remove leftover ``logs/continuous_poll_pid.txt`` when its PID is dead.

    Current health uses ``continuous_poll_supervised.pid`` and
    ``run_locks/continuous_poll.pid``. The Sept-era ``_pid.txt`` is not
    written anymore; a dead PID there makes operators think poll is wedged.
    """
    base = Path(logs) if logs is not None else logs_dir()
    path = base / LEGACY_PID_FILENAME
    if not path.is_file():
        return False
    pid = _read_pid_file(path)
    if pid and pid_alive(pid):
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


def find_live_poll_pids() -> list[int]:
    """PIDs whose cmdline is a real ``scripts/continuous_poll.py`` (not tests)."""
    mine = _self_pids()
    found: list[int] = []
    seen: set[int] = set()
    for marker in POLL_CMDLINE_MARKERS:
        for pid, cmd in cmdlines_matching(marker):
            if pid in seen or pid in mine:
                continue
            if not _is_poll_cmdline(cmd or ""):
                continue
            if not pid_alive(pid):
                continue
            seen.add(pid)
            found.append(pid)
    return found


def _try_win_mutex(jobs_db: Path | None = None) -> int | None | bool:
    """Acquire a Windows named mutex.

    Returns:
      * ``int`` handle on success
      * ``False`` if another process already owns it
      * ``None`` on POSIX / if mutex APIs are unavailable
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None
    name = mutex_name(jobs_db)
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    kernel32.CreateMutexW.argtypes = [
        wintypes.LPVOID,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, True, name)
    if not handle:
        return None
    last = int(kernel32.GetLastError() or 0)
    # ERROR_ALREADY_EXISTS = 183
    if last == 183:
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass
        return False
    return int(handle)


def _release_win_mutex(handle: int | None) -> None:
    if not handle or os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel32.ReleaseMutex(int(handle))
        kernel32.CloseHandle(int(handle))
    except Exception:
        pass


def _probe_flock_free(lock_path: Path) -> bool:
    """True when nobody holds the process-lifetime flock (stale file is free)."""
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.touch(exist_ok=True)
        with open(lock_path, "r+") as fh:
            _ensure_lock_byte(fh)
            if try_flock(fh, exclusive=True):
                try:
                    flock(fh, LOCK_UN)
                except OSError:
                    pass
                return True
            return False
    except OSError:
        return False


def live_poll_holder(
    logs: Path | None = None,
    jobs_db: Path | None = None,
    *,
    scan_processes: bool = True,
) -> int | None:
    """PID of a live poll singleton holder, or ``None`` if the slot is free.

    Prefers the flock/pidfile. When ``scan_processes`` is true, also walks
    cmdlines so a pre-upgrade orphan (no new lock) still blocks a Recover
    or supervisor spawn. Dashboard status should pass ``scan_processes=False``
    — it already has its own orphan probe and must not CIM-scan every poll.
    """
    if _held is not None:
        return int(_held.pid)
    lock_path, pid_path = poll_lock_paths(logs, jobs_db)
    file_pid = _read_pid_file(pid_path) or _read_pid_file(lock_path)
    flock_free = _probe_flock_free(lock_path)
    mine = _self_pids()
    if not flock_free:
        if file_pid and file_pid not in mine and pid_alive(file_pid):
            return file_pid
        if scan_processes:
            scanned = find_live_poll_pids()
            if scanned:
                return scanned[0]
        if file_pid and file_pid not in mine:
            return file_pid
        # Flock probe said busy but no live holder — reclaimable
        # stale lock (never return sentinel -1; that blocked spawn).
        return None
    if scan_processes:
        scanned = find_live_poll_pids()
        if scanned:
            return scanned[0]
    if file_pid and file_pid not in mine and pid_alive(file_pid):
        # Pidfile leftover whose flock is gone: treat as stale unless the
        # process cmdline is actually continuous_poll (covered by scan).
        return None
    return None


def acquire_poll_singleton(
    logs: Path | None = None,
    jobs_db: Path | None = None,
) -> PollSingleton | None:
    """Take the process-lifetime lock. ``None`` if another live instance holds it."""
    global _held, _atexit_registered
    if _held is not None:
        return _held

    try:
        clear_stale_legacy_poll_pidfile(logs)
    except Exception:
        pass

    orphans = find_live_poll_pids()
    if orphans:
        return None

    mutex = _try_win_mutex(jobs_db)
    if mutex is False:
        return None

    lock_path, pid_path = poll_lock_paths(logs, jobs_db)
    try:
        lock_path.touch(exist_ok=True)
        fh = open(lock_path, "r+")
    except OSError:
        _release_win_mutex(mutex if isinstance(mutex, int) else None)
        return None
    _ensure_lock_byte(fh)
    if not try_flock(fh, exclusive=True):
        try:
            fh.close()
        except OSError:
            pass
        _release_win_mutex(mutex if isinstance(mutex, int) else None)
        return None

    db = Path(jobs_db) if jobs_db is not None else jobs_db_path()
    payload: dict[str, Any] = {
        "pid": os.getpid(),
        "jobs_db": str(db),
        "acquired_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        fh.seek(0)
        fh.write(json.dumps(payload, indent=2) + "\n")
        fh.truncate()
        fh.flush()
    except OSError:
        pass
    try:
        pid_path.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    except OSError:
        pass
    try:
        refresh_stale_supervised_pidfile(logs)
    except Exception:
        pass

    held = PollSingleton(
        fh,
        lock_path,
        pid_path,
        mutex_handle=mutex if isinstance(mutex, int) else None,
    )
    _held = held
    if not _atexit_registered:
        atexit.register(_release_held_atexit)
        _atexit_registered = True
    return held


def _release_held_atexit() -> None:
    if _held is not None:
        _held.release()


def reset_for_tests() -> None:
    """Drop in-process holder state (unit tests only)."""
    global _held
    if _held is not None:
        _held.release()
    _held = None


# Keep sys imported for Windows detection in tests.
_ = sys
