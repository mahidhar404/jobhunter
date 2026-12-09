# trust-stored-block-keys-2026-11-24-composer-worker

- **owner** — cursor:composer-worker
- **status** — closed
- **parent** — block-keys-memo-2026-11-24-composer-worker
- **type** — change
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **since** — 2026-11-24T12:05-05:00

## Intent

Cold `load_blocked_url_set` skips re-expanding keys already persisted in `blocked_urls.json`.

## Hypothesis

If expand poison-filters stored url strings and skips `block_keys_for_url` when `urls_keys_expanded` is set, first load drops from 10.11s to ≤1s and the set equals full re-expand (228173 keys).

Belief this fork changes: stored `urls` entries are final keys from merge; re-running `block_keys_for_url` on them was pure CPU.

## Metric

- **name** — Pi cold `load_blocked_url_set` wall; set size; equality vs legacy expand
- **baseline** — block-keys-memo: first 10.1108s, second 0.0309s, keys 228173
- **target** — first ≤1s; second ≤0.05s; keys 228173; expand equality test pass; health 200
- **guardrail** — no autofill; skip behavior unchanged
- **repeat** — `TrustStoredBlockKeysTests`; Pi timeit two loads

## Change

- `scripts/blocked_urls.py`: `URLS_KEYS_EXPANDED` stamp; `_expand_blocked_url_keys_fast` / `_legacy`; merge + purge set stamp; merge ingest existing keys without re-expand when stamped
- `scripts/test_blocked_urls_batch.py`: `TrustStoredBlockKeysTests`
- Pi: rsync two files; atomic stamp on `blocked_urls.json`; `systemctl --user restart jobhunter-prod.service`

## Evidence

partial. first 10.04s → 1.65s (target ≤1s); second 0.018s (≤0.05s); keys 228173; legacy==fast on Pi; health ok.

## Results (immutable)

```text
PRE (old code, cache cleared each call): keys=228173 first=10.04s second=9.87s (both cold expand)
Pi equality (pre-stamp): slow==fast len=228173 in 9.675s
POST stamp + new code: keys=228173 first=1.645s second=0.018s (3-sample first: 1.647/1.644/1.658)
Mac TrustStoredBlockKeysTests + BlockedUrlSetCacheTests + BlockKeysMemoTests: ok
Pi TrustStoredBlockKeysTests: ok
GET /api/health ok=True degraded_reasons=[]
```

## Addendum