# punch-skip-column-hash-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — change
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T13:49-05:00

## Intent

Stop the full URL-column walk inside punch when `meta.url_generation` is set.

## Hypothesis

If `punch_existing_url_cache_after_merge` skips `_fingerprint_url_columns` when `get_url_generation()` is not None, and stores a fingerprint that cannot match the legacy hash (so a later missing-generation read cannot treat the spliced set as hash-equal), then one warm insert's punch calls `iter_job_url_columns` **0** times and the fingerprint section drops from ≥0.50s to ≤0.05s. The following `load_existing_job_urls` stays ≤0.05s, logs no `url-keys scanned`, and equals a cleared full scan.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — Pi copy-db warm load + insert punch; iter calls during punch; follow-up load
- **baseline** — time in `_fingerprint_url_columns` during insert punch **≥0.50s** (stamp walk was **0.8512s**)
- **target** — punch `iter_job_url_columns` **0**; fingerprint section **≤0.05s**; follow-up load **≤0.05s**; set equal cleared full scan; zero `url-keys scanned`; health 200
- **guardrail** — no autofill; if pre-change fingerprint section **<0.50s**, close **reject** without patch; generation None keeps hash walk; description-only generation hit unchanged; empty cache full-scans; splices unchanged; no `jobs_db.py`, `write_discovered_jobs.py`, `posting_identity.py`; no `url_keys` table as dedup set; no per-id fingerprint map
- **repeat** — Pi inline bench + `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`punch_existing_url_cache_after_merge`: when `get_url_generation()` is not None after splice/insert, set `fp` to `_URL_GEN_PUNCH_FP` instead of `_fingerprint_url_columns`. Generation-missing path unchanged. Test `test_punch_skips_column_hash_when_generation_set`.

## Evidence

pass. Pi pre punch `fp_section=0.8351s`, `punch_iter=2` (floor ≥0.50s). Post insert merge `merge_iter=0`, follow-up hot **0.0030s**, `set_equal=True`, zero scan. Tests **9/9**. Health **200** after restart.

## Results (immutable)

**Claim:** `2026-11-24T13:49-05:00` **open** → `2026-11-24T13:51-05:00` **closed** `cursor:worker-pi`

**Floor (pre-patch, Pi `/tmp/jh-punch-skip-bench.db`):**
```
fp_section_wall=0.8351s
punch_wall=0.8374s punch_iter_job_url_columns=2
url_generation=6
```

**After (post-patch, same bench):**
```
merge_punch_wall=0.1465s merge_iter=0
follow_hot_wall=0.0030s follow_iter=0
set_equal=True n=124643
```

**Before → after:** punch column walk **0.8374s / 2 iter** → **0 iter**; follow-up load **0.0030s** (target ≤0.05s).

**Deploy:** rsync `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`; `systemctl --user restart jobhunter-prod`; health **200**.

**Tests:** `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls` — 9/9 (Pi).

## Addendum