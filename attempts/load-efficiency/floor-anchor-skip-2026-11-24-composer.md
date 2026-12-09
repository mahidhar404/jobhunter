# floor-anchor-skip-2026-11-24-composer

- **owner** — cursor:composer
- **status** — closed
- **parent** — floor-anchor-ctx-2026-11-24-composer
- **type** — fork
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T11:50-05:00

## Intent

Skip per-slug floor-anchor work when `now` is outside every jittered anchor band.

## Hypothesis

If `_floor_anchor_ctx` sets `bands_ok` once from `now_s`, then away from anchors `which_floor_anchor` cumulative on the 12:30Z freeze drops from 0.025s to ≤ 0.015s with the same due set at 18:00Z.

Belief this fork changes: most due-checks run outside anchor windows, so per-key sha256 was unnecessary.

## Metric

- **name** — `which_floor_anchor` cumulative seconds on Pi freeze at 12:30Z
- **baseline** — 0.025s (parent partial)
- **target** — ≤ 0.015s; 18:00Z selected set hash unchanged; health 200
- **guardrail** — no autofill; semantics unchanged inside anchor bands
- **repeat** — cProfile `_due_ats_units` on freeze; `FloorAnchorCtxTests`

## Change

`_now_s_could_hit_any_floor_anchor`; `bands_ok` in ctx; early return in `which_floor_anchor` when false.

## Evidence

pass. `which_floor_anchor` cum 0.025s → 0.006484s (target ≤0.015s). jobs 37537, health ok. selected 17 at 12:30Z freeze; 64 / deferred 2304 at 18:00Z.

## Results (immutable)

Mac: `FloorAnchorCtxTests` — 3 tests OK.

Pi cProfile `_due_ats_units` on `/tmp/jh-state-freeze.json`, `now=2026-11-24T12:30Z`, after rsync + before recycle:

```text
which_floor_anchor n=1354 cum=0.006484s
_hot_pairs n=2237 cum=0.004719s
```

`systemctl --user restart jobhunter-prod.service`; health `status=ok`, `degraded_reasons=[]`. jobs 37537.

## Addendum