# workable-source-interval-2026-11-25-poll

- **owner** — cursor:workable-poll-sub
- **status** — closed
- **parent** — full-audit-2026-11-25-cursor
- **type** — change
- **files** — `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/test_poll_units.py`, `scripts/test_continuous_poll.py`
- **since** — 2026-11-25T04:12-05:00

## Intent

Stop false Workable poll staleness when COLD units run on 4h cadence but the source row stays at 1h.

## Hypothesis

If coverage ATS source `interval_s` rolls up from unit schedules and poison-heal stops snapping ≤4h parks to 1h, then stale_enabled_no_circuit drops from 1 to 0 without breaking COLD unit cadence.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — workable source age/interval ratio; stale_enabled_no_circuit count
- **baseline** — age ~204m, stored interval 3600s, ratio 3.41, stale count 1 @ 09:10Z
- **target** — ratio ≤ 2.5; stale count 0; last_ok advances on next unit due tick
- **guardrail** — never-submit; no autofill; VIP GH/Lever/Ashby untouched; health 200
- **repeat** — Pi SSH audit one-liner + `unittest test_poll_units test_continuous_poll`

## Change

- `coverage_platform_source_interval_s` + `sync_coverage_platform_source_intervals` roll source `interval_s` up to max unit effective interval.
- `source_interval_is_poisoned`: coverage ATS ≤ `COVERAGE_TMAX_S` (4h) is not poison.
- `source_due_info` + post-batch `mark_checked` apply rollup for non-VIP ATS.

## Evidence

Verdict: **pass**. workable `interval_s` 3600 → 14400; ratio 3.41 → 0.86; `due` True → False; `STALE_NO_CIRCUIT []`; health ok. Guardrail: held.

## Results (immutable)

**Before (@ 09:10Z):** workable `last_ok` 05:47Z, `interval_s` 3600, age ~204m, ratio 3.41, `due=True`, sole visible stale_enabled_no_circuit source. Units COLD @ 14400 — scheduling correct; source rollup lied.

**Root cause:** Coverage ATS platform rows used 1h `DEFAULT_INTERVALS_S` / `update_source_after_check` floor while units ran on 4h COLD. `source_interval_is_poisoned` also treated any source row >1h as poison and snapped back to 3600 on heal.

**After deploy + restart:** `continuous_poll: synced coverage source intervals workable,…` @ restart. workable `interval_s=14400`, `due=False`, ratio **0.86**, `STALE_NO_CIRCUIT []`, `GET /api/health` ok, degraded [].

**Tests:** `CoveragePlatformSourceIntervalTests`, `WorkableCoverageSourceIntervalTests` — OK.

**Deploy:** rsync `poll_units.py`, `continuous_poll.py`, tests; `systemctl --user restart jobhunter-prod.service`.

## Addendum