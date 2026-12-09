# backfill-report-timeout-2026-11-24

Branched from `health-audit-post-migration-2026-11-24` (JD backfill DEGRADED finding).

## Intent

Make JD backfill batches always rewrite `logs/missing_jd_backfill_report.json` and finish within a realistic wall so the worker does not block enrich for 600s.

## Hypothesis

600s subprocess timeout + missing `finally` report write + `http_should_retry` NameError caused silent degradation; capped timeout (~180s) and per-batch reporting would restore observability and throughput.

## Change

- `scripts/backfill_missing_jds.py`: `write_missing_jd_backfill_report`, incremental `running` writes, `write_backfill_worker_outcome`, `backfill_subprocess_timeout_s()`
- `jobhunter/tasks.py`: bounded timeout; report on `TimeoutExpired` / non-zero exit
- `jobhunter/runtime.py`: queue `backfill` wait **600 → 200s**
- `scripts/scrape_ats.py`: import `http_should_retry` from `poll_backoff`
- Tests: `scripts/test_backfill_missing_jds.py` BackfillReportTests

Deployed to Pi; `jobhunter-prod` restart.

## Evidence

pass on live Pi batch after fix.

## Results (immutable)

Before (health audit cc695d21):

- Report `finished_at` **2026-11-23T21:29:03Z**, 5/5 filled, **remaining ~2538–2566**
- Worker logs: repeated **600s** timeouts on `--limit 5`
- Batches could exit without rewriting report (`http_should_retry` NameError on Workday 403)

After (agent 98c22dca, 2026-11-24 ~04:52 ET):

```json
{
  "finished_at": "2026-11-24T09:52:29Z",
  "attempted": 5,
  "jobs_done": 5,
  "filled": 3,
  "failed": 1,
  "remaining_total": 2563,
  "batch_status": "ok"
}
```

- Batch wall time **~28s** (not 600s)
- `backfill_subprocess_timeout_s(5)` → **180.0** on Pi
- Worker enrich deferral (pending queue empty first) already on prod — verified, not newly shipped in this node

Parent chat summary: **3 filled / 1 failed** live batch.

## Documents

This file is the full record for the node.