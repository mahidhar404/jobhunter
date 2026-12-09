# poll-freshness-quiet-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — poll-freshness-recheck-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T14:35-05:00

## Intent

LEAD_QUEUE quiet after lead refill (`store-url-set-on-rev-drift` + `post-slim-hot-ingest` closed pass): confirm poll sources fresh without opening a fix cut.

## Hypothesis

Post-14:32 queue, every enabled source stays within 2.5× interval and builtin has no false circuit; no poll-health product edit.

## Metric

- **name** — stale_enabled_no_circuit count
- **baseline** — prior worker recheck **0** @ 18:21Z
- **target** — **0**; health ok=True
- **guardrail** — no autofill; no product edit
- **repeat** — SSH Pi `continuous_poll` + `logs/continuous_poll_state.json`

## Change

none

## Evidence

Verdict: **pass**. stale_enabled_no_circuit **0**. enabled **23**; builtin ok_age **43.4m**, circuit **null**. health **ok=True** (poll pid **404215**). `dedup_listings.py` md5 Mac=Pi **d19c686…** (store-url-set deploy already live). No rsync.

## Results (immutable)

**Claim:** `2026-11-24T14:35-05:00` **open** → **closed** `cursor:worker`

LEAD_QUEUE rev **14:32**: no NEW open cut (exclude `list-without-full-hydrate`). Quiet branch only.

```
curl http://127.0.0.1:8788/api/health → ok=true roles poll alive pid=404215
enabled_count=23; builtin circuit=null; stale_enabled_no_circuit=0
STALE_NO_CIRCUIT []
worst ratios (under 2.5×): workable 118.0m/3600s=1.97; remotive 59.0m
```

Deploy this session: **none** (prior `store-url-set-on-rev-drift` already on Pi).

- `2026-11-24T14:35-05:00` **closed** `cursor:worker` node `poll-freshness-quiet-2026-11-24-worker` evidence `pass`

## Addendum