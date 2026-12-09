# workable-cold-interval-2026-11-24-poll

- **owner** — cursor:composer-poll-sub
- **status** — closed
- **parent** — measure-all-sources-2026-11-24-poll
- **type** — measure
- **files** — none
- **since** — 2026-11-24T11:52-05:00

## Intent

Confirm Workable ~198m source staleness is queue/scheduling (not hung `scrape_ats` or dual poll) and estimate time to next successful tick.

## Hypothesis

If the sole Workable board is COLD 4h and not in `_due_ats_units`, then `last_ok` stays ~200m while source rollup looks due; no scrape child should run until unit interval elapses, without coverage loss or dual-start.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — workable_source_last_ok_age_min; workable_in_ats_due_batch; scrape_ats_child_count; continuous_poll_count
- **baseline** — ~198m stale; due=True at source rollup; no circuit (this node)
- **target** — Single `continuous_poll.py`; no hung `scrape_ats.py` >30m; either successful tick within watch window OR documented unit_due_in_min <60 with pass on scheduling explanation
- **guardrail** — No poll restart/start; no coverage disable; health 200; never-submit / no autofill
- **repeat** — SSH Pi: read `logs/continuous_poll_state.json`, `ps` scrape/continuous_poll, `cp._due_ats_units`

## Change

none

## Evidence

Verdict: **pass**. workable last_ok_age_min 200.9 → unchanged over 90s watch; unit_due_in_min ~39.1; workable not in 64-slot due batch; one `continuous_poll.py` PID; zero `scrape_ats.py` children. Guardrail: held.

## Results (immutable)

**Time:** 2026-11-24T16:54Z (Pi prod `/home/yoges/job-hunter-staging`)

```
workable source last_ok_at: 2026-11-24T13:33:13.331371+00:00
workable source last_ok_age_min: 200.9
circuit_open_until: None, consecutive_failed: 0, interval_s (source): 3600
```

**Sole poll unit:** `workable:applied-physics-1` — tier COLD, `interval_s` 14400, same last_ok as source. `build_ats_units` / `load_poll_ats_slugs` workable count: **1**.

**Scheduling:** `_due_ats_units(..., limit=64)` → 64 VIP/coverage units due, **0 workable** in batch; deferred count ~1084. Source rollup stale (>1h) but unit not interval-due until ~17:33Z (**~39 min** from measure).

**Processes:** one `continuous_poll.py` (PID 369397 after post-builtin recycle); **no** `scrape_ats.py` child during 90s watch — not blocked on hung batch.

**Other ATS rollups** (greenhouse, lever, builtin, …) last_ok **3–9m** — batch healthy; Workable omission explained by unit interval, not starvation.

**Health:** `GET /api/health` ok; poll `running: true`, `open_circuits: []`.

## Addendum