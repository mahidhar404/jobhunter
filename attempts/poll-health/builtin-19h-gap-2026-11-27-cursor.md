# builtin-19h-gap-2026-11-27-cursor

- **owner** — cursor:poll-sub2
- **status** — closed
- **parent** — full-audit-2026-11-25-cursor
- **type** — measure (root cause found; repair fork)
- **files** — none
- **since** — 2026-11-27T08:06-05:00

## Intent

Find why Built In jobs in UI lag ~19h and whether any enabled poll source is silently failing.

## Hypothesis

If Built In poll heartbeats are OK but merge/parse yields 0 relevant_new, then DB `created_at` max for builtin will be ~19h old while poll state `last_ok_at` is fresh; otherwise circuit/scrape failure explains the gap.

## Metric

- **name** — builtin_max_created_age_h; stale_enabled_no_circuit count; per-source DB inflow 24h
- **baseline** — this node is the baseline
- **target** — root cause named with raw_count vs relevant_new; stale_enabled_no_circuit 0 or each explained
- **guardrail** — no dashboard edits; no PII reads; no jobs.json hand-edit
- **repeat** — SSH Pi: sqlite on jobs.db + jq on continuous_poll_state.json + tail poll log

## Change

none

## Evidence

Verdict: **pass**. Root cause: corrupt `jobs.db` (tree 45893 page 49668), not Built In scraper. builtin max_ca 19.19h → scrape 175 listings/tick with merge_ok=false.

## Results (immutable)

**2026-11-27 ~08:06Z Pi read-only**

- `jobs.db` integrity: `Tree 45893 page 49668: btreeInitPage() returns error code 11`
- Builtin DB: max `created_at` **2026-11-26T12:55:06Z** (age **~19.2h**); n24=16 before repair
- Poll state `builtin`: `last_ok_at` **2026-11-27T07:54:51Z**, `circuit_open_until` null, `consecutive_failed` 0, outcome `changed`
- Latest poll file `2026-11-27-builtin-poll.json`: **175** listings (1.28MB)
- `poll_metrics` @ 07:55Z: `listing_count` **175**, probe `relevant_new` **0**, `merge_ok` **false**
- `jobhunter-poll.log`: **425** lines with `database disk image is malformed`; merge writer fails on **all** sources during outage (~since last good batch ~12:55Z Nov 26)
- `load_merge_slim_jobs()` raises malformed (ORDER BY created_at hits bad btree)

**Conclusion:** Built In scraper healthy; **DB merge path broken** → zero inserts despite hourly scrapes. Holiday low posting volume not the cause.

## Addendum