# poll-tz-cache-2026-11-24-grok2

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — hot-pairs-stat-once-2026-11-24-grok2
- **type** — change
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T07:43-05:00

## Intent

Build the poll timezone once per name instead of once per slug.

## Hypothesis

If `poll_tz` returns a cached ZoneInfo, then a due-check on the frozen state drops `poll_tz` cumulative time from 0.0216s to ≤ 0.005s, and the 18:00Z selected set matches the uncached call, without dropping jobs.

Belief this fork changes: n/a — root. The post-hot-pairs profile still built ZoneInfo 4230 times.

## Metric

- **name** — `poll_tz` cumulative seconds at 12:30Z, and selected-set equality at 18:00Z
- **baseline** — 0.0216s over 4230 calls
- **target** — ≤ 0.005s and set equal; health 200; jobs ≥ 37376
- **guardrail** — no autofill; no URL-key change; health 200; jobs not down
- **repeat** — cProfile `_due_ats_units` on `/tmp/jh-state-freeze.json`; `python3 -m unittest scripts.test_poll_units.PollTzCacheTests`

## Change

Cached `(name, ZoneInfo)` in `poll_tz`, then reverted. The cumulative time did not move.

## Evidence

fail. `poll_tz` cumulative 0.0216s → 0.0218s (target ≤ 0.005s). Same-process selected sets were equal (64 and 2291). The time is the first zoneinfo load plus 4230 calls, not repeated construction. Reverted.

Verdict: fail. poll_tz cum 0.0216s → 0.0218s (target ≤ 0.005s). Guardrail: held (change reverted, poll not recycled onto it).

`partial` only: n/a.

## Results (immutable)

Mac unit test `PollTzCacheTests` passed before the revert (ZoneInfo call count 1). Pi cProfile after rsync, `_due_ats_units` on `/tmp/jh-state-freeze.json` at 2026-11-24T12:30Z:

```text
poll_tz n 4233 self 0.0048 cum 0.0218
```

Same-process cached vs always-construct at 18:00Z: both 64 selected, deferred 2291, lists equal. No poll recycle. The cache was removed from `scripts/poll_units.py` and `scripts/test_poll_units.py` after this result.

## Addendum
