# Prune to filters

Copy of the working redesign. Personal-fit deletes leave ingest. Hard catalog deletes stay system-wide.

- **question** — Which removals stay system-wide, and which former personal prunes become per-user filters with named favorites?
- **success** — ingest/sweep auto-delete reasons are only age ≥15 (exact and `~` fallback), missing http(s) URL after the existing resolve attempt, missing JD after JD backfill, plus existing duplicate/test/global ops; former personal reasons do not delete; filters popup can hide them and store named favorites with one default or no-filter default in `user_portal.db`
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No secrets. No hard DB wipe (`status=deleted`, not row delete). Dry-run counts on the Pi before mass status moves. No whole-dashboard rsync. Duplicates stay a hard dedup prune.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

Overlap: `attempts/job-age-cap-15d.md` node `cap-15d-2026-12-03-cursor-grok47` (`cursor:grok47`, same owner) still lists `scripts/discovery_filters.py` and related files. This task continues that 15-day cap and adds `~` fallback pruning. It does not edit that node.

## Claims

- `2026-12-03T05:31-05:00` **open** `cursor:grok47` node `hard-prune-2026-12-03-cursor-grok47` parent `none` files: `scripts/discovery_filters.py`, `scripts/discovery_complete.py`, `scripts/write_discovered_jobs.py`, `scripts/poll_batch_pipeline.py`, `scripts/hard_prune_dry_run.py`, `scripts/test_hard_catalog_prune.py`, `jobhunter/apply_resolve_drain.py`, `dashboard/jobs_store.py`, `dashboard/jobs_export.py`, `dashboard/server.py`, `dashboard/discovery_engine.py`, `dashboard/portal_catalog.py`, `dashboard/http_portal.py`, `dashboard/filter_presets.py`, `dashboard/static/app.js`, `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/static/fit_filters.js`, `dashboard/static/ops_filter_presets.js`, `dashboard/static/portal.css`, `attempts/prune-to-filters.md`, `attempts/prune-to-filters/REPORT.md`
- `2026-12-03T06:20-05:00` **closed** `cursor:grok47` node `hard-prune-2026-12-03-cursor-grok47` evidence `pass`

## hard-prune-2026-12-03-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — see claim
- **parent** — none
- **type** — change
- **intent** — Keep only system hard prunes (age including ~, missing URL, missing JD, duplicates and other global ops) and turn personal-fit deletes into per-user filters with named favorites.
- **hypothesis** — If ingest and the sweep stop calling personal-fit `auto_delete_reason` codes, age uses exact or `~` fallback ≥15, missing URL/JD are the other catalog deletes, and the filters popup persists named favorites per user, then unit tests show personal reasons return None from `auto_delete_reason` while stale fallback and missing URL/JD still prune, without submitting or guessing EEO.
- **metric** — personal-fit `auto_delete_reason` hits, count; baseline those codes delete today; target 0 from `auto_delete_reason` for clearance, YOE, citizenship, management, non-US, contract; guardrail duplicates still deduped, never-submit
- **change** — Personal-fit codes no longer come back from `auto_delete_reason` or the sweep. Age uses exact `date_posted` or the `~` fallback at 15 days. Missing URL runs after URL enrich. Missing JD runs after backfill. Duplicates stay on dedup plus the existing org+title tombstone. Former personal reasons are filter hides with named favorites in `user_portal.db`.
- **evidence** — pass. `auto_delete_reason` personal-fit hits 0 (`scripts/test_hard_catalog_prune.py`, 3 passed). Pi discovered 14634 → sweep moved 9136 `stale_listing` (~ fallback) and 83 `missing_jd`; 0 missing URL.
- **results** — `attempts/prune-to-filters/hard-prune-2026-12-03-cursor-grok47.md` section Results
- **documents** — `attempts/prune-to-filters/hard-prune-2026-12-03-cursor-grok47.md`, `attempts/prune-to-filters/REPORT.md`

## Stopped
