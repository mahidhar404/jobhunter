# Reduce false unknown regions

- **question** — Which discovered jobs are stamped `unknown` even though the location, source, URL, or search term already says US or India?
- **success** — Open `region_open.unknown` falls from 3853 without deleting jobs; discovered row count does not fall because of deletes; Indiana/Indianapolis is never `india`; a location that does not say US or India stays `unknown`
- **guardrails** — Never submit, never solve a CAPTCHA, never guess EEO or work-auth, dummy autofill only. Do not guess a country from a bare city name that exists in more than one country. Do not delete jobs. Do not edit poll, ATS scrape, dedup, system health, app.js, or LinkedIn/apply-resolve/chrome files.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-27T06:57-05:00` **open** `cursor:region` node `measure-open-unknown-2026-11-27-cursor-region` parent `none` files: `none`
- `2026-11-27T06:57-05:00` **closed** `cursor:region` node `measure-open-unknown-2026-11-27-cursor-region` evidence `pass`
- `2026-11-27T06:58-05:00` **open** `cursor:region` node `tag-explicit-country-2026-11-27-cursor-region` parent `measure-open-unknown-2026-11-27-cursor-region` files: `scripts/discovery_filters.py`, `scripts/test_region_unknown.py`

## measure-open-unknown-2026-11-27-cursor-region

- **status** — closed
- **owner** — cursor:region
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count open regions and name which unknown rows already carry an explicit US or India signal.
- **hypothesis** — A read-only pass over Pi `data/jobs.db` will show the unknown bucket and whether location, source, URL, or search term already says US or India.
- **metric** — discovered `region_open` counts; baseline this node; target counts plus the share of unknowns with an explicit country signal; guardrail read-only, no PII
- **change** — none
- **evidence** — pass. Discovered region_open us 8766, unknown 3853, india 410 (total discovered 13029). All 3853 unknowns have an empty `search_term`. 3623 have an empty location. Sources: linkedin 1755, recovered 1670, adzuna 173 (host `adzuna.com`, locations like `City, County`), other boards 255. No stored India row is an Indiana/Indianapolis false match.
- **results** — `attempts/region-unknown/measure-open-unknown-2026-11-27-cursor-region.md` section Results
- **documents** — `attempts/region-unknown/measure-open-unknown-2026-11-27-cursor-region.md`

## tag-explicit-country-2026-11-27-cursor-region

- **status** — closed
- **owner** — cursor:region
- **files** — `scripts/discovery_filters.py`, `scripts/test_region_unknown.py`
- **parent** — measure-open-unknown-2026-11-27-cursor-region
- **type** — change
- **intent** — Stamp `us` or `india` only when location, source, URL, or search term already says that country.
- **hypothesis** — If `region_for_job` honors explicit US/India tokens in those four fields, and never treats Indiana or Indianapolis as India, then discovered `region_open.unknown` moves from 3853 to a lower count, discovered rows do not fall because of deletes, and ambiguous locations stay `unknown`.
- **metric** — discovered region_open unknown/us/india and discovered total; baseline unknown 3853, us 8766, india 410, discovered 13029; target unknown < 3853 and discovered total not lower from deletes; guardrail Indiana/Indianapolis is not `india`, a location with no US/India token stays `unknown`
- **change** — `region_for_job` now stamps explicit US/India tokens from location, source, URL host, and search term, and strips Indiana/Indianapolis before any India-word check. Pi backfill `json_set` region on 4837 unknown rows. No scraper edits. No deletes.
- **evidence** — pass. Discovered region_open unknown 3853 → 3677, us 8768 → 8942, india 410 → 412; discovered 13031 → 13031; all rows 39549 → 39549. pytest `scripts/test_region_unknown.py` 4 passed. Health HTTP 200, integrity_ok true, region_open unknown 3677.
- **results** — `attempts/region-unknown/tag-explicit-country-2026-11-27-cursor-region.md` section Results
- **documents** — `attempts/region-unknown/tag-explicit-country-2026-11-27-cursor-region.md`

- `2026-11-27T07:08-05:00` **closed** `cursor:region` node `tag-explicit-country-2026-11-27-cursor-region` evidence `pass`

## Stopped

- 2026-11-27 — done — success metric met (unknown lower, discovered count held, Indiana not india) — region_open unknown 3677, us 8942, india 412, discovered 13031
