# metrics-keep4-2026-11-24-composer

- **owner** — cursor:composer
- **status** — closed
- **parent** — metrics-rotate-prune-2026-11-24-composer
- **type** — fork
- **files** — `scripts/poll_log.py`, `scripts/test_poll_log_prune.py`
- **since** — 2026-11-24T11:50-05:00

## Intent

Finish poll_metrics disk cap: keep four rotated shards, not five.

## Hypothesis

If `KEEP_ROTATED` is 4 and excess `.5` is pruned on deploy, total `poll_metrics.jsonl*` bytes fall from 60110552 to ≤ 52428800 without losing live metrics.

Belief this fork changes: four 10MB shards plus active file fits under 50MB.

## Metric

- **name** — `du -cb logs/poll_metrics.jsonl*` bytes on Pi
- **baseline** — 60110552 (parent partial)
- **target** — ≤ 52428800; health 200
- **guardrail** — no autofill; active file retained
- **repeat** — `du -cb`; `test_poll_log_prune.py`

## Change

`KEEP_ROTATED` 5 → 4; unit test keep=4 case; one-shot prune on Pi deletes shard `.5`.

## Evidence

pass. poll_metrics bytes 60211318 → 49739658 after prune + restart (target ≤52428800). Deleted 1 shard (~10MB). health ok.

## Results (immutable)

`test_poll_log_prune` — OK.

Pi:

```text
prune {'deleted': 1, 'bytes': 10485769, 'keep': 4}
du total 49725549 (pre-restart)
post-restart total 49739658
```

4 rotated shards + active file; health ok; jobs 37537.

## Addendum