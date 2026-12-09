# health-stale-counters-2026-11-27-cursor-sub

Copy to `attempts/<task-slug>/<node-slug>.md` before you edit product code. This file is your claim. If the path already exists, you are not the owner: stop and read it.

- **owner** — cursor:sub
- **status** — closed
- **parent** — health-log-watchdog-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/system_health.py, dashboard/static/app.js
- **since** — 2026-11-27T04:20-05:00

## Intent

Stop stale poll inflow and lifetime work_queue error counts from forcing CRITICAL when DB integrity is ok and polls/merges are healthy now.

## Hypothesis

If `poll_zero_db_inflow` only flags high-volume merge stalls (fresh poll, zero db since repair/6h, listings but merge fail) and `work_queue_errors` uses a 6h/service-start window, then Pi `?fresh=1` overall moves from critical (65) to healthy/degraded without hiding real outages.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Pi overall score/status after deploy
- **baseline** — score 65, status critical; failing checks poll_zero_db_inflow (17), work_queue_errors (254)
- **target** — score ≥85 or status degraded with honest reason; no fail on either stale check when integrity ok and merges inserting
- **guardrail** — never-submit unchanged; real high-volume merge stall still fails
- **repeat** — `curl -sS 'http://127.0.0.1:8788/api/system-health?fresh=1'` on Pi; `.venv/bin/python -m pytest dashboard/test_system_health.py`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`system_health.py`: `db_6h` inflow; `_poll_db_inflow_assessment()` (sparse/COLD exempt; high-volume merge-stall rule); work_queue `error_recent` in 6h/service window; rollup `source_metrics`. `app.js`: Worker Q KPI shows recent vs lifetime errors.

## Evidence

Verdict: **pass**. Pi overall **65 critical → 95 degraded**; `GET /api/health` **200**. Guardrail: never-submit unchanged.

## Results (immutable)

**Before:** score 65, status critical — `poll_zero_db_inflow` (17× db_24h=0), `work_queue_errors` (254 lifetime).

**17 enabled ok sources with db_24h=0:** adzuna_us, remoteok, remotive, jobicy, rss_feeds, expresskaam, ashby, lever, recruitee, personio, smartrecruiters, workable, rippling, breezy, teamtailor, jazzhr, pinpoint — all fresh polls (ratio ≤0.91), circuits closed.

**Inserts since repair (~08:26Z):** linkedin 92, builtin 72, indeed 33, adzuna 24, greenhouse 3 — merges running; watchdog merge_writer_error_lines=0, malformed_recent=0.

**Real merge stall:** none. High-volume `adzuna_us`/`ashby`/`lever` show db_6h=0 but no rollup merge_stall signal (relevant_new>0 ∧ merge_ok=0). `adzuna` row inserts under source id `adzuna` (24 since repair).

**After:** score **95**, status **degraded** (honest warning: `poll_zero_db_inflow` — high_vol_zero_db_6h=3 adzuna_us,ashby,lever no_merge_stall). `work_queue_errors` pass: errors_recent=0 (lifetime 256).

**Tests:** `.venv/bin/python -m pytest dashboard/test_system_health.py -q -k "poll_db or work_queue_historical or malformed"` → 4 passed.

**Deploy:** scp `dashboard/system_health.py`, `dashboard/static/app.js`; `systemctl --user restart jobhunter-prod`.

## Addendum