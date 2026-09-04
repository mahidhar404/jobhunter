#!/usr/bin/env bash
# Supervised Mac fill worker — survives terminal close.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/logs"

export JOBHUNTER_FILL_WORKER_HOST="${JOBHUNTER_FILL_WORKER_HOST:-0.0.0.0}"
export JOBHUNTER_FILL_WORKER_PORT="${JOBHUNTER_FILL_WORKER_PORT:-8791}"

if [[ -z "${JOBHUNTER_FILL_WORKER_TOKEN:-}" ]]; then
  if [[ -s "$ROOT/logs/fill_worker_token" ]]; then
    export JOBHUNTER_FILL_WORKER_TOKEN="$(tr -d '\n' < "$ROOT/logs/fill_worker_token")"
  else
    echo "Set JOBHUNTER_FILL_WORKER_TOKEN or logs/fill_worker_token" >&2
    exit 1
  fi
fi

PY="$ROOT/.venv/bin/python3"
exec "$PY" -u "$ROOT/scripts/fill_worker.py"
