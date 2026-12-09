# poll-freshness-recheck-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — measure-all-sources-2026-11-24-poll
- **type** — measure
- **files** — none
- **since** — 2026-11-24T13:22-05:00

## Intent

Re-verify enabled poll source freshness on Pi after LEAD_QUEUE merge cuts closed; open a fix node only if a source is stale without circuit/COLD explanation.

## Hypothesis

If read-only inspection at 18:21Z shows every enabled source within 2.5× its interval and builtin has no false circuit, no poll-health fix node is warranted.

## Metric

- **name** — stale_enabled_no_circuit count
- **baseline** — prior measure: builtin false 6h circuit (fixed); workable COLD ~4h
- **target** — 0 stale enabled sources without `circuit_open_until`; health ok=True
- **guardrail** — no autofill; no product edit unless stale count > 0
- **repeat** — SSH Pi `scripts/` one-liner with `enabled_poll_sources()` + `continuous_poll_state.json`

## Change

none

## Evidence

Verdict: **pass**. stale_enabled_no_circuit **0** (target 0). builtin ok_age **32.9m**, circuit **null**, last_ok 17:48Z. worst on-map ages: remotive 48.6m / int 3600s (under 2.5× threshold). health **ok=True**; poll PID 387059 alive.

Guardrail: held (read-only).

## Results (immutable)

2026-11-24T18:21Z SSH `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging/scripts`.

```
curl http://127.0.0.1:8788/api/health → ok=true, poll alive pid=387059
enabled_count=23; builtin circuit_open_until=null; consecutive_failed=0
STALE_NO_CIRCUIT []
```

Representative enabled ages (minutes): builtin 32.9, workable 47.5, indeed 34.9, linkedin 5.8, greenhouse/ashby/lever ~0.7 (recent ATS batch).

LEAD_QUEUE revision 13:11: `blocked-doc-mtime` and `soft-link-on-mutate` both closed pass; no new cuts to claim (exclude list-without-full-hydrate per user).

Pi deploy: `blocked_urls.py` and `write_discovered_jobs.py` md5 match Mac (7e8ed55…, 3a3952f…).

Warm empty merge observation: `jobhunter-poll.log` `[18:08:31] done (total 1.54s) relevant_new=0` (post-patch observation; live qualify paths still 9–13s when URL scan runs).

## Addendum