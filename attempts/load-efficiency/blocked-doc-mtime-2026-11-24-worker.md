# blocked-doc-mtime-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — change
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **since** — 2026-11-24T13:15-05:00

## Intent

Keep one parsed `blocked_urls.json` document in memory until its mtime changes, so an id-set read does not parse the file again.

## Hypothesis

If `_read_unlocked` is memoized on `blocked_urls.json` mtime and cleared in `clear_blocked_url_set_cache` (already called from `_write_blocked_atomic`), the second `load_blocked_id_set()` in one process is ≤0.05s and its ids equal a cold read. A pre-change second call is ≥0.40s because each call still parses the file.

Belief this fork changes: n/a — root

## Metric

- **name** — Pi `timeit` second `load_blocked_id_set()` after one cold call in the same process
- **baseline** — this node is the baseline (pre-change second call must be ≥0.40s or reject)
- **target** — ≤0.05s; ids equal cold read; mtime touch reloads; health 200
- **guardrail** — no autofill; no new on-disk format; `load_blocked_url_set` expand rules unchanged
- **repeat** — Pi SSH one-liner; `BlockedDocMtimeTests` in `test_blocked_urls_batch.py`

## Change

- `_BLOCKED_DOC_CACHE` keyed on `blocked_urls.json` mtime; `clear_blocked_url_set_cache` clears it.
- `_read_unlocked` serves cloned docs from cache; `load_blocked_id_set` skips full-doc clone on warm hit.
- `BlockedDocMtimeTests` in `test_blocked_urls_batch.py`.

## Evidence

pass. Pre-change second call **0.4788s** (floor ≥0.40s). Post-patch second **0.0098s** (target ≤0.05s). ids equal; mtime reload test ok; health **ok=True**; deploy rsync + restart.

## Results (immutable)

**Pre-change (Pi prod, before rsync):**

```text
first=0.4871s n=75378
second=0.4788s n=75378
equal=True
```

**Post-patch (Pi, fresh process):**

```text
first=0.5206s n=75378
second=0.0098s n=75378
equal=True
BlockedDocMtimeTests: 2/2 ok
health ok=True (jobhunter-prod restart)
deploy: rsync blocked_urls.py, test_blocked_urls_batch.py; systemctl --user restart jobhunter-prod
```

Warm ingest2 observation: not re-run this node (pass gate is id-set timeit only; baseline 1.415s unchanged expectation).

## Addendum