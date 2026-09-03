#!/usr/bin/env bash
# Install passwordless sudo for job-hunter systemd units (WSL).
# Run once as root: wsl -d Ubuntu -u root -- ./scripts/install_wsl_sudoers.sh
set -euo pipefail
DEST="/etc/sudoers.d/jobhunter"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

cat >"$TMP" <<'EOF'
# job-hunter watchdog tick may restart services as yoges without a password
yoges ALL=(ALL) NOPASSWD: /usr/bin/systemctl start jobhunter-dashboard.service, /usr/bin/systemctl stop jobhunter-dashboard.service, /usr/bin/systemctl restart jobhunter-dashboard.service, /usr/bin/systemctl start jobhunter-poll.service, /usr/bin/systemctl stop jobhunter-poll.service, /usr/bin/systemctl restart jobhunter-poll.service, /usr/bin/systemctl start jobhunter-worker.service, /usr/bin/systemctl stop jobhunter-worker.service, /usr/bin/systemctl restart jobhunter-worker.service, /usr/bin/systemctl enable jobhunter-dashboard.service, /usr/bin/systemctl enable jobhunter-poll.service, /usr/bin/systemctl enable jobhunter-worker.service
EOF

chmod 440 "$TMP"
visudo -cf "$TMP"
install -m 440 "$TMP" "$DEST"
echo "installed $DEST"
