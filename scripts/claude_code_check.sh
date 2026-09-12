#!/usr/bin/env bash
# Minimal preflight for Claude Code sessions in job-hunter.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ok=0
fail=0

check() {
  local label="$1"
  shift
  if "$@"; then
    echo "OK   $label"
    ok=$((ok + 1))
  else
    echo "MISS $label"
    fail=$((fail + 1))
  fi
}

check "claude CLI on PATH" command -v claude >/dev/null 2>&1
check "cwd is job-hunter repo" test -f AGENTS.md -a -f PLAYBOOK.md
check "main venv (.venv)" test -x "$ROOT/.venv/bin/python3"
check "fastfill venv" test -x "$ROOT/skyvern_runtime/venv/bin/python"
check "manager_bridge/inbox" test -d "$ROOT/skyvern_runtime/manager_bridge/inbox"
check "manager_bridge/outbox" test -d "$ROOT/skyvern_runtime/manager_bridge/outbox"
check "manager_bridge/in_progress" test -d "$ROOT/skyvern_runtime/manager_bridge/in_progress"

if [ "$fail" -eq 0 ]; then
  echo "READY ($ok checks passed)"
  exit 0
else
  echo "NOT READY ($fail missing, $ok passed)"
  exit 1
fi
