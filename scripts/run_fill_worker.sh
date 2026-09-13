#!/usr/bin/env bash
# Mac fill worker — headed fast_fill on local Chrome; Windows dashboard delegates here.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export JOBHUNTER_FILL_WORKER_HOST="${JOBHUNTER_FILL_WORKER_HOST:-127.0.0.1}"
export JOBHUNTER_FILL_WORKER_PORT="${JOBHUNTER_FILL_WORKER_PORT:-8791}"

if [[ -z "${JOBHUNTER_FILL_WORKER_TOKEN:-}" ]]; then
  echo "Set JOBHUNTER_FILL_WORKER_TOKEN (shared secret with Windows dashboard)." >&2
  exit 1
fi

PY="$ROOT/.venv/bin/python3"
if [[ ! -x "$PY" ]]; then
  echo "Missing venv at $PY" >&2
  exit 1
fi

mkdir -p "$ROOT/logs"
exec "$PY" -u "$ROOT/scripts/fill_worker.py"
