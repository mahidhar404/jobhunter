# metrics-rotate-prune-2026-11-24-composer

- **owner** — cursor:composer
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/poll_log.py`, `scripts/continuous_poll.py`, `scripts/test_poll_log_prune.py`
- **since** — 2026-11-24T11:40-05:00

## Intent

Drop excess `poll_metrics.jsonl.N` rotated shards so logs disk does not keep ~90MB of stale metrics history.

## Hypothesis

If retention prunes shards above `KEEP_ROTATED` and `KEEP_ROTATED` is 12, then Pi logs bytes under `logs/poll_metrics.jsonl*` fall from ~88MB to ≤ 50MB without changing live poll metrics or coverage.

## Metric

- **name** — total bytes of `logs/poll_metrics.jsonl*`
- **baseline** — ~88MB (7×11MB shards + active file on Pi 2026-11-24)
- **target** — ≤ 50MB after one retention pass; health 200; jobs not down
- **guardrail** — no autofill; active `poll_metrics.jsonl` not deleted; poll still writes metrics
- **repeat** — `du -cb logs/poll_metrics.jsonl*` on Pi; unit test `test_poll_log_prune.py`

## Change

`KEEP_ROTATED` 20 → 5; `prune_excess_rotated_metrics` drops shards with index > keep; retention thread calls it each listing batch.

## Evidence

partial. Total `poll_metrics.jsonl*` bytes 81076316 → 60110552 (−21MB); target ≤50MB not met (60MB remains with five 11MB shards + active). Deleted shards `.6` and `.7`. Health 200 ok after restart; jobs 37537; poll metrics still append.

## Results (immutable)

Unit test `scripts.test_poll_log_prune` — OK.

Pi before prune: `du -cb logs/poll_metrics.jsonl*` → 81076316.

`prune_excess_rotated_metrics(logs, keep=5)` → `{'deleted': 2, 'bytes': 20971965, 'keep': 5}`.

After: `du -cb` → 60110552.

## Addendum