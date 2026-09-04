#!/usr/bin/env bash
# Legacy one-shot WSL dashboard (no systemd). Not production.
# GUARD: WSL is DISABLED. Prod is Windows JobHunterNativeStart. Rollback only — see TOOLS.md.
# Run from Windows (elevated for portproxy/firewall on first use):
#   wsl -d Ubuntu -u yoges -e bash -lc "~/job-hunter/scripts/run_dashboard_wsl.sh"
#
# Binds 0.0.0.0:8787 inside WSL. Windows portproxy forwards LAN → WSL IP.
# Requires logs/dashboard_password (or JOBHUNTER_DASHBOARD_PASSWORD) before open bind.

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export JOBHUNTER_DASHBOARD_HOST="${JOBHUNTER_DASHBOARD_HOST:-0.0.0.0}"
export JOBHUNTER_DASHBOARD_PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"
export JOB_HUNTER_UI_LIFECYCLE=0
export JOBS_STORE="${JOBS_STORE:-sqlite}"

# Password files (gitignored) — create on first deploy; see TOOLS.md.
if [[ -z "${JOBHUNTER_DASHBOARD_PASSWORD:-}" ]] && [[ ! -s "$ROOT/logs/dashboard_password" ]]; then
  echo "error: set logs/dashboard_password or JOBHUNTER_DASHBOARD_PASSWORD before LAN bind" >&2
  exit 1
fi

# Optional Mac fill worker (fast_fill only — PartyRock stays on Windows).
# Production default: Mac Tailscale IP (not stale LAN).
# Example override: JOBHUNTER_FILL_WORKER_URL=http://100.88.62.64:8791
export JOBHUNTER_FILL_WORKER_URL="${JOBHUNTER_FILL_WORKER_URL:-http://100.88.62.64:8791}"
# Prod = SQLite. Never enable JOBS_JSON_EXPORT during HOT (dual-write thrash).
unset JOBS_JSON_EXPORT || true

# Persistent PartyRock Chrome (Windows) — login cookies; never wipe the profile.
# Sourced from logs/dashboard.env when present (see restart_dashboard_wsl.sh).
if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/logs/dashboard.env"
  set +a
fi
export PARTYROCK_CHROME_USER_DATA_DIR="${PARTYROCK_CHROME_USER_DATA_DIR:-C:\\Users\\yoges\\AppData\\Local\\JobHunter\\ChromePartyRock}"
export JOB_HUNTER_PARTYROCK_BROWSER="${JOB_HUNTER_PARTYROCK_BROWSER:-C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe}"

PY="$ROOT/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  echo "Missing venv at $PY — run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

mkdir -p "$ROOT/logs"
echo $$ > "$ROOT/logs/dashboard_supervised.pid"
exec "$PY" -u "$ROOT/dashboard/server.py"
