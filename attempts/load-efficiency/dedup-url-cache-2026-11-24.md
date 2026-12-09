# dedup-url-cache-2026-11-24

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — fetch-enrich-slim-load-2026-11-24
- **type** — change
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T06:05-05:00

Branched from `fetch-enrich-slim-load-2026-11-24`. The code edit started before claim lines existed. This file is the claim. Metric below was the pass line before the post-restart count.

## Intent

Stop re-reading every job URL column on quiet in-process dedup when `jobs.db` revision has not changed.

## Hypothesis

If `load_existing_job_urls` caches the URL set until `meta.revision` changes, then quiet merges scan URL columns once per revision instead of once per merge, without dropping jobs or search-index coverage.

Belief this fork changes: n/a — root under the new record. Parent is the prior slim-load node, not a failed dedup try.

## Metric

- **name** — `url-keys scanned` lines versus quiet `no qualified rows after dedup` lines after the prod process that loaded this cache
- **baseline** — every `qualify_listing_files` call streamed all URL columns. Merge-writer thread was ~44% of one core (4m51s CPU in 11 minutes) while those quiet merges repeated. No scan log existed yet.
- **target** — in one post-restart window that contains at least 2 quiet dedup lines, `url-keys scanned` count is ≤ 1 while revision is unchanged
- **guardrail** — `GET /api/health` 200, job row count does not fall, `job_search` lag stays 0, no autofill
- **repeat** — `grep -E "url-keys scanned|no qualified rows after dedup" logs/jobhunter-poll.log` on the Pi after `systemctl --user restart jobhunter-prod`; `SELECT COUNT(*) FROM jobs` and `job_search`

## Change

`scripts/dedup_listings.py`: `_existing_url_cache` keyed by revision. Scan only on miss or when revision moves during the scan. Tests: `test_reuses_url_set_until_revision_changes` in `scripts/test_dedup_listings_urls.py`.

The edit and the unit test were applied before this claim line. No further product edit in this close.

## Evidence

pass. At revision 2415 the post-restart log shows 1 `url-keys scanned` line and then 2 quiet dedup lines and no second scan. Health 200, jobs 37351, search lag 0.

## Results (immutable)

2026-11-24T06:29-05:00, Pi `jobhunter-prod` pid poll 326159 (restart that loaded `_existing_url_cache`). Repeat: `grep -E "url-keys scanned|no qualified rows after dedup" logs/jobhunter-poll.log`.

```text
[11:26:30] url-keys scanned n=123770 rev=2412 10.88s
continuous_poll: merge writer ats_batch ok no qualified rows after dedup relevant_new=0
[11:27:22] url-keys scanned n=123770 rev=2415 10.11s
continuous_poll: merge writer rss_feeds ok no qualified rows after dedup relevant_new=0
continuous_poll: merge writer ats_batch ok no qualified rows after dedup relevant_new=0
```

`SELECT` revision stayed 2415 after those two quiet lines. The 2412→2415 rescan matches the hypothesis (a write invalidates the cache). The stable-revision window is 1 scan then 2 quiet merges and no further scan. Target was ≤ 1 scan per ≥ 2 quiet lines at one revision.

Guardrail, same window: `systemctl --user is-active` active, `NRestarts=0`, one web/poll/worker, `GET /api/health` 200 `degraded_reasons` [], jobs 37351, `job_search` 37351, lag 0. No autofill.

Unit test before the restart: `python -m unittest scripts.test_dedup_listings_urls.TestLoadExistingJobUrlsSqlite.test_reuses_url_set_until_revision_changes` ok (scan count 1, then 2 after revision 4→5).

## Addendum
