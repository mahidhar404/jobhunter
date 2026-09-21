#!/usr/bin/env bash
# Launch Claude Desktop for peer-mode Claude Code (same repo as Cursor).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ ! -d "/Applications/Claude.app" ]; then
  echo "Claude Desktop not found. Install from https://claude.com/download"
  exit 1
fi

open -a "Claude"
open "$ROOT"

osascript -e 'tell application "Claude" to activate' 2>/dev/null || true

MSG="Code tab → Local → select this folder. CLAUDE.md loads automatically. Peer mode with Cursor — use git branches."
osascript -e "display notification \"$MSG\" with title \"Claude Code + job-hunter\""

echo "Done: Claude launched, Finder opened to $ROOT"
echo ""
echo "In Claude Desktop:"
echo "  1. Code tab → Local"
echo "  2. Select folder: $ROOT"
echo "  3. CLAUDE.md is picked up automatically — no manager prompt to paste"
echo ""
echo "Work on a branch (e.g. claude/my-fix). Cursor works in parallel on other files/branches."
