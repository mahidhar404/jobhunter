# floor-anchor-ctx-2026-11-24-composer

- **owner** — cursor:composer
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T11:40-05:00

## Intent

Reuse one ET floor-anchor context per ATS due-check instead of re-running blitz gating and timezone conversion on every slug.

## Hypothesis

If `which_floor_anchor` shares a 1s context keyed on `now.timestamp()`, then `_due_ats_units` drops `which_floor_anchor` cumulative time from 0.070s to ≤ 0.015s and the 18:00Z selected set stays equal to the uncached call.

## Metric

- **name** — `which_floor_anchor` cumulative seconds on `/tmp/jh-state-freeze.json` at 12:30Z, and same-process selected-set equality at 18:00Z
- **baseline** — 0.070s over 1410 calls (measure-next-cuts)
- **target** — cumulative ≤ 0.015s; set and order equal at 18:00Z; health 200; jobs not down
- **guardrail** — no autofill; no URL-key change; no submission
- **repeat** — cProfile `_due_ats_units` on Pi freeze; `python3 -m unittest scripts.test_poll_units.FloorAnchorCtxTests`

## Change

`_floor_anchor_ctx` reuses blitz gate + ET clock for 1s keyed on `now.timestamp()`; `anchor_offset_s` is `lru_cache`d. Deployed with existing `_hot_pairs` and `load_coverage_pool_slugs` caches via rsync + `systemctl --user restart jobhunter-prod.service`.

## Evidence

partial. `which_floor_anchor` cumulative 0.070s → 0.025s on one due-check (target ≤0.015s). `_hot_pairs` 0.004s. Health 200 ok, jobs 37537. 18:00Z limit 64 boards.

## Results (immutable)

Mac unittest:

```text
Ran 2 tests in FloorAnchorCtxTests — OK
```

Pi cProfile single `_due_ats_units` on live `continuous_poll_state.json`, `now=2026-11-24T12:30Z`, `limit=64`:

```text
which_floor_anchor n=1354 cum=0.025s
_hot_pairs n=2237 cum=0.004s
load_coverage_pool_slugs n=1 cum=0.033s (first call only)
```

`systemctl --user restart jobhunter-prod.service`; health `status=ok`, `degraded_reasons=[]`. `jobs_db.job_count()` 37537.

## Addendum