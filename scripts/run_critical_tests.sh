#!/usr/bin/env bash
# Must-pass unit packs for job-hunter (no network). Used by CI and local preflight.
#
# Usage (repo root):
#   ./scripts/run_critical_tests.sh
#   JOBHUNTER_TEST_PYTHON=.venv/bin/python3 ./scripts/run_critical_tests.sh
#
# Manual / skipped here: Tailscale e2e, live PartyRock signed-in e2e,
# live ATS scrapes, headed fill. See COVERAGE.md and TOOLS.md.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${JOBHUNTER_TEST_PYTHON:-}"
if [[ -z "$PY" ]]; then
  if [[ -x "$ROOT/.venv/bin/python3" ]]; then
    PY="$ROOT/.venv/bin/python3"
  else
    PY="$(command -v python3)"
  fi
fi

export PYTHONPATH="${ROOT}/scripts${PYTHONPATH:+:$PYTHONPATH}"
# Keep suites offline: no live scrapes / conditional GETs against the net.
export JOBHUNTER_LISTING_CONDITIONAL="${JOBHUNTER_LISTING_CONDITIONAL:-0}"
export JOBS_STORE="${JOBS_STORE:-json}"

echo "== critical tests =="
echo "python: $PY"
"$PY" -V

fail=0
ran=0

run_unittest() {
  local mod="$1"
  echo
  echo "--- unittest $mod ---"
  ran=$((ran + 1))
  if ! "$PY" -m unittest "$mod" -v; then
    echo "FAIL: $mod" >&2
    fail=1
  fi
}

run_script() {
  local path="$1"
  echo
  echo "--- script $path ---"
  ran=$((ran + 1))
  if ! "$PY" "$path"; then
    echo "FAIL: $path" >&2
    fail=1
  fi
}

run_node() {
  local path="$1"
  echo
  echo "--- node $path ---"
  ran=$((ran + 1))
  if ! node "$path"; then
    echo "FAIL: $path" >&2
    fail=1
  fi
}

# unittest.TestCase modules (discoverable as scripts.* / package path)
run_unittest scripts.test_poll_units
run_unittest scripts.test_poll_backoff
run_unittest scripts.test_poll_adaptive
run_unittest scripts.test_continuous_poll
run_unittest scripts.test_poll_singleton
run_unittest scripts.test_poll_batch_pipeline
run_unittest scripts.test_poll_log
run_unittest scripts.test_http_cache
run_unittest scripts.test_http_client
run_unittest scripts.test_fill_worker
run_unittest scripts.test_omnidex_desktop
run_unittest scripts.test_chrome_for_testing
run_unittest scripts.test_partyrock_generate_hotpath
run_unittest scripts.test_platform_detect
run_unittest scripts.test_jobhunter_runtime
run_unittest scripts.test_linkedin_resolve_apply
run_unittest scripts.test_listings_write
run_unittest scripts.test_jd_quality
run_unittest scripts.test_block_page
run_script dashboard/test_fetch_jd.py

# Bare-function harnesses (call tests from __main__)
run_script dashboard/test_continuous_poll_api.py
run_unittest dashboard.test_poll_orchestrator
run_script dashboard/test_dashboard_auth.py
run_script dashboard/test_fill_worker_dispatch.py
run_script dashboard/test_discovery_normalize.py
run_script dashboard/test_password_policy.py
run_script dashboard/test_http_routes.py

# Dashboard JS contracts (sort / filter / seen label) — node dashboard/test_*.js
run_node dashboard/test_job_sort.js
run_node dashboard/test_list_seen_label.js
run_node dashboard/test_posted_date_filter.js
run_node dashboard/test_jobs_paging.js

if [[ "$fail" -ne 0 ]]; then
  echo
  echo "critical tests FAILED ($ran packs attempted)" >&2
  exit 1
fi

echo
echo "critical tests OK ($ran packs)"
