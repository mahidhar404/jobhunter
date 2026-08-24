#!/usr/bin/env python3
"""Fetch one job's record without dumping the whole store into an agent turn.

Usage:
  python3 get_job.py JOB_ID
    Prints that job's JSON object (pretty-printed) to stdout.
    Exits 1 with an error on stderr if not found.

Prefers SQLite (``data/jobs.db``) when enabled; otherwise jobs.json + flock.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs_db import get_job, use_jobs_db  # noqa: E402
from jobs_lock import locked_jobs_for_read  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: get_job.py JOB_ID", file=sys.stderr)
        sys.exit(1)
    job_id = sys.argv[1]
    if use_jobs_db():
        job = get_job(job_id)
        if job is not None:
            print(json.dumps(job, indent=2))
            return
        print(f"no job found with id {job_id!r}", file=sys.stderr)
        sys.exit(1)

    with locked_jobs_for_read() as data:
        for job in data["jobs"]:
            if job["id"] == job_id:
                print(json.dumps(job, indent=2))
                return
    print(f"no job found with id {job_id!r}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
