# Poll health — all sources

**question** — Why is Built In ~1h stale and are any other poll sources unhealthy (429 backoff, disabled, stuck)?

**success** — Every enabled source has last_success within its expected cadence; consecutive_failed cleared or explained; health 200; jobs count stable.

**guardrails** — Lossless coverage (no disabling sources without fix); never-submit; no autofill; no fight on `dashboard/app.js` or `continuous_poll.py` while `cursor:composer-lead` holds skip-ttl claim unless disjoint Pi-only state fix.

**status** — exploring

## Claims

- `2026-11-24T12:00-05:00` **open** `cursor:composer-poll` node `measure-all-sources-2026-11-24-poll` parent `none` files: `none`

## measure-all-sources-2026-11-24-poll

- **status** — open
- **owner** — cursor:composer-poll
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Baseline per-source last success, backoff, enabled, due times on Pi prod.
- **hypothesis** — Read-only SSH inspection names unhealthy sources and Built In root cause.
- **metric** — Table: source, last_success age, consecutive_failed, backoff_until, enabled; baseline this node; target all 23/25 sources classified; guardrail health 200
- **change** — none
- **evidence** — pass. 23 enabled; builtin false 6h circuit from ATS 429 in stderr; adzuna/internshala OFF in poll map.
- **results** — `attempts/poll-health/measure-all-sources-2026-11-24-poll.md` section Results
- **documents** — `attempts/poll-health/measure-all-sources-2026-11-24-poll.md`

- `2026-11-24T12:05-05:00` **closed** `cursor:composer-poll` node `measure-all-sources-2026-11-24-poll` evidence `pass`
- `2026-11-24T12:05-05:00` **open** `cursor:composer-poll` node `builtin-ats-429-false-circuit-2026-11-24` parent `measure-all-sources-2026-11-24-poll` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`

## builtin-ats-429-false-circuit-2026-11-24

- **status** — closed
- **owner** — cursor:composer-poll
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — measure-all-sources-2026-11-24-poll
- **type** — change
- **intent** — Stop Workday ATS 429 logs from opening Built In 6h blocker circuit.
- **hypothesis** — Tightening `builtin_error_is_blocker` + clearing false circuit restores hourly Built In without thrash.
- **metric** — builtin `circuit_open_until` null; scrape starts within 2m; no re-open on same stderr pattern
- **change** — Ignore ATS JSON 429 in blocker matcher; Pi state clear + poll recycle + rsync
- **evidence** — pass. Circuit cleared; scrape_builtin running; health 200
- **results** — `attempts/poll-health/builtin-ats-429-false-circuit-2026-11-24.md` section Results
- **documents** — `attempts/poll-health/builtin-ats-429-false-circuit-2026-11-24.md`

- `2026-11-24T12:12-05:00` **closed** `cursor:composer-poll` node `builtin-ats-429-false-circuit-2026-11-24` evidence `pass`

- `2026-11-24T11:52-05:00` **open** `cursor:composer-poll-sub` node `workable-cold-interval-2026-11-24-poll` parent `measure-all-sources-2026-11-24-poll` files: `none`

## workable-cold-interval-2026-11-24-poll

- **status** — closed
- **owner** — cursor:composer-poll-sub
- **files** — none
- **parent** — measure-all-sources-2026-11-24-poll
- **type** — measure
- **intent** — Explain Workable ~198m source staleness without hung scrape or dual-start; ETA next tick.
- **hypothesis** — COLD 4h sole board off due batch until interval elapses; ATS batch otherwise healthy.
- **metric** — last_ok_age_min; workable in due batch (0 target until unit due); single poll PID; no scrape_ats hang
- **change** — none
- **evidence** — pass. last_ok_age ~201m; unit due in ~39m; not in 64-slot batch; one continuous_poll, no scrape_ats child
- **results** — `attempts/poll-health/workable-cold-interval-2026-11-24-poll.md` section Results
- **documents** — `attempts/poll-health/workable-cold-interval-2026-11-24-poll.md`

- `2026-11-24T11:55-05:00` **closed** `cursor:composer-poll-sub` node `workable-cold-interval-2026-11-24-poll` evidence `pass`

- `2026-11-24T13:22-05:00` **open** `cursor:worker-pi` node `poll-freshness-recheck-2026-11-24-worker` parent `measure-all-sources-2026-11-24-poll` files: `none`
- `2026-11-24T13:25-05:00` **closed** `cursor:worker-pi` node `poll-freshness-recheck-2026-11-24-worker` evidence `pass`

- `2026-11-24T14:35-05:00` **open** `cursor:worker` node `poll-freshness-quiet-2026-11-24-worker` parent `poll-freshness-recheck-2026-11-24-worker` files: `none`
- `2026-11-24T14:35-05:00` **closed** `cursor:worker` node `poll-freshness-quiet-2026-11-24-worker` evidence `pass`

## poll-freshness-quiet-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — poll-freshness-recheck-2026-11-24-worker
- **type** — measure
- **intent** — Quiet LEAD_QUEUE worker fallback: stale_enabled_no_circuit after merge cuts closed.
- **hypothesis** — Enabled sources within 2.5× interval; builtin circuit null.
- **metric** — stale_enabled_no_circuit **0**; health ok
- **change** — none
- **evidence** — pass. count **0** @ 19:31Z; deploy n/a
- **results** — `attempts/poll-health/poll-freshness-quiet-2026-11-24-worker.md` section Results
- **documents** — `attempts/poll-health/poll-freshness-quiet-2026-11-24-worker.md`

## poll-freshness-recheck-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — measure-all-sources-2026-11-24-poll
- **type** — measure
- **intent** — Worker fallback when LEAD_QUEUE has no new cuts: confirm no stale enabled source without circuit/COLD.
- **hypothesis** — Post–false-circuit fix, builtin and on-map sources stay within cadence at 2.5× interval.
- **metric** — stale_enabled_no_circuit count; target 0; health ok
- **change** — none
- **evidence** — pass. count 0; builtin circuit null; health ok
- **results** — `attempts/poll-health/poll-freshness-recheck-2026-11-24-worker.md` section Results
- **documents** — `attempts/poll-health/poll-freshness-recheck-2026-11-24-worker.md`

**status** — exploring

- `2026-11-25T03:36-05:00` **open** `cursor:poll-sub` node `full-audit-2026-11-25-cursor` parent `poll-freshness-quiet-2026-11-24-worker` files: `none`

## full-audit-2026-11-25-cursor

- **status** — closed
- **owner** — cursor:poll-sub
- **files** — none
- **parent** — poll-freshness-quiet-2026-11-24-worker
- **type** — measure
- **intent** — Nov-25 thorough poll + discovery→open pipeline audit with soak re-verify.
- **hypothesis** — All enabled sources within 2.5× interval (or COLD/due); merge + jobs.db inserts live → no fix.
- **metric** — stale_enabled_no_circuit 0; health ok; relevant_new + discovered inserts
- **change** — none
- **evidence** — pass. stale **0**; circuits **[]**; 236 discovered/1h; soak 90s ok
- **results** — `attempts/poll-health/full-audit-2026-11-25-cursor.md` section Results
- **documents** — `attempts/poll-health/full-audit-2026-11-25-cursor.md`

- `2026-11-25T03:38-05:00` **closed** `cursor:poll-sub` node `full-audit-2026-11-25-cursor` evidence `pass`

- `2026-11-25T04:15-05:00` **open** `cursor:workable-poll-sub` node `workable-source-interval-2026-11-25-poll` parent `full-audit-2026-11-25-cursor` files: `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/test_poll_units.py`, `scripts/test_continuous_poll.py`
- `2026-11-25T04:18-05:00` **closed** `cursor:workable-poll-sub` node `workable-source-interval-2026-11-25-poll` evidence `pass`

## workable-source-interval-2026-11-25-poll

- **status** — closed
- **owner** — cursor:workable-poll-sub
- **files** — `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/test_poll_units.py`, `scripts/test_continuous_poll.py`
- **parent** — full-audit-2026-11-25-cursor
- **type** — change
- **intent** — Stop false Workable staleness: source interval must match COLD unit cadence.
- **hypothesis** — Rollup + poison-heal fix drops stale count to 0 without breaking 4h unit schedule.
- **metric** — workable ratio ≤2.5; stale_enabled_no_circuit 0
- **change** — coverage platform interval rollup + poison-heal + sync on start/ATS tick
- **evidence** — pass. ratio 3.41→0.86; stale 1→0; due True→False
- **results** — `attempts/poll-health/workable-source-interval-2026-11-25-poll.md` section Results
- **documents** — `attempts/poll-health/workable-source-interval-2026-11-25-poll.md`

**status** — solving

- `2026-11-25T04:20-05:00` **open** `cursor:poll-sub` node `ats-vip-import-2026-11-25-cursor` parent `workable-source-interval-2026-11-25-poll` files: `scripts/continuous_poll.py`

## ats-vip-import-2026-11-25-cursor

- **status** — closed
- **owner** — cursor:poll-sub
- **files** — `scripts/continuous_poll.py`
- **parent** — workable-source-interval-2026-11-25-poll
- **type** — change
- **intent** — Fix ATS tick NameError for missing `ATS_VIP_PLATFORMS` in `run_ats_batch`.
- **hypothesis** — Local import before platform stamp loop clears ATS tick errors without VIP schedule change.
- **metric** — 0 new `ats tick error` over 90s soak post-deploy
- **change** — import before platform stamp loop in `run_ats_batch`
- **evidence** — pass. 0 errors post-restart line 11159
- **results** — `attempts/poll-health/ats-vip-import-2026-11-25-cursor.md`
- **documents** — `attempts/poll-health/ats-vip-import-2026-11-25-cursor.md`

- `2026-11-25T04:22-05:00` **closed** `cursor:poll-sub` node `ats-vip-import-2026-11-25-cursor` evidence `pass`

**status** — exploring

- `2026-11-27T08:06-05:00` **open** `cursor:poll-sub2` node `builtin-19h-gap-2026-11-27-cursor` parent `full-audit-2026-11-25-cursor` files: `none`

## builtin-19h-gap-2026-11-27-cursor

- **status** — open
- **owner** — cursor:poll-sub2
- **files** — none
- **parent** — full-audit-2026-11-25-cursor
- **type** — measure
- **intent** — Root-cause ~19h Built In DB gap vs poll heartbeat; full enabled-source pull health.
- **hypothesis** — Fresh last_ok with zero DB inflow vs circuit/scrape failure vs genuine low site yield.
- **metric** — builtin max created_at age; stale_enabled_no_circuit 0; per-source 24h counts
- **change** — none
- **evidence** — pass. Scraper 175/tick; merge blocked by malformed jobs.db btree page 49668.
- **results** — `attempts/poll-health/builtin-19h-gap-2026-11-27-cursor.md` section Results
- **documents** — `attempts/poll-health/builtin-19h-gap-2026-11-27-cursor.md`

- `2026-11-27T08:36-05:00` **closed** `cursor:poll-sub2` node `builtin-19h-gap-2026-11-27-cursor` evidence `pass`

- `2026-11-27T08:12-05:00` **open** `cursor:poll-sub2` node `jobs-db-repair-2026-11-27-cursor` parent `builtin-19h-gap-2026-11-27-cursor` files: `none`

## jobs-db-repair-2026-11-27-cursor

- **status** — open
- **owner** — cursor:poll-sub2
- **files** — none
- **parent** — builtin-19h-gap-2026-11-27-cursor
- **type** — change
- **intent** — Recover malformed Pi jobs.db so merge writer stops failing for all sources.
- **hypothesis** — sqlite recover + swap restores inserts; scrape already healthy.
- **metric** — integrity ok; 0 malformed in 5m; new created_at rows
- **change** — Pi operational recover
- **evidence** — pass. Rebuild+swap; integrity ok; builtin +72; live merges resume.
- **results** — `attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md` section Results
- **documents** — `attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md`

- `2026-11-27T08:36-05:00` **closed** `cursor:poll-sub2` node `jobs-db-repair-2026-11-27-cursor` evidence `pass`

**status** — done

- `2026-11-27T04:18-05:00` **open** `cursor:grok-orch` node `measure-post-repair-2026-11-27-grok-orch` parent `jobs-db-repair-2026-11-27-cursor` files: `none`

## measure-post-repair-2026-11-27-grok-orch

- **status** — closed
- **owner** — cursor:grok-orch
- **files** — none
- **parent** — jobs-db-repair-2026-11-27-cursor
- **type** — measure
- **intent** — Baseline post-repair integrity, source inserts, errors, queue, disk, thermal.
- **hypothesis** — If the 08:18Z rebuild held, integrity is ok and every enabled source has a fresh heartbeat and DB insert, or a named failure.
- **metric** — integrity_check; enabled sources classified; error/circuit/silent-merge count; ats NameError since restart. Baseline this node. Target: all enabled sources classified. Guardrail: no dashboard edits, no autofill, fan default.
- **change** — none
- **evidence** — pass. integrity ok; jobs 39261; broken sources 0; malformed after 08:26Z 0; ATS NameError after 08:26Z 0
- **results** — `attempts/poll-health/measure-post-repair-2026-11-27-grok-orch.md` section Results
- **documents** — `attempts/poll-health/measure-post-repair-2026-11-27-grok-orch.md`

- `2026-11-27T04:26-05:00` **closed** `cursor:grok-orch` node `measure-post-repair-2026-11-27-grok-orch` evidence `pass`

**status** — exploring

- `2026-11-27T04:47-05:00` **open** `cursor:grok-orch` node `live-audit-2026-11-27-grok-orch` parent `measure-post-repair-2026-11-27-grok-orch` files: `none`

## live-audit-2026-11-27-grok-orch

- **status** — closed
- **owner** — cursor:grok-orch
- **files** — none
- **parent** — measure-post-repair-2026-11-27-grok-orch
- **type** — measure
- **intent** — Re-measure live Pi prod and name any real service, DB, poll, worker, or routing bug.
- **hypothesis** — If the 08:26Z rebuild and 09:25Z baseline still hold, integrity is ok and post-restart logs show no new code traceback, malformed DB, or silent merge failure.
- **metric** — integrity; stale_enabled_no_circuit; post-restart traceback/malformed/merge-fail; HTTP non-200; non-orphan worker errors. Baseline this node. Target: integrity ok, stale 0 or explained, code-bug count 0 or named.
- **change** — none
- **evidence** — pass. quick_check ok; jobs 39264; stale 0; post-restart poll traceback/malformed/merge-fail 0; HTTP non-200 0; scripts bugs 0. Dashboard NameError noted, not edited.
- **results** — `attempts/poll-health/live-audit-2026-11-27-grok-orch.md` section Results
- **documents** — `attempts/poll-health/live-audit-2026-11-27-grok-orch.md`

- `2026-11-27T04:55-05:00` **closed** `cursor:grok-orch` node `live-audit-2026-11-27-grok-orch` evidence `pass`

**status** — done

**status** — exploring

- `2026-11-27T06:28-05:00` **open** `cursor:poll` node `live-load-2026-11-27-cursor-poll` parent `live-audit-2026-11-27-grok-orch` files: `none`

## live-load-2026-11-27-cursor-poll

- **status** — closed
- **owner** — cursor:poll
- **files** — none
- **parent** — live-audit-2026-11-27-grok-orch
- **type** — measure
- **intent** — Confirm poll sources run on sane intervals, merges land in jobs.db, and CPU is not wasted.
- **hypothesis** — If the post-repair pipeline is still healthy, every enabled source is within cadence or explained, 6h inserts match merges, one continuous_poll runs, and the poll log is bounded.
- **metric** — last_ok age vs interval; 6h/24h inserts; poll PID count; poll log bytes; hottest CPU. Baseline this node. Target: all enabled sources classified; integrity_ok true; one poll PID.
- **change** — none
- **evidence** — pass. 26/26 ratio ≤ 0.91; stale 0; one poll PID; integrity_ok true; jobs 39500; post-start merge fail 0
- **results** — `attempts/poll-health/live-load-2026-11-27-cursor-poll.md` section Results
- **documents** — `attempts/poll-health/live-load-2026-11-27-cursor-poll.md`

- `2026-11-27T06:33-05:00` **closed** `cursor:poll` node `live-load-2026-11-27-cursor-poll` evidence `pass`

**status** — done

- `2026-11-30T15:40-05:00` **open** `cursor:sub` node `system-wide-audit-2026-11-30-cursor-sub` parent `none` files: `none`
- `2026-11-30T15:31-05:00` **closed** `cursor:sub` node `system-wide-audit-2026-11-30-cursor-sub` evidence `pass`
