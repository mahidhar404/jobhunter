# url-keys-punch-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-batch-post-patches-2026-11-24-worker
- **type** — change
- **files** — `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T13:00-05:00

## Intent

After merge inserts in-process, update the URL-key cache to the post-write revision so the next dedup does not full-scan.

## Hypothesis

If `apply_merge_writes` updates `_existing_url_cache` to the post-write revision (add keys for inserted ids; clear the cache when an existing row's URL columns change), the next dedup in this process returns a set equal to a full scan and does not log `url-keys scanned`.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Fixture punched set equality + dedup wall; live absence of `url-keys scanned` after insert
- **baseline** — scan **6.87s** (n=124517, rev=3298) and **10.47s** at 17:49:17Z
- **target** — fixture set equals full accumulate after one insert; dedup wall ≤0.05s; health 200; jobs not down
- **guardrail** — no autofill; no new on-disk format; cache miss or URL edit still full-scans; set equals full scan not superset; do not edit `write_discovered_jobs.py`
- **repeat** — `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`; Pi grep `url-keys` in poll log

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`punch_existing_url_cache_after_merge` in `dedup_listings.py`; `apply_merge_writes` classifies inserts vs URL-column edits and calls punch after commit.

## Evidence

pass. Fixture hot dedup 0.0049s, iter calls 0 after insert. Pi copy-db: cold 9.09s → post-merge 0.0049s, scans 1→0. Mac/Pi unit 5/5 ok. Health ok post-restart. Guardrail: no `write_discovered_jobs.py` edit.

## Results (immutable)

**Claim:** `2026-11-24T13:00-05:00` **open** `cursor:worker-pi` `url-keys-punch-2026-11-24-worker` parent `ats-batch-post-patches-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`

**Before (Pi poll log):** `url-keys scanned` 6.87–10.47s on insert path; `relevant_new=1` at 17:51:10 still followed scan 6.87s at 17:51:44.

**Deploy:** rsync three scripts; `systemctl --user restart jobhunter-prod`; health `ok`. Post-restart cold scan 9.26s at 18:00:37 (expected empty cache).

**After (Pi `/tmp` jobs.db copy, same code):**
```
cold_wall=9.090s scans_cold=1
hot_wall=0.0049s scans_hot=0 rev=3306
```

**Mac:** `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls` — 5 ok; punch fixture `<0.05s`.

**Guardrail:** no autofill; cache invalidate on delete/URL edit; hash-reuse path untouched.

## Addendum