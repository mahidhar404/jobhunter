# merge-slim-resident-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-batch-post-patches-2026-11-24-worker
- **type** — change
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **since** — 2026-11-24T13:00-05:00

## Intent

Keep merge slim rows and the in-process identity index resident across back-to-back qualified ingests in the poll merge writer.

## Hypothesis

If `run_ingest_qualified` reuses slim jobs and `_JobIdentityIndex` when `jobs_db.get_revision()` still equals the revision stored at the last flush in this process, the second back-to-back ingest's `done (total …)` drops from 17.5s to ≤2.0s, and a fixture with one new listing and one duplicate returns the same added and skipped ids as a cold `load_merge_slim_jobs`.

## Metric

- **name** — second ingest `done (total Xs)` on Pi poll; fixture added/skipped parity
- **baseline** — 17.56s (17:51:10Z) and 17.73s (17:52:57Z)
- **target** — ≤2.0s second ingest; cold/warm same stats; health 200
- **guardrail** — no autofill; revision mismatch reloads from SQLite; first-wins identity order; duplicate check unchanged
- **repeat** — `scripts/test_write_discovered_slim.py`; Pi poll log after two qualified ingests

## Change

- `_acquire_slim_merge_store` / `_commit_slim_merge_resident`: reuse slim `jobs` + `_JobIdentityIndex` when `jobs_db.get_revision()` unchanged since last flush.
- `_ingest_prepared`: accept resident index via `_resident_identity_index`.
- `_blocked_identities_for_ingest`: tombstone identity keys cached on `blocked_urls.json` mtime (same process).
- Skip second `identity_keys_from_tombstones` under write lock (poll chunk is synchronous).

## Evidence

Verdict: **pass**. Second in-process ingest **1.415s** (target ≤2.0s); baseline poll **17.56s / 17.73s**. Warm `_acquire_slim_merge_store` **0.091s** vs cold load+index **~8.07s** (37,614 rows). Fixture `test_write_discovered_slim` pass (warm parity + one `load_merge_slim_jobs`). Deploy rsync + `jobhunter-prod` restart; health **ok=True**.

## Results (immutable)

**Mac** — `scripts/test_write_discovered_slim.py`: 2/2 ok.

**Pi deploy** — rsync `write_discovered_jobs.py`, `test_write_discovered_slim.py`; `systemctl --user restart jobhunter-prod`; health `ok: true`.

**Pi benchmark** (same process, empty qualified `[]`, `JOBS_STORE=sqlite`, post-deploy):
- ingest1 (cold resident): **13.463s**
- ingest2 (warm): **1.415s**
- ingest3 (warm): **1.414s**

**Pi micro** — warm acquire only: **0.091s**; cold `load_merge_slim_jobs`+index build: **8.070s** (37,614 rows).

**Before (poll log, pre-patch)** — `done (total 17.56s)` 17:51:10Z; `17.73s` 17:52:57Z back-to-back `ats_batch` `relevant_new=0`.

## Addendum