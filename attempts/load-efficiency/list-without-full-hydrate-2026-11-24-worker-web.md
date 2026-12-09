# list-without-full-hydrate-2026-11-24-worker-web

- **owner** — cursor:worker-web
- **status** — open
- **parent** — web-heap-name-2026-11-24-worker
- **type** — change
- **files** — `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, `dashboard/test_jobs_list_perf.py`
- **since** — 2026-11-24T12:32-05:00

## Intent

GET `/api/jobs` cache miss must use `list_stamps` + SQL counts only — never `load_all_as_dict` on the hot list path.

## Hypothesis

If `_read_jobs_for_list_page` feeds the list cache miss and `post_build` runs `_drop_jobs_snapshot` after stamp builds, a cache miss raises zero `load_all_as_dict` calls, stamp counts match SQL, and web RSS after a cold miss stays well below a full hydrate (~300MiB tracemalloc delta).

Belief this fork changes: the miss path still hydrated via `read_jobs()` before stamp wiring was verified on prod.

## Metric

- **name** — `load_all_as_dict` calls on list cache miss; `counts.open` vs SQL; web RSS KB before/after cold miss GET
- **baseline** — web-heap-name: +306MiB tracemalloc on `load_all_as_dict` (37599 rows); RSS ~293500 KB
- **target** — unit tests `test_stamp_list_miss_*` pass; Pi miss GET health 200, `load_all_as_dict_calls=0` in twin script; counts.open equals SQL; RSS delta on one miss ≪ 50MB
- **guardrail** — health 200, jobs count not down, never-submit/autofill untouched
- **repeat** — `pytest dashboard/test_jobs_list_perf.py -k stamp_list`; Pi `curl /api/jobs?limit=50&queue=open`

## Change

Wire confirmed stamp-only miss (`_stamp_jobs_list_page` via `_read_jobs_for_list_page`); add `post_build` hook after stamp cache miss to `_drop_jobs_snapshot(collect=True)`.

## Evidence

<pending until Results exist>

## Results (immutable)

<pending>

## Addendum