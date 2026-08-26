#!/bin/bash
# Optional launchd wrapper for the job-hunter dashboard server.
# Prefer dashboard/launch_dashboard.sh (Desktop app) — that path ties the
# server lifetime to open UI tabs via heartbeat/shutdown. Do NOT use
# KeepAlive=true with UI lifecycle=1: launchd would resurrect the server after
# the dashboard window closes. With JOB_HUNTER_UI_LIFECYCLE=0 (phone/Tailscale),
# KeepAlive=true is correct so a crash does not leave the phone unreachable.
# CHR2-009: resolve repo from this script (no hardcoded absolute path).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export JOBHUNTER_DASHBOARD_PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"

# Tailscale phone access: password file/env → bind 0.0.0.0 unless HOST set.
# Server refuses open bind without auth (_assert_bind_allowed).
if [[ -z "${JOBHUNTER_DASHBOARD_HOST:-}" ]]; then
  if [[ -n "${JOBHUNTER_DASHBOARD_PASSWORD:-}" ]] \
    || [[ -s "$ROOT/logs/dashboard_password" ]]; then
    export JOBHUNTER_DASHBOARD_HOST="0.0.0.0"
  else
    export JOBHUNTER_DASHBOARD_HOST="127.0.0.1"
  fi
fi

# Headless / phone / Tailscale: never quit when no Desktop UI tab is open.
# Force off even if the parent shell exported JOB_HUNTER_UI_LIFECYCLE=1
# (launch_dashboard.sh default) — otherwise remote access dies after Quit.
export JOB_HUNTER_UI_LIFECYCLE=0

PY="$ROOT/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  PY="/opt/homebrew/bin/python3"
fi
echo $$ > "$ROOT/logs/dashboard_supervised.pid"
exec "$PY" -u "$ROOT/dashboard/server.py"
