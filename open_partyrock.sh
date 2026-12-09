#!/bin/bash
# Opens PartyRock in the persistent automation profile + CDP :18800
# so login is shared with scripts/tailor_resume.py / dashboard Start.
#
# **Windows / WSL (authoritative):** Google Chrome +
#   C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock
#   (env: PARTYROCK_CHROME_USER_DATA_DIR). Yogesh signed in 2026-09-02 —
#   NEVER wipe that user-data-dir.
#
# **macOS (fill client only — not PartyRock for the split architecture):**
#   Chrome for Testing + ~/.openclaw/browser/openclaw/user-data (CHR2-001).
#   Prefer Windows for real PartyRock login.
#
# URL comes from partyrock.json via scripts/partyrock_config.py:
#   Real / Test Mode OFF (default): Best-Resume-v1
#   Test Mode ON / TEST_MODE=1:     Best-Resume-v1
#
# Usage:
#   ./open_partyrock.sh                        # Real app (production default)
#   ./open_partyrock.sh --test                 # partyrock.json test key (Best-Resume-v1)
#   ./open_partyrock.sh --real                 # partyrock.json real key (same URL in prod)
#   TEST_MODE=1 ./open_partyrock.sh            # via env (same Best-Resume-v1 in prod)
# Windows PowerShell helper:
#   powershell -ExecutionPolicy Bypass -File scripts/open_partyrock_windows.ps1
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PY="${ROOT}/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  PY=python3
fi

ARGS=()
PS_FLAG=""
case "${1:-}" in
  --real|-r|real) ARGS=(--real); PS_FLAG="-Real" ;;
  --test|-t|test) ARGS=(--test-mode); PS_FLAG="-Test" ;;
  "") ;;
  *)
    echo "usage: $0 [--test|--real]" >&2
    exit 2
    ;;
esac

# bash 3.2 (macOS default) errors on "${ARGS[@]}" with set -u when empty;
# ${ARGS[@]+...} guard keeps no-args (production real) working.
URL="$("$PY" "$ROOT/scripts/partyrock_config.py" ${ARGS[@]+"${ARGS[@]}"})"

is_wsl() {
  [[ -f /proc/sys/fs/binfmt_misc/WSLInterop ]] && return 0
  grep -qi microsoft /proc/version 2>/dev/null
}

if is_wsl || [[ "$(uname -s 2>/dev/null || true)" == MINGW* ]] || [[ "$(uname -s 2>/dev/null || true)" == MSYS* ]]; then
  # Prefer the Windows PowerShell helper (correct Win32 user-data-dir).
  PS1="${ROOT}/scripts/open_partyrock_windows.ps1"
  WIN_PS1=""
  if command -v wslpath >/dev/null 2>&1; then
    WIN_PS1="$(wslpath -w "$PS1" 2>/dev/null || true)"
  fi
  if [[ -z "${WIN_PS1}" ]]; then
    WIN_PS1="C:\\Users\\yoges\\job-hunter\\scripts\\open_partyrock_windows.ps1"
  fi
  echo "Opening PartyRock on Windows Chrome (persistent ChromePartyRock profile)"
  echo "  URL=$URL"
  echo "  NEVER wipe C:\\Users\\yoges\\AppData\\Local\\JobHunter\\ChromePartyRock"
  if command -v powershell.exe >/dev/null 2>&1; then
    # shellcheck disable=SC2086
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$WIN_PS1" $PS_FLAG
    exit $?
  fi
  echo "warn: powershell.exe missing — falling back to chrome_for_testing.py" >&2
fi

OPENCLAW_PROFILE="${HOME}/.openclaw/browser/openclaw/user-data"
OPENCLAW_CDP_PORT=18800
PROFILE="$("$PY" -c "from chrome_for_testing import partyrock_user_data_dir; print(partyrock_user_data_dir())" 2>/dev/null || echo "$OPENCLAW_PROFILE")"

echo "Opening PartyRock (CDP :${OPENCLAW_CDP_PORT}): $URL"
echo "  profile=${PROFILE}"
echo "  (Mac CfT path — prefer Windows PartyRock for production login)"

# Drop stale Chromium singleton files when no live process holds the profile
# (CHR-005). Skipped automatically on WSL/Windows inside chrome_for_testing.py.
clear_stale_profile_locks() {
  local profile="$1"
  local pids
  pids="$(/usr/bin/pgrep -f -- "--user-data-dir=${profile}" 2>/dev/null || true)"
  if [[ -n "${pids}" ]]; then
    return 0
  fi
  # Never touch the Windows ChromePartyRock tree from macOS helpers.
  case "${profile}" in
    *ChromePartyRock*|*JobHunter*) return 0 ;;
  esac
  rm -f \
    "${profile}/SingletonLock" \
    "${profile}/SingletonSocket" \
    "${profile}/SingletonCookie" \
    2>/dev/null || true
}

clear_stale_profile_locks "$PROFILE"

if ! "$PY" "$ROOT/scripts/chrome_for_testing.py" --ensure-partyrock --open-url "$URL"; then
  echo "error: could not start PartyRock browser / CDP." >&2
  echo "Windows: scripts/open_partyrock_windows.ps1" >&2
  echo "macOS: python3 -m playwright install chromium" >&2
  echo "Or set JOB_HUNTER_PARTYROCK_BROWSER + PARTYROCK_CHROME_USER_DATA_DIR." >&2
  exit 1
fi

echo "PartyRock tab opened (shared login with tailor)."
exit 0
