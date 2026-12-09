# web-rss-holder-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — stamp-counts-invalidate-2026-11-24-grok
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:20-05:00

## Intent

Name what holds web RSS after stamp latency is already ~0.006s.

## Hypothesis

If a read-only sample records RSS and one cache or allocator, that name is the next memory cut and the search index stays up.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — web RSS KB and holder name
- **baseline** — 320104 KB (`measure-next-cuts`)
- **target** — both recorded; health 200; no product edit
- **guardrail** — health 200, no product edit
- **repeat** — SSH `ps` + `/proc/<web>/smaps_rollup` + `pmap -x`

## Change

none

## Evidence

pass. RSS 301728 KB. Holder: Python anonymous heap — paginated `_jobs_list_cache` stamp/list JSON bodies (`dashboard/jobs_list.py` / `jobs_store` list path). health 200.

## Results (immutable)

2026-11-24T16:52Z SSH `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`.

```text
web_pid=368054 rss_kb=301280 (ps RSS)
smaps_rollup Rss=301728 kB Pss_Anon=288420 kB Private_Dirty=288420 kB
pmap top anon: four ~64MB rw--- [ anon ] regions + python3.13 text
health 200 degraded []
```

Holder name: **in-process jobs list stamp/page cache** (`_jobs_list_cache` serialized bodies), not SQLite mmap or FTS files (file-backed Pss_File ~2.2MB).

## Addendum