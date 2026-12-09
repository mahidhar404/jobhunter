# measure-merge-wall-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — inproc-merge-10-2026-11-24
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:10-05:00

## Intent

Name the time inside one in-proc merge `done (total ~40s)` that is not `load_existing_job_urls`.

## Hypothesis

One read-only profile of `merge_listing` / ingest on a listing that logs `done (total` records the top cumulative functions outside URL-key derive.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — top cumulative functions and `done (total` seconds
- **baseline** — log lines at 38–45s
- **target** — named next cut outside URL-key derive, root leftovers, stamp counts, hot-pair stats, ZoneInfo, coverage-pool
- **guardrail** — health 200, no product edit, no recycle
- **repeat** — Pi cProfile `merge_listing`

## Change

none

## Evidence

pass. qualify wall dominated by `load_blocked_url_set` 40.24s and `block_keys_for_url` 50.93s cum in dedup (not stamp/hot-pair/ZoneInfo/coverage). Named cut: **cache `load_blocked_url_set` per dedup/qualify pass** (or load poison list once per process).

## Results (immutable)

Pi one-off in-proc `merge_listing` on `2026-11-24-ats-batch-poll-1795538806469483108.json` (re-merge, `relevant_new=0`):

```text
wall 104.86s
qualify_listing_files 82.98s cum
load_blocked_url_set 40.24s cum
block_keys_for_url 50.93s cum (304k calls)
normalize_url 35.64s cum
owned_job_urls 21.39s cum
url-keys scanned n=124352 rev=3151 42.25s (URL derive — excluded from named cut)
outcome: no qualified rows after dedup
```

health 200. No recycle during measure.

## Addendum