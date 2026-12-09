# measure-post-repair-2026-11-27-grok-orch

- **owner** — cursor:grok-orch
- **status** — closed
- **parent** — jobs-db-repair-2026-11-27-cursor
- **type** — measure
- **files** — none
- **since** — 2026-11-27T04:18-05:00

## Intent

Baseline post-repair Pi poll health: integrity, per-source inserts, errors, queue, disk, thermal.

## Hypothesis

If jobs.db stayed healthy after the 08:18Z rebuild, then integrity_check is ok, enabled sources show fresh created_at, and no source is erroring, circuited, or silently not merging.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — integrity_check; sources with created_at in last few hours vs enabled count; error/circuit/silent-merge count; ats NameError count since restart
- **baseline** — this node is the baseline
- **target** — integrity ok; every enabled source classified (heartbeat + DB); broken sources named with evidence
- **guardrail** — never-submit; no autofill; no dashboard edits; no whole-tree rsync; fan stays default thermal policy
- **repeat** — SSH Pi: PRAGMA integrity_check; sqlite source max(created_at); continuous_poll_state.json; journal + poll log tails

## Change

none

## Evidence

Verdict: pass. integrity **ok**; jobs **39261**; broken poll sources **0** (23 enabled classified); malformed after 08:26Z **0**; ATS NameError after 08:26Z **0**. Guardrail: held (no dashboard edit, no autofill, fan left on kernel trip 55C).

## Results (immutable)

**2026-11-27 ~09:18–09:25Z** SSH `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Repeat: `PRAGMA integrity_check`; `jobs` grouped by `source` with Python `datetime` cutoffs (do not use `datetime('now')` string compare against ISO `T` timestamps); `logs/continuous_poll_state.json`; `logs/discovery_settings.json` `discover_sources`; `logs/jobhunter-poll.log` after the `[08:26:23]` jobicy merge-ok line; `GET /api/health`; `GET /api/system-health`.

| check | value |
| --- | --- |
| `PRAGMA integrity_check` | ok (2.3s at 09:18Z; still ok at 09:24Z) |
| jobs | 39034 at repair → **39261** |
| disk `/` | 12G/114G (11%) |
| unit | active, NRestarts=0. Clean starts observed 09:11:40Z, 09:18:54Z, 09:22:20Z (not this node) |
| `/api/health` | 200, degraded_reasons [] |
| malformed lines in full poll log | 425 |
| malformed lines after `[08:26:23]` jobicy ok | **0** |
| merge fail / tick error / circuit OPEN / NameError after that anchor | **0** |
| merge ok lines after that anchor | 63 (sample: indeed +33 @08:29Z, linkedin +92 @09:01Z, adzuna_us +9 @09:15Z) |
| `ATS_VIP_PLATFORMS` lines in whole poll log | 20, all before the anchor |
| workable `interval_s` | **14400**, last_ok 07:07Z, not due |
| circuits | none open; consecutive_failed 0 on every source row |
| fan | kernel `pwm-fan` trip_point_0 **55.0** on CPU zones; cur_state 0 at ~50C, then 4 when CPU ~60C. Not forced on |
| queue | done 8627, error 256 enrich (lifetime since 2026-11-23), pending 2, running 1. errors updated in the last hour: 5, clustered on the restarts (`orphaned running task after worker restart`). Worker log after the latest `listening` banner: 0 `database is locked` |
| script drift | md5 identical local vs Pi for `scripts/continuous_poll.py`, `poll_units.py`, `jobs_db.py`, `write_discovered_jobs.py` |

Enabled in `discover_sources` (23): adzuna_us, ashby, bamboohr, breezy, builtin, expresskaam, greenhouse, himalayas, indeed, jazzhr, jobicy, lever, linkedin, personio, pinpoint, recruitee, remoteok, remotive, rippling, rss_feeds, smartrecruiters, teamtailor, workable. Off: adzuna, internshala.

True DB inserts (parsed `created_at`, 09:24Z): adzuna 24/24/60 (3h/6h/24h), builtin 72/72/85, indeed 33/33/39, linkedin 92/92/121, greenhouse 3/3/7, himalayas 2/2/4, bamboohr 1/1/1. No other `jobs.source` had a row in 24h. Those other enabled sources had a fresh poll heartbeat and a post-repair `merge writer <id> ok` with `relevant_new=0` (or ATS batch `ok no qualified rows after dedup`). That is empty yield, not a failed merge.

`jobs.source` for Adzuna rows is `adzuna`, while the enabled poll id is `adzuna_us`. Health therefore shows adzuna_us db_6h=0. See orchestrator notes. Not a writer bug: tests and enrich code use source `adzuna`.

No product edit. Poll log not truncated (watchdog already `post_recovery`, recent malformed 0). No deploy.

## Addendum
