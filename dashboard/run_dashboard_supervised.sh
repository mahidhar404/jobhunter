#!/bin/bash
# Mac-local always-on wrapper. Not production (Windows JobHunterNativeStart hosts :8787).
# Never run `python -m jobhunter start` on Mac while Windows owns jobs.db.
# Desktop OmniDex quit (lifecycle=1) bootouts this LaunchAgent and kills :8787.
# To restore phone access after quitting OmniDex, reload explicitly, e.g.:
#   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.jobhunter.dashboard-server.plist
# Or run this script manually in a terminal (JOB_HUNTER_UI_LIFECYCLE=0).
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
