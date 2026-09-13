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
from jobhunter.platform.spawn import (
    kill_process_tree,
    run_cmd,
    terminate_pid,
    terminate_process_group,
)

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
    "kill_process_tree",
    "locked_file",
    "logs_dir",
    "pid_alive",
    "pids_matching",
    "port_in_use",
    "python_bin",
    "repo_root",
    "run_cmd",
    "terminate_pid",
    "terminate_process_group",
    "try_flock",
    "venv_dir",
]
