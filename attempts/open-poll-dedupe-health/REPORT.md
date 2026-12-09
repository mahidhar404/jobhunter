# Open, poll, dedupe, prune health (2026-12-03)

Pi prod `jobhunter-prod.service`, `data/jobs.db`. Read at 14:52Z, personal-fit restore and apply-URL collapse applied by 15:16Z. Service restarted 15:02:43Z (tombstone fix) and 15:16:52Z (resolve collapse hook). Both restarts came back active.

## SAP IT Business Systeme

The sidebar repeats are distinct SmartRecruiters postings, not one row drawn many times.

| Title | Open rows | Apply URLs | Locations |
| --- | --- | --- | --- |
| Solution Sales Senior/Expert - AI Expertise | 4 | 4 | dk, fi, no, se |
| Solution Advisor Senior/Expert - AI Expertise | 3 | 3 | se, dk, fi |
| Expert Data Scientist - Agentic AI | 1 | 1 | Brno, cz, posted 2026-11-20 |

Each row has its own `jobs.smartrecruiters.com/SAPITBusinessSysteme/{id}` URL. Ingest keeps them because the posting id differs. Two same-city pairs (Data Engineering- Intelligent Operations, and Industry AI Strategic Execution & Product Expert) also have different URLs and different JD hashes, so they stayed Open. Company Open count stayed 152.

## Dedupe

14:52Z, before edits, among portal-eligible rows:

| Key | Groups | Extra rows |
| --- | --- | --- |
| Normalized company + title | 639 | 858 |
| Exact normalized URL | 161 | 237 |
| Exact normalized apply URL | 152 | 228 |
| Same company + title + specific apply URL | 104 | 147 |

Same company + title with different apply URLs are separate requisitions (the SAP countries, and most of the 858). Same URL across different titles or companies (56 groups, including a shared Greenhouse `/solutions/` job id) was not collapsed.

After the personal-fit restore, same company + title + specific apply URL was 113 groups / 186 extras (restored rows plus new ingest). Collapse soft-deleted those 186 as `deleted_reason=duplicate` (`duplicate_of` the winner). Recount: **0 groups, 0 extras**. Applied stayed 57. The shared apply URL was not blocklisted.

Why ingest allowed them: identity at insert is posting key and URL. Aggregator rows get the shared ATS apply URL later, when resolve copies a sibling URL, and that step did not merge. `persist_job_resolution` now collapses peers with the same company, title, and specific apply URL. Generic forms, Recruitics campaign redirects, and `jobgether.com/how-jobgether-works` are not treated as one posting.

## Prune

Still a hard delete: age ≥ 15 days (exact `date_posted`, else `~` fallback), no usable http(s) URL after resolve, missing JD after backfill, duplicates, plus `not_relevant`, `closed_posting`, `easy_apply`, test rows, and the URL blocklist. Deleted counts at 14:52Z included not_relevant 26, easy_apply 523, closed_posting 10, missing_jd 193, stale_listing 36171. Those codes were not undone.

Personal fit is not a hard delete. `auto_delete_reason` on the Pi already returned only `stale_listing`. Org+title tombstones still included `excessive_yoe`, `management_track`, and `non_us_location`, so a new URL for that company and title stayed deleted. That set is now only `stale_listing`.

Personal-fit rows at 14:52Z: excessive_yoe 339, clearance_or_intel 281, citizenship_or_greencard 46 (666). management_track, non_us_location, and contract were 0. Detail text is mostly "Pruned after JD backfill". Deletes dated today were before the 10:51Z process start. Later `updated_at` bumps kept the old `deleted_at` (tombstone fold).

Dry-run restore 617. Skipped 49: stale 36, missing JD 10, not_relevant 3. Applied restore **617** back to `discovered` and unblocked their URLs. 49 personal-fit rows stayed deleted. Applied jobs were not touched.

Discovered age ≥ 15 was 0 before and the 57 portal-eligible rows aged ≥ 15 are the applied set (not swept).

## Poll (14:52Z)

26/26 sources enabled. State updated 14:52:12Z. Coverage level 0, reason ok, lag_streak 0. `consecutive_failed` 0 on every source. No last_error. The state file does not keep a historical error rate; the live streak is the rate we have.

| Source | Last ok age | 24h created (all / still open) | 7d created | Interval | Last outcome |
| --- | --- | --- | --- | --- | --- |
| indeed | 0.2h | 499 / 476 | 1338 | 1h | changed |
| linkedin | 0.5h | 380 / 169 | 1584 | 1h | changed |
| adzuna (IN) | 0.2h | 276 / 236 | 1539 | 45m | changed |
| adzuna_us | 0.5h | (rolled into adzuna source on the row) | | 45m | changed |
| greenhouse | 0.0h | 247 / 247 | 347 | 20m | changed |
| builtin | 0.7h | 238 / 225 | 541 | 1h | changed |
| smartrecruiters | 0.2h | 393 / 391 | 478 | 4h | skipped_304 |
| ashby | 0.0h | 27 / 27 | 60 | 40m | unchanged |
| lever | 0.0h | 14 / 14 | 35 | 2h | skipped_304 |
| expresskaam | 0.3h | 82 / 82 | 173 | 1h | changed |
| expresskaam_in | 0.7h | | | 1h | changed |
| internshala | 0.3h | 12 / 12 | 124 | 1h | changed |
| jazzhr | 0.2h | 59 / 59 | 101 | 4h | changed |
| himalayas | 0.0h | 9 / 9 | 186 | 30m | unchanged |
| jobicy | 0.9h | 13 / 13 | 15 | 1h | changed |
| bamboohr | 0.1h | 11 / 11 | 20 | 4h | changed |
| remoteok | 0.6h | 7 / 7 | 7 | 1h | unchanged |
| remotive | 0.7h | 0 / 0 | 0 | 2h | unchanged |
| rss_feeds | 0.8h | 3 / 3 | 3 | 1h | unchanged |
| rippling | 0.2h | 5 / 5 | 6 | 4h | changed |
| recruitee | 0.4h | 5 / 5 | 5 | 4h | changed |
| pinpoint | 0.2h | 1 / 1 | 3 | 4h | changed |
| personio | 0.4h | 1 / 1 | 1 | 4h | changed |
| teamtailor | 0.2h | 0 / 0 | 2 | 4h | changed |
| breezy | 0.1h | 0 / 0 | 0 | 4h | skipped_304 |
| workable | 1.2h | 0 / 0 | 0 | 4h | unchanged |

LinkedIn's 24h created-vs-still-open gap (380 vs 169) matches prune, not a dead poller. No poller was restarted for a stall. LinkedIn resolve policy was not changed.

## Open after the pass (15:17Z)

Portal-eligible 7202. discovered about 7138, applied 57, active 1. Exact posted day 5186, `~` fallback only 2015, undated 1. Age: 0–3 days 3435, 4–7 1599, 8–14 2110, 15+ 57 (the applied rows), undated 1. Missing http URL 3. Region list: us 5425, india 906, unknown 867. Non-US rows are still in Open.
