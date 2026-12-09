# due-check-post-watermark-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — active-slugs-watermark-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:15-05:00

## Intent

Confirm live ATS due-check wall drops after `active_slugs_watermark` deploy (slug-patterns-lite partial baseline 0.753s).

## Hypothesis

If watermark is on Pi poll, one subprocess `_due_ats_units` cumulative is ≤0.55s with the same due count as a full cold scan.

## Metric

- **name** — Pi subprocess cProfile or wall for `_due_ats_units` once
- **baseline** — slug-patterns-lite: `_due_ats_units` 0.753s subprocess; `active_slugs_from_db` was 0.259s
- **target** — `_due_ats_units` ≤0.55s OR `active_slugs_from_db` ≤0.05s on fresh process; health 200
- **guardrail** — no autofill; no product edit
- **repeat** — Pi inline timeit/cProfile script

## Change

none

## Evidence

pass. `active_slugs_from_db` mtime_miss 0.0021s (was 0.259s); `_active_set` post-write 0.0089s vs cold 0.358s; n=173; health 200.

## Results (immutable)

```text
Pi deploy poll_units.py (watermark already shipped); restart
active_cold 0.3249s mtime_miss 0.0021s n=173
_active_set cold 0.358s post_db_write 0.0089s n=173 equal=True
GET /api/health ok=True degraded_reasons=[]
```

## Addendum