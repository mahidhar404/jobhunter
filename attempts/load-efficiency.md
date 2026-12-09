# Load and efficiency

Task: cut Pi and Mac job-hunter CPU and memory without losing poll coverage, freshness, or the live search index and backfill.

Methodology: nodes below were written before the 2026-11-24 upgrade in [`AGENTS.md`](../AGENTS.md) and [`attempts/README.md`](README.md). They keep the original six fields. Do not rewrite those blocks or any `## Results` section. New work on this task uses the current node record (owner, parent, metric, claim line) and appends.

In flight at this header edit, with evidence still pending and no owner claim yet: `dedup-url-cache-2026-11-24`, `wal-size-cap-2026-11-24`, `skip-url-atomic-delta-2026-11-24`. Leave those node docs to the agent already writing them.

Reading aid only (already in the node text, not new measurements): `baseline-2026-11-24` measures the tree after `prior-lossless-2026-11-23`. `reject-backfill-early-stop` branches from that node’s partial CPU result and ships no patch. `backfill-report-timeout-2026-11-24` follows the degraded JD-backfill signal on `health-audit-post-migration-2026-11-24`. `fetch-enrich-slim-load-2026-11-24` uses the single-row pattern from `top-5-lossless-wins-2026-11-24`.

No earlier graph existed under `attempts/`. The 2026-11-23 pass is recorded as the first node so later work branches from it instead of repeating it.

## prior-lossless-2026-11-23

- **intent** — Lower Pi RSS and load without dropping sources, dedup, or rows.
- **hypothesis** — Full-store hydrates and overlapping maintenance were the waste.
- **change** — URL-column dedup, slim JD select, per-id poll-batch writes, maintenance lock plus nice, serial stamp threads, SQLite cache and mmap. Restarted prod once.
- **evidence** — partial. Load about 3.4 down to about 2.5. JD drip RSS about 712 MiB down to about 110–165 MiB. Drip CPU stayed high. Same 23 sources. Jobs 36770 to 36775.
- **results** — `attempts/load-efficiency/prior-lossless-2026-11-23.md` section Results.
- **documents** — `attempts/load-efficiency/prior-lossless-2026-11-23.md`

## baseline-2026-11-24

- **intent** — Measure Pi and Mac after that pass without touching running poll, search, or backfill.
- **hypothesis** — The cuts would still be visible and coverage would still be on.
- **change** — Read-only measurement. No code, no restart.
- **evidence** — pass on coverage and RSS versus 2026-11-23. partial on poll CPU: lifetime about 86% during an ATS scrape, threads idle in a short sample. Search HTTP 200. No backfill process running.
- **results** — `attempts/load-efficiency/baseline-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/baseline-2026-11-24.md`

## reject-backfill-early-stop

- **intent** — Cut drip CPU by stopping the candidate scan at `--limit`, linked from the partial CPU result on `prior-lossless-2026-11-23`. Not a second hydrate removal.
- **hypothesis** — SQL order matches the jobs the drip should fetch.
- **change** — None.
- **evidence** — fail. Rank is URL tier, then nextgenfed, then file size, then id. Early stop would change which jobs are fetched.
- **results** — `attempts/load-efficiency/reject-backfill-early-stop.md` section Results.
- **documents** — `attempts/load-efficiency/reject-backfill-early-stop.md`

## post-merge-skip-urls-2026-11-24

- **intent** — Refresh skip-url keys seconds after merge inserts so scouts/feeds do not re-fetch known URLs for up to 15 minutes.
- **hypothesis** — Append-only incremental hydrate from `added_id` is lossless and cheaper than waiting for TTL rebuild.
- **change** — `append_skip_urls_from_job_ids`, `refresh_poll_skip_urls_after_merge` in `known_job_urls.py` / `continuous_poll.py`; Pi rsync + poll child recycle.
- **evidence** — pass on tests and deploy; partial on live `skip-urls +N` log (no inserts since recycle at deploy).
- **results** — `attempts/load-efficiency/post-merge-skip-urls-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/post-merge-skip-urls-2026-11-24.md`

## health-audit-post-migration-2026-11-24

- **intent** — Post-migration exhaustive health with fixes; no autofill.
- **hypothesis** — Stuck queue rows, import bugs, and fat poll state were still hiding; checklist would prove partial vs OK.
- **change** — Worker orphan reap, `STALE_PRUNE_TZ` import, compact poll state JSON; individual role recycles.
- **evidence** — partial. Core stack pass; JD backfill report and CSE quota DEGRADED until sibling fix / human keys.
- **results** — `attempts/load-efficiency/health-audit-post-migration-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/health-audit-post-migration-2026-11-24.md`

## backfill-report-timeout-2026-11-24

- **intent** — JD backfill must always rewrite report and finish in bounded wall time (not 600s silent stall).
- **hypothesis** — 180s cap + report on timeout/error + `http_should_retry` import fixes degraded health signal.
- **change** — `backfill_missing_jds.py` report helpers, `tasks.py` timeout, `runtime.py` 200s queue wait, `scrape_ats.py` import fix.
- **evidence** — pass. Pi live batch ~28s, 3 filled / 1 failed / 5 done, `remaining_total` 2563, `batch_status` ok.
- **results** — `attempts/load-efficiency/backfill-report-timeout-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/backfill-report-timeout-2026-11-24.md`

## top-5-lossless-wins-2026-11-24

- **intent** — Single-row open, chip list, on-open JD, FTS search index, per-job Greenhouse (no autofill).
- **hypothesis** — Full-store reads and 16× prefetch were the web hot path; slim SQL + FTS + targeted GH fetch cuts load losslessly.
- **change** — `jobs_store.py`, `jobs_db.py`, `app.js`, `scrape_ats.py`, etc.; Pi deploy; index warm + until-lag=0 fix.
- **evidence** — pass on index warm 37,343/37,343 and deploy health. partial on unlimited search latency (analyst 3713 hits in 6.7s at full limit).
- **results** — `attempts/load-efficiency/top-5-lossless-wins-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/top-5-lossless-wins-2026-11-24.md`

## do-soon-6-9-2026-11-24

- **intent** — Clicks-first worker, immutable static cache, poll memory scope, listing retention + WAL checkpoint, search limit 400 default.
- **hypothesis** — Desktop Chrome gate, cgroup cap, and listing drain reduce OOM/IO without cutting sources.
- **change** — `desktop_chrome.py`, worker, supervisor scope, `listing_retention`, `continuous_poll` retention hook, `http_jobs` limit.
- **evidence** — pass. Search `data` 3.82s→0.02s at limit 400; 16k listings pruned; poll scope 2.5G/4G; 304 on shell.
- **results** — `attempts/load-efficiency/do-soon-6-9-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/do-soon-6-9-2026-11-24.md`

## inproc-merge-10-2026-11-24

- **intent** — In-process dedup/write on poll merge (no per-chunk Python spawn).
- **hypothesis** — Same merge semantics; interpreter spawn was pure overhead on Pi.
- **change** — `qualify_listing_files`, `run_ingest_qualified`, `JOBHUNTER_POLL_MERGE_INPROC=1`; #11/#12 deferred.
- **evidence** — pass on soak start (health 200, no dedup/write children). partial on merge wall-time A/B not measured.
- **results** — `attempts/load-efficiency/inproc-merge-10-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/inproc-merge-10-2026-11-24.md`

## scout-yield-logging-2026-11-24

- **intent** — Yield logging for scouts (#11 foundation) without rotation change; graph-first for agent 657f2af3 onward.
- **hypothesis** — Log-only yield counters are lossless and unblock weighted rotation later.
- **change** — `scout_yield.py` sidecar + `poll_metrics` `type=yield` rows; `scout.py` per-term counters; `continuous_poll` emit after scout tick. No rotation change.
- **evidence** — partial. Pi deploy + unittest pass; first `scout_term` metrics pending next Indeed/LinkedIn tick.
- **results** — `attempts/load-efficiency/scout-yield-logging-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/scout-yield-logging-2026-11-24.md`

## fetch-enrich-slim-load-2026-11-24

- **intent** — Stop full-store hydrate on manual Fetch JD / Enrich HTTP actions (same pattern as top-5 single-row open).
- **hypothesis** — `_locked_job` / single-row SQL is lossless for these endpoints; poll and list paths unchanged.
- **change** — `dashboard/http_jobs.py`: `_handle_fetch_jd` + `_handle_enrich` use `_locked_job` instead of `read_jobs()`.
- **evidence** — pass. Live on Pi with scout deploy; no `read_jobs()` on fetch-jd/enrich snaps.
- **results** — `attempts/load-efficiency/fetch-enrich-slim-load-2026-11-24.md` section Results.
- **documents** — `attempts/load-efficiency/fetch-enrich-slim-load-2026-11-24.md`

## dedup-url-cache-2026-11-24

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — fetch-enrich-slim-load-2026-11-24
- **type** — change
- **intent** — Stop re-reading every job URL column on quiet in-process dedup when `jobs.db` revision has not changed.
- **hypothesis** — If the URL set is cached until `meta.revision` changes, quiet merges scan once per revision and job count and search lag stay put.
- **metric** — `url-keys scanned` lines per quiet-dedup window; baseline every qualify scanned; target ≤ 1 scan across ≥ 2 quiet dedup lines at a stable revision; guardrail health 200, jobs not down, index lag 0
- **change** — revision cache in `load_existing_job_urls`
- **evidence** — pass. rev 2415: 1 scan, then 2 quiet dedups, no second scan. health 200, jobs 37351, lag 0
- **results** — `attempts/load-efficiency/dedup-url-cache-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/dedup-url-cache-2026-11-24.md`

## wal-size-cap-2026-11-24

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `scripts/jobs_db.py`, `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`
- **parent** — dedup-url-cache-2026-11-24
- **type** — change
- **intent** — Cap the jobs WAL file so a checkpoint can shrink a high-water mark.
- **hypothesis** — If `journal_size_limit` and idle `TRUNCATE` run, a WAL that starts above 32768 bytes ends at or under 32768 without dropping rows.
- **metric** — WAL bytes; baseline PASSIVE left 2562672 in a /tmp trial and prod had sat at 239190752; target test `wal_after` ≤ 32768 and live file ≤ 33554432; guardrail health 200, lag 0
- **change** — `wal_journal_size_limit` on write connect; retention `TRUNCATE` when still over the cap
- **evidence** — partial. Unit test ok. Live WAL 0 both before and after the restart, so this deploy did not shrink the 239190752-byte stick. Next: stop, no second WAL mechanism.
- **results** — `attempts/load-efficiency/wal-size-cap-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/wal-size-cap-2026-11-24.md`

## skip-url-atomic-delta-2026-11-24

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **parent** — post-merge-skip-urls-2026-11-24
- **type** — change
- **intent** — Same skip-key set without rewriting the multi-megabyte base on every few new keys.
- **hypothesis** — If new keys append to a delta and load returns base ∪ delta, the base byte string stays put and the new keys still match.
- **metric** — base bytes and key membership in the two named unit tests; baseline 18874986-byte full rewrite; target both tests ok; guardrail health 200
- **change** — atomic `os.replace` plus `name.delta` append until 256KB
- **evidence** — pass. Both tests ok. Live delta not created yet (no append since restart). health 200.
- **results** — `attempts/load-efficiency/skip-url-atomic-delta-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/skip-url-atomic-delta-2026-11-24.md`

## Claims

- `2026-11-24T06:27-05:00` **open** `cursor:grok-4.7` node `dedup-url-cache-2026-11-24` parent `fetch-enrich-slim-load-2026-11-24` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T06:31-05:00` **closed** `cursor:grok-4.7` node `dedup-url-cache-2026-11-24` evidence `pass`
- `2026-11-24T06:32-05:00` **open** `cursor:grok-4.7` node `wal-size-cap-2026-11-24` parent `dedup-url-cache-2026-11-24` files: `scripts/jobs_db.py`, `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`
- `2026-11-24T06:33-05:00` **closed** `cursor:grok-4.7` node `wal-size-cap-2026-11-24` evidence `partial`
- `2026-11-24T06:34-05:00` **open** `cursor:grok-4.7` node `skip-url-atomic-delta-2026-11-24` parent `post-merge-skip-urls-2026-11-24` files: `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- `2026-11-24T06:35-05:00` **closed** `cursor:grok-4.7` node `skip-url-atomic-delta-2026-11-24` evidence `pass`
- `2026-11-24T06:36-05:00` **open** `cursor:grok-4.7` node `measure-rev-scan-2026-11-24-grok` parent `dedup-url-cache-2026-11-24` files: `none`
- `2026-11-24T06:37-05:00` **closed** `cursor:grok-4.7` node `measure-rev-scan-2026-11-24-grok` evidence `pass`

## measure-rev-scan-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — none
- **parent** — dedup-url-cache-2026-11-24
- **type** — measure
- **intent** — Record revision movement versus URL-cache scans as the baseline for any later cache-key change.
- **hypothesis** — A read-only window yields those two numbers without a restart.
- **metric** — revision delta and `url-keys scanned` count over ~40s; baseline this node; target both numbers recorded; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. 40s: revision 2418→2418, scans 3→3. health 200.
- **results** — `attempts/load-efficiency/measure-rev-scan-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/measure-rev-scan-2026-11-24-grok.md`

## Stopped

- 2026-11-24 — stopped on the “cache key is not revision” fork — the 40s measure saw revision delta 0, so there is no evidence a bump left the URL set unchanged. Do not change the cache key until a later measure shows that. WAL cap stays; no second WAL mechanism. Skip-url delta is in code; live `.delta` waits for the next insert. CSE keys and desktop LinkedIn stay with Yogesh. #11 rotation and #12 ATS overlap stay deferred.

- `2026-11-24T06:42-05:00` **open** `cursor:grok-4.7` node `measure-url-hash-stable-2026-11-24-grok` parent `measure-rev-scan-2026-11-24-grok` files: `none`

## measure-url-hash-stable-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — none
- **parent** — measure-rev-scan-2026-11-24-grok
- **type** — measure
- **intent** — Record whether a raw URL-column hash stays put across a revision bump, and how many seconds that hash takes versus the 10s key derive.
- **hypothesis** — A read-only window yields hash seconds and a match/mismatch across one bump without a restart.
- **metric** — hash seconds, revision before/after, hash match; baseline this node (derive scans 10.12–11.51s); target those numbers recorded; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. Quiet hash 0.763s at rev 2428 (37352 rows). Bump to rev 2429 (37354 rows) hash 2.812s, mismatch. health 200.
- **results** — `attempts/load-efficiency/measure-url-hash-stable-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/measure-url-hash-stable-2026-11-24-grok.md`

- `2026-11-24T06:45-05:00` **closed** `cursor:grok-4.7` node `measure-url-hash-stable-2026-11-24-grok` evidence `pass`
- `2026-11-24T06:45-05:00` **open** `cursor:grok-4.7` node `url-hash-reuse-2026-11-24-grok` parent `measure-url-hash-stable-2026-11-24-grok` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`

## url-hash-reuse-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — measure-url-hash-stable-2026-11-24-grok
- **type** — change
- **intent** — Skip the 10s URL-key derive when a revision bump does not change the raw URL columns.
- **hypothesis** — If the cached set is reused when the raw-column hash matches, an unchanged hash logs `url-keys reused` instead of another `url-keys scanned`, and a changed hash still scans, without dropping jobs.
- **metric** — unit tests plus `url-keys reused` vs `url-keys scanned` after recycle; baseline hash 0.763s/2.812s vs derive 10.12–11.51s, jobs 37354; target both tests ok and ≥1 reused within 4 minutes, health 200, jobs ≥ 37354. No live reuse because every bump changed the hash → partial.
- **change** — cache `(revision, raw-column sha256, keys)` and reuse the set when the hash matches
- **evidence** — partial. Tests 3 ok. Live 4 min: one cold scan 11.10s at rev 2436, zero reused. jobs 37355, health 200. Next: measure the following url-keys line.
- **results** — `attempts/load-efficiency/url-hash-reuse-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/url-hash-reuse-2026-11-24-grok.md`
- forked-by: `measure-url-reuse-next-2026-11-24-grok`

- `2026-11-24T06:52-05:00` **closed** `cursor:grok-4.7` node `url-hash-reuse-2026-11-24-grok` evidence `partial`
- `2026-11-24T06:52-05:00` **open** `cursor:grok-4.7` node `measure-url-reuse-next-2026-11-24-grok` parent `url-hash-reuse-2026-11-24-grok` files: `none`

## measure-url-reuse-next-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — none
- **parent** — url-hash-reuse-2026-11-24-grok
- **type** — measure
- **intent** — Score the next url-keys line after the cold scan so the hash reuse is either confirmed or shown to miss.
- **hypothesis** — The next qualify after rev 2436 either reuses in ≤4s or scans because the key count changed.
- **metric** — next `url-keys` line kind, n, and seconds; baseline cold scan 11.10s n=123777 rev=2436; target `reused` ≤4s, or `scanned` with n≠123777; same n and >8s is fail; guardrail health 200, jobs ≥ 37355
- **change** — none
- **evidence** — pass. Next line scanned n=123778 rev=2440 11.42s (n was 123777). health 200, jobs 37355. Live reuse still unseen.
- **results** — `attempts/load-efficiency/measure-url-reuse-next-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/measure-url-reuse-next-2026-11-24-grok.md`

- `2026-11-24T06:54-05:00` **closed** `cursor:grok-4.7` node `measure-url-reuse-next-2026-11-24-grok` evidence `pass`

## Stopped

- 2026-11-24 — stop this wave after three nodes. Hash reuse is deployed; the next qualify changed `n` (123777→123778) and correctly scanned in 11.42s. Do not add another URL-cache mechanism until a live `url-keys reused` line shows up. WAL cap stays. CSE keys and desktop LinkedIn stay with Yogesh. #11 rotation and #12 ATS overlap stay deferred.

- `2026-11-24T06:55-05:00` **open** `cursor:grok-4.7` node `measure-side-bottlenecks-2026-11-24-grok` parent `measure-url-reuse-next-2026-11-24-grok` files: `none`

## measure-side-bottlenecks-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — none
- **parent** — measure-url-reuse-next-2026-11-24-grok
- **type** — measure
- **intent** — Name two or three lossless bottlenecks outside URL-key derive.
- **hypothesis** — A read-only sample of log bytes, listing age, worker queue, and HTTP timings names a cut that does not touch the URL cache.
- **metric** — those four numbers; baseline this node; target all four recorded and one named non-URL bottleneck; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. logs 88MB; root listings older than 2d 915 files / 913177545 bytes; worker RSS 109856KB queue pending 2 running 1; warm stamp 0.006–0.012s. Bottlenecks: that 913MB pile (poll pruner never visits it) and rev 2446 `/api/jobs` counts all 0 while SQL open was 10634.
- **results** — `attempts/load-efficiency/measure-side-bottlenecks-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/measure-side-bottlenecks-2026-11-24-grok.md`

- `2026-11-24T07:03-05:00` **closed** `cursor:grok-4.7` node `measure-side-bottlenecks-2026-11-24-grok` evidence `pass`
- `2026-11-24T07:05-05:00` **open** `cursor:grok-4.7` node `prune-root-listings-2026-11-24-grok` parent `measure-side-bottlenecks-2026-11-24-grok` files: `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`

## prune-root-listings-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`
- **parent** — measure-side-bottlenecks-2026-11-24-grok
- **type** — change
- **intent** — Unlink listing dumps directly under `listings/` that are already older than two days.
- **hypothesis** — If the retention tick also unlinks those root files, the pile moves from 915 files / 913177545 bytes to 0 without dropping poll young files or jobs.
- **metric** — root files older than 2d and their bytes; baseline 915 / 913177545; target 0 / 0, poll young ≥ 8000, jobs ≥ 37355, health 200
- **change** — `descend=False` prune of files directly under `listings/`
- **evidence** — pass. 913 files / 913146249 bytes → 0 / 0 in 0.022s. poll young 8912, jobs 37355, health 200
- **results** — `attempts/load-efficiency/prune-root-listings-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/prune-root-listings-2026-11-24-grok.md`

- `2026-11-24T07:10-05:00` **closed** `cursor:grok-4.7` node `prune-root-listings-2026-11-24-grok` evidence `pass`
- `2026-11-24T07:11-05:00` **open** `cursor:grok-4.7` node `stamp-counts-invalidate-2026-11-24-grok` parent `measure-side-bottlenecks-2026-11-24-grok` files: `dashboard/jobs_store.py`, `dashboard/test_jobs_list_perf.py`

## stamp-counts-invalidate-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `dashboard/jobs_store.py`, `dashboard/test_jobs_list_perf.py`
- **parent** — measure-side-bottlenecks-2026-11-24-grok
- **type** — change
- **intent** — A quiet revision must not keep serving the all-zero queue counts cached before SQL finished.
- **hypothesis** — If the count thread stores the memo and drops the list cache, the next GET at that revision serves `counts.open` from SQL and the following hit stays under 0.05s.
- **metric** — second-body `counts.open` and third-GET seconds; baseline rev 2446 open 0 vs SQL 10634; target test open 10634, live open equals SQL, next GET < 0.05s, jobs ≥ 37355, health 200
- **change** — count thread drops the list cache; the GET drops it too if the count finished mid-store
- **evidence** — pass. rev 2479: open 0 then 10638 (SQL 10638), third GET 0.006546s. jobs 37360, health 200
- **results** — `attempts/load-efficiency/stamp-counts-invalidate-2026-11-24-grok.md` section Results
- **documents** — `attempts/load-efficiency/stamp-counts-invalidate-2026-11-24-grok.md`

- `2026-11-24T07:14-05:00` **closed** `cursor:grok-4.7` node `stamp-counts-invalidate-2026-11-24-grok` evidence `pass`

## Stopped

- 2026-11-24 — this side wave stops after the two cuts the measure named. Root listing leftovers are 0 bytes. Stamp counts match SQL on the same revision. Do not open another URL-key node; a live `url-keys reused n=123778 rev=2452 0.98s` line is already in the poll log (addendum on `url-hash-reuse-2026-11-24-grok`). Poll-state bytes changed across 76s, so a same-body skip is not justified. Worker `no such table: meta` rows are from 2026-11-23 only.

- `2026-11-24T07:16-05:00` **open** `cursor:grok/2` node `measure-next-cuts-2026-11-24-grok2` parent `stamp-counts-invalidate-2026-11-24-grok` files: `none`

## measure-next-cuts-2026-11-24-grok2

- **status** — closed
- **owner** — cursor:grok/2
- **files** — none
- **parent** — stamp-counts-invalidate-2026-11-24-grok
- **type** — measure
- **intent** — Name two or three lossless cuts outside URL-key derive, root leftovers, and stamp counts.
- **hypothesis** — A read-only sample of disk piles, RSS, and slow poll lines names those cuts.
- **metric** — old poll-listing bytes, largest data files, poll/worker RSS, three slowest poll lines; baseline this node; target all four recorded and two named non-closed bottlenecks; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. Due-check 0.439s with `_hot_pairs` 2222 calls / 0.126s and `poll_tz` 4230 calls / 0.023s. health 200, jobs 37375.
- **results** — `attempts/load-efficiency/measure-next-cuts-2026-11-24-grok2.md` section Results
- **documents** — `attempts/load-efficiency/measure-next-cuts-2026-11-24-grok2.md`

- `2026-11-24T07:36-05:00` **closed** `cursor:grok/2` node `measure-next-cuts-2026-11-24-grok2` evidence `pass`
- `2026-11-24T07:36-05:00` **open** `cursor:grok/2` node `hot-pairs-stat-once-2026-11-24-grok2` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`

## hot-pairs-stat-once-2026-11-24-grok2

- **status** — closed
- **owner** — cursor:grok/2
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Stat the hot allowlist once per ATS due-check instead of once per slug.
- **hypothesis** — If `_hot_pairs` reuses its token for 1s, a due-check on the frozen state drops `_hot_pairs` cumulative time from 0.126s to ≤ 0.02s and the 18:00Z selected-id hash stays `ba12b3fd405810c3a219955840750277c24101875e5bbc1aa6ae0b77ffcd9ef7`.
- **metric** — `_hot_pairs` cumulative seconds on `/tmp/jh-state-freeze.json` at 12:30Z, and sha256 of selected ids at 18:00Z; baseline 0.126s and `ba12b3fd…cd9ef7`; target ≤ 0.02s and the same hash; guardrail health 200, jobs ≥ 37375
- **change** — `_hot_pairs` reuses its token for 1 second
- **evidence** — pass. cum 0.126s → 0.0026s. A/B 64/2290 set and order equal. jobs 37376, health 200
- **results** — `attempts/load-efficiency/hot-pairs-stat-once-2026-11-24-grok2.md` section Results
- **documents** — `attempts/load-efficiency/hot-pairs-stat-once-2026-11-24-grok2.md`

- `2026-11-24T07:42-05:00` **closed** `cursor:grok/2` node `hot-pairs-stat-once-2026-11-24-grok2` evidence `pass`
- `2026-11-24T07:43-05:00` **open** `cursor:grok/2` node `poll-tz-cache-2026-11-24-grok2` parent `hot-pairs-stat-once-2026-11-24-grok2` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`

## poll-tz-cache-2026-11-24-grok2

- **status** — closed
- **owner** — cursor:grok/2
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — hot-pairs-stat-once-2026-11-24-grok2
- **type** — change
- **intent** — Build the poll timezone once per name instead of once per slug.
- **hypothesis** — If `poll_tz` returns a cached ZoneInfo, a due-check drops `poll_tz` cumulative time from 0.0216s to ≤ 0.005s and the 18:00Z selected set stays equal to the uncached call.
- **metric** — `poll_tz` cumulative seconds at 12:30Z on the freeze, and same-process selected-set equality at 18:00Z; baseline 0.0216s over 4230 calls; target ≤ 0.005s and set equal; guardrail health 200, jobs ≥ 37376
- **change** — cached ZoneInfo, then reverted
- **evidence** — fail. cum 0.0216s → 0.0218s. Sets equal. Reverted.
- **results** — `attempts/load-efficiency/poll-tz-cache-2026-11-24-grok2.md` section Results
- **documents** — `attempts/load-efficiency/poll-tz-cache-2026-11-24-grok2.md`

- `2026-11-24T07:48-05:00` **closed** `cursor:grok/2` node `poll-tz-cache-2026-11-24-grok2` evidence `fail`
- `2026-11-24T07:48-05:00` **open** `cursor:grok/2` node `coverage-pool-cache-2026-11-24-grok2` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`

## coverage-pool-cache-2026-11-24-grok2

- **status** — closed
- **owner** — cursor:grok/2
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Reuse the day's coverage-pool ranking instead of re-hashing every cold slug on each due-check.
- **hypothesis** — If the ranking is cached on the hot dict, cold dict, day bucket, and cap, the second due-check's `load_coverage_pool_slugs` cumulative time drops from 0.0245s to ≤ 0.005s and the returned list stays equal.
- **metric** — second-call cumulative seconds and list equality on the freeze at 12:30Z; baseline 0.0245s; target ≤ 0.005s and lists equal; guardrail health 200, jobs ≥ 37376, 18:00Z selected set unchanged versus an uncached call
- **change** — cache the coverage-pool ranking on allowlist identity, day bucket, and cap
- **evidence** — pass. second call 0.0245s → 0.0003s. 18:00Z lists equal, 64 / deferred 2292. jobs 37377, health 200
- **results** — `attempts/load-efficiency/coverage-pool-cache-2026-11-24-grok2.md` section Results
- **documents** — `attempts/load-efficiency/coverage-pool-cache-2026-11-24-grok2.md`

- `2026-11-24T07:52-05:00` **closed** `cursor:grok/2` node `coverage-pool-cache-2026-11-24-grok2` evidence `pass`

## Stopped

- 2026-11-24 — this wave stops after the two due-check cuts that passed and the timezone cache that failed and was reverted. URL-key derive stays as already deployed. Indeed descriptions stay (46 rows on the live file are relevant only in the description). Unreferenced DB backup files were not deleted.

- `2026-11-24T11:40-05:00` **open** `cursor:composer` node `floor-anchor-ctx-2026-11-24-composer` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`
- `2026-11-24T11:45-05:00` **closed** `cursor:composer` node `floor-anchor-ctx-2026-11-24-composer` evidence `partial`
- `2026-11-24T11:40-05:00` **open** `cursor:composer` node `metrics-rotate-prune-2026-11-24-composer` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/poll_log.py`, `scripts/continuous_poll.py`, `scripts/test_poll_log_prune.py`
- `2026-11-24T11:45-05:00` **closed** `cursor:composer` node `metrics-rotate-prune-2026-11-24-composer` evidence `partial`
- `2026-11-24T11:50-05:00` **open** `cursor:composer` node `floor-anchor-skip-2026-11-24-composer` parent `floor-anchor-ctx-2026-11-24-composer` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`
- `2026-11-24T11:55-05:00` **closed** `cursor:composer` node `floor-anchor-skip-2026-11-24-composer` evidence `pass`
- `2026-11-24T11:50-05:00` **open** `cursor:composer` node `metrics-keep4-2026-11-24-composer` parent `metrics-rotate-prune-2026-11-24-composer` files: `scripts/poll_log.py`, `scripts/test_poll_log_prune.py`
- `2026-11-24T11:55-05:00` **closed** `cursor:composer` node `metrics-keep4-2026-11-24-composer` evidence `pass`
- `2026-11-24T07:44-05:00` **open** `cursor:grok/3` node `measure-post-due-2026-11-24-grok3` parent `coverage-pool-cache-2026-11-24-grok2` files: `none`
- `2026-11-24T11:58-05:00` **open** `cursor:composer/2` node `skip-parse-mtime-cache-2026-11-24-composer` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- `2026-11-24T11:58-05:00` **open** `cursor:composer/2` node `slug-patterns-lite-2026-11-24-composer` parent `measure-next-cuts-2026-11-24-grok2` files: `scripts/ats_slug_patterns.py`, `scripts/poll_units.py`, `scripts/scrape_ats.py`
- `2026-11-24T11:58-05:00` **open** `cursor:composer/2` node `scout-yield-live-2026-11-24-composer` parent `scout-yield-logging-2026-11-24` files: `none`
- `2026-11-24T12:10-05:00` **open** `cursor:composer-lead` node `skip-ttl-keep-delta-2026-11-24` parent `skip-url-atomic-delta-2026-11-24` files: `scripts/known_job_urls.py`, `scripts/continuous_poll.py`, `scripts/test_known_job_urls.py`
- `2026-11-24T12:10-05:00` **open** `cursor:composer-lead` node `measure-merge-wall-2026-11-24` parent `inproc-merge-10-2026-11-24` files: `none`
- `2026-11-24T12:10-05:00` **open** `cursor:composer-lead` node `prune-skip-young-names-2026-11-24` parent `prune-root-listings-2026-11-24-grok` files: `scripts/listing_retention.py`, `scripts/test_listing_retention.py`
- `2026-11-24T12:55-05:00` **closed** `cursor:composer-lead` node `skip-ttl-keep-delta-2026-11-24` evidence `pass`
- `2026-11-24T12:55-05:00` **closed** `cursor:composer-lead` node `measure-merge-wall-2026-11-24` evidence `pass`
- `2026-11-24T12:55-05:00` **closed** `cursor:composer-lead` node `prune-skip-young-names-2026-11-24` evidence `pass`
- `2026-11-24T12:55-05:00` **open** `cursor:composer-lead` node `web-rss-holder-2026-11-24` parent `stamp-counts-invalidate-2026-11-24-grok` files: `none`
- `2026-11-24T12:56-05:00` **closed** `cursor:composer-lead` node `web-rss-holder-2026-11-24` evidence `pass`
- `2026-11-24T12:56-05:00` **open** `cursor:composer-lead` node `scout-http-phases-2026-11-24` parent `measure-next-cuts-2026-11-24-grok2` files: `none`
- `2026-11-24T12:57-05:00` **closed** `cursor:composer-lead` node `scout-http-phases-2026-11-24` evidence `pass`
- `2026-11-24T12:57-05:00` **open** `cursor:composer-lead` node `ats-tick-http-2026-11-24` parent `floor-anchor-skip-2026-11-24-composer` files: `none`
- `2026-11-24T12:58-05:00` **closed** `cursor:composer-lead` node `ats-tick-http-2026-11-24` evidence `pass`
- `2026-11-24T12:00-05:00` **open** `cursor:composer-worker` node `cache-blocked-url-set-2026-11-24-composer` parent `measure-merge-wall-2026-11-24` files: `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T13:05-05:00` **closed** `cursor:composer-worker` node `cache-blocked-url-set-2026-11-24-composer` evidence `pass`
- `2026-11-24T12:05-05:00` **open** `cursor:composer-worker` node `block-keys-memo-2026-11-24-composer-worker` parent `cache-blocked-url-set-2026-11-24-composer` files: `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T12:10-05:00` **closed** `cursor:composer-worker` node `block-keys-memo-2026-11-24-composer-worker` evidence `pass`
- `2026-11-24T13:05-05:00` **open** `cursor:composer-worker` node `trust-stored-block-keys-2026-11-24-composer-worker` parent `block-keys-memo-2026-11-24-composer-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T13:15-05:00` **closed** `cursor:composer-worker` node `trust-stored-block-keys-2026-11-24-composer-worker` evidence `partial`
- `2026-11-24T13:10-05:00` **open** `cursor:worker-pi` node `skip-stamp-before-rebuild-2026-11-24-worker` parent `skip-ttl-keep-delta-2026-11-24` files: `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- `2026-11-24T13:10-05:00` **open** `cursor:worker-pi` node `blocked-keys-sidecar-2026-11-24-worker` parent `trust-stored-block-keys-2026-11-24-composer-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T13:20-05:00` **closed** `cursor:worker-pi` node `skip-stamp-before-rebuild-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:20-05:00` **closed** `cursor:worker-pi` node `blocked-keys-sidecar-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:30-05:00` **superseded** `cursor:worker-pi` node `blocked-keys-sidecar-2026-11-24-worker` evidence `reverted` (Yogesh: skip denser format; trust-stored stays partial)
- `2026-11-24T13:30-05:00` **open** `cursor:worker-pi` node `active-slugs-watermark-2026-11-24-worker` parent `slug-patterns-lite-2026-11-24-composer` files: `scripts/poll_units.py`, `scripts/test_poll_units.py`
- `2026-11-24T13:32-05:00` **closed** `cursor:worker-pi` node `active-slugs-watermark-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:15-05:00` **open** `cursor:worker-pi` node `skip-cache-reuse-set-2026-11-24-worker` parent `skip-parse-mtime-cache-2026-11-24-composer` files: `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- `2026-11-24T12:15-05:00` **open** `cursor:worker-pi` node `due-check-post-watermark-2026-11-24-worker` parent `active-slugs-watermark-2026-11-24-worker` files: `none`
- `2026-11-24T12:20-05:00` **closed** `cursor:worker-pi` node `skip-cache-reuse-set-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:20-05:00` **closed** `cursor:worker-pi` node `due-check-post-watermark-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:14-05:00` **open** `cursor:worker-pi` node `ats-batch-real-split-2026-11-24-worker` parent `ats-tick-http-2026-11-24` files: `none`
- `2026-11-24T12:16-05:00` **closed** `cursor:worker-pi` node `ats-batch-real-split-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:16-05:00` **open** `cursor:worker-pi` node `web-heap-name-2026-11-24-worker` parent `web-rss-holder-2026-11-24` files: `none`
- `2026-11-24T12:18-05:00` **closed** `cursor:worker-pi` node `web-heap-name-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:25-05:00` **open** `cursor:worker-pi` node `is-relevant-self-time-2026-11-24-worker` parent `ats-batch-real-split-2026-11-24-worker` files: `none`
- `2026-11-24T12:27-05:00` **closed** `cursor:worker-pi` node `is-relevant-self-time-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:28-05:00` **open** `cursor:worker-pi` node `http-cache-one-conn-2026-11-24-worker` parent `ats-batch-real-split-2026-11-24-worker` files: `scripts/http_cache.py`, `scripts/test_http_cache.py`
- `2026-11-24T12:30-05:00` **closed** `cursor:worker-pi` node `http-cache-one-conn-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:32-05:00` **open** `cursor:worker-web` node `list-without-full-hydrate-2026-11-24-worker-web` parent `web-heap-name-2026-11-24-worker` files: `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/test_jobs_list_perf.py`
- `2026-11-24T12:35-05:00` **open** `cursor:worker-pi` node `fetch-json-keepalive-2026-11-24-worker` parent `ats-batch-real-split-2026-11-24-worker` files: `scripts/scrape_ats.py`, `scripts/test_scrape_ats_platforms.py`
- `2026-11-24T12:40-05:00` **closed** `cursor:worker-pi` node `fetch-json-keepalive-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:42-05:00` **open** `cursor:worker-pi` node `ats-batch-post-patches-2026-11-24-worker` parent `fetch-json-keepalive-2026-11-24-worker` files: `none`
- `2026-11-24T12:45-05:00` **closed** `cursor:worker-pi` node `ats-batch-post-patches-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:00-05:00` **open** `cursor:worker-pi` node `url-keys-punch-2026-11-24-worker` parent `ats-batch-post-patches-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:03-05:00` **closed** `cursor:worker-pi` node `url-keys-punch-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:28-05:00` **open** `cursor:worker-pi` node `url-generation-stamp-2026-11-24-worker` parent `url-keys-punch-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:31-05:00` **closed** `cursor:worker-pi` node `url-generation-stamp-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:52-05:00` **open** `cursor:worker-pi` node `owned-urls-parse-once-2026-11-24-worker` parent `measure-merge-wall-2026-11-24` files: `scripts/posting_identity.py`, `scripts/test_ashby_owned_urls.py`

## url-keys-punch-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — ats-batch-post-patches-2026-11-24-worker
- **type** — change
- **intent** — Punch in-process URL-key set to post-write revision after merge inserts.
- **hypothesis** — `apply_merge_writes` updates cache so next dedup does not log `url-keys scanned`.
- **metric** — post-insert dedup ≤0.05s; set equals full scan; baseline scan 6.87–10.47s
- **change** — `punch_existing_url_cache_after_merge`; insert/URL-edit detection in `apply_merge_writes`
- **evidence** — pass. Pi copy-db hot 0.0049s scans 0; tests 5/5; health ok
- **results** — `attempts/load-efficiency/url-keys-punch-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/url-keys-punch-2026-11-24-worker.md`

## url-generation-stamp-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — url-keys-punch-2026-11-24-worker
- **type** — change
- **intent** — Stamp `meta.url_generation` so description-only rev bumps reuse the in-process URL set without column hash.
- **hypothesis** — If generation bumps only on URL mutations, second `load_existing_job_urls` after description-only update is ≤0.05s with zero column walk.
- **metric** — pre-floor ≥0.50s; target second load ≤0.05s, iter 0
- **change** — `get_url_generation` / `bump_url_generation` / lazy init; cache keyed by generation; `test_reuses_url_set_when_url_generation_unchanged`
- **evidence** — pass. Pi pre **0.8512s** iter 1; post **0.0039s** iter 0; health 200
- **results** — `attempts/load-efficiency/url-generation-stamp-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/url-generation-stamp-2026-11-24-worker.md`

## owned-urls-parse-once-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/posting_identity.py`, `scripts/test_ashby_owned_urls.py`
- **parent** — measure-merge-wall-2026-11-24
- **type** — change
- **intent** — Parse each URL once per `owned_job_urls` (org walk + sibling filter share one `posting_identity_for_url` per URL).
- **hypothesis** — Read-only `load_existing_job_urls` replay drops `owned_job_urls` cum from 21.39s to ≤12s; Ashby sibling list unchanged.
- **metric** — Pi cProfile `owned_job_urls` cum; baseline 21.39s; target ≤12s; `test_ashby_owned_urls` pass; health 200
- **change** — one identity map per `owned_job_urls`; optional `url_identity` on sibling filter
- **evidence** — partial. owned_job_urls cum 21.483s → 12.496s (target ≤12s); tests ok; health 200
- **results** — `attempts/load-efficiency/owned-urls-parse-once-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/owned-urls-parse-once-2026-11-24-worker.md`

- `2026-11-24T12:58-05:00` **closed** `cursor:worker-pi` node `owned-urls-parse-once-2026-11-24-worker` evidence `partial`
- `2026-11-24T13:00-05:00` **open** `cursor:worker-pi` node `merge-slim-resident-2026-11-24-worker` parent `ats-batch-post-patches-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:07-05:00` **closed** `cursor:worker-pi` node `merge-slim-resident-2026-11-24-worker` evidence `pass`

## merge-slim-resident-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **parent** — ats-batch-post-patches-2026-11-24-worker
- **type** — change
- **intent** — Keep slim job rows and identity index resident in the in-process merge writer across back-to-back qualified ingests.
- **hypothesis** — If revision unchanged since last flush in-process, second ingest reuses slim + index; `done (total …)` ≤2.0s vs 17.5s baseline; fixture parity with cold path.
- **metric** — Pi poll log second ingest total; baseline 17.56s / 17.73s; target ≤2.0s; `test_write_discovered_slim.py`; health 200
- **change** — resident slim+index; tombstone identity mtime cache; single tombstone scan per ingest
- **evidence** — pass. Pi warm ingest2 **1.415s**; cold ingest1 13.463s; tests ok; health ok
- **results** — `attempts/load-efficiency/merge-slim-resident-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/merge-slim-resident-2026-11-24-worker.md`

- `2026-11-24T13:12-05:00` **open** `cursor:worker-pi` node `live-merge-gap-2026-11-24-worker` parent `merge-slim-resident-2026-11-24-worker` files: `none`

## live-merge-gap-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — measure
- **intent** — Name why live qualified ingest is ~8–12s while warm empty ingest bench is ~1.4s.
- **hypothesis** — Live−warm delta is dominated by dedup/qualify (URL scan, blocked keys, owned URLs), not slim resident reload.
- **metric** — poll `done (total Xs)` vs 1.415s warm bench; target one named ≥5s gap; no product edit until lead confirms
- **change** — none
- **evidence** — pass. Gap = qualify+url-keys scan vs empty-ingest-only 1.4s bench; slim warm ~0.09s
- **results** — `attempts/load-efficiency/live-merge-gap-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/live-merge-gap-2026-11-24-worker.md`

- `2026-11-24T13:18-05:00` **closed** `cursor:worker-pi` node `live-merge-gap-2026-11-24-worker` evidence `pass`

- `2026-11-24T13:14-05:00` **open** `cursor:worker-pi` node `soft-link-on-mutate-2026-11-24-worker` parent `merge-slim-resident-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:16-05:00` **closed** `cursor:worker-pi` node `soft-link-on-mutate-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:15-05:00` **open** `cursor:worker-pi` node `blocked-doc-mtime-2026-11-24-worker` parent `merge-slim-resident-2026-11-24-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T13:22-05:00` **closed** `cursor:worker-pi` node `blocked-doc-mtime-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:28-05:00` **open** `cursor:worker-pi` node `noop-ingest-skip-txn-2026-11-24-worker` parent `soft-link-on-mutate-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:30-05:00` **closed** `cursor:worker-pi` node `noop-ingest-skip-txn-2026-11-24-worker` evidence `reject`
- `2026-11-24T13:38-05:00` **open** `cursor:worker-pi` node `url-edit-splice-2026-11-24-worker` parent `url-generation-stamp-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:42-05:00` **closed** `cursor:worker-pi` node `url-edit-splice-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:45-05:00` **open** `cursor:worker-pi` node `url-keys-row-delta-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `none`
- `2026-11-24T13:46-05:00` **closed** `cursor:worker-pi` node `url-keys-row-delta-2026-11-24-worker` evidence `reject`
- `2026-11-24T13:49-05:00` **open** `cursor:worker-pi` node `punch-skip-column-hash-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:51-05:00` **closed** `cursor:worker-pi` node `punch-skip-column-hash-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:50-05:00` **open** `cursor:worker` node `post-splice-merge-band-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `none`
- `2026-11-24T13:52-05:00` **closed** `cursor:worker` node `post-splice-merge-band-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:02-05:00` **open** `cursor:worker` node `url-keys-scan-caller-2026-11-24-worker` parent `post-splice-merge-band-2026-11-24-worker` files: `none`
- `2026-11-24T14:06-05:00` **closed** `cursor:worker` node `url-keys-scan-caller-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:05-05:00` **open** `cursor:worker-pi` node `punch-cross-process-cache-2026-11-24-worker` parent `url-keys-scan-caller-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_jobs_db.py`, `scripts/test_dedup_listings_urls.py`

## punch-cross-process-cache-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — url-keys-scan-caller-2026-11-24-worker
- **type** — change
- **intent** — Replay cross-process `url_generation` bumps via persisted key deltas so poll avoids full URL-column scan.
- **hypothesis** — DB-backed gen events + load-side replay yields ≤0.05s follow-up load with set equal to full scan when only another process bumped generation.
- **metric** — Pi two-process copy-db; pre floor ≥4s scanned; target ≤0.05s replay, no scanned line
- **change** — `url_gen_events` table; delta on `bump_url_generation`; replay in `load_existing_job_urls`
- **change** — `url_gen_events` + replay in `load_existing_job_urls`; deltas on all `bump_url_generation` writers
- **evidence** — pass. Pi replay **0.01–0.02s** vs scan floor **≥4s**; tests 10/10 Pi; health 200
- **results** — `attempts/load-efficiency/punch-cross-process-cache-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/punch-cross-process-cache-2026-11-24-worker.md`

- `2026-11-24T14:08-05:00` **closed** `cursor:worker-pi` node `punch-cross-process-cache-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:10-05:00` **open** `cursor:worker` node `keep-scan-across-rev-2026-11-24-worker` parent `punch-cross-process-cache-2026-11-24-worker` files: `none`
- `2026-11-24T14:10-05:00` **closed** `cursor:worker` node `keep-scan-across-rev-2026-11-24-worker` evidence `reject`
- `2026-11-24T14:10-05:00` **open** `cursor:worker` node `post-delta-merge-band-2026-11-24-worker` parent `punch-cross-process-cache-2026-11-24-worker` files: `none`
- `2026-11-24T14:20-05:00` **closed** `cursor:worker` node `post-delta-merge-band-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:16-05:00` **open** `cursor:worker` node `slim-rev-replay-2026-11-24-worker` parent `punch-cross-process-cache-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jobs_db.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T14:22-05:00` **closed** `cursor:worker` node `slim-rev-replay-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:27-05:00` **open** `cursor:worker` node `noop-existing-fold-2026-11-24-worker` parent `slim-rev-replay-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `noop-existing-fold-2026-11-24-worker` evidence `reject`
- `2026-11-24T14:33-05:00` **open** `cursor:worker` node `store-url-set-on-rev-drift-2026-11-24-worker` parent `keep-scan-across-rev-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `store-url-set-on-rev-drift-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:33-05:00` **open** `cursor:worker` node `post-slim-hot-ingest-2026-11-24-worker` parent `slim-rev-replay-2026-11-24-worker` files: `none`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `post-slim-hot-ingest-2026-11-24-worker` evidence `pass`
- `2026-11-25T03:33-05:00` **open** `cursor:worker-pi` node `poll-freshness-overnight-2026-11-25-worker` parent `post-slim-hot-ingest-2026-11-24-worker` files: `none`
- `2026-11-25T03:35-05:00` **closed** `cursor:worker-pi` node `poll-freshness-overnight-2026-11-25-worker` evidence `pass`
- `2026-11-25T03:35-05:00` **open** `cursor:worker-pi` node `warm-feed-ingest-band-2026-11-25-worker` parent `post-slim-hot-ingest-2026-11-24-worker` files: `none`
- `2026-11-25T03:38-05:00` **closed** `cursor:worker-pi` node `warm-feed-ingest-band-2026-11-25-worker` evidence `pass`
- `2026-11-25T03:42-05:00` **open** `cursor:worker` node `store-tombstone-identity-keys-2026-11-25-worker` parent `warm-feed-ingest-band-2026-11-25-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`, `scripts/write_discovered_jobs.py`
- `2026-11-25T03:45-05:00` **closed** `cursor:worker` node `store-tombstone-identity-keys-2026-11-25-worker` evidence `pass`

## store-tombstone-identity-keys-2026-11-25-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`, `scripts/write_discovered_jobs.py`
- **parent** — warm-feed-ingest-band-2026-11-25-worker
- **type** — fork
- **intent** — Persist expanded tombstone identity keys on blocked doc write; cold ingest skips **~2.9s** re-derive.
- **hypothesis** — Stamp + stored list → warm load **≤0.05s**; set equals legacy derive.
- **metric** — Pi floor **2.9769s** derive; target warm **≤0.05s**; cold ingest identity path **≪2.9s**
- **change** — `IDENTITY_KEYS_EXPANDED`, `load_blocked_identity_keys`, ingest hook
- **evidence** — pass. cold **0.704s** warm **0.0001s**; keys **48807**; health **200**
- **results** — `attempts/load-efficiency/store-tombstone-identity-keys-2026-11-25-worker.md` section Results
- **documents** — `attempts/load-efficiency/store-tombstone-identity-keys-2026-11-25-worker.md`

## poll-freshness-overnight-2026-11-25-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — post-slim-hot-ingest-2026-11-24-worker
- **type** — measure
- **intent** — Re-verify poll freshness after merge wave drain and overnight soak.
- **hypothesis** — stale_enabled_no_circuit stays 0 with health ok.
- **metric** — stale count target 0; health 200
- **change** — none
- **evidence** — pass. stale **0**, enabled **23**, builtin last_ok 07:49Z, health 200
- **results** — `attempts/load-efficiency/poll-freshness-overnight-2026-11-25-worker.md` section Results
- **documents** — `attempts/load-efficiency/poll-freshness-overnight-2026-11-25-worker.md`

## warm-feed-ingest-band-2026-11-25-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — post-slim-hot-ingest-2026-11-24-worker
- **type** — measure
- **intent** — Name overnight feed merge wall variance vs ats_batch; url-keys replay vs scan.
- **hypothesis** — Replay dominates live; feed p50 above ats; tombstone identity cold path names next cut.
- **metric** — per-source p50/max relevant_new=0; bench tombstone **2.9s**
- **change** — none
- **evidence** — pass. jobicy p50 8.3s; ats 3.8s; 47 replay vs 2 scans since 19:30Z
- **results** — `attempts/load-efficiency/warm-feed-ingest-band-2026-11-25-worker.md` section Results
- **documents** — `attempts/load-efficiency/warm-feed-ingest-band-2026-11-25-worker.md`

## noop-existing-fold-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **parent** — slim-rev-replay-2026-11-24-worker
- **type** — change
- **intent** — Skip materialize/fold on duplicate-only identity hits when slim replay keeps acquire <1s but merge wall stays ≥5s.
- **hypothesis** — noop on no-op hits drops done (total) ≤2.0s with same skipped_existing and URL/JD parity
- **metric** — live 10.49s post-replay warm; Pi copy-db duplicate-only floor ≥5s; target ≤2.0s
- **change** — none
- **evidence** — reject. 10.49s was cold first ingest; warm empty 0.175s; no patch
- **results** — `attempts/load-efficiency/noop-existing-fold-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/noop-existing-fold-2026-11-24-worker.md`

## store-url-set-on-rev-drift-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — keep-scan-across-rev-2026-11-24-worker
- **type** — fork
- **intent** — Keep walked URL set when generation unchanged but revision drifted mid-scan.
- **hypothesis** — store on gen-stable rev drift → second load ≤0.05s, no rescan
- **metric** — live 8.90s+8.87s double scan; target second ≤0.05s
- **change** — store cache when gen_after == gen_now despite rev mismatch
- **evidence** — pass. unittest + Pi 1/1; health 200
- **results** — `attempts/load-efficiency/store-url-set-on-rev-drift-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/store-url-set-on-rev-drift-2026-11-24-worker.md`

## post-slim-hot-ingest-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — slim-rev-replay-2026-11-24-worker
- **type** — measure
- **intent** — Hot qualified ingest after slim replay excluding cold 10.49s line.
- **hypothesis** — next hot done ≤2.0s or name phase if ≥5s
- **metric** — poll after 19:19:08; exclude 19:21:04
- **change** — none
- **evidence** — pass. 19:28:13 3.44s; 19:28:14 0.24s; no fold
- **results** — `attempts/load-efficiency/post-slim-hot-ingest-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/post-slim-hot-ingest-2026-11-24-worker.md`

## Stopped

- 2026-11-25 — load-efficiency **quiet**. `store-tombstone-identity-keys-2026-11-25-worker` **pass** (derive **2.4943s** → warm **0.0001s**). Poll full-audit **pass**, `stale_enabled_no_circuit` **0**. `LEAD_QUEUE` rev `2026-11-25T03:46-05:00`: no open cut. Skip `list-without-full-hydrate`. Do not persist `_JobIdentityIndex` (live dicts; once per process).

## slim-rev-replay-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — `scripts/jobs_db.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jobs_db.py`, `scripts/test_write_discovered_slim.py`
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — change
- **intent** — Replay cross-process `meta.revision` bumps via persisted slim row deltas so poll avoids cold `load_merge_slim_jobs`.
- **hypothesis** — DB-backed rev events + `_acquire_slim_merge_store` replay yields ≤0.15s acquire with slim parity when only another process bumped revision.
- **metric** — Pi two-process copy-db; pre foreign acquire **1.725s**; target ≤0.15s replay, no full slim load
- **change** — `slim_rev_events`; delta on `bump_revision`; replay in `_acquire_slim_merge_store`
- **evidence** — pass. Pi replay acquire **0.045s**; parity ok; tests 5/5; health 200
- **results** — `attempts/load-efficiency/slim-rev-replay-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/slim-rev-replay-2026-11-24-worker.md`

## keep-scan-across-rev-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — reject
- **intent** — Decide whether to store URL-key cache across revision bumps when generation already matches.
- **hypothesis** — Open only if live scan ≥1s while gen already equals poll cache; else reject for wrong fork.
- **metric** — Pi poll log scan vs gen-match condition; target reject when scans are gen-bump not rev-discard
- **change** — none
- **evidence** — reject. Scans were cross-process gen bumps; LEAD open condition not met; no patch
- **results** — `attempts/load-efficiency/keep-scan-across-rev-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/keep-scan-across-rev-2026-11-24-worker.md`

## post-delta-merge-band-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — measure
- **intent** — Warm merge band after url-gen-delta; replay vs wall without scan ≥1s.
- **hypothesis** — Replay replaces gen scans; or ≥5s total without scan names non-scan phase.
- **metric** — post 19:05:19 UTC restart; baseline 8.71–11.40s post-splice
- **change** — none
- **evidence** — pass. Post-restart warm **8.20–11.58s**; scan×1 **5.07s**; replay×0; **8.20s** no-scan → slim reload wall (not qualify)
- **results** — `attempts/load-efficiency/post-delta-merge-band-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/post-delta-merge-band-2026-11-24-worker.md`

## url-keys-scan-caller-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — post-splice-merge-band-2026-11-24-worker
- **type** — measure
- **intent** — Name callers that leave poll cache stale so `url-keys scanned` still runs after stamp+splice+punch-skip.
- **hypothesis** — Non–`apply_merge_writes` gen bumps and web/poll process split explain ≥5s scans on warm merges.
- **metric** — static bump/punch map + Pi poll log; baseline band 8.71–11.40s
- **change** — none
- **evidence** — pass. Only `apply_merge_writes` punches; web uses `upsert_jobs_batch`/`apply_rmw_diff`; separate poll/web processes
- **results** — `attempts/load-efficiency/url-keys-scan-caller-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/url-keys-scan-caller-2026-11-24-worker.md`

## post-splice-merge-band-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker
- **files** — none
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — measure
- **intent** — Warm merge band post-splice restart; name ≥1s phase.
- **hypothesis** — Three warm `relevant_new=0` ≤2.0s and no later scan ≥1s, else name hot phase.
- **metric** — Pi poll log after 18:41:32 UTC restart; baseline 9–13s
- **change** — none
- **evidence** — pass. Band **8.71–11.40s**; hot **`url-keys scanned` 5.30–8.56s** on rev bump
- **results** — `attempts/load-efficiency/post-splice-merge-band-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/post-splice-merge-band-2026-11-24-worker.md`

## punch-skip-column-hash-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — change
- **intent** — Skip `_fingerprint_url_columns` in punch when url_generation is set.
- **hypothesis** — Punch fingerprint walk ≥0.50s → ≤0.05s; follow-up load ≤0.05s; iter 0 during punch.
- **metric** — Pi copy-db insert punch; floor ≥0.50s pre-change
- **change** — `_URL_GEN_PUNCH_FP` sentinel when generation set
- **evidence** — pass. pre fp 0.8351s iter 2 → post merge_iter 0; follow 0.0030s
- **results** — `attempts/load-efficiency/punch-skip-column-hash-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/punch-skip-column-hash-2026-11-24-worker.md`

## url-keys-row-delta-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — reject
- **intent** — Per-row URL-key delta on generation mismatch without punch.
- **hypothesis** — mismatch scan ≥6s → delta path ≤1.5s.
- **metric** — Pi copy-db mismatch load after one apply_url edit; floor ≥6s
- **change** — none (mismatch 4.76s < 6s floor)
- **evidence** — reject. warm 8.84s; mismatch 4.7643s; no deploy
- **results** — `attempts/load-efficiency/url-keys-row-delta-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/url-keys-row-delta-2026-11-24-worker.md`

## url-edit-splice-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — url-generation-stamp-2026-11-24-worker
- **type** — change
- **intent** — Splice URL keys on edit/delete into resident set; avoid invalidate full-scan on next qualify.
- **hypothesis** — punch removes old keys and adds new; shared URL stays when one of two jobs deleted.
- **metric** — pre follow-up scan 4.79s; target ≤0.05s, set equal full scan
- **change** — splice punch + `iter_jobs_sharing_raw_urls`; apply_merge_writes passes old/new rows
- **evidence** — pass. Pi 4.7909s → 0.0030s; set equal 124583; tests 8/8; health 200
- **results** — `attempts/load-efficiency/url-edit-splice-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/url-edit-splice-2026-11-24-worker.md`

## noop-ingest-skip-txn-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **parent** — soft-link-on-mutate-2026-11-24-worker
- **type** — reject
- **intent** — Skip slim acquire and empty merge txn when prepared list is empty and resident revision matches.
- **hypothesis** — Warm empty wall ≥0.40s → ≤0.12s; `apply_merge_writes` 0 on empty warm ingest.
- **metric** — Pi warm `run_ingest_qualified([])`; floor ≥0.40s pre-change
- **change** — none (pre-floor 0.175s < 0.40s)
- **evidence** — reject. warm **0.175s** < floor **0.40s**; still `apply_merge_writes` 1
- **results** — `attempts/load-efficiency/noop-ingest-skip-txn-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/noop-ingest-skip-txn-2026-11-24-worker.md`

## soft-link-on-mutate-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — change
- **intent** — Skip `soft_link_exact_title_peers` when ingest did not change company/title/status peer inputs.
- **hypothesis** — Empty warm ingest cum ≥0.40s pre-patch → 0s post-skip; fixtures keep peer parity.
- **metric** — Pi cProfile floor ≥0.40s; target 0s; warm ingest2 observation
- **change** — `run_soft_link` gate in `_ingest_prepared`; peer parity tests
- **evidence** — pass. floor 0.469s → cum 0s; Pi tests 4/4; warm wall 0.443s
- **results** — `attempts/load-efficiency/soft-link-on-mutate-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/soft-link-on-mutate-2026-11-24-worker.md`

## blocked-doc-mtime-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — change
- **intent** — Memoize parsed blocked_urls.json on mtime so repeated `load_blocked_id_set` skips json.loads.
- **hypothesis** — Mtime memo in `_read_unlocked` + clear in `clear_blocked_url_set_cache` → second call ≤0.05s; pre-change ≥0.40s.
- **metric** — Pi timeit second `load_blocked_id_set()`; floor ≥0.40s pre-change; target ≤0.05s
- **change** — `_BLOCKED_DOC_CACHE`; warm `load_blocked_id_set` fast path; `BlockedDocMtimeTests`
- **evidence** — pass. second **0.4788s → 0.0098s**; floor met; health ok after restart
- **results** — `attempts/load-efficiency/blocked-doc-mtime-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/blocked-doc-mtime-2026-11-24-worker.md`

## ats-batch-post-patches-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — fetch-json-keepalive-2026-11-24-worker
- **type** — measure
- **intent** — Live 24-board cProfile after http-cache-one-conn + fetch-json-keepalive
- **hypothesis** — `_connect` ≤1.5s; urlopen nc/cum recorded vs 154 / 60.378s baseline
- **metric** — cProfile urlopen nc, `_connect` cum, wall, listings; health 200
- **change** — none
- **evidence** — pass. profile 7.568s; _connect 0.001s; urllib urlopen absent; TCP nc=10; listings 150
- **results** — `attempts/load-efficiency/ats-batch-post-patches-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/ats-batch-post-patches-2026-11-24-worker.md`

## fetch-json-keepalive-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/scrape_ats.py`, `scripts/test_scrape_ats_platforms.py`
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — change
- **intent** — One HTTP(S) connection per host per thread inside `fetch_json`
- **hypothesis** — 30-GET fixture: 1 TCP accept; bodies/status match `urlopen` incl. 304
- **metric** — accept count; baseline 154 urlopen / 60.378s cum; target 1 accept / equality
- **change** — `_keepalive_urlopen` http.client pool in `fetch_json`
- **evidence** — pass. fixture new_accepts=1; Pi tests ok; health 200
- **results** — `attempts/load-efficiency/fetch-json-keepalive-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/fetch-json-keepalive-2026-11-24-worker.md`

## list-without-full-hydrate-2026-11-24-worker-web

- **status** — open
- **owner** — cursor:worker-web
- **files** — `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/test_jobs_list_perf.py`
- **parent** — web-heap-name-2026-11-24-worker
- **type** — change
- **intent** — GET `/api/jobs` cache miss uses stamp SQL only; never `load_all_as_dict`.
- **hypothesis** — If miss path stays on `_stamp_jobs_list_page` and post_build drops snapshot after stamp build, zero full hydrates on miss and RSS stays below full-store delta.
- **metric** — `load_all_as_dict` calls on miss; `counts.open`; RSS KB cold miss; tests `-k stamp_list` pass; health 200
- **change** — `post_build` + `_post_stamp_list_build` (pending close)
- **evidence** — pending
- **results** — `attempts/load-efficiency/list-without-full-hydrate-2026-11-24-worker-web.md` section Results
- **documents** — `attempts/load-efficiency/list-without-full-hydrate-2026-11-24-worker-web.md`

## http-cache-one-conn-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/http_cache.py`, `scripts/test_http_cache.py`
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — change
- **intent** — One SQLite connection per process; `init_db` once per db path
- **hypothesis** — `_connect` cum 9.973s → ≤1.5s on repeat 24-board profile; tests unchanged
- **metric** — Pi cProfile `_connect` cum; baseline 9.973s; target ≤1.5s
- **change** — persistent conn + one-time schema in `http_cache.py`
- **evidence** — pass. `_connect` 0.000811s nc=1; tests ok; health 200
- **results** — `attempts/load-efficiency/http-cache-one-conn-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/http-cache-one-conn-2026-11-24-worker.md`

## is-relevant-self-time-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — measure
- **intent** — 100k title-only is_relevant wall vs cProfile 69s inflate
- **hypothesis** — ≥1s wall → real CPU; <1s → reject fork
- **metric** — 100k wall seconds; pass/fail on fixed title list
- **change** — none
- **evidence** — pass. 100k wall 0.933s <1s; fork rejected (profiler inflate)
- **results** — `attempts/load-efficiency/is-relevant-self-time-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/is-relevant-self-time-2026-11-24-worker.md`

## ats-batch-real-split-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — ats-tick-http-2026-11-24
- **type** — measure
- **intent** — cProfile one live scrape_ats batch child vs probe arithmetic split
- **hypothesis** — ≥1 cumulative function ≥1s not probe latency_ms
- **metric** — child wall; top 5 cumulative; HTTP client cumulative
- **change** — none
- **evidence** — pass. wall 28.1s; urlopen 60.4s cum; skip 0.24s — real split not probe math
- **results** — `attempts/load-efficiency/ats-batch-real-split-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/ats-batch-real-split-2026-11-24-worker.md`

## web-heap-name-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — web-rss-holder-2026-11-24
- **type** — measure
- **intent** — tracemalloc/object sample on web pid for ~302MB RSS
- **hypothesis** — name ≥100MB type or no object ≥20MB (arenas)
- **metric** — RSS KB; top 8 lines
- **change** — none
- **evidence** — pass. RSS 293500 kB; no object ≥20MB; pymalloc arenas not list cache
- **results** — `attempts/load-efficiency/web-heap-name-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/web-heap-name-2026-11-24-worker.md`

## skip-cache-reuse-set-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **parent** — skip-parse-mtime-cache-2026-11-24-composer
- **type** — fork
- **intent** — Return cached skip-url set without copying 280k keys
- **hypothesis** — Pi second load ≤0.002s; assertIs same object
- **metric** — Pi paired wall; baseline 0.029s
- **change** — Cache stores `set`; hit returns same instance
- **evidence** — pass. second 0.000254s; same_id; health 200
- **results** — `attempts/load-efficiency/skip-cache-reuse-set-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/skip-cache-reuse-set-2026-11-24-worker.md`

## due-check-post-watermark-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — none
- **parent** — active-slugs-watermark-2026-11-24-worker
- **type** — measure
- **intent** — Verify live `_active_set` post-write after watermark deploy
- **hypothesis** — Post-write wake ≤0.55s vs 0.753s slug baseline path
- **metric** — Pi `_active_set` cold vs post utime
- **change** — none
- **evidence** — pass. post-write 0.0089s; mtime_miss 0.0021s; n=173
- **results** — `attempts/load-efficiency/due-check-post-watermark-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/due-check-post-watermark-2026-11-24-worker.md`

## active-slugs-watermark-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — slug-patterns-lite-2026-11-24-composer
- **type** — fork
- **intent** — Incremental `active_slugs_from_db` via created_at watermark
- **hypothesis** — No-new-row mtime bump ≤0.05s; set equals full scan
- **metric** — Pi mtime-miss wall; baseline 0.259s
- **change** — Watermark + MAX short-circuit + incremental scan
- **evidence** — pass. mtime_miss 0.0016s; n=173; equal full; health ok
- **results** — `attempts/load-efficiency/active-slugs-watermark-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/active-slugs-watermark-2026-11-24-worker.md`

## skip-stamp-before-rebuild-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **parent** — skip-ttl-keep-delta-2026-11-24
- **type** — change
- **intent** — Stamp compare before `rebuild_store_url_keys` on TTL skip refresh
- **hypothesis** — Matching stamp returns ≤0.2s without rebuild
- **metric** — Pi refresh wall; keys ~281167
- **change** — Moved stamp short-circuit above rebuild
- **evidence** — pass. Stamp match wall 0.0374s; keys 281265; health 200; unit ok
- **results** — `attempts/load-efficiency/skip-stamp-before-rebuild-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/skip-stamp-before-rebuild-2026-11-24-worker.md`

## blocked-keys-sidecar-2026-11-24-worker

- **status** — closed
- **owner** — cursor:worker-pi
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — trust-stored-block-keys-2026-11-24-composer-worker
- **type** — fork
- **intent** — Lossless `blocked_urls.keys` sidecar for cold load without JSON parse
- **hypothesis** — First load ≤1s; set equals JSON fast expand
- **metric** — Pi first/second wall; keys 228173
- **change** — Sidecar write on atomic save; tail-flag + sidecar cold path
- **evidence** — pass. first 0.253s; cached second 0.022s; keys 228173; json equal; health 200
- **results** — `attempts/load-efficiency/blocked-keys-sidecar-2026-11-24-worker.md` section Results
- **documents** — `attempts/load-efficiency/blocked-keys-sidecar-2026-11-24-worker.md`
- `2026-11-24T12:00-05:00` **closed** `cursor:composer/2` node `skip-parse-mtime-cache-2026-11-24-composer` evidence `partial`
- `2026-11-24T12:00-05:00` **closed** `cursor:composer/2` node `slug-patterns-lite-2026-11-24-composer` evidence `partial`
- `2026-11-24T12:00-05:00` **closed** `cursor:composer/2` node `scout-yield-live-2026-11-24-composer` evidence `partial`
- `2026-11-24T11:46-05:00` **abandoned** `cursor:grok/3` node `measure-post-due-2026-11-24-grok3`

## floor-anchor-ctx-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Reuse one ET floor-anchor context per ATS due-check.
- **hypothesis** — If context is shared for 1s keyed on `now.timestamp()`, `which_floor_anchor` cumulative drops from 0.070s to ≤ 0.015s with the same due set.
- **metric** — cProfile cum on freeze at 12:30Z; baseline 0.070s; target ≤ 0.015s; health 200
- **change** — `_floor_anchor_ctx` + `lru_cache` on `anchor_offset_s`; Pi rsync + prod restart
- **evidence** — partial. `which_floor_anchor` cum 0.070s → 0.025s (target ≤0.015s). jobs 37537, health ok
- **results** — `attempts/load-efficiency/floor-anchor-ctx-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/floor-anchor-ctx-2026-11-24-composer.md`

## metrics-rotate-prune-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer
- **files** — `scripts/poll_log.py`, `scripts/continuous_poll.py`, `scripts/test_poll_log_prune.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Unlink excess `poll_metrics.jsonl.N` shards and cap future rotation at 12.
- **hypothesis** — Pi `poll_metrics` bytes fall from ~88MB to ≤ 50MB without breaking live metrics.
- **metric** — `du -cb logs/poll_metrics.jsonl*`; baseline ~88MB; target ≤ 50MB; health 200
- **change** — `KEEP_ROTATED=5`, `prune_excess_rotated_metrics`, retention hook
- **evidence** — partial. poll_metrics bytes 81076316 → 60110552 (target ≤50MB); health ok; jobs 37537
- **results** — `attempts/load-efficiency/metrics-rotate-prune-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/metrics-rotate-prune-2026-11-24-composer.md`

## floor-anchor-skip-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer
- **files** — `scripts/poll_units.py`, `scripts/test_poll_units.py`
- **parent** — floor-anchor-ctx-2026-11-24-composer
- **type** — fork
- **intent** — Skip per-slug floor-anchor work when outside jitter bands.
- **hypothesis** — If `bands_ok` is computed once, 12:30Z freeze cumulative drops to ≤0.015s losslessly.
- **metric** — `which_floor_anchor` cum; baseline 0.025s; target ≤0.015s
- **change** — `_now_s_could_hit_any_floor_anchor` + ctx `bands_ok`
- **evidence** — pass. 0.006484s; jobs 37537; health ok
- **results** — `attempts/load-efficiency/floor-anchor-skip-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/floor-anchor-skip-2026-11-24-composer.md`

## metrics-keep4-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer
- **files** — `scripts/poll_log.py`, `scripts/test_poll_log_prune.py`
- **parent** — metrics-rotate-prune-2026-11-24-composer
- **type** — fork
- **intent** — Cap rotated poll_metrics at four shards.
- **hypothesis** — `KEEP_ROTATED=4` brings Pi total under 50MB.
- **metric** — `du -cb logs/poll_metrics.jsonl*`; baseline 60110552; target ≤52428800
- **change** — `KEEP_ROTATED` 4; prune `.5` on deploy
- **evidence** — pass. 49739658 bytes; health ok
- **results** — `attempts/load-efficiency/metrics-keep4-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/metrics-keep4-2026-11-24-composer.md`

## skip-parse-mtime-cache-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer/2
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Reuse parsed skip-url set when mtimes unchanged.
- **hypothesis** — Double load drops disk reads to one parse per stamp.
- **metric** — test reads==1; Pi second load ≤0.002s
- **change** — `_SKIP_FILE_CACHE` on base+delta mtime
- **evidence** — partial. test pass; Pi 0.2385s→0.029s (set copy cost)
- **results** — `attempts/load-efficiency/skip-parse-mtime-cache-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/skip-parse-mtime-cache-2026-11-24-composer.md`

## slug-patterns-lite-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer/2
- **files** — `scripts/ats_slug_patterns.py`, `scripts/poll_units.py`, `scripts/scrape_ats.py`
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **intent** — Slug regexes without scrape_ats/bs4 on due-check.
- **hypothesis** — `active_slugs_from_db` ≤0.05s cold.
- **metric** — cProfile cum on freeze
- **change** — `ats_slug_patterns.py`
- **evidence** — partial. `_load_slug_patterns` 0.005s; `active_slugs_from_db` 0.259s
- **results** — `attempts/load-efficiency/slug-patterns-lite-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/slug-patterns-lite-2026-11-24-composer.md`

## skip-ttl-keep-delta-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — `scripts/known_job_urls.py`, `scripts/continuous_poll.py`, `scripts/test_known_job_urls.py`
- **parent** — skip-url-atomic-delta-2026-11-24
- **type** — change
- **intent** — TTL skip refresh must not rewrite base or wipe `.delta` when `url_keys` unchanged
- **hypothesis** — If refresh returns before `write_skip_urls_file` when count+rev match stamp, second refresh keeps base and delta
- **metric** — base bytes, `.delta` existence; unit test + live mtime across TTL
- **change** — skip stamp short-circuit in `refresh_skip_url_cache`
- **evidence** — pass. unit ok; Pi second refresh 0.10s, keys 281167
- **results** — `attempts/load-efficiency/skip-ttl-keep-delta-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/skip-ttl-keep-delta-2026-11-24.md`

## trust-stored-block-keys-2026-11-24-composer-worker

- **status** — closed
- **owner** — cursor:composer-worker
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — block-keys-memo-2026-11-24-composer-worker
- **type** — change
- **intent** — Cold load trusts stamped stored block keys; no re-expand.
- **hypothesis** — With `urls_keys_expanded`, first load ≤1s and set equals legacy expand
- **metric** — Pi first/second wall; keys 228173; `TrustStoredBlockKeysTests`
- **change** — `URLS_KEYS_EXPANDED` fast path; merge sets stamp
- **evidence** — partial. first 10.04s→1.65s (miss ≤1s); second 0.018s; keys 228173; health ok
- **results** — `attempts/load-efficiency/trust-stored-block-keys-2026-11-24-composer-worker.md` section Results
- **documents** — `attempts/load-efficiency/trust-stored-block-keys-2026-11-24-composer-worker.md`

## block-keys-memo-2026-11-24-composer-worker

- **status** — closed
- **owner** — cursor:composer-worker
- **files** — `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — cache-blocked-url-set-2026-11-24-composer
- **type** — fork
- **intent** — LRU `block_keys_for_url` + dedupe triple URL fields in qualify
- **hypothesis** — 300k repeat-ish calls drop wall from ~50s cum class to ≤8s microbench
- **metric** — Pi microbench 300k calls; unit `BlockKeysMemoTests`
- **change** — `lru_cache` on `_block_keys_for_url_tuple`; `dict.fromkeys` in evaluate_listing
- **evidence** — pass. Pi microbench 0.971s; Mac 0.822s; tests ok; health 200 after restart
- **results** — `attempts/load-efficiency/block-keys-memo-2026-11-24-composer-worker.md` section Results
- **documents** — `attempts/load-efficiency/block-keys-memo-2026-11-24-composer-worker.md`

## cache-blocked-url-set-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer-worker
- **files** — `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — measure-merge-wall-2026-11-24
- **type** — change
- **intent** — Mtime + qualify-pass cache for `load_blocked_url_set`
- **hypothesis** — If expanded keys load once per mtime / qualify, repeat calls drop from ~40s to ≤0.05s
- **metric** — second `load_blocked_url_set` wall ≤0.05s; baseline measure 40.24s cum
- **change** — mtime cache, qualify pin, write invalidation
- **evidence** — pass. Pi second 9.36s → 0.017s; health 200
- **results** — `attempts/load-efficiency/cache-blocked-url-set-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/cache-blocked-url-set-2026-11-24-composer.md`

## measure-merge-wall-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — none
- **parent** — inproc-merge-10-2026-11-24
- **type** — measure
- **intent** — Name in-proc merge wall time outside URL-key derive
- **hypothesis** — One cProfile of merge_listing on a listing with qualified rows names the next cut
- **metric** — top cumulative functions + `done (total` seconds
- **change** — none
- **evidence** — pass. named cut: cache `load_blocked_url_set` per qualify
- **results** — `attempts/load-efficiency/measure-merge-wall-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/measure-merge-wall-2026-11-24.md`

## prune-skip-young-names-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — `scripts/listing_retention.py`, `scripts/test_listing_retention.py`
- **parent** — prune-root-listings-2026-11-24-grok
- **type** — change
- **intent** — Do not stat poll dumps named for today or yesterday
- **hypothesis** — Skip filename dates ≥ today−1; still unlink older mtime files under older date prefix
- **metric** — stat count on fixture; young files stay on Pi
- **change** — skip stat for today/yesterday poll filename dates
- **evidence** — pass. Pi stats=2197 young 6572
- **results** — `attempts/load-efficiency/prune-skip-young-names-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/prune-skip-young-names-2026-11-24.md`

## web-rss-holder-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — none
- **parent** — stamp-counts-invalidate-2026-11-24-grok
- **type** — measure
- **intent** — Name web RSS holder after stamp fix
- **evidence** — pass. 301728 KB; `_jobs_list_cache` anon heap
- **results** — `attempts/load-efficiency/web-rss-holder-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/web-rss-holder-2026-11-24.md`

## scout-http-phases-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — none
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — measure
- **intent** — LinkedIn scout tick HTTP vs local
- **evidence** — pass. HTTP 343.0s local 0.24s terms 8
- **results** — `attempts/load-efficiency/scout-http-phases-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/scout-http-phases-2026-11-24.md`

## ats-tick-http-2026-11-24

- **status** — closed
- **owner** — cursor:composer-lead
- **files** — none
- **parent** — floor-anchor-skip-2026-11-24-composer
- **type** — measure
- **intent** — ATS tick HTTP vs local after due-check caches
- **evidence** — pass. HTTP 4.1% at tick 5911ms — stop selector-cache branch
- **results** — `attempts/load-efficiency/ats-tick-http-2026-11-24.md` section Results
- **documents** — `attempts/load-efficiency/ats-tick-http-2026-11-24.md`

## scout-yield-live-2026-11-24-composer

- **status** — closed
- **owner** — cursor:composer/2
- **files** — none
- **parent** — scout-yield-logging-2026-11-24
- **type** — measure
- **intent** — Confirm live scout_term yield metrics.
- **hypothesis** — ≥1 yield line since deploy.
- **metric** — grep count in poll_metrics.jsonl
- **change** — none
- **evidence** — partial. 0 lines; scouts not due yet
- **results** — `attempts/load-efficiency/scout-yield-live-2026-11-24-composer.md` section Results
- **documents** — `attempts/load-efficiency/scout-yield-live-2026-11-24-composer.md`

## measure-post-due-2026-11-24-grok3

- **status** — abandoned
- **owner** — cursor:grok/3
- **files** — none
- **parent** — coverage-pool-cache-2026-11-24-grok2
- **type** — measure
- **intent** — Name two or three lossless cuts or real bugs outside the closed due-check caches and the stopped URL-key work.
- **hypothesis** — A read-only profile of one ATS due-check plus the slowest poll lines names those cuts.
- **metric** — top cumulative functions, health, jobs, three slowest poll lines; baseline this node; target all four recorded and two named bottlenecks that are not URL-key derive, root leftovers, stamp counts, hot-pair stats, ZoneInfo caching, or coverage-pool ranking; guardrail health 200, no product edit
- **change** — none
- **evidence** — abandoned. Measure not run. Due-check profile is stale after floor-anchor-skip pass (0.006484s) and metrics-keep4 pass (49739658 bytes).
- **results** — `attempts/load-efficiency/measure-post-due-2026-11-24-grok3.md` section Results
- **documents** — `attempts/load-efficiency/measure-post-due-2026-11-24-grok3.md`

- `2026-11-27T06:38-05:00` **open** `cursor:load` node `measure-gil-hot-2026-11-27-load` parent `store-tombstone-identity-keys-2026-11-25-worker` files: `none`
- `2026-11-27T06:39-05:00` **closed** `cursor:load` node `measure-gil-hot-2026-11-27-load` evidence `pass`
- `2026-11-27T06:39-05:00` **open** `cursor:load` node `state-parse-cache-2026-11-27-load` parent `measure-gil-hot-2026-11-27-load` files: `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`

## measure-gil-hot-2026-11-27-load

- **status** — closed
- **owner** — cursor:load
- **files** — none
- **parent** — store-tombstone-identity-keys-2026-11-25-worker
- **type** — measure
- **intent** — Name the hottest job-hunter CPU path on the live Pi.
- **hypothesis** — A read-only GIL sample names one pure-overhead function and one repeated parse.
- **metric** — GIL leaf share and two `load_state` wall times; baseline this node; target both recorded; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. `release_child_output_heap` 15/45 (33.3%) during an ATS batch. `JSONDecoder.raw_decode` 8/23 (34.8%) in the next window. `load_state` 0.0475s then 0.0459s. health 200, integrity_ok true, 26 sources on
- **results** — `attempts/load-efficiency/measure-gil-hot-2026-11-27-load.md` section Results
- **documents** — `attempts/load-efficiency/measure-gil-hot-2026-11-27-load.md`

## state-parse-cache-2026-11-27-load

- **status** — closed
- **owner** — cursor:load
- **files** — `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`
- **parent** — measure-gil-hot-2026-11-27-load
- **type** — change
- **intent** — Skip re-parsing poll state when the file bytes have not changed.
- **hypothesis** — If `load_state` reuses a detached parse until mtime and size change, the second load drops from 0.0459s to ≤ 0.020s without changing enabled source ids or interval_s.
- **metric** — second `load_state` seconds on the live state file; baseline 0.0459s; target ≤ 0.020s; guardrail health 200, integrity_ok true, same enabled ids
- **change** — mtime+size parse cache in `load_state` / `save_state`; each load still runs `_migrate_state` on a detached copy
- **evidence** — pass. Pi load2 **0.0459s → 0.0173s**. Caller mutation did not stick. Source interval_s equal across loads. tests 84/84
- **results** — `attempts/load-efficiency/state-parse-cache-2026-11-27-load.md` section Results
- **documents** — `attempts/load-efficiency/state-parse-cache-2026-11-27-load.md`

- `2026-11-27T06:41-05:00` **closed** `cursor:load` node `state-parse-cache-2026-11-27-load` evidence `pass`
- `2026-11-27T06:41-05:00` **open** `cursor:load` node `gc-gen0-trim-2026-11-27-load` parent `state-parse-cache-2026-11-27-load` files: `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`

## gc-gen0-trim-2026-11-27-load

- **status** — closed
- **owner** — cursor:load
- **files** — `scripts/continuous_poll.py`, `scripts/test_continuous_poll.py`
- **parent** — state-parse-cache-2026-11-27-load
- **type** — change
- **intent** — Free just-dropped scrape stdout without a full heap collection.
- **hypothesis** — If `release_child_output_heap` calls `gc.collect(0)` instead of `gc.collect()`, an 18s GIL record that overlaps the end of an ATS batch shows that function at ≤ 4 samples and ≤ 10% (baseline 15/45, 33.3%), and enabled source ids stay the same.
- **metric** — GIL samples in `release_child_output_heap`; baseline 15/45 (33.3%); target ≤ 4 and ≤ 10%; guardrail health 200, integrity_ok true, same enabled ids, Chromium pid unchanged
- **change** — `gc.collect()` → `gc.collect(0)` in `release_child_output_heap`; `malloc_trim` kept
- **evidence** — pass. Post-restart 18s GIL record: `release_child_output_heap` **0/88 (0%)** while the log added 4 `ats_batch` lines (baseline 15/45, 33.3%). Enabled ids 26/26. Chromium pid 70285 still up. health 200, integrity_ok true. tests 85/85
- **results** — `attempts/load-efficiency/gc-gen0-trim-2026-11-27-load.md` section Results
- **documents** — `attempts/load-efficiency/gc-gen0-trim-2026-11-27-load.md`

- `2026-11-27T06:44-05:00` **closed** `cursor:load` node `gc-gen0-trim-2026-11-27-load` evidence `pass`

- `2026-11-27T06:50-05:00` **open** `cursor:load2` node `measure-post-gc-2026-11-27-load2` parent `gc-gen0-trim-2026-11-27-load` files: `none`

## measure-post-gc-2026-11-27-load2

- **status** — closed
- **owner** — cursor:load2
- **files** — none
- **parent** — gc-gen0-trim-2026-11-27-load
- **type** — measure
- **intent** — Name the hottest job-hunter CPU or RAM path after the poll-state parse cache and gen-0 GC trim.
- **hypothesis** — A read-only GIL sample of the poll process, plus a CPU-tick sample of poll, scrape, and web, names one function inside the owned scripts that is still pure overhead.
- **metric** — top GIL leaf share on the poll process over 15s, and the top CPU-tick process among poll, scrape_ats, and web; baseline this node; target both recorded and one named coverage-neutral cut, or an explicit stop; guardrail health 200, integrity_ok true, 26 enabled ids, no product edit
- **change** — none
- **evidence** — pass. `_scratch_from_state` 14/72 (19.4%), replay p50 0.0062s on 4012 units. health 200, 26 sources.
- **results** — `attempts/load-efficiency/measure-post-gc-2026-11-27-load2.md` section Results
- **documents** — `attempts/load-efficiency/measure-post-gc-2026-11-27-load2.md`


- `2026-11-27T06:55-05:00` **closed** `cursor:load2` node `measure-post-gc-2026-11-27-load2` evidence `pass`
- `2026-11-27T06:55-05:00` **open** `cursor:load2` node `share-snapshot-units-2026-11-27-load2` parent `measure-post-gc-2026-11-27-load2` files: `scripts/continuous_poll.py`

## share-snapshot-units-2026-11-27-load2

- **status** — closed
- **owner** — cursor:load2
- **files** — `scripts/continuous_poll.py`
- **parent** — measure-post-gc-2026-11-27-load2
- **type** — change
- **intent** — Stop copying every ATS unit dict on the family-tick snapshot.
- **hypothesis** — If `_load_snapshot` reuses the already-detached units map, a 30-call replay of the share path drops p50 from 0.0062s to ≤ 0.0015s and selected family ids stay equal.
- **metric** — p50 seconds of 30 calls on the live 4012-unit state; baseline 0.0062s; target ≤ 0.0015s and equal selected ids; guardrail 26 enabled ids, same interval_s, health 200, wakes 15/15/30/60
- **change** — `_load_snapshot` reuses the detached units map (`share_units=True`); default `_scratch_from_state` still copies
- **evidence** — pass. Replay p50 **0.0062s → 0.000011s**. Due sets equal (now and now+3d, ATS 48/deferred 2817). GIL leaf **14/72 → 0/415**. 26 ids and interval_s unchanged. wakes 15/15/30/60. health 200, integrity_ok true. tests 85/85
- **results** — `attempts/load-efficiency/share-snapshot-units-2026-11-27-load2.md` section Results
- **documents** — `attempts/load-efficiency/share-snapshot-units-2026-11-27-load2.md`

- `2026-11-27T07:00-05:00` **closed** `cursor:load2` node `share-snapshot-units-2026-11-27-load2` evidence `pass`
- `2026-11-27T07:15-05:00` **open** `cursor:load3` node `measure-outside-poll-2026-11-27-load3` parent `share-snapshot-units-2026-11-27-load2` files: `none`
- `2026-11-27T07:24-05:00` **closed** `cursor:load3` node `measure-outside-poll-2026-11-27-load3` evidence `pass`

## measure-outside-poll-2026-11-27-load3

- **status** — closed
- **owner** — cursor:load3
- **files** — none
- **parent** — share-snapshot-units-2026-11-27-load2
- **type** — measure
- **intent** — Name the hottest owned CPU path outside the poll loop.
- **hypothesis** — A read-only GIL sample names one owned function with a wall time, or the hot path is outside those files.
- **metric** — GIL leaf share and full-store `_fingerprint` seconds; baseline this node; target both recorded; guardrail health 200, no product edit
- **change** — none
- **evidence** — pass. `apply_rmw_diff` → `_fingerprint` 74/132 poll samples. Stdlib fingerprint **2.081s** on 39577 jobs. health 200, integrity_ok true
- **results** — `attempts/load-efficiency/measure-outside-poll-2026-11-27-load3.md` section Results
- **documents** — `attempts/load-efficiency/measure-outside-poll-2026-11-27-load3.md`

- `2026-11-27T07:24-05:00` **open** `cursor:load3` node `fingerprint-orjson-2026-11-27-load3` parent `measure-outside-poll-2026-11-27-load3` files: `scripts/jobs_db.py`, `scripts/test_jobs_db.py`, `requirements.txt`

## fingerprint-orjson-2026-11-27-load3

- **status** — closed
- **owner** — cursor:load3
- **files** — `scripts/jobs_db.py`, `scripts/test_jobs_db.py`, `requirements.txt`
- **parent** — measure-outside-poll-2026-11-27-load3
- **type** — change
- **intent** — Same canonical job fingerprint in less wall time.
- **hypothesis** — If `_fingerprint` uses orjson sort-keys and falls back to stdlib, full-store time drops from 2.081s to ≤ 0.60s with mismatch 0.
- **metric** — full-store `_fingerprint` seconds and mismatch vs stdlib canonical JSON; baseline 2.081s; target ≤ 0.60s and mismatch 0; guardrail health 200, integrity_ok true, jobs not down
- **change** — `_fingerprint` uses orjson sort-keys; stdlib fallback on encode errors
- **evidence** — pass. 2.081s → 0.594s (repeat 0.506s), mismatch 0, jobs 39577, health 200, integrity_ok true, tests 18/18
- **results** — `attempts/load-efficiency/fingerprint-orjson-2026-11-27-load3.md` section Results
- **documents** — `attempts/load-efficiency/fingerprint-orjson-2026-11-27-load3.md`

- `2026-11-27T07:28-05:00` **closed** `cursor:load3` node `fingerprint-orjson-2026-11-27-load3` evidence `pass`
- `2026-11-27T07:38-05:00` **open** `cursor:load4` node `measure-identity-wall-2026-11-27-load4` parent `fingerprint-orjson-2026-11-27-load3` files: `none`

## measure-identity-wall-2026-11-27-load4

- **status** — closed
- **owner** — cursor:load4
- **files** — none
- **parent** — fingerprint-orjson-2026-11-27-load3
- **type** — measure
- **intent** — Name the next merge/identity CPU cost after orjson fingerprint, or stop.
- **hypothesis** — One of `ats_org_key` or `posting_key` over every live job is ≥ 0.60s, or both are under that and the branch stops.
- **metric** — wall seconds of one `ats_org_key` pass and one `posting_key` pass; baseline this node (fingerprint already 0.594s); target both recorded and a cut only if one pass ≥ 0.60s; guardrail health 200, integrity_ok true, no product edit
- **change** — none
- **evidence** — pass. full-store `ats_org_key` 2.447s, `posting_key` 0.171s; active repost scan 0.681s on 13112 jobs
- **results** — `attempts/load-efficiency/measure-identity-wall-2026-11-27-load4.md` section Results
- **documents** — `attempts/load-efficiency/measure-identity-wall-2026-11-27-load4.md`

- `2026-11-27T07:48-05:00` **closed** `cursor:load4` node `measure-identity-wall-2026-11-27-load4` evidence `pass`
- `2026-11-27T07:48-05:00` **open** `cursor:load4` node `cache-ats-org-key-2026-11-27-load4` parent `measure-identity-wall-2026-11-27-load4` files: `scripts/posting_identity.py`, `scripts/test_duplicate_identity.py`

## cache-ats-org-key-2026-11-27-load4

- **status** — closed
- **owner** — cursor:load4
- **files** — `scripts/posting_identity.py`, `scripts/test_duplicate_identity.py`
- **parent** — measure-identity-wall-2026-11-27-load4
- **type** — change
- **intent** — Repeat employer-org lookups skip URL parsing when the URL and company fields are unchanged.
- **hypothesis** — If `ats_org_key` memoizes by the fields it reads, a second pass over active jobs drops from 0.681s to ≤ 0.15s and the memoized org mismatches the uncached org on 0 jobs.
- **metric** — second-pass wall seconds of `ats_org_key` on active jobs, and mismatch count versus `_ats_org_key_uncached`; baseline 0.681s; target ≤ 0.15s and mismatch 0; guardrail health 200, integrity_ok true, jobs not down, poll running
- **change** — `ats_org_key` memoizes by URL fields, company, and a description digest
- **evidence** — pass. warm active pass 0.681s → 0.070s, mismatch 0 on 39588 jobs, health 200, integrity_ok true, jobs 39588, tests 51
- **results** — `attempts/load-efficiency/cache-ats-org-key-2026-11-27-load4.md` section Results
- **documents** — `attempts/load-efficiency/cache-ats-org-key-2026-11-27-load4.md`

- `2026-11-27T07:55-05:00` **closed** `cursor:load4` node `cache-ats-org-key-2026-11-27-load4` evidence `pass`

