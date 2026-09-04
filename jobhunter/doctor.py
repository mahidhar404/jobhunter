"""Loud preflight. Fails on port-in-use, missing venv, missing DB.

CDP absence is a warning — it must not block web+poll+worker start.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from jobhunter.platform.paths import jobs_db_path, python_bin, repo_root, venv_dir
from jobhunter.platform.process import cdp_reachable, port_in_use


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def fail_names(self) -> list[str]:
        return [c.name for c in self.checks if not c.ok]

    def render(self) -> str:
        lines = ["jobhunter doctor"]
        for check in self.checks:
            if not check.ok:
                mark = "FAIL"
            elif str(check.detail).startswith("WARN"):
                mark = "WARN"
            else:
                mark = "OK"
            lines.append(f"  [{mark}] {check.name}: {check.detail}")
        lines.append("PASS" if self.ok else "FAIL: " + ", ".join(self.fail_names()))
        return "\n".join(lines)


def _check_venv() -> Check:
    venv = venv_dir()
    py = python_bin()
    if venv is None or not py.is_file():
        root = repo_root()
        hint = f"{root}/.venv-win" if os.name == "nt" else f"{root}/.venv"
        return Check("venv", False, f"missing venv under {hint}")
    return Check("venv", True, f"{py}")


def _check_db() -> Check:
    store = (os.environ.get("JOBS_STORE") or "sqlite").strip().lower()
    path = jobs_db_path()
    if store in ("json",):
        return Check("db", True, "JOBS_STORE=json (skipped sqlite file)")
    if not path.is_file():
        return Check("db", False, f"missing {path}")
    return Check("db", True, str(path))


def _check_port() -> Check:
    raw = (os.environ.get("JOBHUNTER_DASHBOARD_PORT") or "8787").strip()
    try:
        port = int(raw)
    except ValueError:
        port = 8787
    host = (os.environ.get("JOBHUNTER_DASHBOARD_HOST") or "127.0.0.1").strip() or "127.0.0.1"
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    if port_in_use(port, probe_host):
        return Check("port", False, f"{probe_host}:{port} already in use")
    return Check("port", True, f"{probe_host}:{port} free")


def _check_cdp() -> Check:
    if (os.environ.get("JOBHUNTER_DOCTOR_SKIP_CDP") or "").strip() in ("1", "true"):
        return Check("cdp", True, "skipped (JOBHUNTER_DOCTOR_SKIP_CDP=1)")
    if cdp_reachable():
        return Check("cdp", True, "Chrome CDP reachable")
    # Missing CDP must not block web+poll+worker start (LinkedIn resolve warns).
    return Check("cdp", True, "WARN Chrome CDP :18801 absent (does not block start)")


_DEFAULT_CHECKS: tuple[Callable[[], Check], ...] = (
    _check_venv,
    _check_db,
    _check_port,
    _check_cdp,
)


def run_doctor(checks: list[Callable[[], Check]] | None = None) -> DoctorReport:
    report = DoctorReport()
    for fn in checks or list(_DEFAULT_CHECKS):
        report.checks.append(fn())
    return report
