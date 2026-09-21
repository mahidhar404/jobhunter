#!/usr/bin/env bash
# Must-pass regression gate (offline, no live Chrome / CAPTCHA / PII).
# Run before recycle / ship of PartyRock, resume fit, resolve, fill, store, or UI.
#
# Surfaces (offline unit/contract — anything that can break):
#   1 safety (never_submit, CAPTCHA stop, dummy PII)
#   2 store (stamp list, single-row patch, search, tombstones, no Thread-from-store)
#   3 poll contracts (knob freeze / catalog / source health — no cadence edits)
#   4 discover/qualify (filters + snapshot parity, seniority/location prune)
#   5 resolve (Easy Apply, hop SSOT, enrich 202, LinkedIn status shape)
#   6 Adzuna enrich / ATS URL acceptance
#   7 resume (PartyRock markers, tectonic→resume_ready, orphan/lease)
#   8 fit resume / dash_cleanup / desktop sync
#   9 fill (ready-for-review stop, never submit, skip/readback)
#  10 dashboard HTTP (stamp+ETag, /api/status, work-queue, filters_snapshot)
#  11 stop-growth (no manager_bridge, adopt freeze, no hirist/cutshort)
#  12 posted-date (relative Xh ago)
#  13 queue/worker lifecycle
# Live-only holes: signed-in PartyRock, headed CAPTCHA, Tailscale e2e, live ATS.
#
# Usage (repo root):
#   ./scripts/run_critical_tests.sh
#   JOBHUNTER_TEST_PYTHON=.venv-win/Scripts/python.exe ./scripts/run_critical_tests.sh
#
# Not in this gate: Tailscale e2e, live PartyRock signed-in, live ATS scrapes,
# headed Playwright fill. See COVERAGE.md and TOOLS.md.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${JOBHUNTER_TEST_PYTHON:-}"
if [[ -z "$PY" ]]; then
  if [[ -x "$ROOT/.venv/bin/python3" ]]; then
    PY="$ROOT/.venv/bin/python3"
  elif [[ -x "$ROOT/.venv-win/Scripts/python.exe" ]]; then
    PY="$ROOT/.venv-win/Scripts/python.exe"
  else
    PY="$(command -v python3 || true)"
    if [[ -z "$PY" ]]; then
      PY="$(command -v python)"
    fi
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
  if ! command -v node >/dev/null 2>&1; then
    echo "SKIP: node not on PATH ($path) — optional JS list/sort/filter; not a gate failure"
    return 0
  fi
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
run_unittest scripts.test_partyrock_config
run_unittest scripts.test_critical_regression
run_unittest scripts.test_platform_detect
run_unittest scripts.test_jobhunter_runtime
run_unittest scripts.test_linkedin_resolve_apply
run_unittest scripts.test_listings_write
run_unittest scripts.test_jd_quality
run_unittest scripts.test_block_page
run_unittest scripts.test_stop_growth
run_unittest scripts.test_apply_urls
run_unittest scripts.test_posted_date
run_unittest scripts.test_jobs_db
run_unittest scripts.test_jobs_lock_single
run_unittest scripts.test_blocked_urls_batch
run_unittest scripts.test_adzuna_auto_enrich
run_script dashboard/test_fetch_jd.py
run_script dashboard/test_list_search_jd.py
run_script dashboard/test_ready_from_fill_report.py
run_script scripts/test_discovery_filters.py

# Bare-function harnesses (call tests from __main__)
run_script dashboard/test_continuous_poll_api.py
run_unittest dashboard.test_poll_orchestrator
run_script dashboard/test_dashboard_auth.py
run_script dashboard/test_fill_worker_dispatch.py
run_script dashboard/test_discovery_normalize.py
run_script dashboard/test_discovery_source_defs.py
run_script dashboard/test_password_policy.py
run_script dashboard/test_http_routes.py

# Dashboard JS contracts (sort / filter / seen label) — node dashboard/test_*.js
run_node dashboard/test_job_sort.js
run_node dashboard/test_list_seen_label.js
run_node dashboard/test_posted_date_filter.js
run_node dashboard/test_jobs_paging.js
run_node dashboard/test_list_snappy.js
run_node dashboard/test_source_filter_catalog.js
run_script dashboard/test_jd_instant_load.py
run_script scripts/test_company_siblings_filter.py
run_script scripts/test_fit_resume_pages.py
run_script scripts/test_sync_resumes_to_mac_desktop.py

if [[ "$fail" -ne 0 ]]; then
  echo
  echo "critical tests FAILED ($ran packs attempted)" >&2
  exit 1
fi

echo
echo "critical tests OK ($ran packs)"
