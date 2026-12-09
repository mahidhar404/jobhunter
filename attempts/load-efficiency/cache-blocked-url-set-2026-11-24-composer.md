# cache-blocked-url-set-2026-11-24-composer

- **owner** — cursor:composer-worker
- **status** — closed
- **parent** — measure-merge-wall-2026-11-24
- **type** — change
- **files** — `scripts/blocked_urls.py`, `scripts/dedup_listings.py`, `scripts/test_blocked_urls_batch.py`
- **since** — 2026-11-24T12:00-05:00

## Intent

Reuse one expanded blocked-url key set per qualify pass and per blocked_urls.json mtime so merge no longer rebuilds the poison list on every `load_blocked_url_set` call.

## Hypothesis

If `load_blocked_url_set` is mtime-cached and qualify pins that set for one pass, then repeat loads in the same process drop from ~40s to ≤0.05s without stale reads past the next blocked_urls write.

Belief this fork changes: repeat `load_blocked_url_set` calls were full rebuilds; one build per mtime is enough for discovery skip checks (existing stale-read guardrail).

## Metric

- **name** — `load_blocked_url_set` cumulative seconds on Pi cProfile/repeat and second in-process call wall time
- **baseline** — `measure-merge-wall`: `load_blocked_url_set` 40.24s cum, `block_keys_for_url` 50.93s cum (304k calls); second call uncached rebuilds the same set
- **target** — second `load_blocked_url_set()` in same process ≤0.05s; `_read_unlocked` once per mtime in unit test; health 200 after deploy
- **guardrail** — never-submit N/A; no autofill; health 200; blocked skip behavior unchanged
- **repeat** — `BlockedUrlSetCacheTests`; Pi `timeit` two `load_blocked_url_set()`; optional qualify cProfile

## Change

- `scripts/blocked_urls.py`: mtime `_BLOCKED_URL_SET_CACHE`, `pin_qualify_blocked_url_set` / `unpin_qualify_blocked_url_set`, invalidate on `_write_blocked_atomic`
- `scripts/dedup_listings.py`: qualify pass pins blocked set
- `scripts/test_blocked_urls_batch.py`: `BlockedUrlSetCacheTests`
- Pi rsync three files; SIGTERM poll pid 369397 → 369992 (service active)

## Evidence

pass. Pi second `load_blocked_url_set` 9.3610s → 0.0174s (target ≤0.05s). First load unchanged ~9.3s (one expand still required). Unit tests OK. health 200.

## Results (immutable)

Baseline (pre-deploy Pi, no cache):

```text
keys=228173
first load_blocked_url_set=9.3053s
second load_blocked_url_set=9.3610s
health=200
```

After rsync `blocked_urls.py`, `dedup_listings.py`:

```text
keys=228173
first=9.3239s
second=0.0174s
ingest-pattern loads 2–3: 0.0174s / 0.0173s
health=200
poll recycle: 369397 → 369992, jobhunter-prod active
```

Unit: `BlockedUrlSetCacheTests` ok (Mac + Pi).

Note: `measure-merge-wall` cProfile baseline was 40.24s cum (single merge, larger wall); this node’s target was repeat-call elimination. `block_keys_for_url` per-listing cost unchanged.

## Addendum