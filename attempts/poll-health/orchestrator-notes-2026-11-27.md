# Orchestrator notes for the dashboard sibling — 2026-11-27

Poll, merge, and `jobs.db` on Pi were healthy at 09:25Z. No `scripts/` edit and no deploy from `cursor:grok-orch`. Do not rsync `dashboard/` from this note. Graph: `attempts/poll-health.md` node `measure-post-repair-2026-11-27-grok-orch` (pass).

## Live health (Pi `GET /api/system-health`, after the 09:22Z restart)

- `integrity_ok` true. `malformed_errors` **0**. `malformed_errors_tail` **251**. `poll_log_watchdog.watchdog_mode` **post_recovery**.
- Overall was **degraded / amber, score 95**, not critical. The only failing-style check was a **warning**: `poll_zero_db_inflow` / `high_vol_zero_db_6h=3 (adzuna_us,lever,ashby)` with `no_merge_stall`.
- An earlier curl in the same hour (pre-deploy code) was **critical** on `enabled_ok_zero_db_24h=17` and `work_queue_errors errors=254`. That lifetime queue check is already changed in the working tree (`error_recent` vs lifetime). Keep it that way.

## Bugs for you

1. **`adzuna_us` is a false high-volume zero.** `jobs.source` is `adzuna` (60 rows / 24h, 24 rows / 6h at 09:24Z). Poll id `adzuna_us` is enabled; poll id `adzuna` is disabled and is the row that receives those counts. Merge log: `merge writer adzuna_us ok … relevant_new=9` at 09:15Z. `_attach_source_inflow` only aliases when the normalized poll id is a substring of the normalized DB source (`adzunaus` is not inside `adzuna`). The disabled `adzuna` row then shows the inserts, and the enabled `adzuna_us` row stays at db_6h=0, so it is included in `high_vol_zero_db_6h`. Map `adzuna_us` → `adzuna` explicitly. Do not change the writer; enrich and tests use `source="adzuna"`.

2. **Poll-log tail still contains historical `database disk image is malformed` lines** (425 in `logs/jobhunter-poll.log`, ~251 in the last 400KB). Zero of those are after the post-repair line `merge writer jobicy ok [08:26:23]`. Watchdog recent count is already 0. Left the log in place so a running poll append is not raced. If the UI still paints CRITICAL from `malformed_errors_tail` rather than `malformed_errors` / watchdog recent, that is the remaining display bug. Do not treat the tail count as a live btree fault. `PRAGMA integrity_check` is ok.

3. **`lever` and `ashby` db_6h=0 is real and not a merge failure.** Metrics since 08:50Z: ashby ~2120 probe rows `relevant_new` sum 0 `err` 0; lever ~51 rows relevant 0 err 0. Last `jobs.source` inserts are older than 24h. Same pattern for the other enabled sources with db_24h=0 (jobicy, remoteok, remotive, rss_feeds, expresskaam, and the 4h ATS boards): post-repair merge lines are `ok` / `relevant_new=0` or ATS `no qualified rows after dedup`. A warning that lists them next to `adzuna_us` overstates a stall. Workable `interval_s` is 14400; last success 07:07Z; not a false stale.

4. **Work queue `error` is 256, almost all historical `enrich`.** About 5 updated in the last hour, from the 09:11 / 09:18 / 09:22Z service restarts (`orphaned running task after worker restart`) plus occasional "Search did not find a company/ATS apply URL." Worker `database is locked` tracebacks are before the latest `listening` banner (0 after it). Do not fail health on the lifetime total. Those restarts landed while this hunt was running (`NRestarts=0`, clean `systemctl` starts).

## Left alone on purpose

- Fan: kernel thermal trip 55C. `pwm-fan` cur_state was 0 near 50C and 4 after CPU crossed ~60C. Not forced always-on.
- Poll log not truncated.
- No source was erroring, circuited, or failing merge. Builtin / Indeed / LinkedIn / Adzuna are inserting (see counts above). `ATS_VIP_PLATFORMS` NameError: 0 new lines after 08:26Z. Import is present in Pi `scripts/continuous_poll.py`.

## Addendum 09:52Z — live re-audit (`live-audit-2026-11-27-grok-orch`)

Poll, DB, worker, and the 21 HTTP routes were healthy. No `scripts/` edit and no deploy. Quick check ok, jobs 39264, stale_enabled_no_circuit 0, zero merge failures since the 09:32:36Z restart. Builtin merge at 08:56:03Z was `ok` with `relevant_new=0` (rows are still the 08:26Z batch). Lever/ashby db_6h=0 remains empty yield (`no_merge_stall`, exit 0). Retention is pruning (15 lines since restart). Fan not touched.

**Your bug, still live on Pi:** web log since this boot has `warn: continuous poll health snapshot failed: name 'CONTINUOUS_POLL_STATE_FILE' is not defined` (4 times this boot, 742 in the file). `dashboard/system_health.py` imports `poll_supervisor._continuous_poll_health_snapshot` directly, so the adopted `server.py` globals never apply. The snapshot swallows it and `/api/system-health` stays 200, but the hover snapshot does not read `logs/continuous_poll_state.json`. Define the path constant in `poll_supervisor.py` (same for the other server globals that function's siblings use) or call the adopted server function. Do not rsync all of `dashboard/` from the Mac tree.
