#!/usr/bin/env bash
# Legacy supervised WSL dashboard loop. Not production.
# GUARD: WSL is DISABLED. Prod is Windows JobHunterNativeStart. Rollback only — see TOOLS.md.
#
# Usage (WSL):
#   ./scripts/run_dashboard_wsl_supervised.sh
#   # or via Mac:
#   ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12 \
#     'cd /home/yoges/job-hunter && ./scripts/run_dashboard_wsl_supervised.sh'
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/logs"

# Singleton — prevent duplicate supervised loops (watchdog + manual start racing).
LOCK_FILE="$ROOT/logs/dashboard_supervised.lock"
exec 8>"$LOCK_FILE"
if ! flock -n 8; then
  existing="$(pgrep -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null | head -1 || true)"
  echo "run_dashboard_wsl_supervised: already running (pid=${existing:-?}) — exit" >&2
  exit 0
fi
echo $$ >"$ROOT/logs/dashboard_supervised.pid"

export JOBHUNTER_DASHBOARD_HOST="${JOBHUNTER_DASHBOARD_HOST:-0.0.0.0}"
export JOBHUNTER_DASHBOARD_PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"
export JOB_HUNTER_UI_LIFECYCLE=0
export JOBS_STORE="${JOBS_STORE:-sqlite}"
# Prod SQLite — never dual-write JSON during HOT unless explicitly exporting backups.
unset JOBS_JSON_EXPORT || true

# Default Mac fill worker over Tailscale (not stale LAN).
export JOBHUNTER_FILL_WORKER_URL="${JOBHUNTER_FILL_WORKER_URL:-http://100.88.62.64:8791}"

if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/logs/dashboard.env"
  set +a
fi

# Re-apply Tailscale default if env file still has a private LAN URL.
if [[ "${JOBHUNTER_FILL_WORKER_URL:-}" =~ ^http://192\.168\. ]] || \
   [[ "${JOBHUNTER_FILL_WORKER_URL:-}" =~ ^http://10\.0\. ]]; then
  echo "warn: FILL_WORKER_URL looks like LAN (${JOBHUNTER_FILL_WORKER_URL}); prefer Tailscale http://100.88.62.64:8791" >&2
fi

if [[ -z "${JOBHUNTER_DASHBOARD_PASSWORD:-}" ]] && [[ ! -s "$ROOT/logs/dashboard_password" ]]; then
  echo "error: set logs/dashboard_password or JOBHUNTER_DASHBOARD_PASSWORD before LAN bind" >&2
  exit 1
fi

PY="${JOBHUNTER_WSL_PY:-/home/yoges/venvs/job-hunter/bin/python3}"
if [[ ! -x "$PY" ]]; then
  PY="$ROOT/.venv/bin/python3"
fi
if [[ ! -x "$PY" ]]; then
  echo "Missing python at $PY" >&2
  exit 1
fi

BACKOFF=2
MAX_BACKOFF=60
while true; do
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) starting dashboard ($PY)" >> "$ROOT/logs/dashboard_wsl_supervised.log"
  set +e
  "$PY" -u "$ROOT/dashboard/server.py" >> "$ROOT/logs/dashboard_wsl.log" 2>&1
  rc=$?
  set -e
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) dashboard exited rc=$rc; restart in ${BACKOFF}s" \
    >> "$ROOT/logs/dashboard_wsl_supervised.log"
  sleep "$BACKOFF"
  if [[ "$BACKOFF" -lt "$MAX_BACKOFF" ]]; then
    BACKOFF=$((BACKOFF * 2))
    if [[ "$BACKOFF" -gt "$MAX_BACKOFF" ]]; then
      BACKOFF=$MAX_BACKOFF
    fi
  fi
done
