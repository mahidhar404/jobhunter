# open-region-speed-2026-11-27-cursor-openq2

- **owner** — cursor:openq2
- **status** — closed
- **parent** — open-region-filter-2026-11-27-cursor-openq
- **type** — change
- **files** — dashboard/jobs_store.py, dashboard/jobs_list.py, dashboard/test_jobs_list_perf.py
- **since** — 2026-11-27T07:26-05:00

## Intent

The first Open `region=us` and `region=india` page returns in under 500ms on the Pi, still filtered before paging.

## Hypothesis

If a region-only Open page loads id, location, and `json_extract(region)` through the status index, applies the existing region rules, and hydrates chips only for the page slice, then the first Pi `region=india` and `region=us` GETs move from 3698.6ms and 2689.0ms to under 500ms, without putting a US-stamped row on the India page or changing the unfiltered LIMIT/OFFSET path.

Belief this fork changes (forks only): the parent’s full chip scan is required to filter before paging. A key scan plus a page hydrate is enough.

## Metric

- **name** — Pi loopback milliseconds for the first `GET /api/jobs?queue=open&limit=80&region=india` and `region=us` after a cold stamp memo, plus US-stamp count on the India page
- **baseline** — 2026-11-27 Pi, memo cold: india 3698.6ms then 167.4ms, total 415, page us-stamps 0, open 11373; us 2689.0ms then 218.3ms, total 10958, page india-stamps 0; unfiltered 467.1ms then 12.8ms, total 11373
- **target** — first india and first us each under 500ms; india page us-stamps 0; us page india-stamps 0; both totals below `counts.open`; warm unfiltered limit=80 under 500ms
- **guardrail** — filter-before-page stays; `GET /api/system-health?fresh=1` is 200 with `integrity_ok` true; unfiltered page still uses LIMIT/OFFSET
- **repeat** — Pi curls above; `dashboard/test_jobs_list_perf.py::test_stamp_page_applies_region_filter` and `test_load_region_keys_matches_open_stamp_order`

## Change

Region-only Open reads id, location, source, and region, then hydrates chips for the page slice. The region rule matches production export: stamped us/india wins, India-only boards stay India unless stamped, blank locations stay on US, and unknown locations are not pulled into India. On the Pi, `jobs.region_list` plus triggers and covering index `idx_jobs_open_region_keys` answer that read without parsing payloads. Other filters still scan chips. `jobs_db.py` was not edited; if the index is absent the key query falls back to `json_extract`.

## Evidence

Verdict: pass. Settled cold region scan 232.4ms (target <500). Restart-window india 3698.6ms → 706.4ms, us 2689.0ms → 203.8ms. India page us-stamps 0. Guardrail: held.

## Results (immutable)

Before, Pi loopback, process already up, memo cold (2026-11-27):

- `GET /api/jobs?queue=open&limit=80&region=india` → 3698.6ms then 167.4ms, total 415, page us-stamps 0, open 11373
- `GET /api/jobs?queue=open&limit=80&region=us` → 2689.0ms then 218.3ms, total 10958, page india-stamps 0
- `GET /api/jobs?queue=open&limit=80` → 467.1ms then 12.8ms, total 11373

Pi migration while prod was up: `ALTER TABLE jobs ADD COLUMN region_list TEXT`, backfill 39586 rows in 15834ms, triggers `jobs_region_list_ai` and `jobs_region_list_au`, index `idx_jobs_open_region_keys`. Covered discovered read 34.0ms then 35.3ms, n=11377. Probe insert region_list=india, then deleted (0 left).

After the second `systemctl --user restart jobhunter-prod` (first restart was the pre-index code), `/api/build` 200, then:

- india → 706.4ms then 110.3ms, total 424, n=80, us-stamps 0, india-stamps 80, open 11378
- us → 203.8ms then 23.0ms, total 10954, n=80, us-stamps 78, india-stamps 0, open 11378
- unfiltered limit=80 → 112.1ms then 22.2ms, total 11378, open 11378
- 424+10954=11378, overlap 0
- settled cold same key path `region=eu` → 232.4ms, total 2010, us-stamps 0; in-process `load_region_keys` 113.6ms + filter 103.1ms, n=11378, india 424, us 10954
- `GET /api/system-health?fresh=1` → 200, integrity_ok true, ok true, status green, 2528.5ms

Mac: `.venv/bin/python -m pytest dashboard/test_jobs_list_perf.py` → 53 passed, 2 failed. Failures are the pre-existing `test_jobs_list_cache_hit_skips_read_jobs_when_revision_unchanged` and `test_jobs_list_etag_includes_fill_hold`. Not modified.

Backups on the Pi: `dashboard/jobs_store.py.bak-open-region-speed-20261127T1228`, `dashboard/jobs_list.py.bak-open-region-speed-20261127T1228`.

## Addendum
