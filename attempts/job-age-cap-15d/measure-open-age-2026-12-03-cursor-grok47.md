# measure-open-age-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T05:03-05:00

## Intent

Record the live age cap and how many Open rows are already 15 or more calendar days old.

## Hypothesis

If Open rows are counted with the same inclusive local-calendar rule as `is_stale_posted_date` at `max_age_days=15`, then the Open count and the on-disk cap (days) are named numbers without writing jobs.db.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Open jobs with exact `date_posted` age >= 15
- **baseline** — this node is the baseline
- **target** — a recorded count, plus the current cap in days
- **guardrail** — jobs.db writes stay 0; no status changes
- **repeat** — read-only sqlite count on the Pi staging tree using local calendar days and exact `date_posted` (column, else payload)

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

pass. Pi cap 10 in discovery_filters, server.py, jobs_export.py, and app.js. Open (`status=discovered`) exact `date_posted` age >= 15 is 0 (age >= 10 is also 0). Guardrail: read-only sqlite, no writes.

Verdict: pass. Open exact-date age >= 15 is 0 (target: a recorded count). Cap is 10 days. Guardrail: held.

## Results (immutable)

Read-only `file:data/jobs.db?mode=ro` plus `PRAGMA query_only=ON` on Orange Pi `/home/yoges/job-hunter-staging` at 2026-12-03. Process timezone UTC, local today 2026-12-03. Inclusive cutoff for age >= 15 is `date_posted` <= 2026-11-18. Exact date is the `date_posted` column, else `payload_json.date_posted`, first 10 characters.

On-disk `STALE_LISTING_MAX_AGE_DAYS`: discovery_filters 10, server 10, app.js 10, jobs_export 10. No 115-day knob.

discovered 14603; dated 3837; undated 10766; unparsed 0.
discovered_age_ge_10 0.
discovered_age_ge_15 0.
non-discovered catalog rows with exact date age >= 15: applied 49 (not the Open queue).
discovered with only `date_posted_fallback` (shown as `~` on Posted, not used by the stale rule): 10766, of which 9138 have fallback age >= 15.
discovered with neither exact nor fallback and `created_at` age >= 15: 0.

## Addendum
