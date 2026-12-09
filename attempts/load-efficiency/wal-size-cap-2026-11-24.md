# wal-size-cap-2026-11-24

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — dedup-url-cache-2026-11-24
- **type** — change
- **files** — `scripts/jobs_db.py`, `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`
- **since** — 2026-11-24T06:10-05:00

Code edit started before claim lines existed. Metric below is the pass line for the close. Live `jobs.db-wal` had already returned to 0 bytes before the restart that loaded this patch, so a live 228MB→small movement is not available as this node’s result.

## Intent

Cap the jobs WAL file so a checkpoint can shrink it instead of leaving the high-water mark.

## Hypothesis

If write connections set `PRAGMA journal_size_limit` and an idle checkpoint uses `TRUNCATE` when the file is still over that cap, then a WAL that starts above 32,768 bytes ends at or under 32,768 bytes without changing job rows.

Belief this fork changes: n/a — root under the new record.

## Metric

- **name** — WAL file bytes after `passive_checkpoint_jobs_db` when the file starts above the test cap
- **baseline** — Pi `/tmp` experiment before the patch: `PASSIVE` left 2,562,672 bytes (busy 0, 622/622). Prod file had sat at 239,190,752 bytes while checkpoints reported tens of frames.
- **target** — `test_passive_checkpoint_shrinks_wal_above_cap` reports `wal_after` ≤ 32768 with `wal_before` > 32768. Live `data/jobs.db-wal` ≤ 33554432.
- **guardrail** — health 200, job count not down, search lag 0, no autofill
- **repeat** — `.venv/bin/python3 -m unittest scripts.test_listing_retention.PruneOldListingsTests.test_passive_checkpoint_shrinks_wal_above_cap`; on the Pi, `stat -c %s data/jobs.db-wal`

## Change

`jobs_db.wal_journal_size_limit` default 32 MiB on write `connect`. `passive_checkpoint_jobs_db` records bytes and runs `wal_checkpoint(TRUNCATE)` when the file is still over the cap and `busy=0`. Poll log adds `wal=before->after`.

No further product edit in this close.

## Evidence

partial. Unit test passed (`wal_after` ≤ 32768). Live file is 0 bytes, which was already true before this restart, so the deploy did not shrink the earlier 239,190,752-byte file. Passed: test shrink. Failed: live before/after caused by this patch. Next: stop — leave the cap, no second WAL change.

## Results (immutable)

2026-11-24T06:33-05:00.

Repeat: `.venv/bin/python3 -m unittest scripts.test_listing_retention.PruneOldListingsTests.test_passive_checkpoint_shrinks_wal_above_cap -v`

```text
test_passive_checkpoint_shrinks_wal_above_cap ... ok
Ran 1 test in 0.018s
OK
```

The test asserts `wal_before` > 32768 and `wal_after` ≤ 32768. It does not print the byte counts.

Pi, after the restart that loaded the patch: `stat -c %s data/jobs.db-wal` → `0`. `jobs` 37351, `job_search` 37351, lag 0. `GET /api/health` 200.

Pre-restart stat in the same session, before rsync: `WAL=0`. The 239,190,752-byte stick was earlier the same morning and had already cleared before this patch’s restart. Guardrail held. Live shrink target for that stick was not produced by this node.

## Addendum
