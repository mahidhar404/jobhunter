# inproc-merge-10-2026-11-24

Branched from `do-soon-6-9-2026-11-24`.

## Intent

Remove per-chunk Python interpreter spawn on poll merge by calling dedup and write_discovered in-process (`JOBHUNTER_POLL_MERGE_INPROC=1`).

## Hypothesis

Interpreter startup per `dedup_listings.py` / `write_discovered_jobs.py` child was pure overhead; in-process calls with the same locking and logic would lower merge CPU/RSS without changing which jobs are written.

## Change

- `scripts/dedup_listings.py`: `qualify_listing_files()`
- `scripts/write_discovered_jobs.py`: `run_ingest_qualified()`, `run_ingest_qualified` logging
- `scripts/continuous_poll.py`: `_merge_listing_inproc`, `poll_merge_inproc_enabled()`, shared `_merge_listing_finalize`
- `jobhunter/supervisor.py`: default `JOBHUNTER_POLL_MERGE_INPROC=1` for poll env
- Items **#11** yield-weighted scout and **#12** overlap light ATS GETs deferred (no yield log; 429 risk)

Deploy: rsync four files; `systemctl --user restart jobhunter-prod`; soak.

## Evidence

pass for deploy soak start. partial on long-run merge CPU delta: no before/after merge wall-time A/B in this session; structural check only (no dedup/write children during merges).

## Results (immutable)

Pi (agent 8343fa8f, 2026-11-24 ~05:42 ET):

- `JOBHUNTER_POLL_MERGE_INPROC=1` in poll environ
- `health 200`, `NRestarts=0` after restart
- During merges: **no** `dedup_listings` / `write_discovered_jobs` child processes observed
- Listing prune (#9) still draining: ~**209k** files >2d remain; 4k batches active
- Rollback: set env `0` and restart unit (subprocess path preserved)

Skipped tonight:

- #11 — needs yield log before rotation change
- #12 — needs 304-only board split in `scrape_ats`

## Documents

This file is the full record for the node.