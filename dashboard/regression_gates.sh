#!/usr/bin/env bash
# OmniDex dashboard regression gate (UI + server). No fastfill.
# Usage:
#   ./dashboard/regression_gates.sh
#   ./dashboard/regression_gates.sh --self-test
#   ./dashboard/regression_gates.sh --js-only
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${ROOT}/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi
exec "$PY" "${ROOT}/dashboard/regression_gates.py" "$@"
