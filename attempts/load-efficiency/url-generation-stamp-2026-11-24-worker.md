# url-generation-stamp-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — url-keys-punch-2026-11-24-worker
- **type** — change
- **files** — `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T13:28-05:00

## Intent

Reuse the in-process URL-key set after description-only revision bumps without hashing every URL column.

## Hypothesis

If `meta.url_generation` increments only when URL columns change, then after description-only `update_job_fields` the next `load_existing_job_urls` in that process reuses the set in ≤0.05s with zero `iter_job_url_columns` calls.

Belief this fork changes (forks only): n/a — stamps generation instead of relying on revision+hash reuse alone.

## Metric

- **name** — same-process second `load_existing_job_urls` wall after warm load + description-only `update_job_fields`
- **baseline** — pre-change second load **≥0.50s** (quiet hash 0.763s, reuse log 0.98s)
- **target** — second load **≤0.05s**, `iter_job_url_columns` **0**, set equals full scan after `clear_existing_url_cache()`; apply_url change includes new key; health 200
- **guardrail** — no autofill; no hash/punch behavior change for missing meta; no `write_discovered_jobs.py`
- **repeat** — Pi inline bench + `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`meta.url_generation` + `ensure_url_generation_initialized` in `jobs_db.py`; generation-stamped cache in `dedup_listings.load_existing_job_urls`; unit test `test_reuses_url_set_when_url_generation_unchanged`.

## Evidence

pass. Pi pre second load **0.8512s** (floor ≥0.50s, `iter_second=1`). Post **0.0039s**, `iter_second=0`, sets equal. Pi+Mac unittest **6/6**. Health **200** after `jobhunter-prod` restart. Guardrail: no `write_discovered_jobs.py`; missing-meta hash path preserved in tests.

## Results (immutable)

**Claim:** `2026-11-24T13:28-05:00` **open** → `2026-11-24T13:31-05:00` **closed** `cursor:worker-pi`

**Before (Pi copy `data/jobs.db`, pre-patch code):**
```
warm_wall=9.0732s iter_warm=1
second_wall=0.8512s iter_second=1 (url-keys reused log)
rev 3420→3421 description-only update_job_fields
```

**After (Pi copy, post-patch):**
```
warm_wall=8.9308s iter_warm=1
second_wall=0.0039s iter_second=0
rev 3423→3424
```

**Deploy:** rsync `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`; `systemctl --user restart jobhunter-prod`; `GET /api/health` status ok.

**Tests:** `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls` — 6 ok (Pi + Mac).

## Addendum