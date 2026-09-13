#!/usr/bin/env bash
# GUARD: WSL systemd trio is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not run this unless rolling back (see TOOLS.md). Do not enable JobHunterWSLWatchdog.
# One-shot: systemd-only dashboard + poll; kill legacy supervised duplicates.
# Rollback only, inside WSL after enabling systemd units:
#   ./scripts/consolidate_wsl_prod.sh
set -euo pipefail
ROOT="${JOBHUNTER_ROOT:-/home/yoges/job-hunter}"
cd "$ROOT"

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
LOG="$ROOT/logs/consolidate_wsl_prod.log"
mkdir -p "$ROOT/logs"

log() { echo "$(ts) $*" | tee -a "$LOG"; }

if ! systemctl is-enabled jobhunter-dashboard.service >/dev/null 2>&1; then
  log "error: jobhunter-dashboard.service not enabled — run install_wsl_systemd.sh first"
  exit 1
fi

log "stopping legacy supervised loops and stray processes"
pkill -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null || true
pkill -f 'run_continuous_poll_supervised.sh' 2>/dev/null || true
pkill -f 'dashboard/server.py' 2>/dev/null || true
pkill -f 'scripts/continuous_poll.py' 2>/dev/null || true
sleep 3

log "restart systemd units"
sudo /usr/bin/systemctl restart jobhunter-dashboard.service
sudo /usr/bin/systemctl restart jobhunter-poll.service
sleep 5

dash_n="$(pgrep -cf 'dashboard/server.py' 2>/dev/null | tr -d '[:space:]' || echo 0)"
poll_n="$(pgrep -cf 'scripts/continuous_poll.py' 2>/dev/null | tr -d '[:space:]' || echo 0)"
sup_n="$(pgrep -cf 'run_dashboard_wsl_supervised.sh' 2>/dev/null | tr -d '[:space:]' || echo 0)"
dash_n="${dash_n:-0}"
poll_n="${poll_n:-0}"
sup_n="${sup_n:-0}"
log "counts: server.py=$dash_n continuous_poll.py=$poll_n supervised=$sup_n"

if [[ "$dash_n" -gt 1 ]] || [[ "$poll_n" -gt 1 ]] || [[ "$sup_n" -gt 0 ]]; then
  log "warn: duplicates remain — inspect with pgrep -af"
  pgrep -af 'dashboard/server.py|continuous_poll|supervised' >>"$LOG" 2>&1 || true
  exit 1
fi

code="$(curl -sf -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:8787/api/build 2>/dev/null || echo 000)"
log "/api/build=$code"
[[ "$code" == "200" ]] || exit 1
log "consolidate_ok"
