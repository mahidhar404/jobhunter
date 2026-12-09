# open-region-filter-2026-11-27-cursor-openq

- **owner** — cursor:openq
- **status** — closed
- **parent** — health-collect-latency-2026-11-27-cursor-health
- **type** — change
- **files** — dashboard/jobs_store.py, dashboard/test_jobs_list_perf.py
- **since** — 2026-11-27T06:55-05:00

## Intent

Open queue list responses honor region (and the other stamp list filters) so the page and `total` are the matches, not the unfiltered queue.

## Hypothesis

If the stamp list path applies list filters before slicing and sets `page_total` to the match count, then `region=india` and `region=us` return disjoint stamped pages and totals below `counts.open`, without changing the unfiltered page path.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — region-filtered Open page: count of `region=us` stamps on a `region=india` page, and `total` vs `counts.open`
- **baseline** — Pi `GET /api/jobs?queue=open&limit=80&region=india` and `region=us` both `total=11355` (`counts.open=11355`) and the same page mix `india=40 us=32 unknown=8`. Warm unfiltered `limit=80` was 106.5ms.
- **target** — `region=india` page has 0 jobs stamped `us`; `region=us` page has 0 jobs stamped `india`; both `total` values are `< counts.open`; warm unfiltered `limit=80` stays under 500ms
- **guardrail** — unfiltered `GET /api/jobs?queue=open&limit=1` still returns a job; `GET /api/system-health?fresh=1` is 200 with `integrity_ok` true; sidebar `counts` stay store-wide
- **repeat** — `dashboard/test_jobs_list_perf.py::test_stamp_page_applies_region_filter`; Pi curls above

## Change

`_stamp_jobs_list_page` applies non-empty list filters with `jobs_matching_list_filters` on chip batches, then slices. `page_total` is the match count. Sidebar `counts` stay store-wide. Unfiltered GETs still use LIMIT/OFFSET. Matches are memoized per revision, queue, and filters.

## Evidence

Verdict: pass. region=india total 11355 → 583 with 0 stamped-us rows on the page (target < counts.open and 0 us stamps). region=us total 11355 → 10772 with 0 stamped-india rows. Warm unfiltered limit=80 106.5ms → 22.0ms (target <500ms). Guardrail: held.

## Results (immutable)

Baseline (before edit), Pi loopback 2026-11-27, `jobhunter-prod` active:

- `GET /api/jobs?queue=open&limit=80` → 200, 106.5ms, n=80, total=11355, regions india=40 us=32 unknown=8
- `GET /api/jobs?queue=open&limit=80&region=us` → 200, 104.9ms, n=80, total=11355, filters.region=us, regions india=40 us=32 unknown=8
- `GET /api/jobs?queue=open&limit=80&region=india` → 200, 94.5ms, n=80, total=11355, filters.region=india, regions india=40 us=32 unknown=8
- `GET /api/jobs?queue=open&limit=1` → 200, 528.1ms cold, n=1, total=11355

`_stamp_jobs_list_page` slices `list_stamps` and sets `page_total` from the unfiltered queue count. `filters` is unused.

After deploy (backup `dashboard/jobs_store.py.bak-open-region-20261127T0656`, one `systemctl --user restart jobhunter-prod`):

- `GET /api/system-health?fresh=1` → 200, integrity_ok true, ok true, status green, 2232.7ms
- `GET /api/jobs?queue=open&limit=1` → 200, n=1, total=11355, counts.open=11355
- warm `GET /api/jobs?queue=open&limit=80` → 200, 22.0ms (first after restart 123.2ms), total=11355, mix india=40 us=32 unknown=8
- `GET /api/jobs?queue=open&limit=80&region=india` → 200, 4172.8ms first scan, n=80, total=583, stamped us=0 (india=71 unknown=9), counts.open=11355
- `GET /api/jobs?queue=open&limit=80&region=us` → 200, 2646.5ms, n=80, total=10772, stamped india=0, all 80 region=us, counts.open=11355
- `GET /api/jobs?queue=open&limit=80&region=india&offset=80` → 200, 170.8ms, n=80, total=583, stamped us=0
- unit: `test_stamp_page_applies_region_filter` failed before the edit (`page_total` 10 == 4) and passed after. `pytest dashboard/test_jobs_list_perf.py` 51 passed; 2 failures in cache/etag tests that do not call the stamp filter path.

## Addendum
