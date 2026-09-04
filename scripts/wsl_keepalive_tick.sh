#!/usr/bin/env bash
# GUARD: WSL systemd trio is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not run this unless rolling back (see TOOLS.md). Do not enable JobHunterWSLWatchdog.
# One-shot WSL health tick (called from Windows watchdog every ~10m).
# Rollback path: systemd only — no supervised bash loops.
set -euo pipefail
ROOT="${JOBHUNTER_ROOT:-/home/yoges/job-hunter}"
if [[ ! -d "$ROOT/dashboard" ]] && [[ -d /mnt/c/Users/yoges/job-hunter/dashboard ]]; then
  ROOT="/mnt/c/Users/yoges/job-hunter"
fi
PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"
LOG="$ROOT/logs/wsl_keepalive_tick.log"
if [[ -f "$ROOT/logs/NATIVE_WINDOWS_BIND" ]] || [[ -f /mnt/c/Users/yoges/job-hunter/logs/NATIVE_WINDOWS_BIND ]]; then
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) native Windows bind — skip WSL restart" >>"$LOG"
  exit 0
fi
LOG_MAX_BYTES="${JOBHUNTER_LOG_MAX_BYTES:-52428800}"
mkdir -p "$ROOT/logs"

ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }

trim_log() {
  local path="$1" size
  [[ -f "$path" ]] || return 0
  size="$(wc -c <"$path")"
  if (( size > LOG_MAX_BYTES )); then
    # Preserve one recoverable generation, then truncate in place so the
    # service's already-open append descriptor continues to work.
    cp -f -- "$path" "${path}.1"
    : >"$path"
  fi
}

trim_log "$LOG"
trim_log "$ROOT/logs/dashboard_wsl.log"
trim_log "$ROOT/logs/continuous_poll_supervised.log"

http_code() {
  curl -sf -o /dev/null -w '%{http_code}' --max-time 8 "http://127.0.0.1:${PORT}/api/build" 2>/dev/null || echo "000"
}

systemd_dashboard() {
  systemctl is-enabled jobhunter-dashboard.service >/dev/null 2>&1
}

# Legacy supervised loops must not run alongside systemd (duplicate server.py / poll).
if systemd_dashboard; then
  if pgrep -f 'run_dashboard_wsl_supervised.sh' >/dev/null 2>&1; then
    echo "$(ts) killing legacy run_dashboard_wsl_supervised.sh" >>"$LOG"
    pkill -f 'run_dashboard_wsl_supervised.sh' 2>/dev/null || true
  fi
  if pgrep -f 'run_continuous_poll_supervised.sh' >/dev/null 2>&1; then
    echo "$(ts) killing legacy run_continuous_poll_supervised.sh" >>"$LOG"
    pkill -f 'run_continuous_poll_supervised.sh' 2>/dev/null || true
  fi
fi

code="$(http_code)"
if [[ "$code" != "200" ]]; then
  echo "$(ts) dashboard /api/build=$code — restarting" >>"$LOG"
  if systemd_dashboard; then
    sudo /usr/bin/systemctl restart jobhunter-dashboard.service >>"$LOG" 2>&1 || true
  else
    "$ROOT/scripts/restart_dashboard_wsl.sh" >>"$LOG" 2>&1 || true
  fi
  sleep 5
  code="$(http_code)"
  echo "$(ts) after restart /api/build=$code" >>"$LOG"
else
  echo "$(ts) dashboard ok" >>"$LOG"
fi

if [[ "${JOBHUNTER_KEEPALIVE_RESTART_POLL:-1}" == "1" ]]; then
  if systemd_dashboard; then
    if ! systemctl is-active jobhunter-poll.service >/dev/null 2>&1; then
      echo "$(ts) jobhunter-poll inactive — systemctl start" >>"$LOG"
      sudo /usr/bin/systemctl start jobhunter-poll.service >>"$LOG" 2>&1 || true
    fi
  elif ! pgrep -f 'continuous_poll.py' >/dev/null 2>&1; then
    echo "$(ts) continuous_poll missing — starting supervised poll (legacy)" >>"$LOG"
    cd "$ROOT"
    if [[ -f "$ROOT/logs/dashboard.env" ]]; then
      set -a
      # shellcheck disable=SC1091
      source "$ROOT/logs/dashboard.env"
      set +a
    fi
    nohup "$ROOT/scripts/run_continuous_poll_supervised.sh" \
      >>"$ROOT/logs/continuous_poll_supervised.log" 2>&1 &
    echo "$(ts) poll supervisor pid=$!" >>"$LOG"
  fi
fi
