"""Supervise web + poll + worker. Singleton lock. Restart with backoff."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import IO

from jobhunter.platform.lock import LOCK_EX, LOCK_NB, LOCK_UN, LockBusy, _ensure_lock_byte, flock
from jobhunter.platform.paths import logs_dir, python_bin, repo_root
from jobhunter.platform.process import cmdlines_matching, pid_alive
from jobhunter.platform.spawn import hidden_child_kwargs, terminate_pid
from jobhunter.poll_pref import read_poll_enabled

ROLES = ("web", "poll", "worker")
_BACKOFF = (1.0, 2.0, 5.0, 10.0, 20.0, 30.0)
_STOP = False


def poll_memory_scope_command(
    argv: list[str],
    *,
    platform: str | None = None,
    systemd_run: str | None = None,
) -> list[str]:
    """Wrap the poll process in its own systemd scope when that is possible.

    Web, poll, and worker share ``jobhunter-prod.service``. A fat merge in
    that cgroup can get the dashboard killed with it. ``MemoryHigh`` makes
    the kernel reclaim poll first; ``MemoryMax`` kills only the poll scope.
    The supervisor still owns start/stop — this is not a second unit.

    Skipped on macOS, when ``systemd-run`` is missing, and when
    ``JOBHUNTER_POLL_MEMORY_SCOPE=0``.
    """
    plat = platform if platform is not None else sys.platform
    if plat != "linux":
        return list(argv)
    raw = (os.environ.get("JOBHUNTER_POLL_MEMORY_SCOPE") or "1").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return list(argv)
    binary = systemd_run if systemd_run is not None else shutil.which("systemd-run")
    if not binary:
        return list(argv)
    high = (os.environ.get("JOBHUNTER_POLL_MEMORY_HIGH") or "2560M").strip() or "2560M"
    maximum = (os.environ.get("JOBHUNTER_POLL_MEMORY_MAX") or "4096M").strip() or "4096M"
    return [
        binary,
        "--user",
        "--scope",
        "--collect",
        "--quiet",
        "--unit=jobhunter-poll-mem",
        f"--property=MemoryHigh={high}",
        f"--property=MemoryMax={maximum}",
        "--",
        *argv,
    ]


def _stop_stale_poll_scope(argv: list[str]) -> None:
    """Drop a leftover scope so the next poll can take the same unit name.

    Called only when this supervisor is about to spawn poll (the previous
    child is already dead). ``--collect`` usually removes the scope; stop
    covers a crash before collect.
    """
    unit = ""
    for part in argv:
        if part.startswith("--unit="):
            unit = part.split("=", 1)[1].strip()
            break
    if not unit:
        return
    try:
        subprocess.run(
            ["systemctl", "--user", "stop", f"{unit}.scope"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def apply_poll_child_env(env: dict[str, str]) -> dict[str, str]:
    """Force poll-process HTTP flags after env copy.

    Unset or inherited Discover ``JOBHUNTER_LISTING_CONDITIONAL=0`` would
    disable If-None-Match (Saturday NativeStart 304=0). Discover stays 0.
    """
    env["JOBHUNTER_CONTINUOUS_POLL"] = env.get("JOBHUNTER_CONTINUOUS_POLL") or "1"
    env["JOBHUNTER_LISTING_CONDITIONAL"] = "1"
    env["JOBHUNTER_FINGERPRINT_GATE"] = "0"
    # In-process merge avoids interpreter spawn per chunk on the Pi (soak: off via 0).
    env["JOBHUNTER_POLL_MERGE_INPROC"] = env.get("JOBHUNTER_POLL_MERGE_INPROC") or "1"
    # Same cadence day and night. Do not inherit a quiet-hours stretch.
    env["JOBHUNTER_NIGHT_QUIET"] = "0"
    env["PYTHONUTF8"] = "1"
    return env


class Supervisor:
    def __init__(
        self,
        roles: tuple[str, ...] = ROLES,
        *,
        python: Path | None = None,
        root: Path | None = None,
    ) -> None:
        self.roles = tuple(roles)
        self.python = Path(python) if python else python_bin()
        self.root = Path(root) if root else repo_root()
        self.children: dict[str, subprocess.Popen] = {}
        self.restarts: dict[str, int] = {r: 0 for r in self.roles}
        self._lock_fh: IO | None = None
        self._lock_path = logs_dir() / "run_locks" / "jobhunter-supervisor.lock"
        self._pid_path = logs_dir() / "run_locks" / "jobhunter-supervisor.pid"
        self._poll_user_off_logged = False

    def acquire_singleton(self) -> None:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock_path.touch(exist_ok=True)
        fh = open(self._lock_path, "r+")
        _ensure_lock_byte(fh)
        if not _try_exclusive(fh):
            fh.close()
            raise LockBusy("jobhunter already running (supervisor lock held)")
        fh.seek(0)
        fh.write(str(os.getpid()))
        fh.truncate()
        fh.flush()
        self._lock_fh = fh
        try:
            self._pid_path.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass

    def release_singleton(self) -> None:
        if self._lock_fh is None:
            return
        try:
            flock(self._lock_fh, LOCK_UN)
        except OSError:
            pass
        try:
            self._lock_fh.close()
        except OSError:
            pass
        self._lock_fh = None
        try:
            self._pid_path.unlink()
        except OSError:
            pass

    def _argv(self, role: str) -> list[str]:
        py = str(self.python)
        if role == "web":
            return [py, "-u", str(self.root / "dashboard" / "server.py")]
        if role == "poll":
            return [py, "-u", str(self.root / "scripts" / "continuous_poll.py")]
        if role == "worker":
            return [py, "-u", "-m", "jobhunter.worker"]
        raise ValueError(role)

    def _env(self, role: str) -> dict[str, str]:
        env = os.environ.copy()
        env["JOBHUNTER_ROLE"] = role
        # Dashboard must yield (not bash-start / SIGTERM) while this tree owns poll.
        env["JOBHUNTER_SUPERVISOR"] = "1"
        env.setdefault("JOBS_STORE", "sqlite")
        env.setdefault("JOBHUNTER_DASHBOARD_HOST", "0.0.0.0")
        env.setdefault("JOBHUNTER_DASHBOARD_PORT", "8787")
        if role == "web":
            env["JOBHUNTER_SEPARATE_WORKER"] = "1"
        if role == "poll":
            # Child needs the env gate to run. Does not override OmniDex Off:
            # spawn is skipped entirely when read_poll_enabled() is false.
            env.setdefault("JOBHUNTER_CONTINUOUS_POLL", "1")
            apply_poll_child_env(env)
        env["PYTHONPATH"] = os.pathsep.join(
            [
                str(self.root),
                str(self.root / "scripts"),
                str(self.root / "dashboard"),
                env.get("PYTHONPATH") or "",
            ]
        ).rstrip(os.pathsep)
        return env

    def _log_path(self, role: str) -> Path:
        logs_dir().mkdir(parents=True, exist_ok=True)
        return logs_dir() / f"jobhunter-{role}.log"

    def _poll_wanted(self) -> bool:
        """OmniDex Off sticks across Recover — missing pref file means ON."""
        if "poll" not in self.roles:
            return False
        try:
            return bool(read_poll_enabled())
        except Exception as e:
            print(f"jobhunter: warn poll pref read failed: {e}", flush=True)
            return True

    def _foreign_poll_holder(self) -> int | None:
        """Live poll singleton / orphan that is not this supervisor's child."""
        proc = self.children.get("poll")
        if proc is not None and proc.poll() is None:
            return None
        try:
            from jobhunter.poll_singleton import live_poll_holder

            holder = live_poll_holder()
            if isinstance(holder, int) and holder > 0:
                return holder
            return None
        except Exception as e:
            print(f"jobhunter: warn poll singleton probe failed: {e}", flush=True)
            return None

    def spawn(self, role: str) -> subprocess.Popen | None:
        if role == "poll":
            holder = self._foreign_poll_holder()
            if holder is not None:
                print(
                    f"jobhunter: poll spawn skipped — live singleton pid={holder}",
                    flush=True,
                )
                return None
        log = self._log_path(role)
        fh = open(log, "a", encoding="utf-8")
        argv = self._argv(role)
        if role == "poll":
            argv = poll_memory_scope_command(argv)
            _stop_stale_poll_scope(argv)
        proc = subprocess.Popen(
            argv,
            cwd=str(self.root),
            env=self._env(role),
            stdout=fh,
            stderr=subprocess.STDOUT,
            **hidden_child_kwargs(),
        )
        self.children[role] = proc
        print(f"jobhunter: started {role} pid={proc.pid}", flush=True)
        if role == "poll":
            # Seed role heartbeat with the child PID so OmniDex start/status
            # observes running=true before continuous_poll's first tick write.
            try:
                from jobhunter import roles

                roles.write_heartbeat("poll", pid=int(proc.pid))
            except Exception as e:
                print(f"jobhunter: warn seed poll heartbeat failed: {e}", flush=True)
        return proc

    def _stop_role(self, role: str, *, reason: str = "") -> None:
        proc = self.children.pop(role, None)
        if proc is None:
            return
        if proc.poll() is None:
            terminate_pid(proc.pid)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        suffix = f" ({reason})" if reason else ""
        print(f"jobhunter: stopped {role}{suffix}", flush=True)

    def stop_children(self) -> None:
        for role in list(self.children):
            self._stop_role(role)
        self.children.clear()

    def _sync_poll_pref(self) -> None:
        """Start/stop poll child to match sticky user pref (never fight Discover pause)."""
        if "poll" not in self.roles:
            return
        wanted = self._poll_wanted()
        proc = self.children.get("poll")
        alive = proc is not None and proc.poll() is None
        if wanted:
            self._poll_user_off_logged = False
            if not alive:
                holder = self._foreign_poll_holder()
                if holder is not None:
                    print(
                        f"jobhunter: poll not spawned — live singleton pid={holder}",
                        flush=True,
                    )
                    return
                self.restarts["poll"] = 0
                self.spawn("poll")
            return
        if alive:
            self._stop_role("poll", reason="user pref off")
        elif proc is not None and proc.poll() is not None:
            self.children.pop("poll", None)
        try:
            from jobhunter import roles

            roles.clear_role("poll")
        except Exception:
            pass
        if not self._poll_user_off_logged:
            print(
                "jobhunter: poll not started (user pref off — OmniDex Off sticks)",
                flush=True,
            )
            self._poll_user_off_logged = True

    def _reap_and_restart(self) -> None:
        self._sync_poll_pref()
        for role in self.roles:
            if role == "poll" and not self._poll_wanted():
                continue
            proc = self.children.get(role)
            if proc is None:
                if role == "poll":
                    continue
                self.spawn(role)
                continue
            rc = proc.poll()
            if rc is None:
                continue
            if role == "poll" and not self._poll_wanted():
                self.children.pop("poll", None)
                continue
            if role == "poll":
                holder = self._foreign_poll_holder()
                if holder is not None:
                    self.children.pop("poll", None)
                    print(
                        f"jobhunter: poll exited {rc}; live singleton "
                        f"pid={holder} — not respawning",
                        flush=True,
                    )
                    continue
            n = self.restarts.get(role, 0)
            delay = _BACKOFF[min(n, len(_BACKOFF) - 1)]
            self.restarts[role] = n + 1
            print(
                f"jobhunter: {role} exited {rc}; restart in {delay:.0f}s "
                f"(#{n + 1})",
                flush=True,
            )
            time.sleep(delay)
            if _STOP:
                return
            if role == "poll" and not self._poll_wanted():
                self.children.pop("poll", None)
                continue
            self.spawn(role)

    def run_forever(self) -> int:
        self.acquire_singleton()
        try:
            for role in self.roles:
                if role == "poll" and not self._poll_wanted():
                    print(
                        "jobhunter: poll skipped at start (user pref off)",
                        flush=True,
                    )
                    self._poll_user_off_logged = True
                    continue
                self.spawn(role)
            while not _STOP:
                self._reap_and_restart()
                time.sleep(1.0)
            self.stop_children()
            return 0
        finally:
            self.release_singleton()


def _try_exclusive(fh: IO) -> bool:
    try:
        flock(fh, LOCK_EX | LOCK_NB)
        return True
    except (LockBusy, OSError, BlockingIOError):
        return False


def request_stop(_signum=None, _frame=None) -> None:
    global _STOP
    _STOP = True


def _read_pid_file(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        return int(raw.split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _supervisor_pid_from_processes() -> int | None:
    """Find ``-m jobhunter start``. Prefer Python311 over the venv stub."""
    found = cmdlines_matching("-m jobhunter start")
    if not found:
        return None
    preferred = [pid for pid, cmd in found if "Python311" in (cmd or "")]
    if preferred:
        return preferred[0]
    return found[0][0]


def supervisor_pid() -> int | None:
    logs = logs_dir() / "run_locks"
    for path in (logs / "jobhunter-supervisor.pid", logs / "jobhunter-supervisor.lock"):
        pid = _read_pid_file(path)
        if pid and pid_alive(pid):
            return pid
    pid = _supervisor_pid_from_processes()
    return pid if pid and pid_alive(pid) else None


def stop_supervisor() -> bool:
    """Stop the start tree as one unit (venv stub + Python311 + children)."""
    found = cmdlines_matching("-m jobhunter start")
    if found:
        stubs = [pid for pid, cmd in found if ".venv" in (cmd or "")]
        pid = stubs[0] if stubs else found[0][0]
    else:
        pid = supervisor_pid()
    if pid is None:
        return False
    return terminate_pid(pid)


def main(roles: tuple[str, ...] = ROLES) -> int:
    global _STOP
    _STOP = False
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, request_stop)
        except (ValueError, OSError):
            pass
    sup = Supervisor(roles=roles)
    try:
        return sup.run_forever()
    except LockBusy as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
