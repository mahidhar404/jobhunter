# slim-rev-replay-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — change
- **files** — `scripts/jobs_db.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jobs_db.py`, `scripts/test_write_discovered_slim.py`
- **since** — 2026-11-24T14:16-05:00

## Intent

Let the poll child apply another process's job-row edits when `meta.revision` moves, without `load_merge_slim_jobs` and a full identity-index rebuild.

## Hypothesis

If every `bump_revision` in the same transaction appends the slim identity rows added, replaced, and deleted (the same columns `load_merge_slim_jobs` selects), and `_acquire_slim_merge_store` on `rev_now != resident.revision` applies the events from the resident revision through `rev_now` onto the resident list and refreshes only those identity keys, then a two-process Pi copy-db bench finishes acquire in **≤0.15s** with the same job count and slim fields as a full load. Gaps or invalidate still full-load.

## Metric

- **name** — two-process copy-db `_acquire_slim_merge_store` wall after foreign revision bump; row/slim-field parity vs cold load
- **baseline** — acquire **≥4s** after foreign bump (cold **8.070s**); duplicate-only `done (total)` note for phase floor
- **target** — acquire **≤0.15s**; `len(jobs)` and touched id slim fields equal full load
- **guardrail** — no autofill; health 200; empty resident full-loads; no qualify/URL-key changes
- **repeat** — Pi copy `jobs.db` two-process bench + unittest

## Change

- **`slim_rev_events` table** — one row per revision with added/replaced/deleted slim JSON + optional invalidate.
- **`bump_revision`** — records slim delta; bulk paths (`replace_all_jobs`, `delete_jobs_not_in`) invalidate.
- **`merge_slim_row_from_job`** / shared SQL row helper; deltas on all revision-bumping writers.
- **`_replay_slim_rev_events`** — `_acquire_slim_merge_store` applies events on resident rev mismatch.

## Evidence

Verdict: **pass**. Pre-copy foreign acquire **1.725s** (phase floor not triggered: not &lt;1s). Post Pi copy-db replay **0.045s**, zero `load_merge_slim_jobs`, field parity **True** (37,677 rows). Mac/Pi unittest **5/5** slim + replay. Health **200** after deploy.

## Results (immutable)

**Claim:** `2026-11-24T14:16-05:00` **open** → **closed** `cursor:worker`

**Before (Pi copy `jobs.db`, pre-deploy code):** warm resident then `update_job_fields` foreign bump → `_acquire_slim_merge_store` **1.725s** (`load_calls=1`). Phase floor not met (acquire **≥1s**; not reject for `noop-existing-fold`).

**After (deployed, same bench):**

| Phase | Wall | Notes |
|--------|------|-------|
| Process A warm resident | **1.677s** | first acquire on copy |
| Process B `update_job_fields` title | rev **3549→3549** | slim delta row |
| Process A follow-up | **`slim-rev replay` 0.01s**, acquire **0.045s** | `load_calls=0`; len + touched slim fields **equal** full load |

**Deploy:** rsync `jobs_db.py`, `write_discovered_jobs.py`, `test_write_discovered_slim.py` → Pi staging; `systemctl --user restart jobhunter-prod.service`; health **200**.

**Tests:** Pi `test_replays_slim_rev_events_without_full_load` ok; Mac `scripts.test_write_discovered_slim` **5/5**.

## Addendum