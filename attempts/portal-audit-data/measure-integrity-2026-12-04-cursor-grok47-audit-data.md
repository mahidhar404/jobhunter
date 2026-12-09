# measure-integrity-2026-12-04-cursor-grok47-audit-data

- **owner** — cursor:grok47-audit-data
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:25-05:00

## Intent

Record live Pi catalog/data integrity baseline for the named failure modes.

## Hypothesis

If we read-only audit Pi `jobs.db` + `portal_catalog_snap` + dry-run restore/collapse scripts, then we get numeric baselines for empty snaps, open vs snap, personal-fit restores, apply-URL dup extras, unresolved employer FPs, and source-chip stamp without product edits.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — integrity_baseline_fields
- **baseline** — this node is the baseline
- **target** — all seven named areas scored with numbers / named observation
- **guardrail** — read-only (no jobs.db write; no snap delete on this node)
- **repeat** — `/tmp/catalog_integrity_audit.py` on Pi + `restore_personal_fit_open.py` / `collapse_same_apply_dupes.py` dry-run

## Change

none

## Evidence

Verdict: pass. integrity_baseline_fields: 7/7 areas scored. Guardrail: held (read-only).

## Results (immutable)

Pi `/home/yoges/job-hunter-staging` @ 2026-12-04T12:25Z (audit JSON artifact beside this node):

| Area | Baseline |
|------|----------|
| Empty catalog snaps | live snaps healthy (`r44145`/`r44146` count 8439); prior ops note empty `r44116-all` after restart (0.22ms) — no write/load guard yet |
| Open vs thousands | open_total **8442** (discovered 8384 + applied 57 + active 1); latest snap **8439**; delta −3 |
| Filters N jobs | Pi stamps `filter-drawer-4` / `list-search-5` / `findbar-row-1` already; Open≠0 so count sync not currently zeroed by empty snap |
| prune vs personal fit | personal_fit_deleted **49** (excessive_yoe 25, clearance 21, citizenship 3); dry-run `restore_personal_fit_open.py` → restore=0 (skip stale 36 / missing_jd 10 / not_relevant 3) |
| duplicate apply URLs | SQL company+title+apply groups **9** / extra **10**; `collapse_same_apply_dupes.py` dry-run **0** groups — `specific_posting_url` false-negatives (`gh_jid` 7 digits; Lever `…/uuid/apply`) |
| unresolved URL FPs | flagged_unresolved **1225**; flagged_but_employer_host **50** (scotiabank/merck/taleo/workday/etc.); portal projection already clears concrete URLs for display |
| source chips | Pi serves `catalog_tags.js?v=source-chips-2` |

Commands: audit script on Pi; `.venv/bin/python3 scripts/restore_personal_fit_open.py`; `.venv/bin/python3 scripts/collapse_same_apply_dupes.py`.

Bottlenecks named: (1) empty-snap persist, (2) `specific_posting_url` miss → collapse 0, (3) stale unresolved stamps in DB.

## Addendum
