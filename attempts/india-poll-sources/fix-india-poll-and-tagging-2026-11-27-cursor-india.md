# fix-india-poll-and-tagging-2026-11-27-cursor-india

- **owner** — cursor:india
- **status** — closed
- **parent** — measure-baseline-2026-11-27-cursor-india
- **type** — change
- **files** — `dashboard/discovery_sources.py`, `dashboard/discovery_engine.py`, `dashboard/static/filters_snapshot.js`, `dashboard/test_discovery_source_days.py`, `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/discovery_filters.py`, `scripts/write_discovered_jobs.py`, `scripts/scrape_expresskaam.py`, `scripts/scrape_internshala.py`, `scripts/scrape_adzuna.py`, `scripts/test_india_poll_and_tagging.py`
- **since** — 2026-11-27T05:10-05:00

## Intent

Maximize and fix all Indian poll sources (`adzuna` IN, `internshala`, `expresskaam_in`, `indeed` India), guarantee `region="india"` tagging on all India-source and India-location jobs, and prevent continuous poll merge from dropping India jobs as `non_us_location`.

## Hypothesis

If we (1) add `expresskaam_in` as an India-only source, (2) give `adzuna` IN its own fetch gate and term cursor so `adzuna_us` cannot starve it, (3) propagate `JOBHUNTER_DISCOVERY_REGIONS` into continuous_poll merge (`dedup_listings` + `write_discovered_jobs`) and pass `--regions us,india` to `indeed` when `discover_india` is on, (4) expand `discovery_filters` India city tokens + source/url/search_term hints in `region_for_job` and normalize generic locations in India scrapers, and (5) enable `discover_india` + India sources on Pi and backfill untagged India rows in `jobs.db`, then active Indian poll sources move from 0 to 4 (`adzuna`, `internshala`, `expresskaam_in`, `indeed` India), untagged India-source rows in `jobs.db` drop from 24 to 0, and India jobs are preserved in Open (`status="discovered"`, `region="india"`) without breaking existing pytest suites or Pi `/api/system-health?fresh=1`.

Belief this fork changes (forks only): n/a — root change from baseline measure.

## Metric

- **name** — active Indian poll sources on Pi, untagged `internshala`/`adzuna.in` rows in Pi `jobs.db`, targeted pytest pass count, Pi `/api/system-health?fresh=1` `integrity_ok`
- **baseline** — 0 active Indian poll sources; 24 `internshala` rows with `region="unknown"`; 250 discovered `region="india"` jobs in `jobs.db`
- **target** — 4 active Indian poll sources (`adzuna`, `internshala`, `expresskaam_in`, `indeed` India); 0 untagged `internshala`/`adzuna.in` rows in `jobs.db`; all targeted pytest suites green; Pi `/api/system-health?fresh=1` HTTP 200 with `integrity_ok: true`
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; no edits to files on other owners' open claims (`dashboard/static/app.js`, etc.); Pi load stays within normal bounds
- **repeat** — `.venv/bin/python -m pytest scripts/test_india_poll_and_tagging.py scripts/test_continuous_poll.py scripts/test_poll_units.py scripts/test_discovery_filters.py scripts/test_scrape_internshala.py scripts/test_scrape_adzuna.py dashboard/test_discovery_source_defs.py` and Pi health/DB verification queries

## Change

1. Added `expresskaam_in` (`--country India`) as an India-only source in `dashboard/discovery_sources.py`, `dashboard/discovery_engine.py`, `dashboard/static/filters_snapshot.js`, `scripts/poll_units.py`, and `scripts/continuous_poll.py` (`FEEDS_FAMILY_IDS`, `DEFAULT_INTERVALS_S`, `SOURCE_BUCKET`, `catalog_source_ids`, `build_scrape_cmd`).
2. Fixed `scripts/continuous_poll.py` so:
   - `adzuna` (IN) is in `FEEDS_FAMILY_IDS`, has its own fetch gate (`adzuna_in_fetch_gate.json`) and independent term cursor (`adzuna_in_term_idx`) so `adzuna_us` no longer starves it.
   - `_merge_listing_inproc()` and `_merge_listing_subprocess()` propagate `JOBHUNTER_DISCOVERY_REGIONS` (`us,india` when `discover_india` is on) so `dedup_listings.py` + `write_discovered_jobs.py` do not drop India jobs as `non_us_location`.
   - `build_scrape_cmd("indeed", ...)` passes `--regions us,india` when `discover_india` is on (`linkedin` remains `us` for Pi latency safety).
   - `load_poll_sources_map()` defaults India sources ON when `continuous_poll_sources.json` is absent and `discover_india` is on.
3. Hardened India tagging:
   - Expanded `INDIA_CITY_TOKENS` in `scripts/discovery_filters.py` (added `navi mumbai`, `faridabad`, `hosur`, `mohali`, `greater noida`, `dehradun`, etc.) and added `source`/`url`/`search_term` hints to `region_for_job()`.
   - Updated `scripts/write_discovered_jobs.py` to pass `source`, `url`, `search_term` into `region_for_job()`.
   - Normalized generic/WFH locations to include `"India"` in `scripts/scrape_internshala.py`, `scripts/scrape_adzuna.py` (`country="in"`), and `scripts/scrape_expresskaam.py` (`country="India"`, plus `search_term="india:expresskaam"`).
4. Added `scripts/test_india_poll_and_tagging.py` and updated `dashboard/test_discovery_source_days.py`.
5. Deployed only the 10 changed product files to Orange Pi, enabled `discover_india: true` + `internshala`/`adzuna`/`expresskaam_in` in `logs/discovery_settings.json` and `logs/continuous_poll_sources.json`, backfilled `region="india"` on 24 untagged `internshala` rows in `data/jobs.db`, and restarted `jobhunter-prod.service`.

## Evidence

Verdict: pass. Active Indian poll sources 0 → 4 (`adzuna`, `internshala`, `expresskaam_in`, `indeed` India; `scrape_internshala.py` observed actively running on Pi immediately after restart). Untagged `internshala`/`adzuna.in` rows in Pi `jobs.db` 24 → 0. Targeted pytest 309 passed (261 + 48) + 2 JS tests passed. Pi `/api/system-health?fresh=1` HTTP 200 with `integrity_ok: True`. `/api/jobs?queue=open&f_region=india&limit=5` HTTP 200 returning India-tagged Open jobs. Guardrail: held (no edits to files on other owners' open claims, including `dashboard/static/app.js`).

## Results (immutable)

### Local Tests
- `.venv/bin/python -m pytest -q scripts/test_india_poll_and_tagging.py scripts/test_continuous_poll.py scripts/test_poll_units.py scripts/test_discovery_filters.py scripts/test_scrape_internshala.py scripts/test_scrape_adzuna.py dashboard/test_discovery_source_defs.py`: **261 passed in 2.06s**.
- `.venv/bin/python -m pytest -q scripts/test_discovery_incremental.py scripts/test_write_discovered_slim.py dashboard/test_discovery_source_days.py`: **48 passed in 0.28s**.
- `node dashboard/test_source_filter_catalog.js`: `ok: source filter catalog stable at 26`.
- `node dashboard/test_non_us_location.js`: `ok: non-US location (Nederland / Recruitee NL + CA provinces)`.

### Orange Pi Verification (2026-11-27 10:12 UTC)
- `logs/discovery_settings.json`: `discover_india=True`, `internshala=True`, `adzuna=True`, `expresskaam_in=True`.
- `enabled_poll_sources()`: includes `['adzuna', 'internshala', 'expresskaam_in', 'indeed', 'expresskaam', 'adzuna_us']`.
- Backfill on `data/jobs.db`: stamped `region="india"` on 24 `internshala` rows; remaining untagged `internshala` or `adzuna.in` rows = `0`.
- Post-backfill `region="india"` counts in `data/jobs.db`: `('discovered', 250)`, `('deleted', 125)`.
- `systemctl --user is-active jobhunter-prod.service`: `active`.
- `GET http://127.0.0.1:8788/api/system-health?fresh=1`: HTTP `200`, `integrity_ok: True`, `warnings: []`.
- `GET http://127.0.0.1:8788/api/jobs?queue=open&f_region=india&limit=5`: HTTP `200`, returned 5 `adzuna` India jobs (`Gurgaon, Haryana`, `India`, `Bangalore, Karnataka`, `Chennai, Tamil Nadu`, `Pune, Maharashtra`).
- Live process check: `scrape_internshala.py` actively running under `continuous_poll.py` (PID 42092) on Pi.

### Remaining UI Note (Blocked on Claim)
- `dashboard/static/app.js` currently defaults Open `regionFilter = "us"` (lines 511, 1656). Because `dashboard/static/app.js` is on an open claim (`dashboard-regression-2026-11-27-cursor-sub` by `cursor:sub` in `attempts/omnidex-ui.md`), it was NOT edited. Once that claim closes, Open can default `regionFilter` to `""` (All) when `discover_india` is enabled so India jobs appear in Open without switching the Region dropdown from `US` to `All`/`India`.

## Addendum
