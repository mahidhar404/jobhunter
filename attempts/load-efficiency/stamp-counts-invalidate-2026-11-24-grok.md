# stamp-counts-invalidate-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — measure-side-bottlenecks-2026-11-24-grok
- **type** — change
- **files** — `dashboard/jobs_store.py`, `dashboard/test_jobs_list_perf.py`
- **since** — 2026-11-24T07:11-05:00

## Intent

Stop a quiet `/api/jobs` revision from keeping the all-zero queue counts that were cached before the background SQL count finished.

## Hypothesis

If the count thread stores the memo and drops the list cache, then a later GET at that same revision serves `counts.open` from SQL instead of 0, and the following hit stays under 0.05s, without dropping jobs.

Belief this fork changes: n/a — root. The measure saw revision 2446 serve zeros four times while SQL open was 10634.

## Metric

- **name** — `counts.open` on the second `/api/jobs` at one revision, and the seconds of the third GET
- **baseline** — revision 2446, four hits, `counts.open` 0; SQL open 10634; a warm hit after a good cache was 0.006s
- **target** — unit test second body `open` equals the mocked count 10634; live second-or-later GET `open` equals SQL open and the next GET is < 0.05s; jobs ≥ 37355; health 200
- **guardrail** — no autofill; no full-store hydrate; jobs not down; health 200 after one web recycle
- **repeat** — `.venv/bin/python3 dashboard/test_jobs_list_perf.py` (script runner; the case is `test_stamp_counts_refresh_replaces_zero_cache`)

## Change

After `count_jobs_by_queue` stores the memo, it drops the jobs-list cache. If that count finishes while the GET is still storing the zero body, the GET drops the cache again before returning.

## Evidence

pass. Same revision 2479: first GET `counts.open` 0, second GET `open` 10638 matching SQL, third GET 0.006546s. Jobs 37360, health 200.

Verdict: pass. open 0 → 10638 (SQL 10638), third GET 0.006546s (target < 0.05s). Guardrail: held.

## Results (immutable)

Direct case, before the full script’s earlier failure:

```text
.venv/bin/python3 -c "… test_stamp_counts_refresh_replaces_zero_cache(); test_stamp_list_miss_does_not_load_all_as_dict()"
ok both
```

The case asserts the first body is `open` 0 / `total` 3, the body after the held count thread is `open` 10634 / `total` 10634, and the next call does not call `list_stamps` again.

`dashboard/test_jobs_list_perf.py` as a whole still aborts in `test_jobs_list_cache_hit_skips_read_jobs_when_revision_unchanged` (`holds["n"] == 1`). That case calls `jobs_list.cached_jobs_list_response` only, and it fails the same way in a fresh process that never loads this edit.

Pi: rsync `dashboard/jobs_store.py` and `dashboard/test_jobs_list_perf.py`. SIGTERM web pid 326157. New web pid 334166. `NRestarts=0`, health 200. Poll pid stayed 330960. Root listings older than 2 days still 0.

```text
c1 0.063833  rev 2479 total 81 counts open 0
c2 0.069548  rev 2479 total 10638 counts open 10638 applied 57 deleted 24987
c3 0.006546 code 200
sql open 10638 applied 57 deleted 24987
jobs 37360
```

No autofill.

## Addendum
