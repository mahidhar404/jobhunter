# India poll sources, tagging, and Open visibility

- **question** — Why are Indian poll sources idle/incomplete, how are India jobs tagged, and why are India jobs hidden or missing from Open?
- **success** — All working Indian poll sources enabled & running on Pi (`adzuna` IN, `internshala`, `expresskaam_in`, plus Indeed India via `scout`), 100% of India-source & India-location jobs tagged `region="india"`, and India jobs visible in Open without being dropped at ingest/prune
- **guardrails** — Never submit, never solve CAPTCHA, never guess EEO/work-auth, dummy autofill only. Do not touch autofill/fastfill/PartyRock/LinkedIn link-resolution. Respect Pi load-efficiency guardrails (polite delays, no heavy Chrome/CDP for India, small memory/CPU footprint). Do not touch files on another owner's open claim (`dashboard/static/app.js`, `dashboard/test_non_us_location.js`, `dashboard/poll_supervisor.py`, etc. on `cursor:sub`).
- **status** — blocked

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-27T05:06-05:00` **open** `cursor:india` node `measure-baseline-2026-11-27-cursor-india` parent `none` files: `none`

## measure-baseline-2026-11-27-cursor-india

- **status** — closed
- **owner** — cursor:india
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Measure live Pi state, Indian poll source health, India tagging coverage, and Open visibility blockers before any code or config edits.
- **hypothesis** — Read-only audit of Pi `discovery_settings.json`, `continuous_poll_state.json`, `jobs.db`, and repo code will identify every bottleneck preventing Indian poll sources from running, tagging `region="india"`, and appearing in Open.
- **metric** — active Indian poll sources (count), discovered `region="india"` jobs in Pi `jobs.db`, untagged India-source jobs in Pi `jobs.db`; baseline this node; target all bottlenecks enumerated with repeatable commands; guardrail read-only
- **change** — none
- **evidence** — pass. Active Indian poll sources: 0/3 (`adzuna` 0 runs, `internshala` 0 runs, `expresskaam` US-only); Pi `jobs.db` discovered `region="india"`: 250 (162 `adzuna`, 88 `internshala`), 24 `internshala` rows tagged `region="unknown"`; `discover_india: false` in Pi `logs/discovery_settings.json`; `continuous_poll.py` never propagates `JOBHUNTER_DISCOVERY_REGIONS` to merge and starves `adzuna` IN behind `adzuna_us` fetch gate; `dashboard/static/app.js` defaults Open `regionFilter = "us"` (claimed by `cursor:sub`).
- **results** — `attempts/india-poll-sources/measure-baseline-2026-11-27-cursor-india.md` section Results
- **documents** — `attempts/india-poll-sources/measure-baseline-2026-11-27-cursor-india.md`

- `2026-11-27T05:07-05:00` **closed** `cursor:india` node `measure-baseline-2026-11-27-cursor-india` evidence `pass`
- `2026-11-27T05:10-05:00` **open** `cursor:india` node `fix-india-poll-and-tagging-2026-11-27-cursor-india` parent `measure-baseline-2026-11-27-cursor-india` files: `dashboard/discovery_sources.py`, `dashboard/discovery_engine.py`, `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/discovery_filters.py`, `scripts/write_discovered_jobs.py`, `scripts/scrape_expresskaam.py`, `scripts/scrape_internshala.py`, `scripts/scrape_adzuna.py`, `scripts/test_india_poll_and_tagging.py`

## fix-india-poll-and-tagging-2026-11-27-cursor-india

- **status** — closed
- **owner** — cursor:india
- **files** — `dashboard/discovery_sources.py`, `dashboard/discovery_engine.py`, `dashboard/static/filters_snapshot.js`, `dashboard/test_discovery_source_days.py`, `scripts/poll_units.py`, `scripts/continuous_poll.py`, `scripts/discovery_filters.py`, `scripts/write_discovered_jobs.py`, `scripts/scrape_expresskaam.py`, `scripts/scrape_internshala.py`, `scripts/scrape_adzuna.py`, `scripts/test_india_poll_and_tagging.py`
- **parent** — measure-baseline-2026-11-27-cursor-india
- **type** — change
- **intent** — Maximize and fix all Indian poll sources (`adzuna` IN, `internshala`, `expresskaam_in`, `indeed` India), guarantee `region="india"` tagging, and prevent continuous poll merge from dropping India jobs.
- **hypothesis** — Adding `expresskaam_in`, splitting Adzuna IN fetch gate & term cursor, propagating `JOBHUNTER_DISCOVERY_REGIONS` in continuous_poll merge + `indeed` scout, hardening `region_for_job`/India scrapers, and enabling India on Pi moves active Indian poll sources 0 → 4 and untagged `internshala`/`adzuna.in` rows 24 → 0 without breaking tests or Pi health.
- **metric** — active Indian poll sources (0 → 4), untagged `internshala`/`adzuna.in` rows (24 → 0), targeted pytest green, Pi health 200 `integrity_ok: true`
- **change** — Wired `expresskaam_in`, split `adzuna` IN gate/cursor, propagated `JOBHUNTER_DISCOVERY_REGIONS` in poll merge + `indeed` scout, hardened `region_for_job` & India scrapers, added tests, deployed to Pi, enabled `discover_india` + India sources, backfilled 24 untagged `internshala` rows.
- **evidence** — pass. Active Indian poll sources 0 → 4 (`scrape_internshala.py` live on Pi); untagged `internshala`/`adzuna.in` rows 24 → 0; 309 pytest + 2 JS tests passed; Pi `/api/system-health?fresh=1` HTTP 200 `integrity_ok: True`.
- **results** — `attempts/india-poll-sources/fix-india-poll-and-tagging-2026-11-27-cursor-india.md` section Results
- **documents** — `attempts/india-poll-sources/fix-india-poll-and-tagging-2026-11-27-cursor-india.md`

- `2026-11-27T05:15-05:00` **closed** `cursor:india` node `fix-india-poll-and-tagging-2026-11-27-cursor-india` evidence `pass`

## Stopped

- 2026-11-27 — blocked (UI default only) — stop rule 7 (`dashboard/static/app.js` held by open claim `dashboard-regression-2026-11-27-cursor-sub` in `attempts/omnidex-ui.md`) — backend/poll/tagging/Pi deploy all `pass`; only Open's client default `regionFilter = "us"` awaits claim release.
