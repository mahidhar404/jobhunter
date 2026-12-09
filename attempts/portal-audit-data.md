# Portal catalog / data integrity audit

- **question** — Which catalog/data integrity bugs (empty snaps, Open 0, Filters N, prune vs personal fit, duplicate apply URLs, unresolved false positives, source chips) are live on Pi, and can scripts + code guards fix them without hand-editing jobs.json?
- **success** — empty disk snaps = 0 and refused on write/load; Open/catalog count stays thousands (not 0) after snap path; company+title+specific-URL dup extras → 0 via collapse; stale unresolved stamps on concrete employer URLs cleared (display FPs → 0 in projection + DB); personal-fit deletes remain filters-only (restore only when hard prune allows); source chips stamp live. Baseline: measure node.
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; never hand-edit jobs.json (use jobs_db locks / upsert); prefer trash over rm for bad snaps; no force-push; do not dual-write Pi jobs.db from Mac writers.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-04T07:25-05:00` **open** `cursor:grok47-audit-data` node `measure-integrity-2026-12-04-cursor-grok47-audit-data` parent `none` files: `none`
- `2026-12-04T07:32-05:00` **closed** `cursor:grok47-audit-data` node `measure-integrity-2026-12-04-cursor-grok47-audit-data` evidence `pass`
- `2026-12-04T07:32-05:00` **open** `cursor:grok47-audit-data` node `guard-empty-snaps-2026-12-04-cursor-grok47-audit-data` parent `measure-integrity-2026-12-04-cursor-grok47-audit-data` files: `dashboard/portal_catalog.py`, `dashboard/test_portal_unified.py`
- `2026-12-04T07:40-05:00` **closed** `cursor:grok47-audit-data` node `guard-empty-snaps-2026-12-04-cursor-grok47-audit-data` evidence `pass`
- `2026-12-04T07:40-05:00` **open** `cursor:grok47-audit-data` node `fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data` parent `measure-integrity-2026-12-04-cursor-grok47-audit-data` files: `scripts/dedup_jobs.py`, `scripts/test_apply_url_collapse.py`, `scripts/collapse_same_apply_dupes.py`
- `2026-12-04T07:44-05:00` **closed** `cursor:grok47-audit-data` node `fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data` evidence `pass`
- `2026-12-04T07:44-05:00` **open** `cursor:grok47-audit-data` node `clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data` parent `measure-integrity-2026-12-04-cursor-grok47-audit-data` files: `scripts/clear_stale_unresolved_stamps.py`, `scripts/test_clear_stale_unresolved_stamps.py`
- `2026-12-04T07:46-05:00` **closed** `cursor:grok47-audit-data` node `clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data` evidence `pass`
- `2026-12-04T07:46-05:00` **open** `cursor:grok47-audit-data` node `verify-residual-2026-12-04-cursor-grok47-audit-data` parent `measure-integrity-2026-12-04-cursor-grok47-audit-data` files: `none`
- `2026-12-04T07:47-05:00` **closed** `cursor:grok47-audit-data` node `verify-residual-2026-12-04-cursor-grok47-audit-data` evidence `pass`

## measure-integrity-2026-12-04-cursor-grok47-audit-data

- **status** — closed
- **owner** — cursor:grok47-audit-data
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Record live Pi catalog/data integrity baseline for the named failure modes.
- **hypothesis** — If we read-only audit Pi `jobs.db` + `portal_catalog_snap` + dry-run restore/collapse scripts, then we get numeric baselines for empty snaps, open vs snap, personal-fit restores, apply-URL dup extras, unresolved employer FPs, and source-chip stamp without product edits.
- **metric** — integrity_baseline_fields, count; baseline this node; target all seven areas scored with numbers; guardrail read-only (no DB write)
- **change** — none
- **evidence** — pass — 7/7 areas scored; open 8442 / snap 8439; empty-snap guard missing; collapse 0 vs SQL 9; unresolved employer FPs 50
- **results** — `attempts/portal-audit-data/measure-integrity-2026-12-04-cursor-grok47-audit-data.md` section Results
- **documents** — `attempts/portal-audit-data/measure-integrity-2026-12-04-cursor-grok47-audit-data.md`, `attempts/portal-audit-data/measure-baseline-2026-12-04-cursor-grok47-audit-data.json`

## guard-empty-snaps-2026-12-04-cursor-grok47-audit-data

- **status** — closed
- **owner** — cursor:grok47-audit-data
- **files** — `dashboard/portal_catalog.py`, `dashboard/test_portal_unified.py`
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **intent** — Refuse to persist or adopt empty region=all catalog snaps so a restart cannot pin Open at 0.
- **hypothesis** — If `_save_snapshot_disk` skips count==0 and `_load_snapshot_disk` returns None for empty payloads (and scrap leftover empty meta/gz), then empty disk snaps stay 0 and a cold rebuild cannot re-serve count 0 from disk without breaking non-empty snap round-trip.
- **metric** — empty_disk_snap_guard; unit; baseline empty snap would load/save; target save skipped + load None for count 0; guardrail non-empty snap still loads
- **change** — empty snap save/load refuse + purge helper + unit test; deployed to Pi
- **evidence** — pass — pytest + Pi guard ok; live empty_snaps=[]; Open 8434 / snap 8431
- **results** — `attempts/portal-audit-data/guard-empty-snaps-2026-12-04-cursor-grok47-audit-data.md` section Results
- **documents** — `attempts/portal-audit-data/guard-empty-snaps-2026-12-04-cursor-grok47-audit-data.md`

## fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data

- **status** — closed
- **owner** — cursor:grok47-audit-data
- **files** — `scripts/dedup_jobs.py`, `scripts/test_apply_url_collapse.py`, `scripts/collapse_same_apply_dupes.py`
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **intent** — Make company+title+specific-apply-URL collapse see Greenhouse `gh_jid` and Lever `/…/uuid/apply` postings.
- **hypothesis** — If query posting keys / 6+ digit tokens and trailing apply-segment peel land, then Pi collapse finds the CTA groups and `--apply` clears extras.
- **metric** — apply_dup_groups_extras; baseline 0/0 vs SQL 9; target after apply dry-run 0 extras for specific URLs
- **change** — `specific_posting_url` fix + Pi `collapse_same_apply_dupes.py --apply` (merged=9)
- **evidence** — pass — 8 groups/9 extras → after apply 0/0
- **results** — `attempts/portal-audit-data/fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data.md` section Results
- **documents** — `attempts/portal-audit-data/fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data.md`

## clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data

- **status** — closed
- **owner** — cursor:grok47-audit-data
- **files** — `scripts/clear_stale_unresolved_stamps.py`, `scripts/test_clear_stale_unresolved_stamps.py`
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **intent** — Clear stale unresolved stamps when a concrete employer/ATS URL is already on the row.
- **hypothesis** — If script uses `job_has_concrete_listing_url` + upsert, clearable FPs → 0 while aggregators stay.
- **metric** — clearable_unresolved_stamps; baseline 47; target 0 after apply
- **change** — new clear script; Pi `--apply` cleared=47
- **evidence** — pass — clearable 47 → 0; aggregators 1178 kept
- **results** — `attempts/portal-audit-data/clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data.md` section Results
- **documents** — `attempts/portal-audit-data/clear-unresolved-stamps-2026-12-04-cursor-grok47-audit-data.md`

## verify-residual-2026-12-04-cursor-grok47-audit-data

- **status** — closed
- **owner** — cursor:grok47-audit-data
- **files** — none
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — measure
- **intent** — Confirm personal-fit / Filters / source chips need no further product edit.
- **hypothesis** — Re-check shows restore=0 (hard skips), Open/snap thousands, source-chips-2.
- **metric** — residual_areas_ok; baseline measure; target all three OK
- **change** — none
- **evidence** — pass — restore=0; Open 8434; source-chips-2; empty_snaps=[]
- **results** — `attempts/portal-audit-data/verify-residual-2026-12-04-cursor-grok47-audit-data.md` section Results
- **documents** — `attempts/portal-audit-data/verify-residual-2026-12-04-cursor-grok47-audit-data.md`

## Stopped

- 2026-12-04 — done — success metric met: empty-snap guard live; Open/snap ~8434/8431; specific apply-URL dups collapsed (9); stale unresolved employer stamps cleared (47); personal-fit unrestorable under hard prune; source-chips-2
