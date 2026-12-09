# Open jobs older than 15 days

- **question** — What age cap keeps postings in the active Open list, and can both UIs plus the prune sweep share a 15-day cap on the Posted date?
- **success** — Open jobs whose exact `date_posted` is 15 or more local calendar days old, from the Pi baseline to 0
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No jobs.json hand-edit. Soft status change to deleted (existing stale_listing pattern), no hard delete of jobs.db rows. Exact `date_posted` only; `date_posted_fallback` and `created_at` do not prune. Do not touch open claims.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-03T05:03-05:00` **open** `cursor:grok47` node `measure-open-age-2026-12-03-cursor-grok47` parent `none` files: `none`
- `2026-12-03T05:06-05:00` **closed** `cursor:grok47` node `measure-open-age-2026-12-03-cursor-grok47` evidence `pass`
- `2026-12-03T05:06-05:00` **open** `cursor:grok47` node `cap-15d-2026-12-03-cursor-grok47` parent `measure-open-age-2026-12-03-cursor-grok47` files: `scripts/discovery_filters.py`, `dashboard/server.py`, `dashboard/jobs_export.py`, `dashboard/static/app.js`, `dashboard/test_prune_controls.py`, `dashboard/test_jobs_export.py`, `scripts/test_discovery_filters.py`, `scripts/test_write_discovered_tombstone.py`
- `2026-12-03T05:16-05:00` **closed** `cursor:grok47` node `cap-15d-2026-12-03-cursor-grok47` evidence `pass`

## measure-open-age-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record the live age cap and how many Open rows are already 15 or more calendar days old.
- **hypothesis** — If Open rows are counted with the same inclusive local-calendar rule as `is_stale_posted_date` at `max_age_days=15`, then the Open count and the on-disk cap (days) are named numbers without writing jobs.db.
- **metric** — Open jobs with exact `date_posted` age >= 15, count; baseline this node; target a recorded count plus the current cap in days; guardrail jobs.db writes stay 0
- **change** — none
- **evidence** — pass. cap 10 days; Open exact `date_posted` age >= 15 is 0; age >= 10 is 0
- **results** — `attempts/job-age-cap-15d/measure-open-age-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/job-age-cap-15d/measure-open-age-2026-12-03-cursor-grok47.md`

## cap-15d-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `scripts/discovery_filters.py`, `dashboard/server.py`, `dashboard/jobs_export.py`, `dashboard/static/app.js`, `dashboard/test_prune_controls.py`, `dashboard/test_jobs_export.py`, `scripts/test_discovery_filters.py`, `scripts/test_write_discovered_tombstone.py`
- **parent** — measure-open-age-2026-12-03-cursor-grok47
- **type** — change
- **intent** — Make 15 local calendar days the shared Open age cap on exact `date_posted`.
- **hypothesis** — If `STALE_LISTING_MAX_AGE_DAYS` moves from 10 to 15 in `scripts/discovery_filters.py` and server, export, and app.js use that same number, then the Pi cap reads 15 and Open rows with exact `date_posted` age >= 15 stay 0, while a posting dated 14 calendar days ago stays Open.
- **metric** — cap, days, and Open exact-date age >= 15, count; baseline cap 10 and count 0; target cap 15 and count 0; guardrail age-14 stays discovered, applied rows are not stale-pruned, no hard row delete
- **change** — shared cap 10 → 15 on exact `date_posted`; Pi stale sweep run
- **evidence** — pass. cap 10 → 15; Open exact-date age >= 15 stayed 0; sweep moved 0; applied age >= 15 stayed 49
- **results** — `attempts/job-age-cap-15d/cap-15d-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/job-age-cap-15d/cap-15d-2026-12-03-cursor-grok47.md`

## Stopped

- 2026-12-03 — done — success metric met and guardrails held — cap 15; Open exact-date age >= 15 is 0 
