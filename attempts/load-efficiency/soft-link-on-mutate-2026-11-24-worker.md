# soft-link-on-mutate-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — change
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **since** — 2026-11-24T13:14-05:00

## Intent

Skip full-store `soft_link_exact_title_peers` on warm empty ingests when no peer-link inputs changed.

## Hypothesis

If `_ingest_prepared` skips `soft_link_exact_title_peers` when added, upgraded, and dropped are all zero and no job's company, title, or status changed, then warm empty ingest `soft_link_exact_title_peers` cumulative drops from ≥0.40s to 0s without breaking peer links on mutate paths.

## Metric

- **name** — Pi cProfile `soft_link_exact_title_peers` cum on warm empty `run_ingest_qualified`
- **baseline** — pre-change floor ≥0.40s (reject if under)
- **target** — 0s after skip; fixture peer links match full recompute
- **guardrail** — no autofill; no `dedup_jobs.py` edit; no `blocked_urls.py`; mutate paths still full walk
- **repeat** — Pi cProfile script; `scripts/test_write_discovered_slim.py`

## Change

`_ingest_prepared`: `run_soft_link` flag; skip `soft_link_exact_title_peers` unless add/upgrade/drop or company/title/status mutation. Tests for noop skip and peer parity on add.

## Evidence

Verdict: **pass**. Pre-change floor **0.469s** cum (≥0.40s). Post-change **0** calls / **0.0s** cum. Pi tests 4/4. Health **ok**. Warm empty wall **0.443s** (was **2.729s** profiled warm).

## Results (immutable)

**Floor (pre-patch, Pi prod, no code change yet):**

```
cold_wall 13.362
warm_wall 2.729
soft_link_cum 0.469
```

**Post-patch (after rsync + restart):**

```
warm_wall 0.443
soft_link_ncalls 0
soft_link_cum 0.0
```

**Mac tests:** `.venv/bin/python3 -m unittest scripts.test_write_discovered_slim` — 4/4 ok.

**Pi tests:** same — 4/4 ok.

**Deploy:** rsync `write_discovered_jobs.py`, `test_write_discovered_slim.py`; `systemctl --user restart jobhunter-prod`; health `ok: true`.

## Addendum