# url-edit-splice-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — url-generation-stamp-2026-11-24-worker
- **type** — change
- **files** — `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T13:38-05:00

## Intent

After URL-column edits or deletes in-process, splice old/new keys into the resident set so the next qualify does not full-scan.

## Hypothesis

If `punch_existing_url_cache_after_merge` removes keys from edited/deleted rows and adds keys from URL edits (keys still owned by another live row stay), then warm `load_existing_job_urls` after that merge finishes in ≤0.05s with zero `url-keys scanned` and set equal to `clear_existing_url_cache()` + full load.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Pi copy-db follow-up `load_existing_job_urls` after `apply_merge_writes` (one `apply_url` edit + one delete); unittest shared-URL delete fixture
- **baseline** — pre-change follow-up load logs `url-keys scanned` **≥6s** (record before patch)
- **target** — follow-up **≤0.05s**, zero `url-keys scanned`, set equal cleared full scan; health 200
- **guardrail** — no autofill; pure inserts keep punch; empty cache still full-scans; no `write_discovered_jobs.py`; no `owned_job_urls` / `posting_identity.py` edits; no `url_keys` table as dedup set
- **repeat** — Pi inline bench + `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`punch_existing_url_cache_after_merge` splices removed/updated URL keys; `jobs_db.iter_jobs_sharing_raw_urls` for shared-key retention; `apply_merge_writes` passes deleted/edited payloads instead of cache invalidate.

## Evidence

pass. Pi pre **4.7909s** `url-keys scanned`; post **0.0030s**, zero scan lines, `set_equal=True` (124583 keys). Unit **8/8**. Health **200** after restart. Guardrails held.

## Results (immutable)

**Claim:** `2026-11-24T13:38-05:00` **open** → `2026-11-24T13:42-05:00` **closed** `cursor:worker-pi`

**Floor (pre-patch, Pi `/tmp/jh-splice-floor.db`, warm → merge → load):**
```
warm_wall=8.7568s url-keys scanned n=124587
after_merge_wall=4.7909s url-keys scanned n=124583 rev=3430
```

**After (post-patch, Pi `/tmp/jh-splice-post.db`):**
```
after_merge_wall=0.0030s after_log=[]
set_equal=True n=124583
```

**Before → after:** **4.7909s** full scan → **0.0030s** hot (target ≤0.05s).

**Deploy:** rsync `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`; `systemctl --user restart jobhunter-prod`; health **200**.

**Tests:** `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls` — 8/8 (Mac + Pi).

## Addendum