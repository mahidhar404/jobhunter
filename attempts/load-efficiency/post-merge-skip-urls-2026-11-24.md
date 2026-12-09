# post-merge-skip-urls-2026-11-24

Branched from `baseline-2026-11-24`. Early-reject analysis: scouts/feeds could skip known ATS URLs before GET, but the skip file could lag fresh merges.

## Intent

Refresh `continuous_poll_skip_urls.json` within seconds after successful merge inserts so scout, builtin, and feed units see new URL keys without waiting for the 15-minute TTL rebuild.

## Hypothesis

Append-only incremental updates from `added_id` rows (slim `get_jobs_by_ids`, no full-store hydrate) would close the staleness gap losslessly; ATS skip-before-GET behavior stays append-only.

## Change

- `scripts/known_job_urls.py`: `append_skip_urls_from_job_ids()` with non-blocking sidecar lock
- `scripts/continuous_poll.py`: `refresh_poll_skip_urls_after_merge()` from `merge_listing()` / shared finalize path
- Tests in `scripts/test_known_job_urls.py`, `scripts/test_continuous_poll.py`
- Deployed to Pi staging via rsync; poll child SIGTERM recycle only (service stayed active)

## Evidence

pass for lossless append and deploy. partial on live merge metric: no `skip-urls +N` log line yet at deploy time (no inserts since recycle); unit tests assert `skip_urls+=3` in merge detail.

## Results (immutable)

Before:

- Skip file refreshed on `SKIP_URLS_CACHE_TTL_S` (900s) or full `prepare_skip_urls` rebuild
- New merge URL keys invisible to scouts up to ~15 minutes

After (2026-11-24 ~04:30 ET deploy):

- Poll child recycled to pid 246523; `jobhunter-prod.service` active, no full unit restart
- Flow: parse `added_id` → hydrate keys → append under lock → bump `_skip_urls_cache`
- Lock busy: logs `skip-urls incremental skipped`; TTL rebuild still backstops
- `FINGERPRINT_GATE` not touched

Tests:

- `test_append_skip_urls_from_job_ids_merges_losslessly` OK
- `test_merge_listing_runs_incremental_repost_merge_before_batch_pipeline` OK

## Documents

This file is the full record for the node.