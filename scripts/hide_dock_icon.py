#!/usr/bin/env python3
"""Hide a macOS process from the Dock (UIElement transform).

Used by dashboard/launch_dashboard.sh after the OmniDex UI Chrome-for-Testing
main process starts so only the Desktop OmniDex applet shows in the Dock.

Does not affect fill / PartyRock CfT unless their PID is passed explicitly.
"""
from __future__ import annotations

import argparse
import ctypes
import sys
from ctypes import Structure, c_int, c_uint, byref

kProcessTransformToUIElementApplication = 4


class ProcessSerialNumber(Structure):
    _fields_ = [("highLongOfPSN", c_uint), ("lowLongOfPSN", c_uint)]


def _application_services():
    lib = ctypes.CDLL(
        "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
    )
    get_psn = lib.GetProcessForPID
    get_psn.argtypes = [c_int, ctypes.POINTER(ProcessSerialNumber)]
    get_psn.restype = c_int
    transform = lib.TransformProcessType
    transform.argtypes = [ctypes.POINTER(ProcessSerialNumber), c_int]
    transform.restype = c_int
    return get_psn, transform


def hide_pid_from_dock(pid: int) -> bool:
    """Return True when the PID was transformed to a UIElement (no Dock tile)."""
    if pid <= 0:
        return False
    if sys.platform != "darwin":
        return False
    get_psn, transform = _application_services()
    psn = ProcessSerialNumber()
    if get_psn(pid, byref(psn)) != 0:
        return False
    return transform(byref(psn), kProcessTransformToUIElementApplication) == 0


def hide_pid_from_dock_with_retry(
    pid: int,
    *,
    attempts: int = 12,
    delay_s: float = 0.15,
) -> bool:
    """Retry TransformProcessType until CfT main PID is stable (best-effort belt)."""
    import time

    if attempts < 1:
        attempts = 1
    for attempt in range(1, attempts + 1):
        if hide_pid_from_dock(pid):
            return True
        if attempt < attempts:
            time.sleep(delay_s)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True, help="Process ID to hide")
    parser.add_argument(
        "--retry",
        action="store_true",
        help="Retry TransformProcessType until success or attempts exhausted",
    )
    parser.add_argument(
        "--attempts",
        type=int,
        default=12,
        help="Max attempts when --retry (default: 12)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.15,
        help="Seconds between retries (default: 0.15)",
    )
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        print("hide_dock_icon: non-Darwin — no-op", file=sys.stderr)
        return 0
    ok = (
        hide_pid_from_dock_with_retry(
            args.pid, attempts=args.attempts, delay_s=args.delay
        )
        if args.retry
        else hide_pid_from_dock(args.pid)
    )
    if not ok:
        print(f"hide_dock_icon: failed for pid={args.pid}", file=sys.stderr)
        return 1
    print(f"hide_dock_icon: pid={args.pid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
