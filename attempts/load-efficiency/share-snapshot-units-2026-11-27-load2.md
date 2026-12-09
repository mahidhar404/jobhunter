# share-snapshot-units-2026-11-27-load2

- **owner** — cursor:load2
- **status** — closed
- **parent** — measure-post-gc-2026-11-27-load2
- **type** — change
- **files** — scripts/continuous_poll.py
- **since** — 2026-11-27T06:55-05:00

## Intent

Stop copying every ATS unit dict on the family-tick snapshot.

## Hypothesis

If `_load_snapshot` reuses the already-detached units map, a 30-call replay of `_scratch_from_state(..., share_units=True)` on the live state drops p50 from 0.0062s to ≤ 0.0015s, and `select_family_work` task lists stay equal to the copying call.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — p50 seconds of 30 `_scratch_from_state` calls on `logs/continuous_poll_state.json` (4012 units)
- **baseline** — 0.0062s (copy path, this node’s parent)
- **target** — share path ≤ 0.0015s, and ATS/builtin/feeds/scouts selected ids equal between copy and share
- **guardrail** — enabled source ids and interval_s unchanged, health 200, integrity_ok true, wake constants 15/15/30/60, Chromium still running
- **repeat** — fresh-process replay on the Pi state file, then one `jobhunter-prod` restart

## Change

`_load_snapshot` calls `_scratch_from_state(..., share_units=True)`. The default path still copies each unit dict. `gc.collect(0)` and the poll-state parse cache are unchanged.

## Evidence

pass. Replay p50 0.0062s → 0.000011s. Selected ids equal now and at now+3d (ATS 48 tasks, deferred 2817). Live GIL leaf 14/72 → 0/415. Guardrail: held.

Verdict: pass. `_scratch_from_state` p50 0.0062s → 0.000011s (target ≤ 0.0015s). Guardrail: held.

## Results (immutable)

Backup `scripts/continuous_poll.py.bak-20261127T0655load2` (md5 c994906813f934302ccd385c066241c0). Deployed file md5 5fed83b19ed8b3a538ab5a3f9aa334bc.

Replay on the live state, fresh process, before restart: share path 30 calls min 0.000011s p50 0.000011s mean 0.000013s max 0.000035s. `same_map` true. Copy path still isolates records. Source interval_s equal 26/26. Unit interval_s equal 4012/4012.

`select_family_work` at the measured `now`: ats/builtin/feeds/scouts equal (feeds `['rss_feeds']`, others empty). At `now+3d`: ats 48 tasks deferred 2817, builtin `['builtin']`, feeds the 10 feed ids, scouts `['indeed']`, all equal. `gc.collect(0)` still present. `_STATE_PARSE_CACHE` still present.

Local `.venv/bin/python -m pytest scripts/test_continuous_poll.py -q` → 85 passed in 1.27s.

Restart: unit was already `SubState=stop-sigterm` when the one restart was issued. It came back `active/running`, NRestarts=0. New poll pid 88791. Chromium pid 70285 still up.

`GET /api/system-health?fresh=1` http=200 integrity_ok=True ok=True status=green. Poll, web, and worker alive.

Enabled interval_s after restart, same 26 ids and the same seconds as the pre-change snapshot: adzuna 2700, adzuna_us 2700, ashby 7200, bamboohr 14400, breezy 14400, builtin 3600, expresskaam 3600, expresskaam_in 3600, greenhouse 1200, himalayas 900, indeed 3600, internshala 3600, jazzhr 14400, jobicy 3600, lever 7200, linkedin 3600, personio 14400, pinpoint 14400, recruitee 14400, remoteok 3600, remotive 3600, rippling 14400, rss_feeds 1800, smartrecruiters 14400, teamtailor 14400, workable 14400.

Log wake lines after the new process opened `logs/jobhunter-poll.log`: ats 15s, builtin 15s, feeds 30s, scouts 60s.

Post-restart `py-spy record -p 88791 -d 15 -r 40 -g --nonblocking` : 415 samples, `_scratch_from_state` 0 (0.0%). Baseline leaf was 14/72 (19.4%).

## Addendum
