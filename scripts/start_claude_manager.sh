#!/usr/bin/env bash
# Launch Claude Code as Manager (fastfill program) with preflight + prompt reminder.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PROMPT_FILE="$ROOT/skyvern_runtime/manager_bridge/CLAUDE_MANAGER_PROMPT.md"

if ! "$ROOT/scripts/claude_code_check.sh"; then
  echo "Fix the items above, then re-run: ./scripts/start_claude_manager.sh"
  exit 1
fi

echo "--- CLAUDE_MANAGER_PROMPT.md (first 5 lines) ---"
head -n 5 "$PROMPT_FILE"
echo "---"
echo ""
echo "Run: claude"
echo "First message: paste the full contents of:"
echo "  $PROMPT_FILE"
echo ""

if command -v claude >/dev/null 2>&1; then
  exec claude
else
  echo "ERROR: claude CLI not found. Install: npm install -g @anthropic-ai/claude-code"
  exit 1
fi
