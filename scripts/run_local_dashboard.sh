#!/usr/bin/env bash
# Local web-only dashboard for development. Does not start poll or the worker.
# Never run `python -m jobhunter start` on a laptop: that would be a second writer.
#
# The database is data/local-dev/jobs.db inside this checkout (gitignored).
# It is not the Orange Pi jobs.db. The script refuses any other path.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DB="${JOBHUNTER_JOBS_DB:-$ROOT/data/local-dev/jobs.db}"
case "$DB" in
  "$ROOT"/data/local-dev/*) ;;
  *)
    echo "refusing JOBHUNTER_JOBS_DB=$DB" >&2
    echo "local dashboard only opens ${ROOT}/data/local-dev/" >&2
    exit 1
    ;;
esac
case "$DB" in
  *job-hunter-staging*|*jobs.db.prod*)
    echo "refusing a path that looks like production" >&2
    exit 1
    ;;
esac

mkdir -p "$(dirname "$DB")"

export JOBHUNTER_JOBS_DB="$DB"
export JOBS_STORE=sqlite
export TEST_MODE=1
export JOBHUNTER_DASHBOARD_HOST=127.0.0.1
export JOBHUNTER_DASHBOARD_PORT="${JOBHUNTER_DASHBOARD_PORT:-8787}"
export JOBHUNTER_DISCOVERY_AUTO_RESUME=0
export JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=0
export JOBHUNTER_CONTINUOUS_POLL=0
export JOBHUNTER_SEPARATE_WORKER=1
export PYTHONPATH="${ROOT}/scripts${PYTHONPATH:+:$PYTHONPATH}"

if [[ -x "$ROOT/.venv/bin/python3" ]]; then
  PY="$ROOT/.venv/bin/python3"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then
  PY="$ROOT/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

"$PY" - << 'PY'
import os
from pathlib import Path
import jobs_db

db = Path(os.environ["JOBHUNTER_JOBS_DB"])
jobs_db.set_db_path(db)
jobs_db.init_db(db)
if not jobs_db.db_is_populated(db):
    jobs_db.upsert_jobs_batch(
        [
            {
                "id": "local-fixture-open",
                "status": "discovered",
                "title": "Data Scientist (fixture)",
                "company": "Fixture Labs",
                "apply_url": "https://example.test/jobs/local-fixture-open",
                "source": "fixture",
                "timeline": [],
                "created_at": "2026-12-01T00:00:00Z",
            },
            {
                "id": "local-fixture-ready",
                "status": "ready_for_review",
                "title": "ML Engineer (fixture)",
                "company": "Fixture Labs",
                "apply_url": "https://example.test/jobs/local-fixture-ready",
                "source": "fixture",
                "timeline": [],
                "created_at": "2026-12-02T00:00:00Z",
            },
        ],
        path=db,
    )
    print(f"seeded dummy jobs in {db}")
else:
    print(f"using existing local db {db}")
PY

echo "local dashboard http://127.0.0.1:${JOBHUNTER_DASHBOARD_PORT}  db=${DB}"
echo "web only. prod poll on the Pi is untouched."
exec "$PY" "$ROOT/dashboard/server.py"
