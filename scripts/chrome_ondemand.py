"""On-demand PartyRock (:18800) and LinkedIn resolve (:18801) Chromes.

Start via the existing open_*.ps1 scripts with ``-NoSchTask``. Close only that
profile's processes when idle. Never ``taskkill chrome.exe`` unfiltered, never
wipe a user-data-dir.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

_STATE_NAME = "chrome_ondemand.json"
_DEFAULT_IDLE_S = 180.0
PARTYROCK = "partyrock"
LINKEDIN = "linkedin"
_ROLES = (PARTYROCK, LINKEDIN)
_STATE_THREAD_LOCK = threading.Lock()


def _state_path() -> Path:
    try:
        from jobhunter.platform.paths import logs_dir

        return logs_dir() / _STATE_NAME
    except Exception:
        return ROOT / "logs" / _STATE_NAME


def idle_s(role: str = PARTYROCK) -> float:
    env_key = (
        "JOBHUNTER_PARTYROCK_IDLE_S"
        if role == PARTYROCK
        else "JOBHUNTER_LINKEDIN_IDLE_S"
    )
    raw = (os.environ.get(env_key) or os.environ.get("JOBHUNTER_CHROME_IDLE_S") or "").strip()
    try:
        v = float(raw) if raw else _DEFAULT_IDLE_S
    except ValueError:
        v = _DEFAULT_IDLE_S
    return max(30.0, v)


def _read_state() -> dict[str, Any]:
    path = _state_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(data: dict[str, Any]) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


@contextmanager
def _locked_state():
    """Serialize in-flight RMW so concurrent tailor/resolve cannot drop the count."""
    path = _state_path().with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    with _STATE_THREAD_LOCK:
        fh = open(path, "a+", encoding="utf-8")
        try:
            try:
                from jobhunter.platform.lock import LOCK_EX, LOCK_UN, _ensure_lock_byte, flock

                _ensure_lock_byte(fh)
                flock(fh, LOCK_EX)
            except Exception:
                flock = None  # type: ignore[assignment]
                LOCK_UN = None  # type: ignore[assignment]
            try:
                yield
            finally:
                if flock is not None and LOCK_UN is not None:
                    try:
                        flock(fh, LOCK_UN)
                    except Exception:
                        pass
        finally:
            fh.close()


def mark_used(role: str) -> None:
    if role not in _ROLES:
        return
    with _locked_state():
        data = _read_state()
        data[f"{role}_used_at"] = time.time()
        _write_state(data)


def last_used_at(role: str) -> float | None:
    data = _read_state()
    raw = data.get(f"{role}_used_at")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def in_flight(role: str) -> int:
    if role not in _ROLES:
        return 0
    data = _read_state()
    try:
        return max(0, int(data.get(f"{role}_in_flight") or 0))
    except (TypeError, ValueError):
        return 0


def role_begin(role: str) -> None:
    """Mark dedicated Chrome in use (tailor / LinkedIn resolve)."""
    if role not in _ROLES:
        return
    with _locked_state():
        data = _read_state()
        try:
            n = max(0, int(data.get(f"{role}_in_flight") or 0))
        except (TypeError, ValueError):
            n = 0
        data[f"{role}_in_flight"] = n + 1
        data[f"{role}_used_at"] = time.time()
        _write_state(data)


def role_end(role: str, *, close: bool = True) -> dict[str, Any]:
    """Drop in-flight count; optionally close that profile when last holder exits.

    ``close=False`` keeps ``used_at`` so the idle closer (default ~3 min)
    can shut that profile later. Never ``taskkill`` all ``chrome.exe``.
    """
    if role not in _ROLES:
        return {"ok": False, "error": f"unknown role {role}"}
    with _locked_state():
        data = _read_state()
        try:
            n = max(0, int(data.get(f"{role}_in_flight") or 0) - 1)
        except (TypeError, ValueError):
            n = 0
        data[f"{role}_in_flight"] = n
        if n == 0:
            if close:
                data.pop(f"{role}_used_at", None)
            else:
                data[f"{role}_used_at"] = time.time()
        _write_state(data)
    if close and n == 0:
        return stop_role(role)
    return {"ok": True, "role": role, "in_flight": n, "skipped": "still_busy" if n else "no_close"}


def is_idle(role: str, *, now: float | None = None) -> bool:
    if in_flight(role) > 0:
        return False
    ts = last_used_at(role)
    if ts is None:
        return True
    when = time.time() if now is None else float(now)
    return (when - ts) >= idle_s(role)


def cdp_listener_pids(port: int) -> list[int]:
    """PID(s) listening on a dedicated CDP port — cmdline scans often miss Chrome."""
    want = int(port)
    if want <= 0:
        return []
    found: list[int] = []
    try:
        import psutil  # type: ignore[import-untyped]

        for conn in psutil.net_connections(kind="inet"):
            try:
                if conn.status != psutil.CONN_LISTEN:
                    continue
                laddr = conn.laddr
                if not laddr or int(getattr(laddr, "port", 0) or 0) != want:
                    continue
                if conn.pid:
                    found.append(int(conn.pid))
            except (TypeError, ValueError, AttributeError):
                continue
    except Exception:
        pass
    if found:
        return sorted(set(found))
    if sys.platform != "win32":
        return []
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"(Get-NetTCPConnection -LocalPort {want} -State Listen "
                "-ErrorAction SilentlyContinue).OwningProcess",
            ],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    for tok in (proc.stdout or "").split():
        if tok.isdigit():
            found.append(int(tok))
    return sorted(set(found))


def _role_cdp_port(role: str) -> int:
    if role == PARTYROCK:
        try:
            from chrome_for_testing import OPENCLAW_CDP_PORT

            return int(OPENCLAW_CDP_PORT)
        except Exception:
            return 18800
    try:
        from linkedin_resolve_profile import linkedin_resolve_cdp_port

        return int(linkedin_resolve_cdp_port())
    except Exception:
        return 18801


def partyrock_markers() -> tuple[str, ...]:
    try:
        from chrome_for_testing import OPENCLAW_CDP_PORT, partyrock_user_data_dir

        ud = str(partyrock_user_data_dir())
        port = str(OPENCLAW_CDP_PORT)
    except Exception:
        ud = r"JobHunter\ChromePartyRock"
        port = "18800"
    return (
        "ChromePartyRock",
        r"JobHunter\ChromePartyRock",
        "JobHunter/ChromePartyRock",
        f"--user-data-dir={ud}",
        f'--user-data-dir="{ud}"',
        f"--remote-debugging-port={port}",
    )


def linkedin_markers() -> tuple[str, ...]:
    try:
        from linkedin_resolve_profile import (
            linkedin_resolve_cdp_port,
            linkedin_resolve_profile_dir,
        )

        ud = str(linkedin_resolve_profile_dir())
        port = str(linkedin_resolve_cdp_port())
    except Exception:
        ud = r"JobHunter\ChromeLinkedInResolve"
        port = "18801"
    return (
        "ChromeLinkedInResolve",
        r"JobHunter\ChromeLinkedInResolve",
        "JobHunter/ChromeLinkedInResolve",
        f"--user-data-dir={ud}",
        f'--user-data-dir="{ud}"',
        f"--remote-debugging-port={port}",
    )


def _cmd_matches(cmd: str, markers: tuple[str, ...]) -> bool:
    if not cmd:
        return False
    low = cmd.replace("/", "\\")
    for m in markers:
        if m and (m in cmd or m.replace("/", "\\") in low):
            return True
    return False


def pids_for_role(role: str, *, fresh: bool = True) -> list[int]:
    """PIDs for one dedicated profile only. Never every chrome.exe."""
    markers = partyrock_markers() if role == PARTYROCK else linkedin_markers()
    out: list[int] = []
    try:
        from jobhunter.platform.process import process_snapshot

        rows = process_snapshot(fresh=fresh)
    except Exception:
        rows = []
    for pid, cmd in rows:
        if _cmd_matches(cmd, markers):
            out.append(int(pid))
    # Snapshot/psutil often omit Chrome command lines (access denied). The
    # process bound to :18800 / :18801 is still that dedicated profile.
    out.extend(cdp_listener_pids(_role_cdp_port(role)))
    return sorted(set(out))


def stop_role(role: str) -> dict[str, Any]:
    """Close one dedicated Chrome profile. Never wipes user-data-dir."""
    if role not in _ROLES:
        return {"ok": False, "error": f"unknown role {role}", "killed": []}
    pids = pids_for_role(role, fresh=True)
    killed: list[int] = []
    if pids:
        try:
            from jobhunter.platform.spawn import terminate_pid
        except ImportError:
            def terminate_pid(pid: int, *, graceful_s: float = 1.5) -> bool:  # noqa: ARG001
                if pid <= 0:
                    return False
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(pid), "/T"],
                        capture_output=True,
                        timeout=8,
                    )
                    return True
                except (OSError, subprocess.TimeoutExpired):
                    return False

        try:
            for pid in pids:
                if terminate_pid(pid, graceful_s=1.5):
                    killed.append(pid)
        except Exception as e:
            return {"ok": False, "error": str(e)[:200], "killed": killed, "role": role}
    try:
        from jobhunter.platform.process import invalidate_process_snapshot

        invalidate_process_snapshot()
    except Exception:
        pass
    return {"ok": True, "role": role, "killed": killed, "wiped": False}


def close_if_idle(role: str, *, now: float | None = None) -> dict[str, Any]:
    if role == LINKEDIN:
        try:
            from jobhunter.desktop_chrome import linkedin_keep_open

            if linkedin_keep_open():
                return {"ok": True, "role": role, "skipped": "keep_open", "killed": []}
        except Exception:
            pass
    if not is_idle(role, now=now):
        return {"ok": True, "role": role, "skipped": "in_use", "killed": []}
    pids = pids_for_role(role, fresh=True)
    if not pids:
        return {"ok": True, "role": role, "skipped": "already_down", "killed": []}
    return stop_role(role)


def close_idle_dedicated_chromes(*, now: float | None = None) -> dict[str, Any]:
    return {
        PARTYROCK: close_if_idle(PARTYROCK, now=now),
        LINKEDIN: close_if_idle(LINKEDIN, now=now),
    }


def _powershell_exe() -> str:
    if sys.platform == "win32":
        return "powershell.exe"
    return "powershell.exe"


def current_session_id() -> int:
    """Windows session of this process. 0 = services / Recover S4U (invisible)."""
    if sys.platform != "win32":
        return 1
    try:
        import ctypes
        from ctypes import wintypes

        sid = wintypes.DWORD()
        ok = ctypes.windll.kernel32.ProcessIdToSessionId(  # type: ignore[attr-defined]
            wintypes.DWORD(os.getpid()), ctypes.byref(sid)
        )
        if ok:
            return int(sid.value)
    except Exception:
        pass
    return 1


def pid_session_id(pid: int) -> int | None:
    """Windows session for *pid*, or None when unknown."""
    if sys.platform != "win32" or int(pid) <= 0:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        sid = wintypes.DWORD()
        ok = ctypes.windll.kernel32.ProcessIdToSessionId(  # type: ignore[attr-defined]
            wintypes.DWORD(int(pid)), ctypes.byref(sid)
        )
        if ok:
            return int(sid.value)
    except Exception:
        pass
    return None


def role_session_ids(role: str) -> list[int]:
    """Distinct Windows sessions for one dedicated Chrome profile."""
    if role not in _ROLES:
        return []
    found: list[int] = []
    for pid in pids_for_role(role, fresh=True):
        sid = pid_session_id(pid)
        if sid is not None:
            found.append(sid)
    return sorted(set(found))


def linkedin_is_session0_only() -> bool:
    """True when Resolve Chrome exists only in Session 0 (ghost / invisible)."""
    sessions = role_session_ids(LINKEDIN)
    return bool(sessions) and all(sid == 0 for sid in sessions)


def partyrock_is_session0_only() -> bool:
    """True when PartyRock Chrome exists only in Session 0 (ghost / invisible)."""
    sessions = role_session_ids(PARTYROCK)
    return bool(sessions) and all(sid == 0 for sid in sessions)


def linkedin_cdp_up() -> bool:
    try:
        from linkedin_resolve_profile import cdp_port_open, linkedin_resolve_cdp_port

        return bool(cdp_port_open(linkedin_resolve_cdp_port()))
    except Exception:
        return False


def linkedin_needs_relaunch(*, cdp_up: bool | None = None) -> bool:
    """True when drip should start/relaunch headed Resolve Chrome."""
    up = linkedin_cdp_up() if cdp_up is None else bool(cdp_up)
    if linkedin_is_session0_only():
        return True
    return not up


def _run_open_ps1(
    ps1: Path,
    extra: list[str],
    *,
    no_schtask: bool = True,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "ok": False,
        "ps1": str(ps1),
        "via": "noschtask" if no_schtask else "schtasks_it",
        "no_schtask": bool(no_schtask),
    }
    if not ps1.is_file():
        result["error"] = f"missing {ps1}"
        return result
    flags = ["-NoSchTask"] if no_schtask else []
    try:
        from jobhunter.platform.spawn import hidden_child_kwargs, powershell_hidden_prefix

        cmd = [
            *powershell_hidden_prefix(),
            "-File",
            str(ps1),
            *flags,
            *extra,
        ]
        extra_kw = hidden_child_kwargs()
    except Exception:
        cmd = [
            _powershell_exe(),
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps1),
            *flags,
            *extra,
        ]
        extra_kw = {"start_new_session": True}
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **extra_kw,
        )
    except OSError as e:
        result["error"] = str(e)[:300]
        return result
    result["ok"] = True
    result["started"] = True
    return result


def _desktop_chrome_skip(role: str) -> dict[str, Any] | None:
    """Return a no-wait result on the Pi. None when this host may start Chrome."""
    try:
        from jobhunter.desktop_chrome import desktop_chrome_enabled
    except Exception:
        return None
    if desktop_chrome_enabled():
        return None
    return {
        "ok": False,
        "started": False,
        "skipped": "desktop_only",
        "reason": "desktop_only",
        "role": role,
    }


def start_partyrock_noschtask(*, url: str | None = None) -> dict[str, Any]:
    """Start or reuse PartyRock Chrome on the interactive desktop.

    Session 0 ghost (CDP up but invisible): stop only this profile, then
    relaunch. A Session 0 caller cannot use ``-NoSchTask`` (that Popen is
    invisible) — schtasks ``/IT`` instead. Session 1 + ``:18800`` already
    up: reuse. Never starts LinkedIn. Never ``taskkill`` all ``chrome.exe``.
    The Pi does not start or wait: the row stays queued for a desktop.
    """
    skipped = _desktop_chrome_skip(PARTYROCK)
    if skipped is not None:
        return skipped
    try:
        from chrome_for_testing import cdp_port_open, open_partyrock_windows_ps1
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}

    cdp_up = bool(cdp_port_open())
    session0_only = False
    try:
        session0_only = partyrock_is_session0_only()
    except Exception:
        session0_only = False
    caller_sid = current_session_id()

    if cdp_up and not session0_only:
        mark_used(PARTYROCK)
        return {
            "ok": True,
            "via": "already_running",
            "started": False,
            "session0_only": False,
            "caller_session": caller_sid,
        }

    stopped = None
    if session0_only:
        stopped = stop_role(PARTYROCK)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and cdp_port_open():
            time.sleep(0.2)

    extra = ["-NoWait"]
    if url:
        extra.extend(["-Url", url])
    # Session 0 caller: schtasks /IT. Session 1: direct Start-Process.
    no_schtask = caller_sid != 0
    try:
        out = _run_open_ps1(
            open_partyrock_windows_ps1(), extra, no_schtask=no_schtask
        )
    except Exception as e:
        return {"ok": False, "error": str(e)[:300]}
    if session0_only:
        out["stopped_session0"] = True
        out["session0_killed"] = (
            stopped.get("killed") if isinstance(stopped, dict) else []
        )
    if out.get("ok"):
        mark_used(PARTYROCK)
    out["session0_only"] = session0_only
    out["caller_session"] = caller_sid
    return out


PARTYROCK_SCHTASK = "JobHunterPartyRockChrome"
LINKEDIN_SCHTASK = "JobHunterLinkedInLogin"


def disable_watchdog_scheduled_tasks() -> dict[str, Any]:
    """Disable timer schtasks that relaunch idle PartyRock / LinkedIn Chromes."""
    out: dict[str, Any] = {"ok": True, "tasks": {}}
    if sys.platform != "win32":
        out["skipped"] = "not_windows"
        return out
    for name in (PARTYROCK_SCHTASK, LINKEDIN_SCHTASK):
        entry: dict[str, Any] = {"name": name}
        try:
            proc = subprocess.run(
                ["schtasks", "/Change", "/TN", name, "/DISABLE"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            entry["disable_rc"] = proc.returncode
            entry["disable_out"] = (proc.stdout or proc.stderr or "").strip()[:400]
        except OSError as e:
            entry["error"] = str(e)[:200]
        try:
            proc_del = subprocess.run(
                ["schtasks", "/Delete", "/TN", name, "/F"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            entry["delete_rc"] = proc_del.returncode
        except OSError as e:
            entry["delete_error"] = str(e)[:200]
        out["tasks"][name] = entry
    return out


def dedicated_chrome_ram_mb() -> dict[str, float]:
    """Sum WorkingSet for PIDs tied to PartyRock / LinkedIn profiles only."""
    totals = {PARTYROCK: 0.0, LINKEDIN: 0.0}
    if sys.platform != "win32":
        return totals
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return totals
    for role in _ROLES:
        for pid in pids_for_role(role, fresh=True):
            try:
                totals[role] += psutil.Process(pid).memory_info().rss / (1024 * 1024)
            except (OSError, psutil.Error):
                pass
    return totals


def _linkedin_open_ps1() -> Path:
    return Path(__file__).resolve().parent / "open_linkedin_windows.ps1"


def start_linkedin_noschtask(*, url: str | None = None) -> dict[str, Any]:
    """Start or reuse headed LinkedIn Resolve Chrome on the interactive desktop.

    Session 0 ghost (CDP up but invisible): stop only this profile, then
    relaunch headed on Session 1. Caller in Session 0 cannot use
    ``-NoSchTask`` (that Popen is invisible) — use schtasks ``/IT`` instead.
    Session 1 + ``:18801`` already up: reuse the existing LinkedIn tab
    (no new window, no ``/json/new``, no PS1). Never starts PartyRock.
    Never ``taskkill`` all ``chrome.exe``.
    The Pi returns immediately — no CDP connect, no 25s wait.
    """
    skipped = _desktop_chrome_skip(LINKEDIN)
    if skipped is not None:
        return skipped
    cdp_up = linkedin_cdp_up()
    session0_only = False
    try:
        session0_only = linkedin_is_session0_only()
    except Exception:
        session0_only = False
    caller_sid = current_session_id()
    ps1 = _linkedin_open_ps1()
    extra: list[str] = []

    if cdp_up and not session0_only:
        mark_used(LINKEDIN)
        # Already Session 1 + :18801 — reuse the existing tab. Do not run
        # the PS1 (it used to /json/new a Feed tab every drip tick).
        try:
            from linkedin_resolve_profile import reuse_linkedin_session_tab

            reuse_linkedin_session_tab(url=url, create_if_missing=False)
        except Exception:
            pass
        return {
            "ok": True,
            "via": "already_running",
            "started": False,
            "session0_only": False,
        }

    if session0_only:
        stopped = stop_role(LINKEDIN)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and linkedin_cdp_up():
            time.sleep(0.2)

    # Session 0 caller: schtasks /IT so Chrome lands on the interactive
    # desktop. Session 1 caller: -NoSchTask (direct Start-Process).
    no_schtask = caller_sid != 0
    out = _run_open_ps1(ps1, extra, no_schtask=no_schtask)
    if session0_only:
        out["stopped_session0"] = True
        out["session0_killed"] = stopped.get("killed") if isinstance(stopped, dict) else []
    if out.get("ok"):
        mark_used(LINKEDIN)
    out["session0_only"] = session0_only
    out["caller_session"] = caller_sid
    return out


def ensure_linkedin_headed(*, wait_s: float = 25.0) -> dict[str, Any]:
    """Start headed Resolve Chrome if needed; wait until CDP is up on Session 1."""
    skipped = _desktop_chrome_skip(LINKEDIN)
    if skipped is not None:
        return skipped
    launched = start_linkedin_noschtask()
    if launched.get("via") == "already_running" and not launched.get("session0_only"):
        return launched
    deadline = time.monotonic() + max(0.0, float(wait_s))
    while time.monotonic() < deadline:
        if linkedin_cdp_up() and not linkedin_is_session0_only():
            launched["ok"] = True
            launched["cdp_ready"] = True
            mark_used(LINKEDIN)
            return launched
        time.sleep(0.25)
    launched["cdp_ready"] = bool(linkedin_cdp_up() and not linkedin_is_session0_only())
    if not launched.get("cdp_ready"):
        launched["ok"] = False
        launched.setdefault("error", "LinkedIn resolve CDP did not come up headed")
    return launched


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="On-demand PartyRock / LinkedIn Chrome helpers")
    parser.add_argument("--disable-schtasks", action="store_true")
    parser.add_argument("--close-idle", action="store_true")
    parser.add_argument("--close-now", action="store_true", help="Close both profiles if idle")
    args = parser.parse_args()
    if args.disable_schtasks:
        print(disable_watchdog_scheduled_tasks())
    if args.close_idle:
        print(close_idle_dedicated_chromes())
    if args.close_now:
        ram_before = dedicated_chrome_ram_mb()
        closed = {
            PARTYROCK: stop_role(PARTYROCK) if in_flight(PARTYROCK) == 0 else {"skipped": "in_flight"},
            LINKEDIN: stop_role(LINKEDIN) if in_flight(LINKEDIN) == 0 else {"skipped": "in_flight"},
        }
        ram_after = dedicated_chrome_ram_mb()
        print({"ram_mb_before": ram_before, "closed": closed, "ram_mb_after": ram_after})
