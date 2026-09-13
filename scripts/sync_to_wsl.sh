#!/usr/bin/env bash
# Sync job-hunter code Mac → Windows path → WSL home tree.
#
# Why not plain rsync/scp to /home/yoges/…?
# SSH lands on Windows OpenSSH; Linux paths fail. Working path:
#   scp → C:/Users/yoges/job-hunter/… then wsl cp into /home/yoges/job-hunter.
#
# Preferred when WSL tracks origin with committed code:
#   ./scripts/sync_to_wsl.sh --git-pull
# Add --restart only when server.py must reload (auth/env changes).
#
# Default push (critical subset; uncommitted local edits):
#   ./scripts/sync_to_wsl.sh
#
# Quoting note: Windows OpenSSH runs the remote command through cmd.exe.
# `printf %q` / bash backslashes break there. Always base64-wrap WSL scripts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WSL_HOST="${JOBHUNTER_WSL_HOST:-yoges@100.105.181.12}"
WSL_KEY="${JOBHUNTER_WSL_SSH_KEY:-$HOME/.ssh/jobhunter_win}"
WSL_DISTRO="${JOBHUNTER_WSL_DISTRO:-Ubuntu}"
WSL_USER="${JOBHUNTER_WSL_USER:-yoges}"
WSL_ROOT="${JOBHUNTER_WSL_ROOT:-/home/yoges/job-hunter}"
WIN_ROOT_SCP="${JOBHUNTER_WIN_SCP_ROOT:-C:/Users/yoges/job-hunter}"
WIN_ROOT_WSL="${JOBHUNTER_WIN_WSL_ROOT:-/mnt/c/Users/yoges/job-hunter}"
MODE="push"
RESTART=0

usage() {
  cat <<EOF
Usage: $(basename "$0") [--git-pull|--push] [--restart]

  --git-pull   wsl: git pull --ff-only in $WSL_ROOT
  --push       scp critical files to Windows path, mirror into WSL home (default)
  --restart    restart dashboard in WSL (uses root kill if PID owned by root)
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --git-pull) MODE="git-pull"; shift ;;
    --push|--rsync) MODE="push"; shift ;;
    --restart) RESTART=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown arg: $1" >&2; usage; exit 2 ;;
  esac
done

SSH=(ssh -i "$WSL_KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 "$WSL_HOST")
SCP=(scp -i "$WSL_KEY" -o StrictHostKeyChecking=accept-new)

# Run a bash script inside WSL as $WSL_USER without cmd.exe mangling quotes.
# Payload is base64 so pipes, quotes, and newlines survive Windows OpenSSH.
wsl_bash() {
  local inner="$1"
  local b64
  b64="$(printf '%s' "$inner" | base64 | tr -d '\n')"
  # Double-quoted remote string is required: cmd.exe must see one argument.
  "${SSH[@]}" "wsl -d ${WSL_DISTRO} -u ${WSL_USER} -- bash -lc \"echo ${b64} | base64 -d | bash\""
}

# Same as wsl_bash but as root (kill stuck dashboard / start su - yoges).
wsl_bash_root() {
  local inner="$1"
  local b64
  b64="$(printf '%s' "$inner" | base64 | tr -d '\n')"
  "${SSH[@]}" "wsl -d ${WSL_DISTRO} -u root -- bash -lc \"echo ${b64} | base64 -d | bash\""
}

if [[ "$MODE" == "git-pull" ]]; then
  echo "== git pull on WSL =="
  wsl_bash "set -euo pipefail
cd '$WSL_ROOT'
git status -sb
git pull --ff-only"
else
  echo "== scp → Windows $WIN_ROOT_SCP then mirror to WSL =="
  "${SCP[@]}" \
    "$ROOT/dashboard/discovery_normalize.py" \
    "$ROOT/dashboard/poll_discovery_pause.py" \
    "$ROOT/dashboard/poll_orchestrator.py" \
    "$ROOT/dashboard/dashboard_auth.py" \
    "$ROOT/dashboard/http_health.py" \
    "$ROOT/dashboard/http_jobs.py" \
    "$ROOT/dashboard/http_jobs_detail.py" \
    "$ROOT/dashboard/http_jobs_write.py" \
    "$ROOT/dashboard/http_enrich.py" \
    "$ROOT/dashboard/http_discovery.py" \
    "$ROOT/dashboard/http_settings.py" \
    "$ROOT/dashboard/http_poll.py" \
    "$ROOT/dashboard/http_ops.py" \
    "$ROOT/dashboard/http_cron.py" \
    "$ROOT/dashboard/http_profile.py" \
    "$ROOT/dashboard/http_static.py" \
    "$ROOT/dashboard/test_http_routes.py" \
    "$ROOT/dashboard/jobs_list.py" \
    "$ROOT/dashboard/stats_aggregate.py" \
    "$ROOT/dashboard/scheduler.py" \
    "$ROOT/dashboard/server.py" \
    "$ROOT/dashboard/run_guard.py" \
    "$ROOT/dashboard/test_discovery_normalize.py" \
    "$ROOT/dashboard/test_jobs_list_perf.py" \
    "$ROOT/dashboard/test_password_policy.py" \
    "$ROOT/dashboard/test_poll_orchestrator.py" \
    "$ROOT/dashboard/test_coverage_self_heal.py" \
    "$ROOT/dashboard/test_prune_controls.py" \
    "$ROOT/dashboard/test_discovery_cleanup.py" \
    "$ROOT/dashboard/test_scheduler.py" \
    "$WSL_HOST:$WIN_ROOT_SCP/dashboard/"
  "${SCP[@]}" \
    "$ROOT/dashboard/static/app.js" \
    "$ROOT/dashboard/static/index.html" \
    "$ROOT/dashboard/static/job_sort.js" \
    "$ROOT/dashboard/static/discovery-pipeline.js" \
    "$WSL_HOST:$WIN_ROOT_SCP/dashboard/static/"
  "${SCP[@]}" \
    "$ROOT/scripts/systemd/jobhunter-dashboard.service" \
    "$ROOT/scripts/systemd/jobhunter-poll.service" \
    "$ROOT/scripts/systemd/jobhunter-worker.service" \
    "$WSL_HOST:$WIN_ROOT_SCP/scripts/systemd/"
  "${SCP[@]}" \
    "$ROOT/scripts/fastfill/platform_detect.py" \
    "$ROOT/scripts/fastfill/field_map.py" \
    "$WSL_HOST:$WIN_ROOT_SCP/scripts/fastfill/"
  "${SCP[@]}" \
    "$ROOT/scripts/jobs_lock.py" \
    "$ROOT/scripts/jobs_db.py" \
    "$ROOT/scripts/blocked_urls.py" \
    "$ROOT/scripts/partyrock_tabs.py" \
    "$ROOT/scripts/test_jobhunter_runtime.py" \
    "$ROOT/scripts/continuous_poll.py" \
    "$ROOT/scripts/poll_units.py" \
    "$ROOT/scripts/poll_log.py" \
    "$ROOT/scripts/poll_backoff.py" \
    "$ROOT/scripts/poll_adaptive.py" \
    "$ROOT/scripts/poll_batch_pipeline.py" \
    "$ROOT/scripts/discovery_complete.py" \
    "$ROOT/scripts/discovery_filters.py" \
    "$ROOT/scripts/listing_relevance.py" \
    "$ROOT/scripts/listings_write.py" \
    "$ROOT/scripts/india_scrape_common.py" \
    "$ROOT/scripts/dedup_listings.py" \
    "$ROOT/scripts/scout.py" \
    "$ROOT/scripts/scrape_himalayas.py" \
    "$ROOT/scripts/scrape_rss_feeds.py" \
    "$ROOT/scripts/scrape_ats.py" \
    "$ROOT/scripts/http_client.py" \
    "$ROOT/scripts/http_cache.py" \
    "$ROOT/scripts/extract_job_posting.py" \
    "$ROOT/scripts/jd_quality.py" \
    "$ROOT/scripts/write_discovered_jobs.py" \
    "$ROOT/scripts/backfill_missing_jds.py" \
    "$ROOT/scripts/linkedin_resolve_apply.py" \
    "$ROOT/scripts/linkedin_resolve_profile.py" \
    "$ROOT/scripts/test_backfill_missing_jds.py" \
    "$ROOT/scripts/test_linkedin_resolve_apply.py" \
    "$ROOT/scripts/test_continuous_poll.py" \
    "$ROOT/scripts/test_poll_log.py" \
    "$ROOT/scripts/test_poll_batch_pipeline.py" \
    "$ROOT/scripts/test_poll_units.py" \
    "$ROOT/scripts/test_poll_backoff.py" \
    "$ROOT/scripts/test_poll_adaptive.py" \
    "$ROOT/scripts/poll_analyze/__init__.py" \
    "$ROOT/scripts/test_listings_write.py" \
    "$ROOT/scripts/test_discovery_filters.py" \
    "$ROOT/scripts/test_platform_detect.py" \
    "$ROOT/scripts/test_http_client.py" \
    "$ROOT/scripts/test_http_cache.py" \
    "$ROOT/scripts/sync_to_wsl.sh" \
    "$ROOT/scripts/run_dashboard_wsl_supervised.sh" \
    "$ROOT/scripts/restart_dashboard_wsl.sh" \
    "$ROOT/scripts/run_dashboard_wsl.sh" \
    "$ROOT/scripts/wsl_keepalive_tick.sh" \
    "$ROOT/scripts/consolidate_wsl_prod.sh" \
    "$ROOT/scripts/install_wsl_systemd.sh" \
    "$ROOT/scripts/install_wsl_sudoers.sh" \
    "$ROOT/scripts/windows_install_wsl_keepalive_task.ps1" \
    "$ROOT/scripts/windows_wsl_watchdog_tick.ps1" \
    "$ROOT/scripts/windows_portproxy_dashboard.ps1" \
    "$ROOT/scripts/windows_portproxy_linkedin_cdp.ps1" \
    "$ROOT/scripts/deploy_wslconfig.ps1" \
    "$ROOT/scripts/wslconfig.example" \
    "$ROOT/scripts/open_linkedin_windows.ps1" \
    "$ROOT/scripts/run_critical_tests.sh" \
    "$ROOT/scripts/com.jobhunter.fill-worker.plist" \
    "$WSL_HOST:$WIN_ROOT_SCP/scripts/"
  "${SCP[@]}" \
    "$ROOT/TOOLS.md" \
    "$ROOT/CLAUDE.md" \
    "$ROOT/TECH_DEBT.md" \
    "$ROOT/ARCHITECTURE.md" \
    "$ROOT/COVERAGE.md" \
    "$WSL_HOST:$WIN_ROOT_SCP/"
  "${SCP[@]}" -r \
    "$ROOT/jobhunter" \
    "$ROOT/bin" \
    "$WSL_HOST:$WIN_ROOT_SCP/"

  wsl_bash "set -euo pipefail
WIN='$WIN_ROOT_WSL'
ROOT='$WSL_ROOT'
mkdir -p \"\$ROOT/dashboard/static\" \"\$ROOT/scripts/fastfill\"
cp -f \"\$WIN/dashboard/\"*.py \"\$ROOT/dashboard/\"
cp -f \"\$WIN/dashboard/static/app.js\" \"\$ROOT/dashboard/static/\" 2>/dev/null || true
cp -f \"\$WIN/dashboard/static/index.html\" \"\$ROOT/dashboard/static/\" 2>/dev/null || true
cp -f \"\$WIN/dashboard/static/job_sort.js\" \"\$ROOT/dashboard/static/\" 2>/dev/null || true
cp -f \"\$WIN/dashboard/static/discovery-pipeline.js\" \"\$ROOT/dashboard/static/\" 2>/dev/null || true
cp -f \"\$WIN/scripts/fastfill/platform_detect.py\" \"\$ROOT/scripts/fastfill/\"
cp -f \"\$WIN/scripts/\"*.py \"\$WIN/scripts/\"*.sh \"\$WIN/scripts/\"*.plist \"\$ROOT/scripts/\" 2>/dev/null || true
mkdir -p \"\$ROOT/scripts/systemd\" \"\$ROOT/scripts/poll_analyze\"
cp -f \"\$WIN/scripts/systemd/\"*.service \"\$ROOT/scripts/systemd/\" 2>/dev/null || true
cp -f \"\$WIN/scripts/poll_analyze/__init__.py\" \"\$ROOT/scripts/poll_analyze/\" 2>/dev/null || true
cp -f \"\$WIN/scripts/wslconfig.example\" \"\$ROOT/scripts/\" 2>/dev/null || true
cp -f \"\$WIN/TOOLS.md\" \"\$WIN/CLAUDE.md\" \"\$WIN/TECH_DEBT.md\" \"\$WIN/ARCHITECTURE.md\" \"\$WIN/COVERAGE.md\" \"\$ROOT/\"
mkdir -p \"\$ROOT/jobhunter/platform\" \"\$ROOT/bin\"
cp -a \"\$WIN/jobhunter/.\" \"\$ROOT/jobhunter/\" 2>/dev/null || true
cp -f \"\$WIN/bin/jobhunter\" \"\$ROOT/bin/jobhunter\" 2>/dev/null || true
chmod +x \"\$ROOT/bin/jobhunter\" \"\$ROOT/scripts/\"*.sh
ls -la \"\$ROOT/dashboard/static/discovery-pipeline.js\" \"\$ROOT/dashboard/static/app.js\" \"\$ROOT/scripts/sync_to_wsl.sh\"
echo mirrored_ok"
fi

if [[ "$RESTART" -eq 1 ]]; then
  echo "== restart WSL dashboard (systemd preferred; root -9 only if stuck) =="
  wsl_bash "set -euo pipefail
cd '${WSL_ROOT}'
if systemctl is-enabled jobhunter-dashboard.service >/dev/null 2>&1; then
  ./scripts/consolidate_wsl_prod.sh || ./scripts/restart_dashboard_wsl.sh
else
  ./scripts/restart_dashboard_wsl.sh
fi
sleep 2
if pgrep -af 'dashboard/server.py' >/dev/null 2>&1; then
  echo restart_ok
  exit 0
fi
echo 'warn: server.py missing after yoges restart' >&2
exit 1" || {
    echo "== yoges restart failed — escalating root kill =="
    wsl_bash_root "set -euo pipefail
pkill -9 -f 'dashboard/server.py' || true
pkill -9 -f 'run_dashboard_wsl_supervised' || true
sleep 3
su - ${WSL_USER} -c 'cd ${WSL_ROOT} && ./scripts/restart_dashboard_wsl.sh'
ROOT_LEFT=\$(ps -u root -o pid=,cmd= 2>/dev/null | grep -E 'dashboard/server.py|run_dashboard_wsl_supervised' | grep -v grep || true)
if [[ -n \"\$ROOT_LEFT\" ]]; then
  echo \"ERROR: root still owns dashboard:\" >&2
  echo \"\$ROOT_LEFT\" >&2
  exit 1
fi"
  }
  wsl_bash "set -euo pipefail
echo restart_ok_as_${WSL_USER}
pgrep -af 'dashboard/server.py|run_dashboard_wsl_supervised' || true
curl -sf -m 5 http://127.0.0.1:8787/api/build >/dev/null && echo build_ok || echo build_fail"
fi

echo "OK sync ($MODE)"
