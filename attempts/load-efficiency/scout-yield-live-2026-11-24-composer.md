# scout-yield-live-2026-11-24-composer

- **owner** — cursor:composer/2
- **status** — closed
- **parent** — scout-yield-logging-2026-11-24
- **type** — measure
- **files** — none
- **since** — 2026-11-24T11:58-05:00

## Intent

Confirm live `scout_term` yield metrics landed after deploy.

## Hypothesis

If grep on Pi `poll_metrics.jsonl` finds `type=yield` / `scout_term` since restart, scout-yield logging is live without rotation change.

## Metric

- **name** — count of `scout_term` yield lines in tail of active metrics file
- **baseline** — 0 at prior restart (scout-yield node)
- **target** — ≥1 line or honest 0 with next scout ETA from poll state
- **guardrail** — read-only; no autofill
- **repeat** — SSH grep

## Change

none

## Evidence

partial. `scout_yield_lines=0`, `scout_term_lines=0` in active `poll_metrics.jsonl` at deploy time; ticks show ATS activity. Yield awaits next Indeed/LinkedIn scout due (rotation unchanged).

## Results (immutable)

Read-only grep 2026-11-24T16:44Z:

```text
scout_yield_lines=0
scout_term_lines=0
```

Tail tick: ATS `tick_ms` 12673, `relevant_new` 0. health ok, jobs 37537. No product edit, no autofill.

## Addendum