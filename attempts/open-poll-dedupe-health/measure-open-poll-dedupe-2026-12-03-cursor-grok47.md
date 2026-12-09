# measure-open-poll-dedupe-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-03T09:50-05:00

## Intent

Record Open duplicate keys, deleted-reason mix, per-source poll recency, and Open age/URL/JD health on Pi prod.

## Hypothesis

If the read-only Pi queries group Open rows by normalized company+title, exact URL, and apply_url, and count `deleted_reason`, then the SAP cluster and any personal-fit hard prunes are classifiable without writing `jobs.db`.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Open duplicate group counts (company+title, URL, apply_url) and personal-fit deleted row count
- **baseline** — this node is the baseline
- **target** — counts recorded from Pi `data/jobs.db` and poll state
- **guardrail** — no status writes, never submit, never CAPTCHA, never guess EEO
- **repeat** — SSH read-only sqlite + `logs/continuous_poll_state.json` on `/home/yoges/job-hunter-staging`

## Change

none

## Evidence

pass. This node is the baseline. Open duplicate extras: company+title 858 (639 groups), exact URL 237 (161 groups), apply_url 228 (152 groups). Same company+title+apply_url extras: 147 (104 groups). Personal-fit deleted: excessive_yoe 339, clearance_or_intel 281, citizenship_or_greencard 46 (666). Guardrail: read-only, no status writes.

## Results (immutable)

2026-12-03T14:52Z read-only on Pi `/home/yoges/job-hunter-staging/data/jobs.db` (432455680 bytes) and `logs/continuous_poll_state.json`. Service `jobhunter-prod.service` active, NRestarts=0, start 2026-12-03 10:51:04 UTC.

Status: deleted 38876, discovered 6668, applied 57, active 1. Portal-eligible (not deleted/skipped/cancelled) 6726. Screenshot Open tab was 6706.

Open dates: exact 5128, fallback-only 1597, undated 1. Age buckets on posted day: 0-3 3323, 4-7 1479, 8-14 1866, 15+ 57, undated 1. All 57 aged ≥15 are `applied` (not discovered). Missing http URL among eligible: 3. `job_description` length ≥80: 6719; shorter: 10; `jd_incomplete` flag 322. Region: us 5045, india 899, unknown 778, empty 4. Location heuristic CZ/Brno 79; non-US location heuristic 1282.

SAP IT Business Systeme Open 152 / all 252. 136 titles. 11 titles repeat. Solution Sales Senior/Expert - AI Expertise n=4, four countries, four SmartRecruiters ids. Solution Advisor Senior/Expert - AI Expertise n=3, three countries, three ids. Expert Data Scientist - Agentic AI is one row (Brno, cz, posted 2026-11-20, id 744000162716119). Two titles share a city but not a URL (Data Engineering- Intelligent Operations f/m/d; Industry AI Strategic Execution & Product Expert). No SAP repeat shares an apply URL.

Same company+title+normalized apply_url: 104 groups, 147 extra Open rows. Largest: Deloitte Customer Agentic AI Engineer n=20 (one equest response id, adzuna+linkedin). Cross-title shared URLs: 56 groups (not collapsed).

Deleted reasons: stale_listing 36171, repost 1287, easy_apply 523, excessive_yoe 339, clearance_or_intel 281, missing_jd 193, citizenship_or_greencard 46, not_relevant 26, closed_posting 10. management_track, non_us_location, contract: 0. Personal rows say "Pruned after JD backfill" (317/248/42). Fresh personal deletes today are before the 10:51 UTC restart (example AWS excessive_yoe deleted_at 08:33Z). Later updated_at bumps keep the old deleted_at (tombstone fold).

Poll: 26/26 sources enabled, state updated 14:52Z, coverage level 0 reason ok. Every source last_ok under 1.2h, consecutive_failed 0. workable 1.2h on a 4h interval. smartrecruiters last_ok 0.2h outcome skipped_304.

Created last 24h (all statuses) vs still-open created last 24h: indeed 499/476, smartrecruiters 393/391, linkedin 380/169, adzuna 276/236, greenhouse 247/247, builtin 238/225. LinkedIn's gap matches personal-fit and other prunes, not a dead poller.

Pi `auto_delete_reason` on disk returns only stale_listing. `ORG_TITLE_TOMBSTONE_REASONS` still includes excessive_yoe, management_track, non_us_location, stale_listing. Running poll process started 10:51 UTC with that tombstone set.
