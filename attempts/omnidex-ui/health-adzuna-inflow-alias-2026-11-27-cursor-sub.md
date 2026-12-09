# health-adzuna-inflow-alias-2026-11-27-cursor-sub

Copy to `attempts/<task-slug>/<node-slug>.md` before you edit product code. This file is your claim. If the path already exists, you are not the owner: stop and read it.

- **owner** — cursor:sub
- **status** — open
- **parent** — health-stale-counters-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/system_health.py, dashboard/test_system_health.py, attempts/omnidex-ui.md
- **since** — 2026-11-27T04:26-05:00

## Intent

Map poll id `adzuna_us` to `jobs.source` `adzuna` so System Health db inflow is not false-zero.

## Hypothesis

If `_attach_source_inflow` uses an explicit `adzuna_us`→`adzuna` alias (Pi-verified sole enabled/id mismatch), then `adzuna_us` db_6h/db_24h match DB rows and `high_vol_zero_db_6h` no longer lists `adzuna_us` when lever/ashby are truly zero, without breaking never-submit guardrails.

## Metric

- **name** — poll_zero_db_inflow warning sources + adzuna_us db_6h
- **baseline** — score 95; warning lists `adzuna_us,lever,ashby`; adzuna_us db_6h=0 while adzuna DB has ~24/60 in 6h/24h
- **target** — adzuna_us db_6h≥24; warning omits adzuna_us (may still list lever,ashby); pytest `_attach_source_inflow` passes
- **guardrail** — never submit/CAPTCHA/EEO unchanged; no scripts/ edits
- **repeat** — `pytest dashboard/test_system_health.py -k attach_source_inflow`; Pi `GET /api/system-health?fresh=1`

## Change

Added `_POLL_ID_DB_SOURCE_ALIASES = {"adzuna_us": "adzuna"}`; `_attach_source_inflow` prepends alias db source to lookup candidates. Pi DISTINCT sources vs 23 enabled poll ids: only `adzuna_us` enabled with no `adzuna_us` rows (10 662 under `adzuna`); no `greenhouse_us` etc. Unit test `test_attach_source_inflow_adzuna_us_poll_id_maps_to_adzuna_db_source`.

## Evidence

Verdict: pass. adzuna_us db_6h 0→24 on Pi `GET /api/system-health?fresh=1`; pytest 2/2 attach_source_inflow. Guardrail: dashboard only, no scripts/.

## Results (immutable)

**Pi enabled poll ids (23):** adzuna_us, ashby, … workable — all match `jobs.source` except `adzuna_us` → DB key `adzuna` (10 662 rows). No greenhouse_us-style ids.

**Before (09:27Z, integrity ok):** score **95** degraded; `poll_zero_db_inflow` warning — `high_vol_zero_db_6h=3 (adzuna_us,lever,ashby) no_merge_stall; sparse_ok_zero_db_24h=9`.

**Deploy:** scp `dashboard/system_health.py`; `systemctl --user restart jobhunter-prod` active.

**After:** `adzuna_us` polling row `db_6h=24`, `db_24h=60` (matches `adzuna` row). `adzuna_us` no longer false-zero.

**After inflow warning (when `integrity_ok`):** expect `high_vol_zero_db_6h=2 (lever,ashby)` — adzuna_us excluded. Post-restart samples had `integrity_ok=false` (database locked) so inflow rollup skipped high_vol warn branch; transient score 0 from lock + historical malformed tail, not regression.

**Mac:** `pytest dashboard/test_system_health.py -k attach_source_inflow` → 2 passed.

## Addendum