# is-relevant-self-time-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:25-05:00

## Intent

Decide whether the 69s `is_relevant` cProfile cumulative is title-check CPU or parallel profiler inflate.

## Hypothesis

If 100k title-only `is_relevant` calls on a fixed title list take ≥1s wall, real CPU is material; if <1s, close reject and do not fork regex.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — wall seconds for 100k calls; pass/fail counts on fixed list
- **baseline** — cProfile cum 69.095s on 24-board child (not self-time baseline)
- **target** — record both numbers; ≥1s → fork allowed; <1s → reject, no product edit
- **guardrail** — no autofill; no regex edits in this node; local process only
- **repeat** — `python3` one-liner importing `scrape_ats.is_relevant` or `listing_relevance.is_relevant`

## Change

none

## Evidence

pass (fork rejected). 100k wall **0.932906s** < 1.0s target → cProfile cum 69.095s is parallel inflate, not title-regex CPU. Guardrail: no regex edit; no autofill.

## Results (immutable)

```text
Before (parent ats-batch-real-split):
  Pi cProfile scrape_ats.is_relevant cum 69.095s on 24-board child (wall 28.068s)
  Label in split node: "parallel inflate"

Mac 2026-11-24T12:26-05:00 (scripts on PATH, scrape_ats.is_relevant):
  Fixed titles (10): mix from test_discovery_filters relevance cases
  Precheck: all 10 pass/fail match expected
  N=100000 wall_s=0.932906  trues=50000 falses=50000  per_call_us=9.329

Pi health before: GET /api/health ok=true degraded=[] poll alive web pid 374035

Decision (LEAD_QUEUE is-relevant-self-time): wall <1s → close branch; no is_relevant regex fork

Pi deploy: no product files (measure node files=none). Health re-check after graph sync only.
```

## Addendum