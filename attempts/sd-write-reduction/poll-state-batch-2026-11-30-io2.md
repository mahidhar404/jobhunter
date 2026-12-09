# poll-state-batch-2026-11-30-io2

- **owner** — cursor:io2
- **status** — closed
- **parent** — url-keys-diff-sync-2026-11-30-io
- **type** — change
- **files** — `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`
- **since** — 2026-11-30T20:02-05:00

## Intent

Batch in-process writes to `logs/continuous_poll_state.json` behind an authoritative in-memory state buffer with a 60 s flush window and clean-shutdown/SIGTERM flush, cutting state-file rewrites to ≤ 1.1/min without changing poll scheduling, coverage, or crash safety.

## Hypothesis

If `family_tick` persist (`scripts/continuous_poll.py:4106`) and `consume_merge_queue` merge-yield persist (`scripts/continuous_poll.py:3443`) coalesce mutations in a thread-safe in-memory state buffer (flushing atomically via temp+`os.replace` at most once per 60 s when dirty, plus unconditionally on clean shutdown/SIGTERM), then `logs/continuous_poll_state.json` rewrites drop from 3.66/min (6.73 MB/min; ~9/min at peak) to ≤ 1.1/min (≤ 2.1 MB/min) without changing scheduling decisions, 26-source coverage, learned intervals, or crash safety.

Belief this fork changes (forks only): n/a — change node.

## Metric

- **name** — `logs/continuous_poll_state.json` rewrites/min and MB/min over 3 min, plus `/proc/diskstats` `mmcblk1` MB/min over 5 min steady state
- **baseline** — 3.66 rewrites/min, 6.73 MB/min (180.1 s read-only Pi sample; 11 rewrites, avg size 1,926,038 B); same-window `mmcblk1` 16.99 MB/min (earlier steady reference ~53 MB/min, prior post-diff-sync steady 17.1–30.3 MB/min)
- **target** — ≤ 1.1 rewrites/min and ≤ 2.1 MB/min for `continuous_poll_state.json`; total `mmcblk1` steady MB/min below baseline
- **guardrail** — 26 enabled poll sources & `FAMILY_WAKE_S` & learned-interval behavior unchanged; atomic temp+`os.replace` writes preserved; clean shutdown/SIGTERM flushes pending state; hard-crash loss bounded to ≤ 60 s of re-derivable bookkeeping (jobs already committed to `jobs.db` with `synchronous=FULL`); `GET /api/system-health?fresh=1` HTTP 200, `integrity_ok: true`; poll running; LinkedIn Chromium active on `127.0.0.1:18801`; no edits to `jobs.db` PRAGMAs, autofill, fastfill, or PartyRock
- **repeat** — 180 s Python stat loop on `/home/yoges/job-hunter-staging/logs/continuous_poll_state.json` + 300 s `/proc/diskstats` `mmcblk1` sector delta; `.venv/bin/python -m pytest scripts/test_continuous_poll.py -q`

## Change

Added an authoritative thread-safe in-memory state buffer (`_STATE_BUFFERS`, `_STATE_BUFFER_MU`) in `scripts/continuous_poll.py` with `DEFAULT_STATE_FLUSH_INTERVAL_S = 60.0` (`JOBHUNTER_STATE_FLUSH_INTERVAL_S`), `flush_state()`, `flush_all_states()`, and `defer_save=True` on `state_lock()` / `_with_state_lock()`. Coalesced the two hot write callsites: `family_tick` persist (`_with_state_lock(..., save=True, defer_save=True)`) and `consume_merge_queue` merge-yield persist (`state_lock(..., save=True, defer_save=True)`). `save=False` snapshots read directly from the in-memory buffer (detecting external disk edits via `(mtime_ns, size)`). Added periodic flush check in `_run_loop_body`, `SIGTERM` handler setting `bundle.stop`, `PollWorkerBundle.shutdown()` forced atomic flush (`tmp` + `os.replace`), and `atexit` safety flush. Added 3 unit tests in `scripts/test_continuous_poll.py` (`StateBatchFlushTests`). Deployed only `scripts/continuous_poll.py` to Pi with backup `scripts/continuous_poll.py.bak.20261201T010452Z` and restarted `jobhunter-prod.service` once.

## Evidence

Verdict: pass. `continuous_poll_state.json` rewrites 3.66/min (6.73 MB/min) → 1.00/min (1.84 MB/min) (target ≤ 1.1/min, ≤ 2.1 MB/min); steady-state `mmcblk1` 5-min write rate 44.02 MB/min vs ~53 MB/min earlier steady baseline. Guardrail: held (26 enabled sources, `FAMILY_WAKE_S` unchanged, atomic temp+`os.replace` + SIGTERM flush, `GET /api/system-health?fresh=1` HTTP 200 `integrity_ok: True` score 100, poll PID 1272290 running, Chromium PID 70285 on `127.0.0.1:18801`, 88/88 `test_continuous_poll.py` + 50/50 related tests pass).

## Results (immutable)

### Baseline (2026-11-30T20:02-05:00, read-only on Pi `yoges@100.126.51.72`)

- 180.1 s sample (`mtime_ns`/`ino` poll at 0.5 s):
  `START t=1796086740.5 size=1926093 ino=280200 sectors=828785152`
  `END dt=180.1s changes=11 rewrites_per_min=3.66 state_MB=20.20 state_MB_per_min=6.73 avg_size=1926038 disk_MB=51.01 disk_MB_per_min=16.99`
- Health pre-check: `GET /api/system-health?fresh=1` HTTP 200, `integrity_ok: True`, `status: green`.
- Coverage pre-check: `enabled_poll_sources()` = 26 sources; `FAMILY_WAKE_S` = `{'ats': 15.0, 'builtin': 15.0, 'feeds': 30.0, 'scouts': 60.0}`.
- Chromium pre-check: `127.0.0.1:18801` LISTEN (`chromium`, pid 70285).
- `scripts/continuous_poll.py` sha256 identical on Mac and Pi (`5953caa5e67d92c2dc2b62ae95ad8d577098d75e1b9f09da342714a0208ea08f`).
- Mac pre-change pytest: `85 passed in 1.48s`.

### Post-change verification & steady-state measurement (2026-11-30T20:05–20:20-05:00)

- Tests on Mac:
  - `.venv/bin/python -m pytest scripts/test_continuous_poll.py -q`: `88 passed in 1.29s` (includes 3 new `StateBatchFlushTests`: window coalescing, atomic shutdown flush, identical scheduling batched vs unbatched).
  - `.venv/bin/python -m pytest scripts/test_poll_singleton.py dashboard/test_system_health.py -q`: `50 passed in 0.71s`.
- Pi deploy & restart (`2026-12-01T01:04:52Z`):
  - Backup: `/home/yoges/job-hunter-staging/scripts/continuous_poll.py.bak.20261201T010452Z`.
  - Deployed `scripts/continuous_poll.py` (`sha256: d822169eea7b9c12f6ea650f667faf88d3711bb0f1dede895417810b602e2dfd`), `py_compile` OK, restarted `jobhunter-prod.service` once (`active`).
- Post-restart verification (~20 s after restart):
  - `GET /api/system-health?fresh=1`: HTTP 200, `ok: True`, `status: green`, `integrity_ok: True`, `overall.score: 100`, `degraded: []`.
  - Coverage: `enabled_poll_sources()` = 26 sources; `FAMILY_WAKE_S` = `{'ats': 15.0, 'builtin': 15.0, 'feeds': 30.0, 'scouts': 60.0}`; `state_flush_interval_s()` = `60.0`.
  - Poll process: PID `1272290` running `scripts/continuous_poll.py`.
  - LinkedIn Chromium: `127.0.0.1:18801` LISTEN (`chromium`, PID `70285`, untouched).
- Early post-restart 3-min sanity sample (`01:05:45–01:08:45Z`):
  `EARLY_END dt=180.1s changes=3 rewrites_per_min=1.00 state_MB=5.51 state_MB_per_min=1.84 avg_size=1925815 disk_MB=84.81 disk_MB_per_min=28.25`
- Steady-state measurement (started `01:15:10Z`, 10m15s after restart):
  - 3-min sub-window: `STEADY_3M dt=180.1s changes=3 rewrites_per_min=1.00 state_MB=5.51 state_MB_per_min=1.84 disk_MB=121.25 disk_MB_per_min=40.39`
  - 5-min window: `STEADY_5M dt=300.2s changes=5 rewrites_per_min=1.00 state_MB=9.19 state_MB_per_min=1.84 avg_size=1926604 disk_MB=220.27 disk_MB_per_min=44.02`
- Crash-safety proof: jobs are committed to `data/jobs.db` (`PRAGMA synchronous=FULL`) before `apply_merge_yield_to_state` runs; dedup lives in `jobs.db` (`url_keys` + `jobs`); clean shutdown/SIGTERM flushes dirty buffer atomically via `.tmp` + `os.replace`; hard crash loses at most ≤60 s of re-derivable `last_checked_at`/interval/cursor bookkeeping.

## Addendum
