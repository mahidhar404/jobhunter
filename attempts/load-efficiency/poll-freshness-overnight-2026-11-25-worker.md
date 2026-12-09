# poll-freshness-overnight-2026-11-25-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — post-slim-hot-ingest-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-25T03:33-05:00

## Intent

Re-verify Pi poll source freshness after LEAD_QUEUE drain (all merge cuts closed) and ~14h soak.

## Hypothesis

If enabled sources are within 2.5× interval and builtin has no false circuit, no poll-health product edit is needed.

## Metric

- **name** — stale_enabled_no_circuit count
- **baseline** — prior quiet recheck **0** @ 14:35Z 2026-11-24
- **target** — **0**; health ok=True; enabled **23**
- **guardrail** — no autofill; no product edit
- **repeat** — SSH Pi `enabled_poll_sources()` + `continuous_poll_state.json`

## Change

none

## Evidence

Verdict: **pass**. stale_enabled_no_circuit **0**. enabled **23**; builtin last_ok **07:49:41Z**, circuit **None**. Health **200**, poll pid **404215** alive (~13h uptime). Mac=Pi md5 parity on `dedup_listings.py`, `write_discovered_jobs.py`, `jobs_db.py`.

## Results (immutable)

2026-11-25T08:33Z SSH `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`.

```
GET /api/health → ok=true poll pid=404215 worker queue pending=0 running=1
enabled_count=23; builtin last_ok=2026-11-25T07:49:41.942555+00:00 circuit=None
stale_enabled_no_circuit=0
STALE_NO_CIRCUIT []
worst ratios (under 2.5×): workable 166.5m/7200s=1.39; remoteok 58.6m/3600s=0.98; builtin 44.0m/3600s=0.73
```

Deploy this session: **none**.