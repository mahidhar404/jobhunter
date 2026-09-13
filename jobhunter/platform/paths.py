"""Repo / data / venv path resolution. No secrets, no PII files."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def repo_root() -> Path:
    env = (os.environ.get("JOBHUNTER_ROOT") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    env = (os.environ.get("JOBHUNTER_DATA_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return repo_root() / "data"


def logs_dir() -> Path:
    env = (os.environ.get("JOBHUNTER_LOGS_DIR") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return repo_root() / "logs"


def jobs_db_path() -> Path:
    env = (os.environ.get("JOBHUNTER_JOBS_DB") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return data_dir() / "jobs.db"


def venv_dir() -> Path | None:
    root = repo_root()
    env = (os.environ.get("JOBHUNTER_VENV") or "").strip()
    candidates: list[Path] = []
    if env:
        candidates.append(Path(env).expanduser().resolve())
    if os.name == "nt":
        candidates.extend((root / ".venv-win", root / ".venv"))
    else:
        candidates.extend((root / ".venv", root / ".venv-win"))
    candidates.append(Path("/home/yoges/venvs/job-hunter"))
    for d in candidates:
        if d.is_dir():
            return d
    return None


def python_bin() -> Path:
    env = (os.environ.get("JOBHUNTER_PYTHON") or "").strip()
    if env:
        p = Path(env).expanduser()
        if p.is_file():
            return p
    venv = venv_dir()
    if venv is not None:
        for rel in ("bin/python3", "bin/python", "Scripts/python.exe"):
            cand = venv / rel
            if cand.is_file():
                return cand
    return Path(sys.executable)
