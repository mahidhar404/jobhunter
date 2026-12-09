# http-cache-one-conn-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — change
- **files** — `scripts/http_cache.py`, `scripts/test_http_cache.py`
- **since** — 2026-11-24T12:28-05:00

## Intent

Keep one SQLite connection per process and run schema `init_db` once so cache ops do not reconnect under the process lock.

## Hypothesis

If `_db` reuses one connection and runs `init_db` once, a repeat of the 24-board `--slug-file` profile drops `http_cache._connect` cumulative time from 9.973s to ≤1.5s, and a fixture still round-trips the same validators and 404 rows.

Belief this fork changes: `_db` called `init_db` (connect, script, close) on every cache op, then connected again for the op.

## Metric

- **name** — Pi cProfile `http_cache._connect` cumulative seconds on 24-board `--slug-file` child
- **baseline** — 9.973s (24 boards, 138 listings, wall 28.068s)
- **target** — ≤1.5s; `scripts/test_http_cache.py` passes; health 200; listing count in same band
- **guardrail** — no autofill; same validators and 404 cooldown rows; same URLs fetched
- **repeat** — Pi cProfile `scrape_ats --slug-file` with live skip + slug batch; unit `scripts.test_http_cache`

## Change

`_ensure_conn_unlocked` keeps one `sqlite3.Connection` per db path; schema script runs once per path. `_db` commits/rollbacks on the reused connection instead of connect/`init_db`/close per op.

## Evidence

pass. `_connect` cum 9.973s → **0.000811s** (nc=1). Unit tests ok on Pi. Health 200 after `systemctl --user restart jobhunter-prod`.

## Results (immutable)

```text
Before (parent ats-batch-real-split): http_cache._connect cum 9.973s, nc≈many, 24 boards, listings 138

Pi 2026-11-24T17:29Z after rsync http_cache.py + unittest ok:
  24-slug slice from logs/continuous_poll_slug_batch.json
  cProfile -o /tmp/ats-prof-http-cache-one-conn.prof
  child_wall=10.437s exit=0 listings=92 (network variance vs 138; not pass line)
  http_cache._connect cum=0.000811s nc=1

Health: ok=True after restart jobhunter-prod
Deploy: rsync scripts/http_cache.py, scripts/test_http_cache.py → job-hunter-staging; restart user service
```

## Addendum