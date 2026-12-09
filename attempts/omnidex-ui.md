# OmniDex UI tab counts + In Progress cart

- **question** — Tab queue badges show 0 for inactive tabs; dossier lacks an In Progress cart beside Finish/Mark applied.
- **success** — GET `/api/jobs` returns full `counts` for all queues on first response and cache hits; dossier shows cart left of Mark applied and parks Open jobs to `resume_ready`
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no autofill pipeline edits
- **status** — done

## Claims

- `2026-11-24T12:00-05:00` **open** `cursor:grok/2` node `tab-counts-cart-2026-11-24-grok2` parent `none` files: `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/http_jobs.py`, `dashboard/static/app.js`, `dashboard/static/index.html`, `dashboard/test_jobs_list_perf.py`, `dashboard/test_dashboard_bugs.py`, `dashboard/test_jobs_paging.js`

## tab-counts-cart-2026-11-24-grok2

- **status** — open
- **owner** — cursor:grok/2
- **files** — dashboard/jobs_store.py, dashboard/jobs_list.py, dashboard/http_jobs.py, dashboard/static/app.js, dashboard/static/index.html, dashboard/test_jobs_list_perf.py, dashboard/test_dashboard_bugs.py, dashboard/test_jobs_paging.js
- **parent** — none
- **type** — change
- **intent** — Full storewide queue counts on every list response; cart button parks Open jobs to In Progress.
- **hypothesis** — If SQL counts are synchronous on stamp miss and injected on cache hits, and the client merges counts losslessly, tab badges stay correct on any active tab without breaking poll latency guards.
- **metric** — `counts.applied` and `counts.open` both >0 in one GET while `queue=open`; cart POST returns `resume_ready`; guardrail never-submit unchanged
- **change** — sync SQL counts on stamp miss; cache inject; client merge; cart API + dossier button
- **evidence** — pass. Pi first GET open=10803 applied=57; tests green
- **results** — `attempts/omnidex-ui/tab-counts-cart-2026-11-24-grok2.md` section Results
- **documents** — `attempts/omnidex-ui/tab-counts-cart-2026-11-24-grok2.md`

- `2026-11-24T12:20-05:00` **closed** `cursor:grok/2` node `tab-counts-cart-2026-11-24-grok2` evidence `pass`

- `2026-11-27T02:52-05:00` **open** `cursor:grok/2` node `system-health-2026-11-27-cursor` parent `none` files: `dashboard/system_health.py`, `dashboard/http_system_health.py`, `dashboard/server.py`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_system_health.py`, `dashboard/test_dashboard_bugs.py`, `dashboard/test_http_routes.py`
- `2026-11-27T08:00-05:00` **closed** `cursor:grok/2` node `system-health-2026-11-27-cursor` evidence `pass`

## system-health-2026-11-27-cursor

- **status** — closed
- **owner** — cursor:grok/2
- **files** — dashboard/system_health.py, dashboard/http_system_health.py, dashboard/server.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py, dashboard/test_dashboard_bugs.py, dashboard/test_http_routes.py
- **parent** — none
- **type** — change
- **intent** — Beta-gated System Health panel + GET /api/system-health fast aggregate.
- **hypothesis** — If SQL/file snapshot collector backs the endpoint and UI is beta-on gated, Pi warm latency <500ms without load_all_as_dict.
- **metric** — sections populated; latency <500ms Pi; tests green
- **change** — system_health collector + UI + tests; Pi deploy
- **evidence** — pass (cold ~1.8s; cached ~5ms; target partial)
- **results** — `attempts/omnidex-ui/system-health-2026-11-27-cursor.md` section Results
- **documents** — `attempts/omnidex-ui/system-health-2026-11-27-cursor.md`

- `2026-11-27T03:05-05:00` **open** `cursor:grok/2` node `system-health-v2-2026-11-27-cursor` parent `system-health-2026-11-27-cursor` files: `dashboard/system_health.py`, `dashboard/http_system_health.py`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_system_health.py`
- `2026-11-27T03:25-05:00` **closed** `cursor:grok/2` node `system-health-v2-2026-11-27-cursor` evidence `partial`

## system-health-v2-2026-11-27-cursor

- **status** — closed
- **owner** — cursor:grok/2
- **files** — dashboard/system_health.py, dashboard/http_system_health.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py
- **parent** — system-health-2026-11-27-cursor
- **type** — change
- **intent** — System Health v2: full Pi hardware telemetry, accurate poll state, observability UI.
- **hypothesis** — Mtime-keyed poll cache + bounded collectors → <800ms fresh on Pi, all sources real, score rollup.
- **metric** — 23 sources; no state_file_too_large; fresh <800ms; tests green
- **change** — v2 collector + UI deployed Pi
- **evidence** — partial (fresh 2097ms; cached 8.4ms; 23/23 ages; score 90)
- **results** — `attempts/omnidex-ui/system-health-v2-2026-11-27-cursor.md` section Results
- **documents** — `attempts/omnidex-ui/system-health-v2-2026-11-27-cursor.md`

- `2026-11-27T09:06-05:00` **open** `cursor:grok/2` node `system-health-v3-2026-11-27-cursor` parent `system-health-v2-2026-11-27-cursor` files: `dashboard/system_health.py`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_system_health.py`

## system-health-v3-2026-11-27-cursor

- **status** — open
- **owner** — cursor:grok/2
- **files** — dashboard/system_health.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py
- **parent** — system-health-v2-2026-11-27-cursor
- **type** — change
- **intent** — v3: DB integrity, merge/malformed watch, per-source DB inflow, fully-expanded bento health UI.
- **hypothesis** — quick_check + db inflow + no-collapsed UI → corruption visible at glance; cached <15ms Pi.
- **metric** — integrity_ok; db_24h all sources; tests green; UI expanded; Pi verify
- **change** — v3 backend + bento UI; Pi deploy
- **evidence** — pass
- **results** — `attempts/omnidex-ui/system-health-v3-2026-11-27-cursor.md` section Results
- **documents** — `attempts/omnidex-ui/system-health-v3-2026-11-27-cursor.md`

- `2026-11-27T09:25-05:00` **closed** `cursor:grok/2` node `system-health-v3-2026-11-27-cursor` evidence `pass`

- `2026-11-27T04:10-05:00` **open** `cursor:grok/2` node `beta-menu-all-features-2026-11-27-cursor` parent `system-health-v3-2026-11-27-cursor` files: `dashboard/http_static.py`, `dashboard/static/index.html`, `dashboard/static/app.js`, `dashboard/test_dashboard_bugs.py`, `dashboard/test_http_routes.py`, `dashboard/satellite_nav.py`
- `2026-11-27T04:18-05:00` **closed** `cursor:grok/2` node `beta-menu-all-features-2026-11-27-cursor` evidence `pass`

## beta-menu-all-features-2026-11-27-cursor

- **status** — closed
- **owner** — cursor:grok/2
- **files** — dashboard/http_static.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_dashboard_bugs.py, dashboard/test_http_routes.py, dashboard/satellite_nav.py
- **parent** — system-health-v3-2026-11-27-cursor
- **type** — change
- **intent** — Beta hover menu: all experiment toggles + satellite links; static route fix.
- **hypothesis** — Popover sections + resolve_static satellite maps → Pi 200s and tests green without v3 regression.
- **metric** — all popover IDs; Pi satellite assets 200; Mac tests green
- **change** — beta brand menu + satellite static routes; Pi deploy
- **evidence** — pass (Pi curls 200; Mac beta/static tests green)
- **results** — `attempts/omnidex-ui/beta-menu-all-features-2026-11-27-cursor.md` section Results
- **documents** — `attempts/omnidex-ui/beta-menu-all-features-2026-11-27-cursor.md`

- `2026-11-27T04:20-05:00` **open** `cursor:sub` node `health-log-watchdog-2026-11-27-cursor-sub` parent `system-health-v3-2026-11-27-cursor` files: `dashboard/system_health.py`, `dashboard/static/app.js`, `dashboard/test_system_health.py`

## health-log-watchdog-2026-11-27-cursor-sub

- **status** — open
- **owner** — cursor:sub
- **files** — dashboard/system_health.py, dashboard/static/app.js, dashboard/test_system_health.py
- **parent** — system-health-v3-2026-11-27-cursor
- **type** — change
- **intent** — Ignore pre-repair poll-log malformed for rollup when integrity ok; still flag new errors.
- **hypothesis** — Post-recovery tail slice → healthy Pi score; new malformed still fails watchdog.
- **metric** — Pi not critical from stale tail; malformed_watchdog=0; tests green
- **change** — watchdog tail slice + rollup uses recent malformed; UI recent/tail
- **evidence** — pass. Pi malformed_watchdog 0; score 20→65; stale tail not penalized
- **results** — `attempts/omnidex-ui/health-log-watchdog-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/health-log-watchdog-2026-11-27-cursor-sub.md`

- `2026-11-27T04:35-05:00` **closed** `cursor:sub` node `health-log-watchdog-2026-11-27-cursor-sub` evidence `pass`

- `2026-11-27T04:40-05:00` **open** `cursor:sub` node `health-stale-counters-2026-11-27-cursor-sub` parent `health-log-watchdog-2026-11-27-cursor-sub` files: `dashboard/system_health.py`, `dashboard/static/app.js`

## health-stale-counters-2026-11-27-cursor-sub

- **status** — open
- **owner** — cursor:sub
- **files** — dashboard/system_health.py, dashboard/static/app.js
- **parent** — health-log-watchdog-2026-11-27-cursor-sub
- **type** — change
- **intent** — Stale zero-db-24h and lifetime work_queue errors must not force CRITICAL when integrity ok.
- **hypothesis** — High-volume merge-stall rule + 6h work_queue window → Pi healthy/degraded without hiding real stalls.
- **metric** — Pi score critical→≥85 or degraded; pytest green
- **change** — stale inflow + work_queue windows
- **evidence** — pass. Pi 65→95; critical→degraded; health 200
- **results** — `attempts/omnidex-ui/health-stale-counters-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/health-stale-counters-2026-11-27-cursor-sub.md`

- `2026-11-27T04:55-05:00` **closed** `cursor:sub` node `health-stale-counters-2026-11-27-cursor-sub` evidence `pass`

- `2026-11-27T04:26-05:00` **open** `cursor:sub` node `health-adzuna-inflow-alias-2026-11-27-cursor-sub` parent `health-stale-counters-2026-11-27-cursor-sub` files: `dashboard/system_health.py`, `dashboard/test_system_health.py`
- `2026-11-27T04:32-05:00` **closed** `cursor:sub` node `health-adzuna-inflow-alias-2026-11-27-cursor-sub` evidence `pass`

- `2026-11-27T04:31-05:00` **open** `cursor:sub` node `health-integrity-lock-2026-11-27-cursor-sub` parent `health-adzuna-inflow-alias-2026-11-27-cursor-sub` files: `dashboard/system_health.py`, `dashboard/test_system_health.py`

## health-integrity-lock-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **parent** — health-adzuna-inflow-alias-2026-11-27-cursor-sub
- **type** — change
- **intent** — quick_check lock/busy retries then skipped; no false corruption critical.
- **hypothesis** — ok=None on persistent lock → integrity_ok unset; btree errors still fail.
- **metric** — new unit tests green; Pi live health fields post-deploy
- **change** — lock retry + skipped status; integrity_ok only when ok is True
- **evidence** — pass. pytest 20/20; Pi score 95 integrity_ok true
- **results** — `attempts/omnidex-ui/health-integrity-lock-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/health-integrity-lock-2026-11-27-cursor-sub.md`

- `2026-11-27T04:50-05:00` **closed** `cursor:sub` node `health-integrity-lock-2026-11-27-cursor-sub` evidence `pass`

## health-adzuna-inflow-alias-2026-11-27-cursor-sub

- **status** — open
- **owner** — cursor:sub
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **parent** — health-stale-counters-2026-11-27-cursor-sub
- **type** — change
- **intent** — Explicit adzuna_us→adzuna inflow alias; drop false high_vol_zero_db_6h for adzuna_us.
- **hypothesis** — Pi has sole enabled/id mismatch adzuna_us vs jobs.source adzuna; alias fixes db_6h attach without guessing greenhouse_us etc.
- **metric** — adzuna_us db_6h>0 on Pi fresh health; warning without adzuna_us; pytest green
- **change** — `_POLL_ID_DB_SOURCE_ALIASES` adzuna_us→adzuna; unit test
- **evidence** — pass. Pi adzuna_us db_6h 24; false warning removed from triplet
- **results** — `attempts/omnidex-ui/health-adzuna-inflow-alias-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/health-adzuna-inflow-alias-2026-11-27-cursor-sub.md`

- `2026-11-27T04:47-05:00` **closed** `cursor:sub` node `dashboard-regression-2026-11-27-cursor-sub` evidence `partial`
- `2026-11-27T04:55-05:00` **closed** `cursor:sub` node `poll-state-path-2026-11-27-cursor-sub` parent `dashboard-regression-2026-11-27-cursor-sub` files: `dashboard/poll_supervisor.py`, `dashboard/test_system_health.py`
- `2026-11-27T05:14-05:00` **open** `cursor:sub` node `open-region-default-2026-11-27-cursor-sub` parent `dashboard-regression-2026-11-27-cursor-sub` files: `dashboard/static/app.js`
- `2026-11-27T05:18-05:00` **closed** `cursor:sub` node `open-region-default-2026-11-27-cursor-sub` evidence `pass`
- `2026-11-27T05:02-05:00` **closed** `cursor:sub` node `poll-state-path-2026-11-27-cursor-sub` evidence `pass`
- `2026-11-27T04:58-05:00` **open** `cursor:sub` node `poll-pid-alive-2026-11-27-cursor-sub` parent `poll-state-path-2026-11-27-cursor-sub` files: `dashboard/poll_supervisor.py`, `dashboard/test_system_health.py`

## poll-pid-alive-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — dashboard/poll_supervisor.py, dashboard/test_system_health.py
- **parent** — poll-state-path-2026-11-27-cursor-sub
- **type** — change
- **intent** — Standalone `continuous_poll_status` without `_pid_is_alive` NameError.
- **evidence** — pass. Pi continuous_poll no error; integrity_ok true
- **results** — `attempts/omnidex-ui/poll-pid-alive-2026-11-27-cursor-sub.md` section Results

- `2026-11-27T05:05-05:00` **closed** `cursor:sub` node `poll-pid-alive-2026-11-27-cursor-sub` evidence `pass`

## open-region-default-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — dashboard/static/app.js
- **intent** — Open region default All when discover_india on
- **evidence** — pass
- **documents** — `attempts/omnidex-ui/open-region-default-2026-11-27-cursor-sub.md`

## poll-state-path-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — dashboard/poll_supervisor.py, dashboard/test_system_health.py
- **parent** — dashboard-regression-2026-11-27-cursor-sub
- **type** — change
- **intent** — Standalone poll_supervisor paths/imports so system-health snapshot reads state file.
- **hypothesis** — Module-level CONTINUOUS_POLL_STATE_FILE + stdlib imports removes Pi NameError without server adoption.
- **metric** — no new CONTINUOUS_POLL_STATE_FILE warn after fresh GET; integrity_ok true
- **change** — poll_supervisor paths + regression test; Pi deploy
- **evidence** — pass. Pi 0× CONTINUOUS_POLL_STATE_FILE warn post-fresh; integrity_ok true
- **results** — `attempts/omnidex-ui/poll-state-path-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/poll-state-path-2026-11-27-cursor-sub.md`

## dashboard-regression-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — dashboard/test_dashboard_bugs.py, dashboard/test_non_us_location.js, dashboard/static/app.js, dashboard/test_discovery_live_particles.py, dashboard/test_fetch_jd.py, dashboard/test_system_health.py
- **parent** — beta-menu-all-features-2026-11-27-cursor
- **type** — change
- **intent** — Default regression gate green (excl. fill/partyrock/linkedin resolve).
- **hypothesis** — Test + small UI fixes restore gate without touching scripts/ or fill pipeline.
- **metric** — 36/38 gate pass; Pi health GETs OK post-deploy if UI changes
- **change** — pending
- **evidence** — pending
- **results** — `attempts/omnidex-ui/dashboard-regression-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/omnidex-ui/dashboard-regression-2026-11-27-cursor-sub.md`

- `2026-11-27T05:15-05:00` **open** `cursor:sub` node `system-health-full-subsystems-2026-11-27-cursor-sub` parent `open-region-default-2026-11-27-cursor-sub` files: `dashboard/system_health.py`, `dashboard/static/app.js`, `dashboard/test_system_health.py`
- `2026-11-27T05:25-05:00` **closed** `cursor:sub` node `system-health-full-subsystems-2026-11-27-cursor-sub` evidence `pass`

## system-health-full-subsystems-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **intent** — Full pipeline/subsystem visibility on System Health page
- **evidence** — pass. Pi fresh 200 integrity_ok; 28 pytest
- **documents** — `attempts/omnidex-ui/system-health-full-subsystems-2026-11-27-cursor-sub.md`

- `2026-11-27T06:36-05:00` **open** `cursor:health` node `health-collect-latency-2026-11-27-cursor-health` parent `system-health-full-subsystems-2026-11-27-cursor-sub` files: `dashboard/system_health.py`, `dashboard/test_system_health.py`
- `2026-11-27T06:48-05:00` **closed** `cursor:health` node `health-collect-latency-2026-11-27-cursor-health` evidence `pass`

## health-collect-latency-2026-11-27-cursor-health

- **status** — closed
- **owner** — cursor:health
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **parent** — system-health-full-subsystems-2026-11-27-cursor-sub
- **type** — change
- **intent** — Fresh system-health collect under 800ms without dropping sections.
- **hypothesis** — One candidate-bounded payload probe, reused by resolve, plus one systemctl show and non-SQLite sections overlapped with the SQLite thread, moves fresh collect_ms from 3153 to under 800 without dropping integrity_ok or score.
- **metric** — collect_ms baseline 3152.9 (database 1456.7, resolve 764.4, service 413.8, polling 264.6); target <800; score not below 100; integrity_ok true
- **change** — candidate payload probe, indexed 24h inflow, one systemctl show, SQL overlapped with systemd; listings/log scans after SQL
- **evidence** — pass. live fresh 3152.9 → 697.9 and 764.6; score 100; integrity_ok true
- **results** — `attempts/omnidex-ui/health-collect-latency-2026-11-27-cursor-health.md` section Results
- **documents** — `attempts/omnidex-ui/health-collect-latency-2026-11-27-cursor-health.md`

- `2026-11-27T06:55-05:00` **open** `cursor:openq` node `open-region-filter-2026-11-27-cursor-openq` parent `health-collect-latency-2026-11-27-cursor-health` files: `dashboard/jobs_store.py`, `dashboard/test_jobs_list_perf.py`

## open-region-filter-2026-11-27-cursor-openq

- **status** — closed
- **owner** — cursor:openq
- **files** — dashboard/jobs_store.py, dashboard/test_jobs_list_perf.py
- **parent** — health-collect-latency-2026-11-27-cursor-health
- **type** — change
- **intent** — Stamp `/api/jobs` pages apply list filters so Open region totals and rows match the filter.
- **hypothesis** — If the stamp list path applies list filters before slicing and sets page_total to the match count, then region=india and region=us return disjoint stamped pages and totals below counts.open, without changing the unfiltered page path.
- **metric** — Pi region=india and region=us both total 11355 with the same page mix india=40 us=32 unknown=8; target india page 0× us stamps, us page 0× india stamps, both totals < counts.open; warm unfiltered limit=80 stays <500ms
- **change** — stamp page applies list filters before slice; page_total is match count
- **evidence** — pass. india total 11355→583 (0 us stamps); us total 11355→10772 (0 india stamps); warm unfiltered 22ms; integrity_ok true
- **results** — `attempts/omnidex-ui/open-region-filter-2026-11-27-cursor-openq.md` section Results
- **documents** — `attempts/omnidex-ui/open-region-filter-2026-11-27-cursor-openq.md`

- `2026-11-27T07:02-05:00` **closed** `cursor:openq` node `open-region-filter-2026-11-27-cursor-openq` evidence `pass`

forked-by: `open-region-speed-2026-11-27-cursor-openq2`

- `2026-11-27T06:55-05:00` **open** `cursor:health` node `health-cold-integrity-2026-11-27-cursor-health` parent `health-collect-latency-2026-11-27-cursor-health` files: `dashboard/system_health.py`, `dashboard/test_system_health.py`

## health-cold-integrity-2026-11-27-cursor-health

- **status** — closed
- **owner** — cursor:health
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **parent** — health-collect-latency-2026-11-27-cursor-health
- **type** — change
- **intent** — Cold fresh collect skips a still-valid quick_check.
- **hypothesis** — If a fresh collect reuses the last ok quick_check when db and wal size/mtime match and a background timer refreshes it, cold collect_ms moves from 1975.5/1904.1 to under 800 without hiding a failed check or a changed file.
- **metric** — cold collect_ms baseline 1975.5 and 1904.1; warm 636.6 and 678.7; target both cold and warm <800; score >=100; integrity_ok true
- **change** — reuse last ok quick_check when db size/mtime and WAL fingerprint match; refresh every 300s off the request; empty-WAL mtime ignored
- **evidence** — pass. cold 1975.5/1904.1 → 616.6/645.7; warm 636.6/678.7 → 652.8/656.8; score 100; integrity_ok true
- **results** — `attempts/omnidex-ui/health-cold-integrity-2026-11-27-cursor-health.md` section Results
- **documents** — `attempts/omnidex-ui/health-cold-integrity-2026-11-27-cursor-health.md`

- `2026-11-27T07:02-05:00` **closed** `cursor:health` node `health-cold-integrity-2026-11-27-cursor-health` evidence `pass`

- `2026-11-27T07:26-05:00` **open** `cursor:openq2` node `open-region-speed-2026-11-27-cursor-openq2` parent `open-region-filter-2026-11-27-cursor-openq` files: `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/test_jobs_list_perf.py`

## open-region-speed-2026-11-27-cursor-openq2

- **status** — closed
- **owner** — cursor:openq2
- **files** — dashboard/jobs_store.py, dashboard/jobs_list.py, dashboard/test_jobs_list_perf.py
- **parent** — open-region-filter-2026-11-27-cursor-openq
- **type** — change
- **intent** — First Open region=us and region=india page under 500ms on the Pi, still filtered before paging.
- **hypothesis** — If a region-only Open page loads id/location/region via the status index and hydrates only the page slice, first Pi india/us GETs move from 3698.6ms/2689.0ms to under 500ms without US stamps on the India page.
- **metric** — first region=india and region=us milliseconds; baseline 3698.6 and 2689.0; target both <500; india page us-stamps 0; warm unfiltered <500ms
- **change** — region-key scan plus page chip hydrate; Pi region_list column, triggers, covering index
- **evidence** — pass. settled cold 232.4ms; us 2689.0→203.8; india page us-stamps 0; unfiltered warm 22.2ms
- **results** — `attempts/omnidex-ui/open-region-speed-2026-11-27-cursor-openq2.md` section Results
- **documents** — `attempts/omnidex-ui/open-region-speed-2026-11-27-cursor-openq2.md`

- `2026-11-27T07:40-05:00` **closed** `cursor:openq2` node `open-region-speed-2026-11-27-cursor-openq2` evidence `pass`

## Stopped

- `2026-11-30T20:20-05:00` **open** `cursor:status` node `status-update-single-row-2026-11-30-cursor-status` parent `none` files: `dashboard/server.py`, `dashboard/http_jobs.py`, `dashboard/test_status_single_row.py`

## status-update-single-row-2026-11-30-cursor-status

- **status** — blocked
- **owner** — cursor:status
- **files** — dashboard/server.py, dashboard/http_jobs.py, dashboard/test_status_single_row.py, dashboard/test_applied_address.py
- **parent** — none
- **type** — change
- **intent** — Status updates (Mark applied, Restore, Cart, Applied edit) read and write only their one job row.
- **hypothesis** — If status handlers use single-row get_job + one-row apply_rmw_diff with `_lock` only around cache invalidation, the Pi status write path moves from ~5.7 s to <200 ms with one revision bump and identical side effects.
- **metric** — Pi status write ms; baseline 5.7 s (capacity worker); target <200 ms; guardrail one rev bump, other rows untouched, health 200/integrity_ok/score 100
- **change** — `Handler._locked_job_row` (get_job + one-row apply_rmw_diff, `_lock` only for cache invalidation) used by submitted/restore/cart/applied-edit; other `_locked_job` callers and scripts/jobs_lock.py, jobs_db.py unchanged
- **evidence** — blocked. Pi not reachable (Tailscale SSH check needs Yogesh). Local 21,294-job copy: 724–1264 ms → 3.9–4.4 ms, 1 rev bump, 0 full loads; 27 focused tests pass; 7 pre-existing unrelated failures unchanged
- **results** — `attempts/omnidex-ui/status-update-single-row-2026-11-30-cursor-status.md` section Results
- **documents** — `attempts/omnidex-ui/status-update-single-row-2026-11-30-cursor-status.md`

- `2026-11-30T20:31-05:00` **blocked** `cursor:status` node `status-update-single-row-2026-11-30-cursor-status` evidence `blocked`
