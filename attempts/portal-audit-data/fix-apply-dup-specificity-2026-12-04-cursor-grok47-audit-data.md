# fix-apply-dup-specificity-2026-12-04-cursor-grok47-audit-data

- **owner** — cursor:grok47-audit-data
- **status** — closed
- **parent** — measure-integrity-2026-12-04-cursor-grok47-audit-data
- **type** — change
- **files** — scripts/dedup_jobs.py, scripts/test_apply_url_collapse.py, scripts/collapse_same_apply_dupes.py
- **since** — 2026-12-04T07:40-05:00

## Intent

Make company+title+specific-apply-URL collapse see Greenhouse `gh_jid` and Lever `/…/uuid/apply` postings.

## Hypothesis

If `_query_has_posting_id` accepts named posting keys / 6+ digit tokens and `specific_posting_url` peels trailing `apply|jobs|…` segments, then Pi collapse dry-run moves from 0 groups to the SQL CTA groups and `--apply` clears those extras without collapsing generic career homes.

Belief this fork changes (forks only): 7-digit `gh_jid` and Lever `/apply` tails were treated as non-specific.

## Metric

- **name** — apply_dup_groups_extras
- **baseline** — dry-run groups 0 / extras 0 while SQL CTA 9/10
- **target** — dry-run groups ≥7 extras ≥8; after --apply dry-run extras 0 for specific URLs
- **guardrail** — forms.gle / recruitics / talent.fonzi.ai stay non-specific; never hand-edit jobs.json
- **repeat** — `pytest scripts/test_apply_url_collapse.py`; Pi `collapse_same_apply_dupes.py`

## Change

`_POSTING_QUERY_KEYS` + lower numeric threshold; `_TRAILING_APPLY_SEGMENTS` peel; tests for gh_jid / Lever / fonzi. Deployed `dedup_jobs.py`. Ran `collapse_same_apply_dupes.py --apply` on Pi (merged=9 upserted=17).

## Evidence

Verdict: pass. apply_dup_groups_extras: 0 → 8 groups / 9 extras → after apply dry-run 0/0. Guardrail: held (fonzi residual specific=False).

## Results (immutable)

- Mac pytest `test_apply_url_collapse.py` 9 passed
- Pi dry-run before apply: `apply_dup_groups=8 extras=9`
- Pi apply: `merged=9 upserted=17`
- Pi dry-run after: `apply_dup_groups=0 extras=0`
- Residual SQL CTA (intentionally not collapsed): fonzi `talent.fonzi.ai`; reed smith truncated/non-specific path (2 rows)

## Addendum
