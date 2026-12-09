# live-load-2026-11-27-cursor-poll

- **owner** — cursor:poll
- **status** — closed
- **parent** — live-audit-2026-11-27-grok-orch
- **type** — measure
- **files** — none
- **since** — 2026-11-27T06:28-05:00

## Intent

Confirm every poll source is on a sane interval, merges land in jobs.db, and nothing is wasting CPU.

## Hypothesis

If the post-repair pipeline is still healthy, then every enabled source is within its cadence or explained (cold/sparse), 6h inserts match successful merges, exactly one continuous_poll is running, and the poll log is bounded. A miss names one fixable bug.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — per-source last_ok age vs interval; jobs.db inserts in 6h and 24h; continuous_poll PID count; poll log bytes; hottest poll/scrape CPU
- **baseline** — this node is the baseline (parent ~09:52Z: integrity ok, jobs 39264, stale_enabled_no_circuit 0, one poll PID)
- **target** — every enabled source classified ok or one named problem; integrity_ok true; continuous_poll count 1; no unbounded log or stuck scrape
- **guardrail** — never-submit; no CAPTCHA; no secrets; no LinkedIn resolve edits; no dashboard/system_health.py or app.js; no interval tightening for expected cold sparse zeros; restart at most once and only after a deployed fix
- **repeat** — SSH Pi: sources from logs/continuous_poll_state.json; sqlite counts on data/jobs.db via created_at; ps poll/scrape; log sizes; GET /api/system-health integrity_ok

## Change

none

## Evidence

Verdict: pass. 26/26 enabled sources ratio ≤ 0.91 (max remoteok 0.91); stale_enabled_no_circuit **0**; continuous_poll PIDs **1**; integrity_ok **true**; quick_check **ok**; jobs **39500** (parent 39264); post-start merge fail **0** / merge ok **9**; poll log **2.3MB**. Guardrail: held (no product edit, no restart, no interval change, no forbidden files).

## Results (immutable)

**2026-11-27 11:29Z–11:32Z** SSH `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Unit active, MainPID 76187, start `2026-11-27 11:23:04 UTC`, NRestarts=0. One `continuous_poll.py` pid 76191 (etime ~9m at 11:32Z). No second poller. A `scrape_ats.py` child appeared and exited inside a 12s sample. `scout.py --sites indeed` was present at 11:28Z and gone by 11:29Z.

`logs/continuous_poll_sources.json` version 2, updated 10:12:07Z, all 26 sources true (including `adzuna`, `internshala`, `expresskaam_in`). `discover_india` true. `discover_sources` still has adzuna/internshala/expresskaam_in false; `enabled_poll_sources` ignores that map. Health `polling.enabled_count=26`, `stale_enabled_no_circuit=0`, `open_circuits_count=0`.

Last ok age at 11:31:58Z (age / interval / ratio / exit / fail). All exit 0, consecutive_failed 0.

| source | age | interval | ratio |
| --- | --- | --- | --- |
| builtin | 2109s | 3600 | 0.59 |
| adzuna (IN) | 2073s | 2700 | 0.77 |
| adzuna_us | 112s | 2700 | 0.04 |
| internshala | 1179s | 3600 | 0.33 |
| expresskaam | 2343s | 3600 | 0.65 |
| expresskaam_in | 3064s | 3600 | 0.85 |
| indeed | 232s | 3600 | 0.06 |
| lever | 146s | 7200 | 0.02 |
| ashby | 20s | 7200 | 0.00 |
| greenhouse | 20s | 1200 | 0.02 |
| workable | 1480s | 14400 | 0.10 |
| linkedin | 2085s | 3600 | 0.58 |
| himalayas | 262s | 900 | 0.29 |
| remoteok | 3274s | 3600 | 0.91 |
| remotive | 2283s | 3600 | 0.63 |
| jobicy | 352s | 7200 | 0.05 |
| rss_feeds | 352s | 3600 | 0.10 |
| bamboohr | 1407s | 14400 | 0.10 |
| breezy | 176s | 14400 | 0.01 |
| jazzhr | 1407s | 14400 | 0.10 |
| personio | 1521s | 14400 | 0.11 |
| pinpoint | 1744s | 14400 | 0.12 |
| recruitee | 1521s | 14400 | 0.11 |
| rippling | 1407s | 14400 | 0.10 |
| smartrecruiters | 176s | 14400 | 0.01 |
| teamtailor | 1284s | 14400 | 0.09 |

Greenhouse `interval_s` 1200 equals `VIP_UNIT_BASE_S` (20 min) after `outcome=changed`. Ashby/lever `skipped_304`. Workable `unchanged` on the 4h cadence.

Inserts parsed from `created_at` (indexed), cutoff via Python, SQL bound 36h. At 11:29Z, jobs **39500**. 6h / 24h:

| jobs.source | 6h | 24h |
| --- | --- | --- |
| linkedin | 97 | 116 |
| adzuna | 93 | 100 |
| indeed | 93 | 93 |
| builtin | 73 | 81 |
| internshala | 56 | 56 |
| greenhouse | 17 | 17 |
| expresskaam | 15 | 15 |
| smartrecruiters | 14 | 14 |
| himalayas | 3 | 4 |
| bamboohr | 3 | 3 |
| lever | 2 | 2 |

No other `jobs.source` in 24h. Host bucket on 6h url columns (counts only): internshala 56, adzuna.in 55, builtin.com-class 54, indeed.com-class 27, greenhouse hosts 11. Remaining adzuna rows are non-`.in` apply hosts (US lane). `expresskaam_in` has no separate `jobs.source`; poll id ran once (`runs=1`, outcome changed) and the log has 1 `merge writer expresskaam_in` ok. Ashby and workable 6h inserts 0 with fresh exit 0.

`PRAGMA quick_check` ok in 1.42s. `GET /api/system-health` HTTP 200 in 4.99s, `integrity_ok` true, `status` green, `malformed_errors` 0, `degraded_reasons` [].

Poll log `jobhunter-poll.log` 2,296,750 bytes. Full file still contains 425 historical `database disk image is malformed` lines and old `ATS_VIP_PLATFORMS` NameErrors. After the last `continuous_poll: start tick` (india=on): malformed 0, Traceback 0, NameError 0, tick error 0, merge fail 0, database locked 0, merge ok 9. `poll_metrics.jsonl` 4.8MB with `.1`–`.4` rotations near 10MB. `continuous_poll_skip_urls.json` 19MB, no growth in a 3s sample. State file 1.9MB, `updated_at` age 0 during the read.

Units 4012. consecutive_failed rows 130 (greenhouse/ashby/lever/bamboohr/recruitee http_404 or failed). None checked in the last 5 min. Age p50 166800s, min 7588s. Open unit circuits 29. `interval_s` under 120s: 0.

CPU: 8 cores, load ~2.3–2.9. continuous_poll 4.4% over 12s and 11.6% over 5s. No stuck scrape. Headed chromium ~24% over 5s (etime ~28m) left alone. `server.py` ~26% over 5s during the health request; dashboard health files were not edited.

No product edit. No deploy. No restart.

## Addendum
