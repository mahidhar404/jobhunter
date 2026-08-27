#!/usr/bin/env python3
"""Validation harness for community discovery adaptations (phases A/B/C).

Captures baseline job-store metrics, runs phase pytest subsets, validates parser
goldens, and optionally compares against a saved baseline.

Usage:
  .venv/bin/python3 scripts/validate_adaptations.py --phase all
  .venv/bin/python3 scripts/validate_adaptations.py --capture-baseline
  .venv/bin/python3 scripts/validate_adaptations.py --compare-baseline --phase all
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DEFAULT_BASELINE = ROOT / "logs" / "adaptation_baseline.json"
PARSER_GOLDEN = SCRIPTS / "fixtures" / "parser_golden.jsonl"
HOT_ALLOWLIST = ROOT / "logs" / "ats_hot_allowlist.json"
TIER1_FILE = ROOT / "logs" / "ats_cold_tier1.json"
REGISTRY_FILE = ROOT / "ats_companies.json"

sys.path.insert(0, str(SCRIPTS))

PHASE_TESTS: dict[str, list[str]] = {
    "A": [
        "scripts/test_discovery_filters.py",
        "scripts/test_prune_tag_goldens.py",
    ],
    "B": [
        "scripts/test_ats_hot_allowlist_promote.py",
        "scripts/test_ats_cold_shard.py",
        "scripts/test_scrape_ats_platforms.py",
    ],
    "C": [
        "scripts/test_write_discovered_tombstone.py",
        "scripts/test_resolve_apply_urls.py",
        "scripts/test_link_liveness.py",
    ],
}

SOAK_TESTS = [
    "scripts/test_link_liveness.py",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _slug_sets_from_nested(data: dict) -> dict[str, set[str]]:
    slugs = data.get("slugs")
    if not isinstance(slugs, dict):
        return {}
    out: dict[str, set[str]] = {}
    for plat, rows in slugs.items():
        if not isinstance(rows, list):
            continue
        out[str(plat).strip().lower()] = {
            str(s).strip().lower() for s in rows if str(s).strip()
        }
    return out


def _count_nested_slugs(data: dict) -> int:
    return sum(len(v) for v in _slug_sets_from_nested(data).values())


def _registry_slug_count() -> int:
    import scrape_ats as sa

    reg = sa.load_registry() if REGISTRY_FILE.is_file() else {}
    tried = reg.get("tried_and_failed") or {}
    total = 0
    for ats in sa.SLUG_PATTERNS:
        failed = {str(s).strip().lower() for s in (tried.get(ats) or []) if s}
        for slug in reg.get(ats) or []:
            norm = str(slug).strip().lower()
            if norm and norm not in failed:
                total += 1
    return total


def _tier1_hot_overlap() -> int:
    tier1 = _slug_sets_from_nested(_load_json(TIER1_FILE))
    hot = _slug_sets_from_nested(_load_json(HOT_ALLOWLIST))
    overlap = 0
    for plat, slugs in tier1.items():
        overlap += len(slugs & hot.get(plat, set()))
    return overlap


def _has_jd_full(job: dict) -> bool:
    from backfill_missing_jds import has_jd_full

    job_id = job.get("id")
    if not job_id:
        return False
    return has_jd_full(str(job_id))


def capture_baseline_metrics() -> dict:
    from discovery_filters import looks_like_staffing
    from jobs_lock import locked_jobs_for_read

    with locked_jobs_for_read() as data:
        jobs = data.get("jobs") if isinstance(data, dict) else []
        jobs = jobs if isinstance(jobs, list) else []

    # Dashboard Open = status "discovered" (see dashboard/stats_aggregate.OPEN_STATUSES).
    open_jobs = [
        j for j in jobs
        if isinstance(j, dict) and str(j.get("status") or "").lower() == "discovered"
    ]
    open_n = len(open_jobs)
    staffing_n = sum(
        1
        for j in open_jobs
        if looks_like_staffing(
            j.get("company") or "",
            description=j.get("job_description") or j.get("description") or "",
        )
        or bool(j.get("staffing_agency"))
    )
    open_non_staffing = open_n - staffing_n
    staffing_pct = round(100.0 * staffing_n / open_n, 2) if open_n else 0.0

    with_jd = [j for j in open_jobs if _has_jd_full(j)]
    jd_n = len(with_jd)
    salary_stamped = sum(1 for j in with_jd if j.get("salary_min") is not None)
    salary_stamped_pct = round(100.0 * salary_stamped / jd_n, 2) if jd_n else 0.0

    region_stamped = sum(
        1
        for j in open_jobs
        if str(j.get("region") or "").strip() not in ("", "unknown")
    )
    region_stamped_pct = round(100.0 * region_stamped / open_n, 2) if open_n else 0.0

    return {
        "captured_at": _now_iso(),
        "open_jobs": open_n,
        "open_non_staffing": open_non_staffing,
        "staffing_pct": staffing_pct,
        "salary_stamped_pct": salary_stamped_pct,
        "region_stamped_pct": region_stamped_pct,
        "hot_allowlist_count": _count_nested_slugs(_load_json(HOT_ALLOWLIST)),
        "registry_slug_count": _registry_slug_count(),
        "tier1_count": _count_nested_slugs(_load_json(TIER1_FILE)),
        "tier1_hot_overlap": _tier1_hot_overlap(),
    }


def compare_baseline(current: dict, baseline: dict) -> dict:
    checks: dict[str, dict] = {}

    def _pct_drop(cur: float | int, base: float | int) -> float | None:
        if not base:
            return None
        return round(100.0 * (float(base) - float(cur)) / float(base), 2)

    open_drop = _pct_drop(
        current.get("open_non_staffing", 0),
        baseline.get("open_non_staffing", 0),
    )
    staffing_delta = round(
        float(current.get("staffing_pct", 0)) - float(baseline.get("staffing_pct", 0)),
        2,
    )
    open_ok = open_drop is None or open_drop <= 5.0
    staffing_ok = staffing_delta <= 3.0
    checks["open_non_staffing"] = {
        "pass": open_ok,
        "current": current.get("open_non_staffing"),
        "baseline": baseline.get("open_non_staffing"),
        "drop_pct": open_drop,
        "threshold": "drop <= 5%",
    }
    checks["staffing_pct"] = {
        "pass": staffing_ok,
        "current": current.get("staffing_pct"),
        "baseline": baseline.get("staffing_pct"),
        "delta_pp": staffing_delta,
        "threshold": "increase <= 3pp",
    }
    return {
        "pass": open_ok and staffing_ok,
        "checks": checks,
    }


def run_parser_golden_checks() -> dict:
    from discovery_filters import (
        extract_salary,
        extract_salary_fallback,
        region_for_job,
        region_for_location,
    )

    if not PARSER_GOLDEN.is_file():
        return {"pass": False, "error": f"missing {PARSER_GOLDEN}", "failures": []}

    failures: list[str] = []
    rows = 0
    for line_no, line in enumerate(PARSER_GOLDEN.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        rows += 1
        row = json.loads(line)
        text = row.get("text") or ""
        sal = extract_salary(description=text) or extract_salary_fallback(description=text)
        got_min = sal.get("min") if sal else None
        got_max = sal.get("max") if sal else None
        if row.get("as_location"):
            got_region = region_for_location(text)
        else:
            got_region = region_for_job(title="", location="", description=text)

        exp_min = row.get("expect_salary_min")
        exp_max = row.get("expect_salary_max")
        exp_region = row.get("expect_region")

        if exp_min is not None and got_min != exp_min:
            failures.append(f"line {line_no}: salary_min {got_min!r} != {exp_min!r}")
        if exp_max is not None and got_max != exp_max:
            failures.append(f"line {line_no}: salary_max {got_max!r} != {exp_max!r}")
        if exp_region is not None and got_region != exp_region:
            failures.append(f"line {line_no}: region {got_region!r} != {exp_region!r}")

    return {
        "pass": not failures,
        "rows": rows,
        "failures": failures,
    }


def run_pytest(tests: list[str]) -> dict:
    if not tests:
        return {"pass": True, "tests": [], "returncode": 0}
    cmd = [str(ROOT / ".venv" / "bin" / "python3"), "-m", "pytest", "-q", *tests]
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return {
        "pass": proc.returncode == 0,
        "tests": tests,
        "returncode": proc.returncode,
        "stdout": proc.stdout[-4000:] if proc.stdout else "",
        "stderr": proc.stderr[-2000:] if proc.stderr else "",
    }


def run_phase(phase: str, *, skip_soak: bool) -> dict:
    tests = list(PHASE_TESTS.get(phase, []))
    if phase == "C" and skip_soak:
        soak = set(SOAK_TESTS)
        tests = [t for t in tests if t not in soak]
    report: dict = {"phase": phase, "checks": {}}

    if phase == "A":
        golden = run_parser_golden_checks()
        report["checks"]["parser_golden"] = golden

    pytest_report = run_pytest(tests)
    report["checks"]["pytest"] = pytest_report
    report["pass"] = all(c.get("pass") for c in report["checks"].values())
    return report


def build_report(
    phases: list[str],
    *,
    skip_soak: bool,
    compare: bool,
    baseline_path: Path,
) -> dict:
    metrics = capture_baseline_metrics()
    report: dict = {
        "generated_at": _now_iso(),
        "phases": phases,
        "metrics": metrics,
        "phase_results": {},
        "pass": True,
    }

    if compare:
        baseline = _load_json(baseline_path)
        if not baseline:
            report["baseline_compare"] = {
                "pass": False,
                "error": f"baseline missing or unreadable: {baseline_path}",
            }
            report["pass"] = False
        else:
            cmp = compare_baseline(metrics, baseline)
            report["baseline_compare"] = cmp
            if not cmp.get("pass"):
                report["pass"] = False

    for phase in phases:
        phase_report = run_phase(phase, skip_soak=skip_soak)
        report["phase_results"][phase] = phase_report
        if not phase_report.get("pass"):
            report["pass"] = False

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate community adaptation gates.")
    parser.add_argument(
        "--phase",
        choices=["A", "B", "C", "all"],
        default="all",
        help="Which adaptation phase to validate (default: all).",
    )
    parser.add_argument(
        "--capture-baseline",
        action="store_true",
        help=f"Write baseline metrics to {DEFAULT_BASELINE}",
    )
    parser.add_argument(
        "--compare-baseline",
        action="store_true",
        help="Compare current metrics vs saved baseline (exit 1 on regression).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write full validation report JSON to PATH.",
    )
    parser.add_argument(
        "--skip-soak",
        action="store_true",
        help="Skip Phase C soak pytest targets.",
    )
    parser.add_argument(
        "--baseline-path",
        type=Path,
        default=DEFAULT_BASELINE,
        help=f"Baseline JSON path (default: {DEFAULT_BASELINE})",
    )
    args = parser.parse_args()

    phases = ["A", "B", "C"] if args.phase == "all" else [args.phase]

    if args.capture_baseline:
        metrics = capture_baseline_metrics()
        args.baseline_path.parent.mkdir(parents=True, exist_ok=True)
        args.baseline_path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
        print(f"captured baseline → {args.baseline_path}")
        print(json.dumps(metrics, indent=2))

    report = build_report(
        phases,
        skip_soak=args.skip_soak,
        compare=args.compare_baseline,
        baseline_path=args.baseline_path,
    )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote report → {args.json_out}")

    status = "PASS" if report.get("pass") else "FAIL"
    print(f"\nvalidate_adaptations: {status}")
    for phase, pr in report.get("phase_results", {}).items():
        mark = "ok" if pr.get("pass") else "FAIL"
        print(f"  phase {phase}: {mark}")
    if report.get("baseline_compare"):
        bc = report["baseline_compare"]
        mark = "ok" if bc.get("pass") else "FAIL"
        print(f"  baseline compare: {mark}")

    return 0 if report.get("pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
