# coverage-pool-cache-2026-11-24-grok2

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T07:48-05:00

## Intent

Reuse the day's coverage-pool ranking instead of re-hashing every cold slug on each due-check.

## Hypothesis

If the ranking is cached on the hot dict, cold dict, day bucket, and cap, then the second due-check's `load_coverage_pool_slugs` cumulative time moves from 0.0245s to ≤ 0.005s and the returned ranking stays equal, without dropping jobs.

Belief this fork changes: n/a — sibling of the hot-pairs cut. `poll_tz` caching failed on time and was reverted; this caches the ranking work, not ZoneInfo.

## Metric

- **name** — second-call `load_coverage_pool_slugs` cumulative seconds, and selected-set equality
- **baseline** — 0.0245s
- **target** — second call ≤ 0.005s; 18:00Z selected set equal to the uncached call; health 200; jobs ≥ 37376
- **guardrail** — no autofill; no URL-key change; health 200 after one poll recycle; jobs not down
- **repeat** — cProfile two `_due_ats_units` calls on `/tmp/jh-state-freeze.json`; `python3 -m unittest scripts.test_poll_units.CoveragePoolCacheTests`

## Change

`load_coverage_pool_slugs` stores the ranking under `(id(hot), id(tier1), bucket, cap, rotate)` and returns a copy.

## Evidence

pass. Second call 0.0245s → 0.0003s. 18:00Z selected lists equal (64, deferred 2292). jobs 37377, health 200.

Verdict: pass. pool cum 0.0245s → 0.0003s (target ≤ 0.005s). Guardrail: held.

## Results (immutable)

Mac `.venv/bin/python3 -m unittest scripts.test_poll_units`:

```text
Ran 81 tests in 0.576s
OK
```

`test_second_call_does_not_rehash` held.

Pi cProfile after rsync, `/tmp/jh-state-freeze.json`, now 2026-11-24T12:30Z:

```text
first pool n 1 cum 0.0326
second pool n 1 cum 0.0003
quiet_equal True
```

Same freeze at 2026-11-24T18:00Z, cache cold then warm:

```text
due_equal True n 64 deferred 2292 2292
```

Poll recycle: SIGTERM pid 337256, new pid 338118 in 1s. `NRestarts=0`, health 200, `degraded_reasons` [], jobs 37377. Disk file has `_COVERAGE_POOL_CACHE` and `_HOT_PAIRS_TTL_S`, and does not have `_POLL_TZ_CACHE`.

## Addendum
