# active-slugs-watermark-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — slug-patterns-lite-2026-11-24-composer
- **type** — fork
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **since** — 2026-11-24T13:25-05:00

## Intent

`active_slugs_from_db` regex-scans only rows newer than the last watermark when `created_at` did not advance.

## Hypothesis

A utc-day watermark plus a full rescan once per day drops a no-new-row wake from 0.259s to ≤0.05s and the set equals a full scan.

## Metric

- **name** — Pi second wake wall with mtime miss; set equality vs full scan
- **baseline** — slug-patterns-lite: `active_slugs_from_db` 0.259s
- **target** — second wake ≤0.05s; set equal; health 200
- **guardrail** — no autofill; do not edit scrape_ats
- **repeat** — `ActiveSlugsWatermarkTests`; Pi timeit script

## Change

Utc-day watermark with `MAX(created_at)` short-circuit; incremental `_scan_active_slugs_rows` when timestamps advance; full scan on new utc day.

## Evidence

pass. Pi mtime-miss 0.0016s (target ≤0.05); set equal vs full rescan; 173 slugs; health ok.

## Results (immutable)

```text
Pi active_slugs_from_db(7):
  cold_s 0.2367
  mtime_miss_s 0.0016  (jobs.db utime only, no new created_at)
  n=173 equal sets True
  full_rescan_s 0.2297 equal_full True
Unit: ActiveSlugsWatermarkTests ok (Pi + Mac)
health ok=True degraded_reasons=[]
```

## Addendum