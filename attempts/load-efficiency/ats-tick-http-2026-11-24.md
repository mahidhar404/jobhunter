# ats-tick-http-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — floor-anchor-skip-2026-11-24-composer
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:24-05:00

## Intent

Split ATS tick wall into HTTP wait vs local CPU now that the due-check caches have passed.

## Hypothesis

If one tick records HTTP seconds and local seconds, HTTP ≥ 80% of wall means no further selector cache is the cut.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — HTTP seconds and local seconds on one p50-class tick
- **baseline** — tick p50 5911 ms, pre-cut `_due_ats_units` 0.439s (`measure-next-cuts`)
- **target** — both recorded; health 200; jobs not down; no product edit
- **guardrail** — health 200, no product edit
- **repeat** — metrics tick `family=ats` tick_ms=5911 + nearby `probe` `latency_ms`

## Change

none

## Evidence

pass. HTTP max 0.243s, local ≈ 5.67s on the 5911 ms tick (HTTP 4.1% of wall, not ≥80%). Stop selector-cache branch; wall is local/scheduling.

## Results (immutable)

Tick row (`poll_metrics.jsonl`):

```text
family=ats tick_ms=5911 relevant_new=0 ts=2026-11-24T11:33:11.062133+00:00
```

Probes within ±30s of that ts: 20+ greenhouse probes, **max latency_ms=243**, sum irrelevant (parallel units).

Split (serial upper bound): **http_max_s=0.243**, **local_est_s=5.668** (tick − max probe). **HTTP share 4.1%** → hypothesis branch: **do not open another due-check/selector cache**; next cuts are elsewhere (batch wall / merge), not HTTP-dominated ATS ticks at this p50.

Post-`floor-anchor-skip`, due-check local was already 0.006484s on freeze (`measure-next-cuts` wave).

health 200.

## Addendum