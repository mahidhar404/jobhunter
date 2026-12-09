# hard-prune-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — see `attempts/prune-to-filters.md` claim
- **since** — 2026-12-03T05:31-05:00

## Intent

System hard prune is age (exact or ~ fallback ≥ 15 days), no usable http(s) URL after the existing resolve path, and no JD after backfill. Duplicates stay on the dedup path. Personal-fit reasons become filters with named favorites.

## Hypothesis

If ingest and the sweep stop calling personal-fit `auto_delete_reason` codes, age uses exact or `~` fallback ≥15, missing URL/JD are the other catalog deletes, and the filters popup persists named favorites per user, then unit tests show personal reasons return None from `auto_delete_reason` while stale fallback and missing URL/JD still prune, without submitting or guessing EEO.

Belief this fork changes: n/a — root.

## Metric

- **name** — personal-fit codes returned by `auto_delete_reason`
- **baseline** — clearance, YOE ≥6, citizenship, management, non-US, and contract delete at ingest
- **target** — those codes are not returned; stale fallback ≥15, missing URL, and missing JD are
- **guardrail** — never submit, never CAPTCHA, never guess EEO; duplicates still collapse; no hard row wipe
- **repeat** — `.venv/bin/python -m pytest scripts/test_hard_catalog_prune.py -q`

## Change

`auto_delete_reason` returns only `stale_listing` or None. The daily sweep and ingest use age (exact or `~` ≥ 15), missing URL after enrich, and missing JD after backfill. Personal-fit codes are filter hides. Duplicates stay on dedup and the org+title tombstone. Named favorites persist in `user_portal.db`.

## Evidence

pass. Personal-fit `auto_delete_reason` hits: 0. Command: `.venv/bin/python -m pytest scripts/test_hard_catalog_prune.py -q` (3 passed). Broader suites updated to the same contract also passed (`scripts/test_discovery_filters.py` 57, `scripts/test_write_discovered_tombstone.py` 14, `dashboard/test_prune_controls.py` except one mid-edit import that passed on rerun, `dashboard/test_portal_unified.py`).

Pi dry-run then sweep, 2026-12-03: discovered 14634; moved 9136 `stale_listing` (all `~` fallback) and 83 `missing_jd`; missing URL 0. Status soft-delete only. Batch URL tombstone: 9219 jobs, 28505 keys. Later read: 5442 discovered. Guardrail: no submit, no CAPTCHA, no EEO guess, no row wipe.

## Results (immutable)

- 2026-12-03T06:20-05:00 pass. Metric: personal-fit `auto_delete_reason` count 0 (baseline: those codes deleted). Pi hard prune moved 9219 discovered rows (9136 age, 83 missing JD, 0 missing URL). See `attempts/prune-to-filters/REPORT.md`.

## Addendum
