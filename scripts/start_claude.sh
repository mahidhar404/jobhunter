#!/usr/bin/env bash
# Launch Claude Code in job-hunter with preflight checks.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! "$ROOT/scripts/claude_code_check.sh"; then
  echo "Fix the items above, then re-run: ./scripts/start_claude.sh"
  exit 1
fi

echo "Next: peer mode with Cursor — read CLAUDE.md (loaded automatically). Use a git branch for your work."

if command -v claude >/dev/null 2>&1; then
  exec claude
else
  echo "ERROR: claude CLI not found. Install: npm install -g @anthropic-ai/claude-code"
  exit 1
fi
