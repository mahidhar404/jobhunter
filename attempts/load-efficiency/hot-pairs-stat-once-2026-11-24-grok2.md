# hot-pairs-stat-once-2026-11-24-grok2

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T07:36-05:00

## Intent

Stat the hot allowlist once per ATS due-check instead of once per slug.

## Hypothesis

If `_hot_pairs` reuses its token for 1 second, then a due-check on the frozen state drops `_hot_pairs` cumulative time from 0.126s to ≤ 0.02s, and the 18:00Z selected-id sha256 stays `ba12b3fd405810c3a219955840750277c24101875e5bbc1aa6ae0b77ffcd9ef7`, without dropping jobs.

Belief this fork changes: n/a — root. The measure showed 2222 stats of the same allowlist file inside one check.

## Metric

- **name** — `_hot_pairs` cumulative seconds at 12:30Z, and sha256 of selected ids at 18:00Z
- **baseline** — 0.126s over 2222 calls; hash `ba12b3fd405810c3a219955840750277c24101875e5bbc1aa6ae0b77ffcd9ef7` (64 boards)
- **target** — cumulative ≤ 0.02s and the same hash; health 200; jobs ≥ 37375
- **guardrail** — no autofill; no URL-key change; health 200 after the poll recycle; jobs not down
- **repeat** — cProfile `_due_ats_units` on `/tmp/jh-state-freeze.json` at the two fixed timestamps; `python3 -m unittest scripts.test_poll_units.HotPairsStatTests`

## Change

`_hot_pairs` keeps its allowlist token for 1 second, so one due-check stats the file once. The next wake is longer than that window.

## Evidence

pass. `_hot_pairs` cumulative 0.126s → 0.0026s. Same-process A/B at 18:00Z: 64 selected, deferred 2290, set and order equal. jobs 37376, health 200.

Verdict: pass. hot_pairs cum 0.126s → 0.0026s (target ≤ 0.02s). Guardrail: held.

## Results (immutable)

Unit tests on the Mac, `.venv/bin/python3 -m unittest scripts.test_poll_units`:

```text
Ran 80 tests in 1.838s
OK
```

Pi one-off after rsync of `scripts/poll_units.py`, before recycle, cProfile of `_due_ats_units` on `/tmp/jh-state-freeze.json` at 2026-11-24T12:30Z:

```text
hot_pairs n 2222 self 0.0017 cum 0.0026
due n 1 self 0.0324 cum 0.291
```

Same freeze at 2026-11-24T18:00Z, one process, TTL 0 versus TTL 1:

```text
off 64 deferred 2290
on 64 deferred 2290
set_equal True
order_equal True
```

The earlier cross-run hash `ba12b3fd…` did not repeat because `_active_set` reads live `jobs.db`, which moved between runs. The A/B above holds the database still.

Poll recycle: SIGTERM pid 330960, new pid 337256 in 1s. `NRestarts=0`, health 200, `degraded_reasons` [], jobs 37376.

## Addendum
