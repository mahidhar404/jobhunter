# live-audit-2026-11-27-grok-orch

- **owner** — cursor:grok-orch
- **status** — closed
- **parent** — measure-post-repair-2026-11-27-grok-orch
- **type** — measure
- **files** — none
- **since** — 2026-11-27T04:47-05:00

## Intent

Re-measure live Pi prod after the post-repair baseline and name any real service, DB, poll, worker, or routing bug.

## Hypothesis

If the 08:26Z rebuild and the 09:25Z baseline still hold, then integrity is ok, every enabled source is within cadence or explained, and post-restart logs show no new code traceback, malformed DB, or silent merge failure.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — integrity result; stale_enabled_no_circuit; post-restart traceback/NameError/malformed/merge-fail counts; HTTP non-200 routes; worker errors that are not enrich-orphan and not autofill
- **baseline** — this node is the baseline (parent at 09:25Z: integrity ok, broken sources 0, malformed after 08:26Z 0)
- **target** — integrity ok; stale_enabled_no_circuit 0 or each miss explained; new code-bug count 0 or a named fix; every listed route 200 or a dashboard-owned 404 noted
- **guardrail** — never-submit; no autofill; no CAPTCHA; no dashboard edits; no whole-tree rsync; fan unchanged; poll log not truncated unless safety requires it
- **repeat** — SSH Pi: systemctl --user status jobhunter-prod; curl localhost:8788 routes; PRAGMA quick_check; source last_ok vs interval from continuous_poll_state.json; journal and poll/worker logs since latest restart

## Change

none

## Evidence

Verdict: pass. quick_check **ok**; jobs **39264**; stale_enabled_no_circuit **0**; open circuits **0**; post-restart poll Traceback/NameError/malformed/merge-fail **0**; listed HTTP non-200 **0**; scripts code bugs **0**. Dashboard NameError noted for the sibling (not this node's files). Guardrail: held (no dashboard edit, no autofill, no deploy, fan unchanged, poll log not truncated).

## Results (immutable)

**2026-11-27 ~09:47–09:52Z** SSH `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Unit start `2026-11-27 09:32:36 UTC`, MainPID **34629**, NRestarts=0, still that PID at the end of the audit.

| check | value |
| --- | --- |
| unit | active/running; web pid 34631 `:8788`; poll 34633; worker 34634 |
| scrape children | one `scrape_ats.py` observed at etime 00:00 during the audit; none stuck; none at close |
| `PRAGMA quick_check` | ok |
| `/api/system-health` `integrity_ok` | true (`PRAGMA quick_check: ok` in the db_integrity check) |
| jobs | 39264 |
| inserts since 08:26Z | builtin 72, indeed 33, linkedin 92, adzuna 24, plus himalayas 2, greenhouse 4, bamboohr 2, smartrecruiters 1 |
| newest created_at | smartrecruiters 09:44:56Z |
| stale_enabled_no_circuit | 0 |
| open circuits / consecutive_failed | 0 / 0 on every source row read |
| enabled sources | 23; adzuna and internshala disabled |
| poll log since `start tick` at line 25782 (129 lines) | Traceback 0, NameError 0, malformed 0, merge fail 0; merge ok 32 (ats_batch 30, himalayas 1, remoteok 1) |
| merge lines after last malformed | jobicy ok 08:26:23 relevant_new=0; indeed ok 08:29:38 relevant_new=33; adzuna_us ok 08:33:20 relevant_new=15; builtin ok 08:56:03 relevant_new=0; linkedin ok 09:01:24 relevant_new=92; adzuna_us ok 09:15:11 relevant_new=9; jobicy ok 09:25:55 relevant_new=0; indeed ok 09:27:07 relevant_new=0 |
| retention | 15 `pruned N listing files` lines since that start |
| worker since last `listening` | 0 Traceback/Error/Exception lines; queue error_recent=1 is enrich `low_confidence` at 09:36:41Z (plus restart orphans before the window) |
| HTTP | 200 on all 21 listed paths |
| fan | trip_point_0 55000; left unchanged. pwm1 0 at ~54.7C; one cooling cur_state was 2 when zone0 was 55.3C |
| journal since 09:32:36 | 0 lines |

Builtin last_ok 08:55:02Z with merge ok relevant_new=0 at 08:56:03Z explains no builtin rows newer than 08:26:46Z. LinkedIn last_ok 08:54:46Z is still inside the 3600s interval at 09:52Z (ratio ~0.97). Lever and ashby last_ok 09:49Z and 09:51Z, exit 0, db_6h=0; health warning is `no_merge_stall`, not a failed merge. `adzuna_us` db_6h=24 matches `jobs.source=adzuna`.

Web log since this boot: 4× `warn: continuous poll health snapshot failed: name 'CONTINUOUS_POLL_STATE_FILE' is not defined` (742 historical). `dashboard/system_health.py` imports `poll_supervisor._continuous_poll_health_snapshot` directly, so the function runs without `server.py` globals. Caught inside the snapshot; `/api/system-health` still 200. Not edited: `dashboard/` is the sibling's claim (`system-health-v3`, `health-adzuna-inflow-alias`, `health-integrity-lock` open on `dashboard/system_health.py`).

No product edit. No rsync. Poll log not truncated.
