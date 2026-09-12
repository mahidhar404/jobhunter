"""jobhunter start|stop|status|doctor — also ``python -m jobhunter``."""

from __future__ import annotations

import argparse
import json
import sys

from jobhunter import roles
from jobhunter.doctor import run_doctor
from jobhunter.health import health_payload
from jobhunter.platform.paths import python_bin, repo_root
from jobhunter.supervisor import stop_supervisor, supervisor_pid


def _parse_roles(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ("web", "poll", "worker")
    parts = tuple(p.strip() for p in raw.split(",") if p.strip())
    unknown = [p for p in parts if p not in ("web", "poll", "worker")]
    if unknown:
        raise SystemExit(f"unknown roles: {', '.join(unknown)}")
    return parts or ("web", "poll", "worker")


def cmd_start(args: argparse.Namespace) -> int:
    from jobhunter.health import dashboard_build_is_ours

    # Prefer skip-if-ours over killing a second python. NativeStart PS1 also
    # gates this; keep the same contract for `python -m jobhunter start`.
    if dashboard_build_is_ours():
        print("jobhunter: skip start — :8787 already ours")
        return 0
    roles_t = _parse_roles(getattr(args, "roles", None))
    if not getattr(args, "no_doctor", False):
        report = run_doctor()
        print(report.render())
        if not report.ok:
            return 1
    from jobhunter.supervisor import main as supervisor_main

    return supervisor_main(roles_t)


def cmd_stop(_args: argparse.Namespace) -> int:
    if stop_supervisor():
        print("jobhunter: stop signal sent")
        return 0
    print("jobhunter: not running")
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    pid = supervisor_pid()
    payload = {
        "supervisor_pid": pid,
        "running": pid is not None,
        "roles": roles.snapshot(),
        "health": health_payload(),
        "python": str(python_bin()),
        "root": str(repo_root()),
    }
    print(json.dumps(payload, indent=2))
    return 0 if pid is not None else 1


def cmd_doctor(_args: argparse.Namespace) -> int:
    report = run_doctor()
    print(report.render())
    return 0 if report.ok else 1


def cmd_worker(args: argparse.Namespace) -> int:
    from jobhunter.worker import main as worker_main

    argv = ["--once"] if getattr(args, "once", False) else []
    return worker_main(argv)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jobhunter", description="JobHunter portable runtime")
    sub = p.add_subparsers(dest="cmd", required=True)

    st = sub.add_parser("start", help="Start web + poll + worker under supervisor")
    st.add_argument("--roles", default="web,poll,worker")
    st.add_argument("--no-doctor", action="store_true")
    st.set_defaults(func=cmd_start)

    sp = sub.add_parser("stop", help="Stop supervisor and children")
    sp.set_defaults(func=cmd_stop)

    ss = sub.add_parser("status", help="Supervisor + role heartbeats")
    ss.set_defaults(func=cmd_status)

    sd = sub.add_parser("doctor", help="Fail loud if the host cannot start")
    sd.set_defaults(func=cmd_doctor)

    sw = sub.add_parser("worker", help="Run the JD/resolve worker (systemd unit)")
    sw.add_argument("--once", action="store_true")
    sw.set_defaults(func=cmd_worker)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
