#!/usr/bin/env bash
# Fast gate for the Orange Pi auto-deploy. Not the full critical suite.
# GitHub Actions runs scripts/run_critical_tests.sh on pull requests and on main.
# This script only compiles the changed Python and runs two offline safety packs.
# It must not open the production jobs.db. Callers set JOBHUNTER_JOBS_DB and JOBS_STORE.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${JOBHUNTER_TEST_PYTHON:-python3}"
export JOBS_STORE="${JOBS_STORE:-json}"
export JOBHUNTER_LISTING_CONDITIONAL="${JOBHUNTER_LISTING_CONDITIONAL:-0}"
export PYTHONPATH="${ROOT}/scripts${PYTHONPATH:+:$PYTHONPATH}"

if [[ -z "${JOBHUNTER_JOBS_DB:-}" ]]; then
  scratch="$(mktemp -d "${TMPDIR:-/tmp}/jh-deploy-smoke.XXXXXX")"
  export JOBHUNTER_JOBS_DB="${scratch}/jobs.db"
fi
mkdir -p "$(dirname "$JOBHUNTER_JOBS_DB")"

list_file="${1:-}"
if [[ -n "$list_file" && -f "$list_file" ]]; then
  while IFS= read -r rel || [[ -n "$rel" ]]; do
    [[ "$rel" == *.py ]] || continue
    [[ -f "$ROOT/$rel" ]] || continue
    "$PY" -m py_compile "$ROOT/$rel"
  done < "$list_file"
fi

# stop_growth is not in this gate: main already has backfill_description_html.py
# outside that test's allowlist, so the pack fails before any deploy diff.
"$PY" -m unittest scripts.test_critical_regression -q
echo "pi_deploy_smoke OK"
