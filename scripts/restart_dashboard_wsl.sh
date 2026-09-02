#!/usr/bin/env bash
# Restart dashboard in WSL (home tree). Sync auth from Windows mount if present.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WIN_ROOT="/mnt/c/Users/yoges/job-hunter"
if [[ -d "$WIN_ROOT/dashboard" ]]; then
  cp "$WIN_ROOT/dashboard/dashboard_auth.py" "$WIN_ROOT/dashboard/server.py" "$ROOT/dashboard/"
fi
if [[ -f "$WIN_ROOT/logs/dashboard.env" ]]; then
  mkdir -p "$ROOT/logs"
  cp "$WIN_ROOT/logs/dashboard.env" "$ROOT/logs/dashboard.env"
fi
PY="${JOBHUNTER_WSL_PY:-/home/yoges/venvs/job-hunter/bin/python3}"
if [[ ! -x "$PY" ]]; then
  PY="$ROOT/.venv/bin/python3"
fi
pkill -f 'dashboard/server.py' 2>/dev/null || true
sleep 2
cd "$ROOT"
if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/logs/dashboard.env"
  set +a
fi
export JOB_HUNTER_UI_LIFECYCLE=0
export JOBHUNTER_DASHBOARD_HOST="${JOBHUNTER_DASHBOARD_HOST:-0.0.0.0}"
mkdir -p "$ROOT/logs"
nohup "$PY" -u "$ROOT/dashboard/server.py" >> "$ROOT/logs/dashboard_wsl.log" 2>&1 &
echo $! > "$ROOT/logs/dashboard_deploy.pid"
sleep 2
echo "PID=$(cat "$ROOT/logs/dashboard_deploy.pid")"
pgrep -af 'dashboard/server.py' || true
