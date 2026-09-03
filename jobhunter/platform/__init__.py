"""OS adapters: lock, process, paths, spawn. No fcntl/pgrep in callers."""

from __future__ import annotations

from jobhunter.platform.lock import (
    LOCK_EX,
    LOCK_NB,
    LOCK_SH,
    LOCK_UN,
    LockBusy,
    flock,
    locked_file,
    try_flock,
)
from jobhunter.platform.paths import (
    data_dir,
    jobs_db_path,
    logs_dir,
    python_bin,
    repo_root,
    venv_dir,
)
from jobhunter.platform.process import (
    cdp_reachable,
    pid_alive,
    pids_matching,
    port_in_use,
)
from jobhunter.platform.spawn import run_cmd, terminate_pid

__all__ = [
    "LOCK_EX",
    "LOCK_NB",
    "LOCK_SH",
    "LOCK_UN",
    "LockBusy",
    "cdp_reachable",
    "data_dir",
    "flock",
    "jobs_db_path",
    "locked_file",
    "logs_dir",
    "pid_alive",
    "pids_matching",
    "port_in_use",
    "python_bin",
    "repo_root",
    "run_cmd",
    "terminate_pid",
    "try_flock",
    "venv_dir",
]
