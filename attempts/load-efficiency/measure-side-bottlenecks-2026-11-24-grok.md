# measure-side-bottlenecks-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — open
- **parent** — measure-url-reuse-next-2026-11-24-grok
- **type** — measure
- **files** — none
- **since** — 2026-11-24T06:55-05:00

## Intent

Name two or three lossless bottlenecks outside URL-key derive: logs, leftover listings, worker, web latency, or empty gaps.

## Hypothesis

If a read-only Pi sample records log bytes, listing age, worker queue, and a few HTTP timings, then at least two of those numbers identify a cut that does not touch URL-key caching.

Belief this fork changes: n/a — root of a new branch. The URL-hash reuse node stays partial; this measure does not change that cache.

## Metric

- **name** — log directory bytes, poll-listing files older than 2d, worker RSS and queue counts, `/api/health` and one search timing
- **baseline** — this node is the baseline
- **target** — all four recorded, plus a named bottleneck that is not URL-key derive
- **guardrail** — health 200, no product edit, no recycle, no autofill
- **repeat** — SSH read-only block in Results (du, find counts, ps, curl timings, sqlite queue counts)

## Change

none

## Evidence

pass. Four numbers recorded. Two bottlenecks are not URL-key derive: 913177545 bytes of listing files older than 2 days sit outside `listings/poll`, and a warm `/api/jobs` at revision 2446 served counts all 0 while SQL open was 10634.

Verdict: pass. log dir 88MB, root leftovers 913177545 bytes / 915 files, worker RSS 109856KB with queue pending 2 / running 1, warm stamp 0.006–0.012s (target was to record them). Guardrail: held.

## Results (immutable)

Read-only SSH `yoges@100.126.51.72` at 2026-11-24T11:56Z, cwd `/home/yoges/job-hunter-staging`. No recycle, no product edit, no autofill.

```text
health_s 0.017190 code 200
status=ok degraded_reasons=[]
stamp first s 0.911432 code 200 bytes 103294
stamp warm try1-4 s 0.006873 0.009222 0.007816 0.012293
search analyst limit=400 s 0.053233 code 200
jobs 37355  db_bytes 279863296  wal_bytes 0  sql count s 0.003
queue [('done', 1249), ('error', 167), ('pending', 2), ('running', 1)]
worker rss 109856 KB cpu 5.9%   poll rss later 294152 KB cpu 50.8%
logs 88M   poll_metrics live 5167243 plus six ~10MB rotations
listings walk: files 9812 old 915 young 8897
root_nonpoll (915 files, 915 old, 0 young, bytes_old 913177545, newest_age_s 5383121)
poll (8905 files, 4 old, 8901 young, bytes_old 34646, bytes_young 707946003)
df 12G used / 114G (11%)
```

`/api/jobs` at revision 2446, four cache hits, `counts` all 0 and `total` 81. SQL `count_jobs_by_queue` 0.357s later: open 10634, ready 0, stuck 0, progress 0, applied 57, deleted 24986. A later miss at revision 2449 served those counts; warm follow-up 0.006s. The zero body is the cached page from before the background count, held until revision moves.

Poll log is still pruning 1–16 files under `listings/poll` only. Root dumps are 62–122 days old (`2026-07-29` through `2026-09`).

Not taken as bottlenecks: worker `no such table: meta` errors are 36 rows from 2026-11-23 only. Enrich "Search did not find a company/ATS apply URL" is 120 historical misses, newest 2026-11-24T11:49Z, not a stuck runner (running row started 11:59Z). Poll state body hash changed across 76s (1333251 → 1333244 bytes), so a same-bytes skip would not fire. No `url-keys reused` line was required or opened.

Named next cuts: root listing prune, then stamp-count cache invalidate. Stop URL-key work.

## Addendum
