#!/usr/bin/env bash
# Thorough offline packs: critical + broader dashboard/scripts/fastfill unit suites.
# No Tailscale / PartyRock signed-in / live ATS / headed Chrome required.
#
# Usage (repo root):
#   ./scripts/run_thorough_tests.sh
#   JOBHUNTER_TEST_PYTHON=.venv/bin/python3 ./scripts/run_thorough_tests.sh
#
# See COVERAGE.md and scripts/manual_e2e_checklist.md for live/manual gaps.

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

FF_PY="${JOBHUNTER_FASTFILL_PYTHON:-}"
if [[ -z "$FF_PY" ]]; then
  if [[ -x "$ROOT/skyvern_runtime/venv/bin/python" ]]; then
    FF_PY="$ROOT/skyvern_runtime/venv/bin/python"
  else
    FF_PY="$PY"
  fi
fi

export PYTHONPATH="${ROOT}/scripts${PYTHONPATH:+:$PYTHONPATH}"
export JOBHUNTER_LISTING_CONDITIONAL="${JOBHUNTER_LISTING_CONDITIONAL:-0}"
export JOBS_STORE="${JOBS_STORE:-json}"

echo "== thorough tests =="
echo "python: $PY"
"$PY" -V
echo "fastfill python: $FF_PY"

fail=0
extra_packs=0
extra_cases=0

count_unittest() {
  local out="$1"
  local n
  n="$(printf '%s\n' "$out" | awk '/^Ran [0-9]+ tests/{s+=$2} END{print s+0}')"
  extra_cases=$((extra_cases + n))
}

run_unittest() {
  local mod="$1"
  echo
  echo "--- unittest $mod ---"
  extra_packs=$((extra_packs + 1))
  local out rc
  set +e
  out="$("$PY" -m unittest "$mod" -v 2>&1)"
  rc=$?
  set -e
  printf '%s\n' "$out"
  count_unittest "$out"
  if [[ "$rc" -ne 0 ]]; then
    echo "FAIL: $mod" >&2
    fail=1
  fi
}

run_script() {
  local path="$1"
  echo
  echo "--- script $path ---"
  extra_packs=$((extra_packs + 1))
  local out rc
  set +e
  out="$("$PY" "$path" 2>&1)"
  rc=$?
  set -e
  printf '%s\n' "$out"
  if [[ "$rc" -ne 0 ]]; then
    echo "FAIL: $path" >&2
    fail=1
  else
    local n
    n="$("$PY" - <<PY
import ast
from pathlib import Path
p = Path(r"$path")
try:
    tree = ast.parse(p.read_text(encoding="utf-8"))
except Exception:
    print(0); raise SystemExit
print(sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")))
PY
)"
    extra_cases=$((extra_cases + n))
  fi
}

echo
echo "== layer: critical (fast must-pass) =="
if ! bash "$ROOT/scripts/run_critical_tests.sh"; then
  fail=1
fi

echo
echo "== layer: scripts unittest (beyond critical) =="
for mod in \
  scripts.test_apply_urls \
  scripts.test_ats_board_activity \
  scripts.test_ats_cold_shard \
  scripts.test_ats_hot_allowlist_promote \
  scripts.test_backfill_missing_jds \
  scripts.test_backfill_salary_location_stamps \
  scripts.test_block_page \
  scripts.test_blocked_urls_batch \
  scripts.test_discovery_incremental \
  scripts.test_duplicate_identity \
  scripts.test_incremental_scrape \
  scripts.test_jd_fingerprint \
  scripts.test_jobs_db \
  scripts.test_known_job_urls \
  scripts.test_link_liveness \
  scripts.test_linkedin_resolve_apply \
  scripts.test_listings_write \
  scripts.test_parsers_salary_location \
  scripts.test_poll_analyze_schema \
  scripts.test_posted_date \
  scripts.test_promote_tier1_to_hot \
  scripts.test_report_board_misses \
  scripts.test_report_probe_yield \
  scripts.test_resolve_apply_urls \
  scripts.test_resume_publish \
  scripts.test_scrape_adzuna \
  scripts.test_scrape_ats_platforms \
  scripts.test_scrape_builtin \
  scripts.test_scrape_builtin_url \
  scripts.test_scrape_cutshort \
  scripts.test_scrape_himalayas \
  scripts.test_scrape_hirist \
  scripts.test_scrape_internshala \
  scripts.test_scrape_jobicy \
  scripts.test_scrape_remoteok \
  scripts.test_scrape_remotive \
  scripts.test_scrape_rss_feeds \
  scripts.test_text_normalize \
  scripts.test_write_discovered_jd \
  scripts.test_write_discovered_tombstone
do
  run_unittest "$mod"
done

echo
echo "== layer: scripts harnesses (offline) =="
for path in \
  scripts/test_adaptive_recency.py \
  scripts/test_backfill_in_progress_applied_addresses.py \
  scripts/test_company_siblings_filter.py \
  scripts/test_discovery_complete_regions.py \
  scripts/test_discovery_filters.py \
  scripts/test_ensure_ui_browser_app.py \
  scripts/test_extract_job_posting_pw.py \
  scripts/test_http_backoff.py \
  scripts/test_listing_relevance_onet.py \
  scripts/test_multi_opening.py \
  scripts/test_partyrock_generate_hotpath.py \
  scripts/test_partyrock_tabs.py \
  scripts/test_profile_disk_hygiene.py \
  scripts/test_prune_tag_goldens.py \
  scripts/test_pw_fetch_html.py \
  scripts/test_scrape_builtin_pacing.py \
  scripts/test_scrapling_fetch.py \
  scripts/test_tailor_resume_location.py \
  scripts/test_tailor_resume_partyrock_ui.py \
  scripts/test_window_geometry.py
do
  run_script "$path"
done

echo
echo "== layer: dashboard beyond critical (offline; no Playwright UI) =="
CRITICAL_DASH=(
  test_continuous_poll_api.py
  test_dashboard_auth.py
  test_fill_worker_dispatch.py
)
for path in dashboard/test_*.py; do
  base="$(basename "$path")"
  skip=0
  for c in "${CRITICAL_DASH[@]}"; do
    if [[ "$base" == "$c" ]]; then skip=1; break; fi
  done
  case "$base" in
    test_posted_sort_ui.py|test_section_filter_state.py) skip=1 ;;
  esac
  if [[ "$skip" -eq 1 ]]; then
    echo "(skip) $base"
    continue
  fi
  run_script "$path"
done

echo
echo "== layer: fastfill (skyvern_runtime venv; unit/safety) =="
extra_packs=$((extra_packs + 1))
set +e
ff_out="$("$FF_PY" "$ROOT/scripts/run_fastfill_offline_tests.py" 2>&1)"
ff_rc=$?
set -e
printf '%s\n' "$ff_out"
# Parse case count from runner summary if present
ff_cases="$(printf '%s\n' "$ff_out" | awk -F'cases≈' '/fastfill offline:/{split($2,a," "); print a[1]+0; exit}')"
extra_cases=$((extra_cases + ${ff_cases:-0}))
if [[ "$ff_rc" -ne 0 ]]; then
  echo "FAIL: fastfill offline" >&2
  fail=1
fi

echo
if [[ "$fail" -ne 0 ]]; then
  echo "thorough tests FAILED (extra packs=$extra_packs, extra cases≈$extra_cases; plus critical runner)" >&2
  exit 1
fi
echo "thorough tests OK (critical runner + extra packs=$extra_packs, extra cases≈$extra_cases)"
