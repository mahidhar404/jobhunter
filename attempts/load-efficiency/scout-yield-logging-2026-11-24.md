# scout-yield-logging-2026-11-24

Branched from `inproc-merge-10-2026-11-24`. Agent **657f2af3** continuation — graph-first from this point.

## Intent

Add scout **yield logging** (foundation for brainstorm #11) without changing term rotation yet; continue listing prune progress check and one more lossless win if found.

## Hypothesis

Per-term yield counters in poll logs/metrics will make #11 safe later; logging-only change does not alter which terms run today.

## Change

Mac repo → Pi rsync; `jobhunter-prod` restart 2026-11-24 ~11:03 UTC.

- `scripts/scout_yield.py` — sidecar path + `emit_scout_yield_metrics` (`type=yield`, `yield_kind=scout_term|scout_run`).
- `scripts/scout.py` — per-term `listing_new`, `skipped_known`, `jobspy_rows`, `soft_fails`; writes `{listing}.scout_yield.json`.
- `scripts/continuous_poll.py` — emit metrics after every scout source tick (rotation unchanged).
- `scripts/test_scout_yield.py` — sidecar + emit unit test (Pi OK).

## Graph-first rule (657f2af3)

EVERY further change on this wave:

1. Read `attempts/load-efficiency.md`
2. Add or extend node **intent + hypothesis** before code
3. Create/update `attempts/load-efficiency/<node-slug>.md`
4. After work: append immutable **Results** only; evidence pass/fail/partial with measured numbers

## Evidence

partial. Code deploy + unittest pass; live `scout_term` JSONL lines await next Indeed/LinkedIn due tick (~1h). Prune/health measured same session.

## Results (immutable)

2026-11-24 ~06:03 ET (post-restart):

- Deploy: `scripts.test_scout_yield` OK on Pi; `jobhunter-prod` health **200**, `NRestarts=0`, web/poll/worker **alive**.
- Listing prune (#9) draining: **8,905** files older than 2d / **17,797** total (down from ~209k+ backlog at #10 handoff; batches still running when idle).
- Index lag: `jobs` **37,346** = `job_search` **37,346** → **0** (`data/jobs.db`).
- Scout yield sidecars/metrics: **0** immediately after restart (expected until next scout scrape).

Graph catch-up: prior work (top-5, 6–9, #10, skip-urls, health, backfill) backfilled as sibling nodes same session.

## Documents

This file is the full record for the node.