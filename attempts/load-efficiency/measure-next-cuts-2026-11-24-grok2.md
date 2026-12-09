# measure-next-cuts-2026-11-24-grok2

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — stamp-counts-invalidate-2026-11-24-grok
- **type** — measure
- **files** — none
- **since** — 2026-11-24T07:16-05:00

## Intent

Name two or three lossless cuts that are not URL-key derive, root listing leftovers, or the stamp-count cache.

## Hypothesis

If a read-only Pi sample records disk piles, process RSS, and the slowest recent poll lines, then at least two numbers name a cut outside those closed nodes.

Belief this fork changes: n/a — root of the next wave. The prior side wave already closed root prune and stamp counts.

## Metric

- **name** — poll-listing files older than 2d and their bytes, largest data files, poll and worker RSS, and the three slowest recent poll log lines
- **baseline** — this node is the baseline
- **target** — all four recorded, plus two named bottlenecks that are not URL-key derive, root leftovers, or stamp counts
- **guardrail** — health 200, no product edit, no recycle, no autofill
- **repeat** — SSH read-only block in Results

## Change

none

## Evidence

pass. Four numbers recorded. Two cuts are outside the closed nodes: each ATS due-check stats the hot allowlist 2222 times (0.126s of a 0.439s check), and `poll_tz` builds a ZoneInfo 4230 times (0.023s). A third, `load_coverage_pool_slugs`, re-hashes the cold pool on every check.

Verdict: pass. old poll listings 0 bytes, largest dead DB copies 467116032 bytes each, poll RSS 262968 KB, slowest lines url-keys scan 12.82s (not taken), scout tick 343254 ms, ATS due-check 0.439s. Guardrail: held.

## Results (immutable)

Read-only SSH `yoges@100.126.51.72` at 2026-11-24T12:16Z–12:33Z, cwd `/home/yoges/job-hunter-staging`. No recycle, no product edit, no autofill.

```text
health_s 0.013531 code 200 status ok degraded []
jobs 37375 db 279908352 wal 0
poll rss 262968 KB lifetime cpu 45.7%  (5s sample later 9.2%)
web rss 320104 KB  (5s sample 0.0%)
worker rss 98132 KB  (5s sample 4.0%)
listings/poll young 8908 bytes 708809384 old 0
root listings old 0
logs 89M  resumes 931M (82995 dirs, scan 0.54s)
unreferenced db copies:
  jobs.db.corrupt-20261123T151355Z 467116032
  jobs.db.bak-repair-20261123T151309Z 467116032
  jobs.db.bak-native-20260904 78196736 x2
  jobs.db.pre-native-20260904 56557568
state json 1333199 (units 2792) dumps 0.017s  unchanged across 12s
skip-url load 280621 keys in 0.215s
unresolved count 830 in 0.235s
```

Poll metrics tick wall (current jsonl): ATS n=191 sum 2526.8s p50 5911ms; scouts n=4 sum 740.6s with two LinkedIn runs at 333472ms and 343254ms and relevant_new 0 on the tick but non-zero listing_new per term; feeds n=24 sum 121.1s p50 3937ms. HTTP status in that file: 304 × 5855, 200 × 710.

cProfile of `_due_ats_units` on `/tmp/jh-state-freeze.json` at fixed now 2026-11-24T12:30Z (quiet): cumulative 0.439s, `_hot_pairs` 2222 calls / 0.126s, `which_floor_anchor` 1410 / 0.070s, `poll_tz` 4230 / 0.023s. Same freeze at 2026-11-24T18:00Z selected 64 boards, deferred 2290, id sha256 `ba12b3fd405810c3a219955840750277c24101875e5bbc1aa6ae0b77ffcd9ef7`.

Indeed listing `2026-11-24-indeed-poll.json` is 7799242 bytes / 1060 rows; title-only relevance drops 46 rows that the description still marks relevant. Descriptions stay.

Not taken: URL-key derive (live reuse already logged). Worker `600 seconds` backfill lines and missing Playwright browsers are earlier in `jobhunter-worker.log` than the last `listening` line; the running worker (pid 326160, started 11:26Z) has `backfill_subprocess_timeout_s(5) == 180` and has not logged a new 600s timeout. `/usr/bin/chromium` resolves. Dead DB copies are unreferenced but are recovery files, not a CPU cut.

Named next cuts: stat the hot allowlist once per due-check, cache `poll_tz`, cache the coverage-pool ranking for the same day bucket.

## Addendum
