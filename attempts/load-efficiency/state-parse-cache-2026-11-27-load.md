# state-parse-cache-2026-11-27-load

- **owner** — cursor:load
- **status** — closed
- **parent** — measure-gil-hot-2026-11-27-load
- **type** — change
- **files** — scripts/continuous_poll.py, scripts/test_continuous_poll.py
- **since** — 2026-11-27T06:39-05:00

## Intent

Skip re-parsing poll state when the file bytes have not changed.

## Hypothesis

If `load_state` reuses a detached parse until mtime and size change, the second load of the live state file drops from 0.0459s to ≤ 0.020s, and a load right after `save_state` does not call `json.loads`, without changing enabled source ids or interval_s.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — second `load_state` wall seconds on the Pi state file after the parse cache is warm
- **baseline** — 0.0459s (first 0.0475s)
- **target** — ≤ 0.020s
- **guardrail** — enabled source ids unchanged, interval_s unchanged by this code, health 200, integrity_ok true, unit tests pass
- **repeat** — one-off `load_state` twice on `/home/yoges/job-hunter-staging/logs/continuous_poll_state.json` after clearing `_STATE_PARSE_CACHE`

## Change

`load_state` and `save_state` keep one detached parse of the state file until `(mtime_ns, size)` changes. Every load still runs `_migrate_state` on a fresh copy, so expired circuits still clear.

## Evidence

pass. Second load 0.0459s → 0.0173s. Guardrail: held on the one-off (source interval_s equal). Live health rechecked after the later restart.

Verdict: pass. `load_state` second call 0.0459s → 0.0173s (target ≤ 0.020s). Guardrail: held.

## Results (immutable)

Pi one-off after deploying `scripts/continuous_poll.py` (backup `continuous_poll.py.bak-20261127T064001`), running poll process still on the previous code:

`load1_s=0.0546 load2_s=0.0173 load3_s=0.0174 units=4012 poisoned_key_kept=True source_intervals_equal=True`

Local: `.venv/bin/python -m pytest scripts/test_continuous_poll.py -q` → 84 passed in 1.63s.

## Addendum

2026-11-27T06:44-05:00 — After the prod restart that loaded this cache, an 18s GIL record showed `JSONDecoder.raw_decode` 1/88 (1.1%), versus 8/23 (34.8%) in the measure window. `_detach_parsed_state` was 7/88.
