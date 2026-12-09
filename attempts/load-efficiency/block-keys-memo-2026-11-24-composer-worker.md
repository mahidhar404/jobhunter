# block-keys-memo-2026-11-24-composer-worker

- **owner** — cursor:composer-worker
- **status** — closed
- **parent** — cache-blocked-url-set-2026-11-24-composer
- **type** — fork
- **files** — `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- **since** — 2026-11-24T12:05-05:00

## Intent

Cut per-listing `block_keys_for_url` CPU during qualify after the blocked set cache landed.

## Hypothesis

If `block_keys_for_url` is LRU-memoized on the URL string and evaluate_listing dedupes the three URL fields before expanding keys, then 300k repeat-ish calls drop cumulative time from measure-merge-wall 50.93s toward ≤15s on the same listing volume without changing skip behavior.

Belief this fork changes: repeat calls for the same URL string were full re-normalize; triple fields often repeat two of three.

## Metric

- **name** — microbench 300k calls (100k listings × 3 fields) wall seconds; unit test memo hit
- **baseline** — measure-merge-wall: `block_keys_for_url` 50.93s cum / 304k calls
- **target** — microbench ≤8s with cache on; `BlockKeysMemoTests` pass; `/api/health` 200 on Pi
- **guardrail** — no autofill; blocked skip identical on sample URLs; health 200
- **repeat** — `BlockKeysMemoTests`; Pi `python3` microbench script

## Change

- `scripts/blocked_urls.py`: `@lru_cache` `_block_keys_for_url_tuple`, `clear_block_keys_for_url_cache`, hook in `clear_blocked_url_set_cache`
- `scripts/dedup_listings.py`: `dict.fromkeys` on url triple before `block_keys_for_url`
- `scripts/test_blocked_urls_batch.py`: `BlockKeysMemoTests`
- Pi rsync three files; `systemctl --user restart jobhunter-prod.service`

## Evidence

pass. Pi microbench 300k calls 0.971s (target ≤8s). Mac 0.822s; uncached sample ~4.6s at 300k. Unit tests ok. `load_blocked_url_set` repeat 0.031s. health 200 `degraded_reasons=[]`.

## Results (immutable)

```text
Mac: BlockKeysMemoTests + BlockedUrlSetCacheTests ok; microbench 300k wall=0.822s
Pi: same tests ok; microbench 300k wall=0.971s
Pi blocked set: first=10.1108s second=0.0309s keys=228173
Pi: systemctl --user restart jobhunter-prod.service → active; GET /api/health 200 ok
```

## Addendum