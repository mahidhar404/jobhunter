#!/bin/bash
# Legacy supervised poll loop. Production on WSL is jobhunter-poll.service
# (or `python -m jobhunter start` on a host without those units — never both).
#
# Default OFF — OmniDex quit does NOT start this. Enable explicitly:
#   JOBHUNTER_CONTINUOUS_POLL=1 ./scripts/run_continuous_poll_supervised.sh
# Or pass --force to the python entrypoint for a one-off.
#
# Does not solve CAPTCHAs, submit applications, or touch fastfill.
# Yields while manual Discover status=running|completing|incomplete.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export JOBHUNTER_CONTINUOUS_POLL="${JOBHUNTER_CONTINUOUS_POLL:-1}"
export JOBHUNTER_CONTINUOUS_POLL_SCOUT="${JOBHUNTER_CONTINUOUS_POLL_SCOUT:-1}"
export JOBHUNTER_ATS_FETCH_MODE="${JOBHUNTER_ATS_FETCH_MODE:-hot}"
export JOBHUNTER_LISTING_CONDITIONAL="${JOBHUNTER_LISTING_CONDITIONAL:-1}"
export JOBHUNTER_FINGERPRINT_GATE="${JOBHUNTER_FINGERPRINT_GATE:-0}"
export JOBHUNTER_UNITS_PER_TICK="${JOBHUNTER_UNITS_PER_TICK:-64}"

mkdir -p "$ROOT/logs"

# Canonical WSL poller is systemd jobhunter-poll.service — do not start a
# second loop from the dashboard supervised helper.
if command -v systemctl >/dev/null 2>&1; then
  if systemctl is-enabled --quiet jobhunter-poll.service 2>/dev/null \
     || systemctl is-active --quiet jobhunter-poll.service 2>/dev/null; then
    echo "continuous_poll: jobhunter-poll.service owns polling — exiting" >&2
    exit 0
  fi
fi

if [[ -f "$ROOT/logs/dashboard.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT/logs/dashboard.env"
  set +a
fi
# Discover / dashboard.env may set LISTING_CONDITIONAL=0. Poll child must 304.
export JOBHUNTER_LISTING_CONDITIONAL=1
export JOBHUNTER_FINGERPRINT_GATE=0
export PYTHONUTF8=1

PY="${JOBHUNTER_WSL_PY:-/home/yoges/venvs/job-hunter/bin/python3}"
if [[ ! -x "$PY" ]]; then
  PY="$ROOT/.venv/bin/python3"
fi
if [[ ! -x "$PY" ]]; then
  PY="/opt/homebrew/bin/python3"
fi

# Portable singleton lock (fcntl) — no external `flock` CLI (missing on macOS).
# Acquire LOCK_EX|LOCK_NB, write pid, then exec continuous_poll.py in the same
# process so the lock FD survives and is released only when the poller exits.
# NOTE: Python 3.4+ opens FDs non-inheritable; must set_inheritable before exec.
exec "$PY" -u - "$ROOT" "$@" <<'PY'
import fcntl
import os
import sys

root = sys.argv[1]
args = sys.argv[2:]
logs = os.path.join(root, "logs")
os.makedirs(logs, exist_ok=True)
lock_path = os.path.join(logs, "continuous_poll_supervised.lock")
pid_path = os.path.join(logs, "continuous_poll_supervised.pid")

lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
try:
    fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    print(
        f"continuous_poll: another supervised loop holds {lock_path} — exiting",
        file=sys.stderr,
    )
    sys.exit(1)

# Keep lock across execve (Python defaults to non-inheritable FDs).
os.set_inheritable(lock_fd, True)

with open(pid_path, "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))

script = os.path.join(root, "scripts", "continuous_poll.py")
os.execv(sys.executable, [sys.executable, "-u", script, *args])
PY
