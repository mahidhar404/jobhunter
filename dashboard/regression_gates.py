#!/usr/bin/env python3
"""CI-like regression gates for OmniDex dashboard (UI + server).

Default lane (fast, no live Chrome / network)::

  .venv/bin/python3 dashboard/regression_gates.py
  ./dashboard/regression_gates.sh

Runs:
  - All ``dashboard/test_*.js`` via ``node``
  - A curated set of fast ``dashboard/test_*.py`` via ``.venv/bin/python3``

Exit non-zero on any failure. Prints a clear pass/fail summary.

Opt-in / excluded by default (slow, flaky, network, live Chrome, or auth)::
see ``OPT_IN_PY`` and comments below. Use ``--all-py`` only when you mean it.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = ROOT / ".venv" / "bin" / "python3"
if not PY.is_file():
    PY = Path(sys.executable)

# Curated fast Python unit/smoke tests (server + lifecycle + UI source contracts).
# All dashboard/test_*.js are auto-discovered separately (list/sort/view-state).
# Keep in sync with TOOLS.md "Dashboard regression gate" note.
DEFAULT_PY: tuple[str, ...] = (
    "test_ui_lifecycle.py",
    "test_discovery_stuck_abort.py",
    "test_dashboard_bugs.py",
    "test_prune_controls.py",
    "test_applied_address.py",
    "test_discovery_live_particles.py",
    "test_discovery_pipeline_phase_map.py",
    "test_discovery_streaming.py",
    "test_discovery_backfill_jd_skip.py",
    "test_discovery_parallel_speedups.py",
    "test_job_delete.py",
    "test_resume_only.py",
    "test_triage_redesign.py",
    "test_jd_incomplete.py",
    "test_fetch_jd.py",
    "test_list_tag_stamps.py",
)

DEFAULT_PY_ONLY: tuple[str, ...] = DEFAULT_PY

# Opt-in only: network, PartyRock, live Chrome, long integration, auth fixtures.
# Run with: --extra test_foo.py  or  --all-py (not recommended as merge gate).
OPT_IN_PY: tuple[str, ...] = (
    # Auth / password / bind — needs env fixtures; not always offline-safe
    "test_dashboard_auth.py",
    # Heavy discovery integration / resume paths
    "test_discovery_resume.py",
    "test_discovery_apply_resolve.py",
    "test_discovery_cleanup.py",
    "test_discovery_startup_recovery.py",
    # Export / list perf (larger I/O)
    "test_jobs_export.py",
    "test_jobs_list_perf.py",
    "test_copy_kit.py",
    "test_fill_parity.py",
    "test_section_filter_state.py",
    "test_posted_sort_ui.py",
)


def _run(cmd: list[str], *, label: str, cwd: Path | None = None) -> tuple[int, str, float]:
    t0 = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
    )
    elapsed = time.monotonic() - t0
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, f"[{label}] ({elapsed:.1f}s)\n{out}", elapsed


def discover_js_tests() -> list[Path]:
    return sorted(HERE.glob("test_*.js"))


def discover_all_py_tests() -> list[Path]:
    return sorted(HERE.glob("test_*.py"))


def gate_js(path: Path) -> tuple[int, str, float]:
    return _run(["node", str(path)], label=f"node {path.name}")


def gate_py(path: Path) -> tuple[int, str, float]:
    return _run([str(PY), str(path)], label=f"py {path.name}")


def self_test() -> dict:
    """Sanity: discovery + curated list exists; no fastfill import."""
    js = discover_js_tests()
    assert js, "no dashboard/test_*.js found"
    for name in DEFAULT_PY_ONLY:
        p = HERE / name
        assert p.is_file(), f"missing curated test: {name}"
    # Ensure this gate does not import or shell out to fastfill
    src = Path(__file__).read_text(encoding="utf-8")
    banned = ("from fast" + "fill", "import fast" + "fill", "scripts/fast" + "fill/")
    for needle in banned:
        assert needle not in src, f"gate must not reference {needle!r}"
    return {
        "js_count": len(js),
        "default_py": list(DEFAULT_PY_ONLY),
        "opt_in_py": list(OPT_IN_PY),
        "python": str(PY),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--self-test",
        action="store_true",
        help="Validate gate discovery/lists only (no tests)",
    )
    ap.add_argument(
        "--js-only",
        action="store_true",
        help="Run only dashboard/test_*.js",
    )
    ap.add_argument(
        "--py-only",
        action="store_true",
        help="Run only curated (or --all-py) Python tests",
    )
    ap.add_argument(
        "--all-py",
        action="store_true",
        help="Run every dashboard/test_*.py (includes OPT_IN; may be slow/flaky)",
    )
    ap.add_argument(
        "--extra",
        action="append",
        default=[],
        metavar="NAME",
        help="Add an opt-in test_*.py by filename (repeatable)",
    )
    ap.add_argument(
        "--quiet",
        action="store_true",
        help="Print summary + failures only (not full stdout of passes)",
    )
    args = ap.parse_args(argv)

    if args.self_test:
        info = self_test()
        print("regression_gates self-test OK")
        for k, v in info.items():
            print(f"  {k}: {v}")
        return 0

    results: list[tuple[str, int, str, float]] = []
    worst = 0

    if not args.py_only:
        for path in discover_js_tests():
            code, out, elapsed = gate_js(path)
            results.append((path.name, code, out, elapsed))
            worst = max(worst, 1 if code else 0)

    if not args.js_only:
        if args.all_py:
            py_paths = discover_all_py_tests()
        else:
            names = list(DEFAULT_PY_ONLY)
            for extra in args.extra or []:
                name = Path(extra).name
                if not name.endswith(".py"):
                    name = f"{name}.py" if not name.startswith("test_") else name
                if name not in names:
                    names.append(name)
            py_paths = []
            for name in names:
                p = HERE / name
                if not p.is_file():
                    results.append(
                        (name, 1, f"[{name}] MISSING FILE\n", 0.0)
                    )
                    worst = 1
                    continue
                py_paths.append(p)
        for path in py_paths:
            code, out, elapsed = gate_py(path)
            results.append((path.name, code, out, elapsed))
            worst = max(worst, 1 if code else 0)

    # Report
    passed = [(n, e) for n, c, _, e in results if c == 0]
    failed = [(n, c, o, e) for n, c, o, e in results if c != 0]

    print("\n=== dashboard regression_gates ===")
    print(f"python: {PY}")
    print(f"ran: {len(results)}  pass: {len(passed)}  fail: {len(failed)}")
    print()
    for name, elapsed in passed:
        print(f"  PASS  {name}  ({elapsed:.1f}s)")
    for name, code, out, elapsed in failed:
        print(f"  FAIL  {name}  exit={code}  ({elapsed:.1f}s)")
        if args.quiet:
            # Tail of failure output
            lines = out.strip().splitlines()
            tail = "\n".join(lines[-40:])
            print(tail)
            print()
        else:
            print(out)
            if not out.endswith("\n"):
                print()

    if not args.quiet:
        for name, code, out, elapsed in results:
            if code == 0 and out.strip():
                # Keep pass logs available but compact: last line often has OK
                pass

    if worst == 0:
        print("=== regression_gates: PASS ===")
    else:
        print(f"=== regression_gates: FAIL ({len(failed)} failed) ===")
        if OPT_IN_PY and not args.all_py:
            print(
                "(default lane excludes OPT_IN_PY — see dashboard/regression_gates.py)"
            )
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
