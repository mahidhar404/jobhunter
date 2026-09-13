#!/usr/bin/env bash
# GUARD: WSL systemd trio is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not run this unless rolling back (see TOOLS.md). Do not enable JobHunterWSLWatchdog.
# Restart dashboard in WSL (home tree). Sync auth from Windows mount if present.
# Rollback only: systemd jobhunter-dashboard.service.
# Supervised bash is leftover only when systemd is not installed — not a second prod path.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WIN_ROOT="/mnt/c/Users/yoges/job-hunter"

# Prefer WSL home tree; optionally refresh auth/server from Windows mount.
if [[ -d "$WIN_ROOT/dashboard" ]]; then
  cp "$WIN_ROOT/dashboard/dashboard_auth.py" "$WIN_ROOT/dashboard/server.py" "$ROOT/dashboard/" 2>/dev/null || true
  # Also sync extracted helpers when present on the Windows mount.
  for f in discovery_normalize.py poll_discovery_pause.py poll_orchestrator.py discovery_sources.py; do
    if [[ -f "$WIN_ROOT/dashboard/$f" ]]; then
      cp "$WIN_ROOT/dashboard/$f" "$ROOT/dashboard/" 2>/dev/null || true
    fi
  done
fi
# Sync lean-poll runtime when present on the Windows mount.
if [[ -d "$WIN_ROOT/scripts" ]]; then
  for f in continuous_poll.py poll_units.py poll_batch_pipeline.py discovery_complete.py scrape_himalayas.py scrape_rss_feeds.py; do
    if [[ -f "$WIN_ROOT/scripts/$f" ]]; then
      cp "$WIN_ROOT/scripts/$f" "$ROOT/scripts/" 2>/dev/null || true
    fi
  done
  if [[ -f "$WIN_ROOT/dashboard/static/app.js" ]]; then
    mkdir -p "$ROOT/dashboard/static"
    cp "$WIN_ROOT/dashboard/static/app.js" "$ROOT/dashboard/static/" 2>/dev/null || true
  fi
fi
if [[ -f "$WIN_ROOT/logs/dashboard.env" ]]; then
  mkdir -p "$ROOT/logs"
  cp "$WIN_ROOT/logs/dashboard.env" "$ROOT/logs/dashboard.env"
fi
# systemd EnvironmentFile rejects `export` prefixes; bash source accepts plain KEY=val.
if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  if grep -q '^export ' "$ROOT/logs/dashboard.env" 2>/dev/null; then
    sed -i 's/^export //' "$ROOT/logs/dashboard.env" 2>/dev/null \
      || sed -i '' 's/^export //' "$ROOT/logs/dashboard.env"
    echo "warn: stripped export prefixes from logs/dashboard.env" >&2
  fi
fi
# Mac fill worker callbacks must hit Windows Tailscale, not WSL/Windows localhost.
if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  if grep -q 'JOBHUNTER_FILL_WORKER_CALLBACK_HOST=127\.0\.0\.1' "$ROOT/logs/dashboard.env" 2>/dev/null \
    || grep -q 'JOBHUNTER_FILL_WORKER_CALLBACK_HOST=localhost' "$ROOT/logs/dashboard.env" 2>/dev/null; then
    sed -i 's/JOBHUNTER_FILL_WORKER_CALLBACK_HOST=127\.0\.0\.1/JOBHUNTER_FILL_WORKER_CALLBACK_HOST=100.105.181.12/' \
      "$ROOT/logs/dashboard.env" 2>/dev/null \
      || sed -i '' 's/JOBHUNTER_FILL_WORKER_CALLBACK_HOST=127\.0\.0\.1/JOBHUNTER_FILL_WORKER_CALLBACK_HOST=100.105.181.12/' \
        "$ROOT/logs/dashboard.env"
    echo "warn: rewrote FILL_WORKER_CALLBACK_HOST localhost → 100.105.181.12" >&2
  fi
fi

PY="${JOBHUNTER_WSL_PY:-/home/yoges/venvs/job-hunter/bin/python3}"
if [[ ! -x "$PY" ]]; then
  PY="$ROOT/.venv/bin/python3"
fi

PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"
LOCK_FILE="$ROOT/logs/dashboard_restart.lock"
mkdir -p "$ROOT/logs"

# Prevent concurrent restarts (sync --restart + keepalive tick racing → EADDRINUSE).
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "warn: another dashboard restart in progress — skipping" >&2
  exit 0
fi

wait_port_free() {
  local port="$1" tries=15
  while [[ "$tries" -gt 0 ]]; do
    if ! ss -tln 2>/dev/null | grep -q ":${port} "; then
      return 0
    fi
    sleep 1
    tries=$((tries - 1))
  done
  return 1
}

systemd_dashboard() {
  systemctl is-enabled jobhunter-dashboard.service >/dev/null 2>&1
}

supervised_pid() {
  pgrep -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null | head -1
}

# Rollback only: systemd owns dashboard — recycle via systemctl, never supervised.
if systemd_dashboard; then
  echo "systemd enabled — restarting jobhunter-dashboard.service" >&2
  pkill -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null || true
  sudo /usr/bin/systemctl restart jobhunter-dashboard.service
  sleep 3
  if command -v curl >/dev/null 2>&1; then
    curl -sS -m 3 "http://127.0.0.1:${PORT}/api/build" || true
    echo
  fi
  exit 0
fi

# Legacy supervised path (only when systemd is not installed).
if spid="$(supervised_pid)"; then
  echo "supervised running pid=$spid — recycling server.py only" >&2
  pkill -f 'dashboard/server.py' 2>/dev/null || true
  sleep 2
  if ! wait_port_free "$PORT"; then
    echo "warn: port :$PORT still bound after recycle — may be root-owned" >&2
  fi
  if pgrep -af 'dashboard/server.py' >/dev/null 2>&1; then
    echo "warn: server.py still running — may need root kill (sync_to_wsl.sh --restart)" >&2
  fi
  sleep 3
  if command -v curl >/dev/null 2>&1; then
    curl -sS -m 3 "http://127.0.0.1:${PORT}/api/build" || true
    echo
  fi
  exit 0
fi

# Cold start: kill any stale server, then launch supervised once.
pkill -f 'dashboard/server.py' 2>/dev/null || true
pkill -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null || true
sleep 2
wait_port_free "$PORT" || echo "warn: port :$PORT still bound before cold start" >&2
if pgrep -af 'dashboard/server.py' >/dev/null 2>&1; then
  echo "warn: dashboard/server.py still running after pkill — may be root-owned; sync_to_wsl.sh --restart uses root kill" >&2
fi

cd "$ROOT"
if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/logs/dashboard.env"
  set +a
fi

export JOB_HUNTER_UI_LIFECYCLE=0
export JOBHUNTER_DASHBOARD_HOST="${JOBHUNTER_DASHBOARD_HOST:-0.0.0.0}"
export JOBS_STORE="${JOBS_STORE:-sqlite}"
# Tailscale Mac fill worker (override via dashboard.env).
export JOBHUNTER_FILL_WORKER_URL="${JOBHUNTER_FILL_WORKER_URL:-http://100.88.62.64:8791}"
unset JOBS_JSON_EXPORT || true

mkdir -p "$ROOT/logs"

USE_SUPERVISED="${JOBHUNTER_DASHBOARD_SUPERVISED:-1}"
if [[ "$USE_SUPERVISED" == "1" ]]; then
  nohup "$ROOT/scripts/run_dashboard_wsl_supervised.sh" \
    >> "$ROOT/logs/dashboard_wsl_supervised.log" 2>&1 &
  echo $! > "$ROOT/logs/dashboard_deploy.pid"
else
  nohup "$PY" -u "$ROOT/dashboard/server.py" >> "$ROOT/logs/dashboard_wsl.log" 2>&1 &
  echo $! > "$ROOT/logs/dashboard_deploy.pid"
fi

sleep 3
echo "PID=$(cat "$ROOT/logs/dashboard_deploy.pid")"
pgrep -af 'dashboard/server.py' || echo "warn: server.py not yet visible in pgrep"
# Quick bind smoke (best-effort)
if command -v curl >/dev/null 2>&1; then
  curl -sS -m 3 "http://127.0.0.1:${JOBHUNTER_DASHBOARD_PORT:-8787}/api/build" || true
  echo
fi
