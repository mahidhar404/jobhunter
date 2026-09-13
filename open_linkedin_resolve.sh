#!/bin/bash
# Opens LinkedIn login in the dedicated resolve browser.
#
# **Windows/WSL (production):** regular Google Chrome + persistent profile + CDP
#   C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve  :18801
#   scripts/open_linkedin_windows.ps1  (schtasks /IT when launched remotely)
#
# **macOS:** Chrome for Testing + gitignored linkedin_resolve_profile (legacy)
#
# Leave the window open after sign-in — Resolve ATS attaches via CDP.
# Never: PartyRock/OpenClaw profile (:18800), dashboard UI, or fill profiles.
#
# Usage:
#   ./open_linkedin_resolve.sh
#   ./scripts/linkedin_resolve_login.sh   # same
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"

is_wsl() {
  grep -qi microsoft /proc/version 2>/dev/null
}

if is_wsl || [[ "$(uname -s 2>/dev/null || true)" == MINGW* ]] || [[ "$(uname -s 2>/dev/null || true)" == MSYS* ]]; then
  PS1="${ROOT}/scripts/open_linkedin_windows.ps1"
  WIN_PS1=""
  if command -v wslpath >/dev/null 2>&1; then
    WIN_PS1="$(wslpath -w "$PS1" 2>/dev/null || true)"
  fi
  if [[ -z "${WIN_PS1}" ]]; then
    WIN_PS1="C:\\Users\\yoges\\job-hunter\\scripts\\open_linkedin_windows.ps1"
  fi
  export JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR="${JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR:-C:\\Users\\yoges\\AppData\\Local\\JobHunter\\ChromeLinkedInResolve}"
  echo "Opening LinkedIn login on Windows Chrome (ChromeLinkedInResolve profile)"
  echo "  CDP :${JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT:-18801}"
  echo "  NEVER wipe ChromePartyRock — separate profile."
  if command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$WIN_PS1"
    exit $?
  fi
  echo "error: powershell.exe missing on WSL" >&2
  exit 1
fi

PY="${ROOT}/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  PY=python3
fi

PROFILE="${JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE:-${ROOT}/linkedin_resolve_profile}"
CDP_PORT="${JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT:-18801}"

echo "Opening LinkedIn resolve browser (CfT + CDP :${CDP_PORT})"
echo "  profile=${PROFILE}"
echo "Sign in until feed/home loads, then leave this window open for Resolve ATS."

if ! "$PY" "$ROOT/scripts/linkedin_resolve_profile.py" --login; then
  echo "error: could not start LinkedIn resolve CDP browser." >&2
  echo "Install CfT: python3 -m playwright install chromium" >&2
  exit 1
fi

echo "LinkedIn resolve CDP browser ready (shared login with Resolve ATS)."
exit 0
