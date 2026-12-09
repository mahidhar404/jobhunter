# reject-backfill-early-stop

Branched from `prior-lossless-2026-11-23`, which left the `--limit 5` drip CPU-heavy after RSS fell.

## Intent

Stop the JD candidate walk once five fetchable jobs are in hand, so the next drip uses less CPU. Do not restart poll, web, or an in-flight backfill.

## Hypothesis

SQL order is `nextgenfed` then id, and the drip already slices `--limit`. Stopping the scan at that limit would fetch the same jobs and skip the rest of the table.

## Change

None. The hypothesis is false, so no patch was applied and nothing was synced.

## Evidence

fail. `backfill_target_rank` in `scripts/backfill_missing_jds.py` sorts by URL tier (public ATS/API, then other, then doomed), then nextgenfed, then on-disk JD size, then id. `iter_backfill_candidates` passes `limit=0` into the row filter and only then calls `_rank_backfill_targets`. Stopping at the SQL limit would prefer id order over that tier order and would change which five jobs are fetched. That is a freshness change, which this task forbids.

The Pi copy of this file already has `_JD_NEEDS_REVIEW_SQL`, so the stamp-based SQL prefilter from the earlier pass is already in prod. Re-deploying the same selector would be a duplicate.

## Results (immutable)

Rejected before any edit. Fetch priority stays `backfill_target_rank`. No before/after CPU for a new drip, because no new drip code was shipped.
