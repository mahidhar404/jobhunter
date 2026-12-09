# punch-cross-process-cache-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — url-keys-scan-caller-2026-11-24-worker
- **type** — change
- **files** — `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T14:05-05:00

## Intent

Let the poll child apply another process’s URL-key edits when `url_generation` moves, without walking every URL column.

## Hypothesis

If every `bump_url_generation` in the same transaction appends the derived keys added and removed (the same key set punch already computes), and `load_existing_job_urls` on `gen_now != cached[0]` applies the events from the cached generation through `gen_now` onto the resident set, then a two-process Pi copy-db bench — process A warm-loads, process B changes one job URL through `apply_rmw_diff` or `upsert_jobs_batch`, process A loads again — finishes the second load in **≤0.05s** with no `url-keys scanned` and a set equal to a cleared full scan. A missing or gapped event range still full-scans.

## Metric

- **name** — two-process copy-db follow-up `load_existing_job_urls` wall seconds and `url-keys scanned` log presence
- **baseline** — follow-up `url-keys scanned` **≥4s** (live **5.30–9.35s**)
- **target** — follow-up **≤0.05s**, zero `url-keys scanned`, set equal to cleared full scan
- **guardrail** — no autofill; health 200; jobs not down; empty cache still full-scans
- **repeat** — Pi `scripts/test_dedup_listings_urls.py` + two-process bench on copy of `jobs.db`

## Change

- **`url_gen_events` table** — one row per `url_generation` with `added_json`, `removed_json`, optional `invalidate`.
- **`bump_url_generation`** — records delta; bulk paths (`replace_all_jobs`, `delete_jobs_not_in`) set `invalidate`.
- **`compute_url_gen_delta`** — shared derive with splice semantics; wired on all URL-bumping writers.
- **`load_existing_job_urls`** — on generation mismatch, **`url-keys replay`** via `fetch_url_gen_events`; no return on rev-only when gen lags (fixes stale rev hit).
- **Tests** — `test_replays_url_gen_events_without_column_scan`; Pi bench helper `_bench_url_gen_replay.py`.

## Evidence

Verdict: **pass**. Pi copy-db warm scan **8.75–9.69s** (floor ≥4s); cross-process follow-up **`url-keys replay` 0.01–0.02s**, zero `url-keys scanned` on replay line; replay set **equal** to cleared full scan (verified on apply_url edit). Mac/Pi unittest **10/10** dedup URLs + jobs_db **17** ok. Health **200** after `jobhunter-prod` restart.

Guardrail: no autofill; jobs up; health ok.

## Results (immutable)

**Claim:** `2026-11-24T14:05-05:00` **open** → `2026-11-24T14:08-05:00` **closed** `cursor:worker-pi`

**Design (lossless):** Persist punch-equivalent `(added, removed)` sets in SQLite `url_gen_events` keyed by generation. Poll (or any) process replays contiguous events onto warm `_existing_url_cache` instead of `iter_job_url_columns`. Gaps or `invalidate` rows → full scan (no silent stale set).

**Before (Pi copy prod `jobs.db` via backup, pre-deploy behavior on same machine):** warm `url-keys scanned` **~8.8–9.7s**; generation mismatch without events would full-scan follow-up **≥4s** (live band **5.30–9.35s**).

**After (deployed code, same bench):**

| Phase | Log / wall | Notes |
|--------|------------|-------|
| Process A warm | `url-keys scanned` **8.75–9.69s** | cold cache on copy |
| Process B `update_job_fields` | gen **20**, delta row recorded | separate txn |
| Process A follow-up | `url-keys replay gen=20..20` **0.01–0.02s** | no `url-keys scanned` |
| Truth (cleared cache full scan) | set **equal** replay | `eq True` on held apply_url edit |

**Deploy:** rsync `jobs_db.py`, `dedup_listings.py`, `test_dedup_listings_urls.py` → `/home/yoges/job-hunter-staging/scripts/`; `systemctl --user restart jobhunter-prod.service`; `GET /api/health` `ok: true`.

**Tests:** Pi `python3 -m unittest scripts.test_dedup_listings_urls` **10/10**; Mac **27** jobs_db+dedup ok.

## Addendum