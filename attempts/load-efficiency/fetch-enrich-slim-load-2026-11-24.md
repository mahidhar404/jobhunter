# fetch-enrich-slim-load-2026-11-24

Branched from `scout-yield-logging-2026-11-24` (same wave).

## Intent

Stop full-store hydrate on manual Fetch JD / Enrich HTTP actions — same lossless pattern as top-5 single-row open.

## Hypothesis

`_locked_job` loads one row from SQLite/JSON; behavior unchanged vs `read_jobs()` + `_job()` for these endpoints.

## Change

`dashboard/http_jobs.py`:

- `_handle_fetch_jd` initial snap via `_locked_job` (not `read_jobs()`).
- `_handle_enrich` first load and post-resolve reload via `_locked_job`.

## Evidence

pass. `_handle_fetch_jd` / `_handle_enrich` no longer call `read_jobs()` for initial snap (grep); deployed with scout-yield rsync + prod restart.

## Results (immutable)

2026-11-24 ~06:03 ET: `dashboard/http_jobs.py` slim load live on Pi. No autofill touched. Manual Fetch JD / Enrich now use `_locked_job` single-row load only.

## Documents

This file is the full record for the node.