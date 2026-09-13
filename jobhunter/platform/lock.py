"""Portable advisory file locks (fcntl on POSIX, msvcrt on Windows).

Callers must not ``import fcntl``. Windows import of this module never raises.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Iterator

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8

_IS_WINDOWS = os.name == "nt"


class LockBusy(OSError):
    """Non-blocking lock could not be acquired."""


def _posix_flock(fileobj: IO, flags: int) -> None:
    import fcntl as _fcntl

    flock_flags = 0
    if flags & LOCK_UN:
        flock_flags = _fcntl.LOCK_UN
    elif flags & LOCK_EX:
        flock_flags = _fcntl.LOCK_EX
    elif flags & LOCK_SH:
        flock_flags = _fcntl.LOCK_SH
    if flags & LOCK_NB:
        flock_flags |= _fcntl.LOCK_NB
    _fcntl.flock(fileobj.fileno(), flock_flags)


def _win_flock(fileobj: IO, flags: int) -> None:
    import msvcrt

    fd = fileobj.fileno()
    # msvcrt locks a byte range; lock one byte at start of file.
    if flags & LOCK_UN:
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        return
    _ensure_lock_byte(fileobj)
    mode = msvcrt.LK_NBLCK if (flags & LOCK_NB) else msvcrt.LK_LOCK
    try:
        msvcrt.locking(fd, mode, 1)
    except OSError as e:
        if flags & LOCK_NB:
            raise LockBusy(str(e)) from e
        raise


def _ensure_lock_byte(fileobj: IO) -> None:
    """msvcrt.locking needs a byte to lock; empty files do not serialize."""
    fileobj.seek(0, 2)
    if fileobj.tell() < 1:
        fileobj.write("0")
        fileobj.flush()
    fileobj.seek(0)


def flock(fileobj: IO, flags: int) -> None:
    """Lock or unlock ``fileobj`` (fcntl-compatible flags)."""
    if _IS_WINDOWS:
        _win_flock(fileobj, flags)
        return
    _posix_flock(fileobj, flags)


def try_flock(fileobj: IO, exclusive: bool = True) -> bool:
    """Non-blocking exclusive/shared lock. False if busy."""
    flags = (LOCK_EX if exclusive else LOCK_SH) | LOCK_NB
    try:
        flock(fileobj, flags)
        return True
    except (LockBusy, OSError, BlockingIOError):
        return False


@contextmanager
def locked_file(
    path: Path | str,
    *,
    exclusive: bool = True,
    blocking: bool = True,
) -> Iterator[IO]:
    """Open ``path`` and hold an advisory lock for the block."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch(exist_ok=True)
    fh = open(p, "r+")
    _ensure_lock_byte(fh)
    flags = LOCK_EX if exclusive else LOCK_SH
    if not blocking:
        flags |= LOCK_NB
    try:
        try:
            flock(fh, flags)
        except (LockBusy, OSError, BlockingIOError):
            fh.close()
            raise LockBusy(f"lock busy: {p}")
        yield fh
    finally:
        try:
            flock(fh, LOCK_UN)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass


def singleton_lock_path(name: str, directory: Path | None = None) -> Path:
    from jobhunter.platform.paths import logs_dir

    d = directory or (logs_dir() / "run_locks")
    d.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name) or "lock"
    return d / f"{safe}.lock"


# Silence unused-import lint on sys (kept for Windows detection tests).
_ = sys
