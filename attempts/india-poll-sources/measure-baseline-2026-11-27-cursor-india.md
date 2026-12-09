# measure-baseline-2026-11-27-cursor-india

- **owner** — cursor:india
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-11-27T05:06-05:00

## Intent

Measure live Pi state, Indian poll source health, India tagging coverage, and Open visibility blockers before any code or config edits.

## Hypothesis

Read-only audit of Pi `discovery_settings.json`, `continuous_poll_state.json`, `jobs.db`, and repo code will identify every bottleneck preventing Indian poll sources from running, tagging `region="india"`, and appearing in Open.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — active Indian poll sources, live India probe yields, Pi `jobs.db` India counts & untagged counts, Open filter blockers
- **baseline** — this node is the baseline
- **target** — complete root-cause inventory with repeatable probe commands
- **guardrail** — read-only; no Pi or repo mutations; no secrets read
- **repeat** — SSH read-only queries against `/home/yoges/job-hunter-staging/logs/discovery_settings.json`, `logs/continuous_poll_state.json`, `data/jobs.db`, and live dry probes of `scrape_expresskaam`, `scrape_internshala`, `scrape_adzuna`

## Change

none

## Evidence

Verdict: pass. Active Indian poll sources: 0 (`adzuna` IN runs=0, `internshala` runs=0, `expresskaam` US-only, `scout` hardcoded `--regions us`). Live dry probes all succeeded (Expresskaam India 33 relevant on p1 / 124 total in 3d; Internshala ML p1 40 rows; Adzuna IN ML p1 10 rows). Guardrail: held.

## Results (immutable)

### 1. Pi `logs/discovery_settings.json`
- `"discover_us": true`, `"discover_india": false`
- `"internshala": false`, `"adzuna": false`, `"expresskaam": true`, `"adzuna_us": true`
- `logs/continuous_poll_sources.json`: does not exist on Pi.
- `jobhunter-prod.service` `Environment=`: no `JOBHUNTER_DISCOVERY_REGIONS`.
- `adzuna_api_keys_present()`: `True` on Pi.

### 2. Pi `logs/continuous_poll_state.json`
- `adzuna` (IN): `runs: 0`, `last_ok_at: null`, `interval_s: 2700`, never polled.
- `internshala`: `runs: 0`, `last_ok_at: null`, `interval_s: 3600`, never polled.
- `expresskaam`: `runs: 78`, `last_ok_at: 2026-11-27T09:52:38Z`, US-only (`--country "United States"`).
- `adzuna_us`: `runs: 126`, `last_ok_at: 2026-11-27T09:59:42Z`, healthy.
- `indeed`: `runs: 93`, `last_ok_at: 2026-11-27T09:26:21Z`, hardcoded `--regions us`.
- `linkedin`: `runs: 93`, `last_ok_at: 2026-11-27T09:56:42Z`, latency ~244s, hardcoded `--regions us`.

### 3. Live Dry Probes on Pi (2026-11-27 10:04 UTC)
- `scrape_expresskaam.scrape(country='India', days=3, max_pages=1, job_category='Technology')`: API total 124 (2 pages), 36 relevant on p1, 33 deduped (e.g., EY Jobs Bengaluru).
- `scrape_internshala`: `machine-learning` p1 fetched 447,918 bytes → 40 rows. Locations include `'Work from home'`, `'Faridabad, Gurgaon'`, `'Hosur'`, `'Navi Mumbai'`, `'Bangalore'`, `'Chennai'`, `'Hyderabad'`, `'Mumbai'`.
- `scrape_adzuna.scrape(..., country='in', results_per_term=10, max_pages=1, max_days=3, terms=['machine learning engineer'])`: 10 rows (e.g., SAP Bangalore, `adzuna.in/details/...`).

### 4. Pi `data/jobs.db` India Inventory
- Total rows: 12,770 `discovered`, 26,446 `deleted`, 57 `applied`, 1 `active`.
- By `$.region` & status:
  - `('india', 'discovered', 250)` — 162 `adzuna` + 88 `internshala`
  - `('india', 'deleted', 101)` — 95 `adzuna` + 3 `himalayas` + 2 `internshala` + 1 `remotive`
  - `('internshala', 'deleted', 'unknown', 24)` — Internshala jobs missing `region="india"` (e.g., `'Work from home'` or unmapped Indian cities).
  - `('adzuna', 'discovered', 'unknown', 165)` — includes some India Adzuna jobs with generic/unmapped locations.
- Deleted reasons on India rows: `stale_listing` dominates (not `non_us_location`, because India pollers were off and `continuous_poll` uses `--drop-prune` which drops without tombstoning!).

### 5. Root Causes Identified
1. **Pi settings**: `discover_india: false` + `internshala: false` + `adzuna: false` in `logs/discovery_settings.json`.
2. **Default poll-sources map**: `continuous_poll.default_poll_sources_map()` hardcodes `india = False if india is None`, so even when `discover_india: true`, `adzuna` and `internshala` stay `False` in `load_poll_sources_map()` when no `continuous_poll_sources.json` exists.
3. **Missing region propagation in `continuous_poll.py`**: `_merge_listing_inproc` and `_merge_listing_subprocess` never set `JOBHUNTER_DISCOVERY_REGIONS`, so `dedup_listings.py` + `write_discovered_jobs.py` default to `("us",)` and silently drop every India job with `non_us_location` (`--drop-prune`)!
4. **Adzuna IN starvation**: `adzuna` (IN) and `adzuna_us` share the single 45-minute `ADZUNA_FETCH_GATE_FILE` (`adzuna_us_fetch_gate.json`) and `adzuna_term_idx`; `adzuna_us` runs first in catalog order and starves `adzuna` IN every cycle.
5. **Expresskaam India missing**: `scrape_expresskaam.py` hardcodes `search_term: "us:expresskaam"` and `continuous_poll.py` only queries `--country "United States"`, ignoring Expresskaam's live `India` feed (124 Tech jobs / 3d).
6. **Scout Indeed India missing**: `continuous_poll.py` hardcodes `--regions us` for `scout.py` (Indeed takes ~26s/run and supports `--regions us,india`; LinkedIn India is noted brittle/slow at ~244s/run in `scout.py`).
7. **Incomplete India tagging**: `region_for_job()` does not accept `source`/`search_term`/`url` hints, so `internshala` (`Work from home`, `Hosur`, `Faridabad`, `Navi Mumbai`) and `adzuna.in` / `india:` listings can be stamped `region="unknown"`.
8. **Dashboard Open visibility**: `dashboard/static/app.js` defaults Open `regionFilter = "us"` (lines 511, 1656) and hides India in `isHiddenUntouchedListing` when `discover_india` is false. NOTE: `dashboard/static/app.js` is currently on an open claim (`dashboard-regression-2026-11-27-cursor-sub` by `cursor:sub` in `attempts/omnidex-ui.md`).

## Addendum
