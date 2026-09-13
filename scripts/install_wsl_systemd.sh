#!/usr/bin/env bash
# GUARD: WSL systemd trio is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not run this unless rolling back (see TOOLS.md). Do not enable JobHunterWSLWatchdog.
# Install job-hunter systemd units in WSL (requires [boot] systemd=true in /etc/wsl.conf).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="/etc/systemd/system"

if ! systemctl is-system-running >/dev/null 2>&1; then
  echo "error: systemd not running in WSL — add [boot] systemd=true to /etc/wsl.conf and wsl --shutdown" >&2
  exit 1
fi

for unit in jobhunter-dashboard jobhunter-poll jobhunter-worker; do
  sudo cp "$ROOT/scripts/systemd/${unit}.service" "$UNIT_DIR/${unit}.service"
done
sudo systemctl daemon-reload
sudo systemctl enable jobhunter-dashboard.service jobhunter-poll.service jobhunter-worker.service
echo "enabled jobhunter-dashboard + jobhunter-poll + jobhunter-worker (start with: sudo systemctl start jobhunter-dashboard jobhunter-poll jobhunter-worker)"
