# restore-personal-fit-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — measure-open-poll-dedupe-2026-12-03-cursor-grok47
- **type** — change
- **files** — scripts/discovery_complete.py, scripts/write_discovered_jobs.py, scripts/test_write_discovered_tombstone.py, scripts/restore_personal_fit_open.py
- **since** — 2026-12-03T10:05-05:00

## Intent

Stop personal-fit tombstones from swallowing a new listing, and restore deleted personal-fit rows that are not also a hard prune.

## Hypothesis

If org+title tombstones keep only `stale_listing`, and deleted rows whose reason is excessive_yoe, clearance_or_intel, or citizenship_or_greencard are set back to discovered when they are not stale, missing a URL, missing a JD, easy-apply, closed, or not-relevant, then a new company+title no longer stays deleted for those personal reasons and the safe personal-fit tombstones return to Open, without submitting or wiping rows.

Belief this fork changes (forks only): n/a — child of the measure.

## Metric

- **name** — personal-fit deleted rows restored to discovered, and new-URL swallows by personal org+title tombstone
- **baseline** — 666 personal-fit deleted (339 excessive_yoe, 281 clearance_or_intel, 46 citizenship); tombstone swallow of a new LinkedIn id is 1 in `test_excessive_yoe_tombstone_matches_new_linkedin_id` and `test_permanent_tombstone_matches_new_linkedin_id`
- **target** — those two tests show a new discovered row; Pi restore count equals the dry-run of rows that fail no hard prune; rows that are stale, missing URL, missing JD, easy-apply, closed, or not-relevant stay deleted
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no hard row wipe; applied rows untouched; age/missing URL/missing JD/not_relevant/easy_apply/closed still delete
- **repeat** — `.venv/bin/python -m pytest scripts/test_write_discovered_tombstone.py -q` and `scripts/restore_personal_fit_open.py --dry-run` on the Pi

## Change

`ORG_TITLE_TOMBSTONE_REASONS` is only `stale_listing`. Management, non-US, and YOE tombstones no longer swallow a new URL. `scripts/restore_personal_fit_open.py` sets personal-fit deletes back to discovered when they are not stale, missing a URL, missing a JD, easy-apply, closed, or not-relevant, and unblocks those URLs in one batch.

## Evidence

pass. Tombstone tests 14 passed (`.venv/bin/python -m pytest scripts/test_write_discovered_tombstone.py -q`). Pi dry-run restore=617, skip stale 36, missing JD 10, not_relevant 3. Applied upserted=609 after 8 rows from the first pass; `status_detail` like Restored: personal-fit is 617. Personal-fit still deleted: excessive_yoe 25, clearance_or_intel 21, citizenship_or_greencard 3 (49, the skip set). discovered 6668 → 7304 (617 restored plus poll ingest). applied stayed 57. SAP IT Business Systeme discovered stayed 152. Guardrail held.

## Results (immutable)

2026-12-03T15:02Z restarted user `jobhunter-prod.service` (active, start 15:02:43 UTC) after copying `discovery_complete.py` and `write_discovered_jobs.py`.

Dry-run before the batch write: personal_deleted=666, restore=617, skip stale_listing=36, missing_jd=10, not_relevant=3.

A per-row `locked_job_for_write` loop restored 8 rows in about 2.5 minutes and was stopped. The batch path then saw personal_deleted=658, restore=609, same skip counts, and wrote upserted=609, unblocked_urls=330.

Read-back: restored_detail=617, personal still deleted 25+21+3=49, discovered=7304, applied=57, sap_open=152. Service still active.

## Addendum
