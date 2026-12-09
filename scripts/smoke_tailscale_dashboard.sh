#!/usr/bin/env bash
# Readonly Mac→Tailscale dashboard smoke (no login required beyond HTTPS reachability).
# Not part of CI. Usage: ./scripts/smoke_tailscale_dashboard.sh
set -euo pipefail
URL="${JOB_HUNTER_DASHBOARD_URL:-https://orangepizero3w.tail393012.ts.net/}"
echo "GET $URL"
code="$(curl -fsS -o /tmp/jh_dash_smoke_body -w '%{http_code}' --max-time 20 "$URL" || true)"
echo "http_code=$code"
if [[ "$code" != "200" && "$code" != "401" && "$code" != "302" && "$code" != "303" ]]; then
  echo "unexpected status" >&2
  exit 1
fi
echo "smoke ok"
