# skip-cache-reuse-set-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — skip-parse-mtime-cache-2026-11-24-composer
- **type** — fork
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **since** — 2026-11-24T12:15-05:00

## Intent

Second `load_skip_urls_file` in one tick returns the cached set object instead of copying ~280k keys.

## Hypothesis

If the mtime cache stores and returns the same `set` instance on hit, the Pi paired second load drops from 0.029s to ≤0.002s with the same membership and no extra disk reads.

Belief this fork changes: cache hit used `set(frozenset)` which allocated a full copy every scout subprocess call.

## Metric

- **name** — unit identity + Pi paired wall on live skip file
- **baseline** — skip-parse-mtime-cache partial: Pi second 0.029006s, keys 269624
- **target** — `assertIs` same object; Pi second ≤0.002s; reads==1; health 200
- **guardrail** — no autofill; delta still visible after mtime bump
- **repeat** — `test_load_skip_urls_file_reuses_mtime_cache`; Pi micro-bench on `logs/continuous_poll_skip_urls.json`

## Change

`_SKIP_FILE_CACHE` stores the parsed `set`; cache hit returns the same instance (not `set(frozenset)`).

## Evidence

pass. Pi second 0.029006s → 0.000254s; `same_id=True`; keys 281265; unit `assertIs`; health 200.

## Results (immutable)

```text
Mac: test_load_skip_urls_file_reuses_mtime_cache ok (assertIs)
Pi rsync known_job_urls.py + test; restart jobhunter-prod
skip paired first=0.207484s second=0.000254s keys=281265 same_id=True
GET /api/health ok=True degraded_reasons=[]
```

## Addendum