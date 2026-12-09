# blocked-keys-sidecar-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — trust-stored-block-keys-2026-11-24-composer-worker
- **type** — fork
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **since** — 2026-11-24T12:05-05:00

## Intent

Cold `load_blocked_url_set` reads newline sidecar `blocked_urls.keys` when stamped expanded, avoiding JSON parse of 228k URLs.

## Hypothesis

If expanded keys are persisted losslessly in a `.keys` sidecar synced on write, first load drops from 1.65s to ≤1s with set equality vs fast expand.

## Metric

- **name** — Pi cold first load wall; set size 228173; legacy==fast
- **baseline** — trust-stored partial: first 1.645s, second 0.018s
- **target** — first ≤1s; second ≤0.05s; keys 228173; equality; health 200
- **guardrail** — lossless vs JSON urls when expanded; no autofill
- **repeat** — `BlockedKeysSidecarTests`; Pi timeit

## Change

`blocked_urls.keys` sidecar on `_write_blocked_atomic`; `_blocked_urls_keys_expanded_flag` tail read; `_fresh_blocked_url_set` uses sidecar when fresh; one-time sidecar backfill from JSON when missing.

## Evidence

pass. Pi sidecar bootstrap 3.421s once (legacy path); then cold 0.253s, mtime-cached second 0.022s; keys 228173; json_fast equal True; health 200.

## Results (immutable)

```text
Mac: BlockedKeysSidecarTests + TrustStoredBlockKeysTests ok
Pi rsync blocked_urls.py + tests
sidecar_bootstrap 3.421 keys 228173 (first run created blocked_urls.keys)
cold_first 0.233 cold_again 0.227 (cache cleared between)
first 0.2527 second_cached 0.0216 keys 228173 json_fast_len 228173 equal True
GET /api/health ok=True degraded_reasons=[]
```

## Addendum

2026-11-24T13:30-05:00 — Reverted from tree per Yogesh (skip denser format; trust-stored stays partial at 1.65s). Pi sidecar file may linger on disk but code no longer reads/writes it.

Lossless: sidecar lines are poison-filtered keys from stamped `urls`; mtime must be ≥ JSON mtime.