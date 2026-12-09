# noop-ingest-skip-txn-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — soft-link-on-mutate-2026-11-24-worker
- **type** — reject
- **files** — none (no product edit)
- **since** — 2026-11-24T13:28-05:00

## Intent

Skip slim store acquire, id walks, and empty `apply_merge_writes` transaction on warm ingests that prepared zero listings.

## Hypothesis

If `run_ingest_qualified` returns before `_acquire_slim_merge_store` and `_flush_slim_merge` when `preps` is empty and in-process resident revision still matches `jobs_db.get_revision()`, warm empty wall drops from **0.443s** to ≤**0.12s** and `apply_merge_writes` is not called.

## Metric

- **name** — Pi warm `run_ingest_qualified([])` wall; `apply_merge_writes` call count on empty warm ingest
- **baseline** — pre-change floor ≥**0.40s**
- **target** — ≤**0.12s** warm; `apply_merge_writes` **0** on empty warm
- **guardrail** — no autofill; no `jobs_db.py` edit
- **repeat** — Pi perf bench in `/home/yoges/job-hunter-staging/scripts`

## Change

none — pre-change warm wall under floor; graph stops without patch.

## Evidence

Verdict: **reject**. Pre-change warm empty wall **0.1748s** (repeat **0.1819s**) is below floor **≥0.40s** (stale LEAD_QUEUE figure **0.443s** was post-`soft-link-on-mutate`; `blocked-doc-mtime` + warm blocked caches lowered live warm empty before this node opened). `apply_merge_writes` still **1** on warm empty (txn tax remains but metric gate failed). No rsync.

## Results (immutable)

**Claim:** `2026-11-24T13:28-05:00` open; `2026-11-24T13:30-05:00` closed reject. Sibling `url-generation-stamp-2026-11-24-worker` untouched.

**Pi pre-patch floor** (`JOBS_STORE=sqlite`, same process: clear resident → cold `run_ingest_qualified([])` → warm `run_ingest_qualified([])`):

| Run | cold wall | warm wall | `apply_merge_writes` (warm) |
|-----|-----------|-----------|-----------------------------|
| 1 | 13.6533s | 0.1819s | 1 |
| 2 | 10.3321s (ingest1) | 0.1748s | 1 |

**Deploy:** none

**Before/after product:** unchanged

## Addendum

Warm empty **0.175s** is already above target **0.12s** but below **reject floor 0.40s**. Re-open only if lead lowers the floor or re-baselines after a regression above **0.40s**.