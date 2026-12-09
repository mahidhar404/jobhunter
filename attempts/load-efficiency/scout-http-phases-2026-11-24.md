# scout-http-phases-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:22-05:00

## Intent

Split the LinkedIn scout tick into HTTP wait vs local work without changing which terms run.

## Hypothesis

If one tick’s phase seconds are recorded, a later cut can target wait only, and term count stays the same.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — phase seconds and term count
- **baseline** — tick 343254 ms, `relevant_new` 0 (`measure-next-cuts`)
- **target** — phases plus term count recorded; health 200; no rotation change
- **guardrail** — health 200, no product edit, same term list
- **repeat** — `poll_metrics.jsonl` tick + `yield` `scout_run` at same ts

## Change

none

## Evidence

pass. HTTP wait 343.011s (subprocess `scout_run` `latency_ms`), local overhead 0.243s (tick wall − run latency), 8 terms. health 200.

## Results (immutable)

From `logs/poll_metrics.jsonl` (+ rotated shards), tick row:

```text
type=tick family=scouts tick_ms=343254 relevant_new=0 ts=2026-11-24T12:12:05.581389+00:00
```

Co-located yield row:

```text
source_id=linkedin yield_kind=scout_run latency_ms=343011
scout_terms=8 (applied scientist … ml platform engineer)
listing_rows=760 skipped_known_total=53 relevant_new=0
ts=2026-11-24T12:12:05.368544+00:00
```

Phases: **HTTP/subprocess ≈ 343.0s**; **local poll path ≈ 0.24s**. Term count **8** (unchanged rotation set). Per-term `scout_term` rows reuse the run-level `latency_ms` (not independent HTTP splits).

## Addendum