# cap-15d-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-open-age-2026-12-03-cursor-grok47
- **type** — change
- **files** — `scripts/discovery_filters.py`, `dashboard/server.py`, `dashboard/jobs_export.py`, `dashboard/static/app.js`, `dashboard/test_prune_controls.py`, `dashboard/test_jobs_export.py`, `scripts/test_discovery_filters.py`, `scripts/test_write_discovered_tombstone.py`
- **since** — 2026-12-03T05:06-05:00

## Intent

Make 15 local calendar days the shared Open age cap on exact `date_posted`.

## Hypothesis

If `STALE_LISTING_MAX_AGE_DAYS` moves from 10 to 15 in `scripts/discovery_filters.py` and server, export, and app.js use that same number, then the Pi cap reads 15 and Open rows with exact `date_posted` age >= 15 stay 0, while a posting dated 14 calendar days ago stays Open.

Belief this fork changes (forks only): n/a — root. The measure showed the live cap is 10 and the Open exact-date backlog at 15 days is already 0. This node moves the shared knob. It does not start pruning `~` fallback dates.

## Metric

- **name** — canonical cap in days, and Open (`discovered`) rows whose exact `date_posted` age is >= 15
- **baseline** — cap 10; Open exact-date age >= 15 count 0
- **target** — cap 15 on the Pi copies of the shared constant; Open exact-date age >= 15 count 0
- **guardrail** — a posting dated 14 calendar days ago stays discovered; applied rows are not moved by the stale sweep; no hard delete of jobs.db rows
- **repeat** — `dashboard/test_prune_controls.py` stale tests, `scripts/test_discovery_filters.py` `test_stale_posted_date_prunes`, `dashboard/test_jobs_export.py` stale asserts, `scripts/test_write_discovered_tombstone.py` stale tests; Pi read-only count after deploy

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`STALE_LISTING_MAX_AGE_DAYS` 10 → 15 in `scripts/discovery_filters.py` (canonical). `dashboard/server.py` re-exports that name. `dashboard/jobs_export.py` imports it. `dashboard/static/app.js` uses 15 for the Open hide and the prune label. Tests follow the same inclusive cutoff (14 stays, 15 prunes). Pi `jobs_export.py` only had its local assignment set to 15, because the rest of that file differs from the Mac copy.

## Evidence

pass. Cap 10 → 15. Open exact-`date_posted` age >= 15 stayed 0 → 0. Stale sweep moved 0. Applied rows with exact date age >= 15 stayed 49. Guardrail held (unit test keeps a 14-day posting; no hard row delete).

Verdict: pass. cap 10 → 15; Open exact-date age >= 15 is 0 → 0 (target 15 and 0). Guardrail: held.

## Results (immutable)

Timestamp the cap uses: exact `date_posted` (first 10 chars, `YYYY-MM-DD`), local calendar days, inclusive (`age >= 15`). Same field as the non-tilde Posted label and the old 10-day stale rule. `date_posted_fallback` (`~`) and `created_at` do not count. Pi local timezone is UTC. No 115-day knob existed.

Local tests, 2026-12-03: `test_stale_posted_date_prunes` ok; pytest 8 passed (`test_stale_listing_prune_is_optional_and_defaults_on`, nest/created_at/exact-date/app.js/daily stale, `test_filter_jobs_for_export_date_uses_calendar_days`, tombstone stale tests).

Pi before (read-only, today 2026-12-03, cutoff <= 2026-11-18): discovered exact age >= 15 = 0; exact age >= 10 = 0; discovered 14603. Caps on disk were 10.

Deploy: scp `scripts/discovery_filters.py`, `dashboard/server.py`, `dashboard/static/app.js`. Pi `dashboard/jobs_export.py` assignment edited 10 → 15 in place (Mac file also changes the India-board region filter, so it was not copied). `systemctl --user restart jobhunter-prod`. Service active. `http://127.0.0.1:8788/` → 200. Boot build id includes app.js sha prefix `2876881e`.

Apply: `.venv/bin/python3` imported `server` (`loaded_cap 15`) and called `_run_daily_stale_prune_once`. Result `{'moved': 0, 'by_reason': {}}`. After: discovered exact age >= 15 = 0; applied exact age >= 15 = 49. Status change path is the existing one (`status=deleted`, `deleted_reason=stale_listing`); this run changed no rows.

Observation, not part of the metric: 9138 discovered rows have no exact `date_posted` and a `date_posted_fallback` age >= 15. They stay Open because `~` never prunes.

## Addendum
