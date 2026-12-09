# measure-false-unresolved-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T04:47-05:00

## Intent

Count jobs whose Unresolved URL stamp is set even though a concrete apply or listing URL is already stored.

## Hypothesis

If the badge is a misread of `unresolved_apply_url` while `apply_url` / `job_url` / `source_url` / alternates already contain a non-aggregator URL, then the false-unresolved count is greater than 0 and a display/API derivation can clear it without a poller change.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — false-unresolved jobs (stamp true and a non-aggregator http(s) apply/listing URL already present)
- **baseline** — this node is the baseline
- **target** — record the count, plus how many stamped jobs have no usable apply/ATS URL
- **guardrail** — jobs.db writes stay 0; read-only URI
- **repeat** — SSH read-only query in Results

## Change

none

## Evidence

pass. Portal-eligible false-unresolved 43; all-status false-unresolved 132; portal still-unresolved 1481. jobs.db writes 0. Description-only ATS hits 0.

Verdict: pass. false-unresolved portal-eligible unknown → 43 (target: record the baseline). Guardrail: held.

## Results (immutable)

Read-only `python3 attempts/unresolved-url-false-positive/count_false_unresolved.py` over `file:/home/yoges/job-hunter-staging/data/jobs.db?mode=ro` on 2026-12-03. `PRAGMA query_only=ON`. No writes.

```
rows 44163
portal_eligible 14661
stamped_unresolved_all_statuses 2529
stamped_unresolved_portal_eligible 1524
false_unresolved_url_fields 132
false_unresolved_url_fields_portal 43
false_only_in_description_text 0
false_only_in_description_text_portal 0
still_unresolved_no_concrete_url 2397
portal_still_unresolved_no_concrete_url 1481
```

Top concrete hosts among stamped rows included `grnh.se` (6), `jobs.dayforcehcm.com` (14), `workforcenow.adp.com` (9), `jobs.smartrecruiters.com` (5), `amazon.jobs` (4), `oraclecloud.com` boards (4+).

Screenshot row: company Talkdesk, title Applied AI Engineer, status discovered, apply host `grnh.se`, job host `builtin.com`, `unresolved_apply_url=1`. A second Applied AI Engineer row for the same company has apply host `grnh.se` and a null stamp. Photon “Forward Deployed Engineer - Agentic AI” discovered row: apply host `fa-ertb-saasfaprod1.fa.ocs.oraclecloud.com`, `unresolved_apply_url=1`.

Bottleneck: the portal badge is `unresolved_apply_url || (unresolved aggregator href)`. The stamp stays true after `apply_url` is already a direct ATS or company URL. No description-only misses, so a DB backfill is unnecessary.

## Addendum
