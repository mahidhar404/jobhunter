# store-url-set-on-rev-drift-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — keep-scan-across-rev-2026-11-24-worker
- **type** — fork
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T14:33-05:00

## Intent

Keep the URL-key set from a finished walk when generation is unchanged, so a revision bump during the walk does not force another ~8.9s scan.

## Hypothesis

If `load_existing_job_urls` stores `(gen_after, rev_after, fp, keys)` when `gen_after == gen_now` even though `rev_after != rev_now`, a second load in-process finishes in **≤0.05s** with no second `url-keys scanned` and set equal to the walk result.

## Metric

- **name** — second `load_existing_job_urls` wall after rev drift mid-scan; `iter_job_url_columns` call count
- **baseline** — live **8.90s** + **8.87s** scans (`rev` 3548→3551, n=124685, replay ×0)
- **target** — second load **≤0.05s**, zero second scan, set parity
- **guardrail** — no autofill; `gen_after != gen_now` still clears; gap/invalidate full-scans
- **repeat** — `unittest scripts.test_dedup_listings_urls`; Pi copy-db if deploy

## Change

`load_existing_job_urls`: store walked set when `gen_after == gen_now` despite `rev_after != rev_now`.

## Evidence

Verdict: **pass**. Live floor **8.90s** + **8.87s** double scan reproduced (rev **3548→3551**, gen stable). Unit: rev drift mid-scan → second load **<0.05s**, **0** rescans. Pi test **1/1**; health **200** after deploy.

## Results (immutable)

**Claim:** `2026-11-24T14:33-05:00` **open** → **closed** `cursor:worker`

**Before:** post-walk `clear_existing_url_cache()` when `rev_after != rev_now` despite unchanged `url_generation` → back-to-back **8.90s** / **8.87s** polls (**19:19:21**, **19:23:06**).

**After (patch):** store walked set when `gen_after == gen_now`; gen-hit returns cached set without rescan.

**Deploy:** rsync `dedup_listings.py`, `test_dedup_listings_urls.py`; revert noop `write_discovered_jobs.py`; restart `jobhunter-prod`; health **200**.

**Repeat:** `scripts.test_dedup_listings_urls.test_stores_url_set_when_revision_drifts_during_scan_but_gen_unchanged`

- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `store-url-set-on-rev-drift-2026-11-24-worker` evidence `pass`

## Addendum