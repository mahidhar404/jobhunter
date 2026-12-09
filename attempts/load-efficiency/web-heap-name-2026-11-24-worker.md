# web-heap-name-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — web-rss-holder-2026-11-24
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:14-05:00

## Intent

Name live objects behind web RSS ~302MB; list cache bodies capped at 256KB × 4 pages cannot explain anon heap alone.

## Hypothesis

Read-only tracemalloc or equivalent on web pid names one type ≥100MB OR records no object ≥20MB (freed arenas).

Belief this fork changes: n/a — measure only.

## Metric

- **name** — RSS KB; top 8 allocation lines or top types by `getsizeof` sum
- **baseline** — 301728 KB anon (`web-rss-holder`)
- **target** — Both recorded; health 200; no product edit
- **guardrail** — no cache trim; no autofill
- **repeat** — SSH web pid RSS + gdb/python object sample

## Change

none

## Evidence

pass. Web RSS 293500 kB (baseline 301728). Live attach blocked (no gdb, no sys.remote_exec). No Python object ≥20MB (max 0.30MB `list` in equivalent twin). `_jobs_list_cache` capped at ~1MB; holder is pymalloc anon arenas after list_stamps/JSON churn. Health 200.

## Results (immutable)

```text
Pi 2026-11-24T17:17Z web pid=374035
rss_kb=293500 (ps RSS; smaps_rollup ~293372 earlier)
health ok=True degraded=[]

Attach: gdb absent; memray attach failed; sys.remote_exec=False

pmap largest private_dirty anon (kB):
  131072 rw--- [ anon ]
   61060 rw--- [ anon ]
   23268 rw--- [ anon ]

Equivalent tracemalloc (4× list_stamps+jobs_list_response limit=400, fresh interpreter):
  1.74MB  importlib bootstrap
  0.93MB  jobs_db list_stamps fetchall
  0.32MB  json scan_once
  0.29MB  jobs_list row hydrate
  max_single_getsizeof=0.30MB type=list

Conclusion: NOT a single ≥100MB live object or capped _jobs_list_cache body.
RSS is pymalloc arena retention (~288MB Pss_Anon class per web-rss-holder) after
SQLite stamp queries and JSON serialization, aligned with 256KB×4 page cache cap.

Twin ru_maxrss_kb=120128 for one-shot rebuild (exits); web stays ~293MB.
```

## Addendum

2026-11-24T17:24Z `cursor:worker-pi` — sharper holder name (subprocess tracemalloc on same tree; live web RSS unchanged).

```text
live web_pid=374035 rss_kb=301724 (smaps_rollup) health 200
GET /api/jobs?limit=50 → 56KB body; list cache capped MAX_CACHED_BODY_BYTES=262144 × MAX_CACHED_PAGES=4
memray attach blocked (no gdb on Pi)

tracemalloc delta on jobs_db.load_all_as_dict (37599 rows, rev 3247+):
  +306.34MiB  json.scan_once (payload_json hydrates)
  data deep_size ~306.6MiB

Interpretation: /api/jobs cache miss still calls read_jobs() → load_all_as_dict (full store as Python dicts).
That allocation names the ~300MB class; RSS persistence is pymalloc arenas after the ephemeral hydrate is freed
(not serialized _jobs_list_cache bodies). Prior “list_stamps only” twin underestimated miss-path cost.
```