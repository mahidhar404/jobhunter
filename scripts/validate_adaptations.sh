#!/usr/bin/env bash
# Wrapper for scripts/validate_adaptations.py
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$ROOT/.venv/bin/python3" "$ROOT/scripts/validate_adaptations.py" "$@"
