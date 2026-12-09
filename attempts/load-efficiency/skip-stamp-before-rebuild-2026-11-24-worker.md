# skip-stamp-before-rebuild-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — skip-ttl-keep-delta-2026-11-24
- **type** — change
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **since** — 2026-11-24T12:05-05:00

## Intent

TTL skip refresh returns before `rebuild_store_url_keys` when the sidecar stamp already matches the DB.

## Hypothesis

If `refresh_skip_url_cache` compares stamps before `rebuild_store_url_keys`, a matching stamp returns in ≤0.2s and the key count stays stable.

## Metric

- **name** — Pi refresh wall on matching stamp; key count
- **baseline** — skip-ttl-keep-delta: first refresh 5.47s with stamp match (rebuild ran)
- **target** — ≤0.2s; unit test; health 200
- **guardrail** — no autofill; do not edit rebuild_store_url_keys
- **repeat** — `test_refresh_skip_stamp_before_rebuild`; Pi stamp-match refresh

## Change

Moved existing `db_stamp == file_stamp` short-circuit to run before `rebuild_store_url_keys`; kept second check after rebuild before full stream/write.

## Evidence

pass. stamp (281265, 3154) match → wall 0.0374s. Second double-refresh 0.049s. keys 281265. Unit ok. health 200 after restart.

## Results (immutable)

```text
Mac: unittest test_refresh_skip_stamp_before_rebuild ok
Pi rsync known_job_urls.py + test
db (281265, 3154) file (281265, 3154) refresh wall 0.0374s
GET /api/health ok=True degraded_reasons=[]
systemctl --user restart jobhunter-prod.service
```

## Addendum