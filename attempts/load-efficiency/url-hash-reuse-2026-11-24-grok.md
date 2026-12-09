# url-hash-reuse-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — measure-url-hash-stable-2026-11-24-grok
- **type** — change
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **since** — 2026-11-24T06:45-05:00

## Intent

Skip the 10s URL-key derive when a revision bump does not change the raw URL columns.

## Hypothesis

If `load_existing_job_urls` reuses the cached set when the raw-column hash matches, then an unchanged hash logs `url-keys reused` instead of another `url-keys scanned`, and a changed hash still scans, without dropping jobs.

Belief this fork changes: n/a — the measure showed the hash pass is 0.763s quiet (2.812s contended) against a 10–11s derive. This node uses that hash as the reuse key. It does not claim every bump is stable; the 2428→2429 bump changed the hash.

## Metric

- **name** — unit-test result, and after poll recycle the count of `url-keys reused` versus `url-keys scanned`
- **baseline** — hash 0.763s quiet / 2.812s contended; derive scans 10.12–11.51s; a revision bump always logged `url-keys scanned` before this change. Jobs at the measure: 37354.
- **target** — `test_reuses_url_set_when_revision_changes_but_rows_match` and `test_rescans_when_url_rows_change` ok; within 4 minutes of recycle, ≥1 `url-keys reused` while health is 200 and jobs ≥ 37354. If every bump in that window changes the hash, tests ok and live reuse absent is `partial`.
- **guardrail** — health 200, jobs not below 37354, no autofill, poll comes back after one recycle
- **repeat** — `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`; Pi `grep -E "url-keys (reused|scanned)" logs/jobhunter-poll.log`

## Change

`load_existing_job_urls` keeps `(revision, raw-column sha256, keys)`. A new revision hashes the URL columns and returns the cached set when the hash matches. A mismatch derives again.

## Evidence

partial. Tests 3 ok, including `url-keys reused` on an unchanged row set. Live: after poll recycle, one cold `url-keys scanned` 11.10s and zero `url-keys reused` inside 4 minutes. Jobs 37355, health 200. Passed: tests and guardrail. Failed: no live reuse line in the window. Next: `measure-url-reuse-next-2026-11-24-grok`.

## Results (immutable)

2026-11-24T06:46-05:00 local tests:

```text
Ran 3 tests in 0.016s
OK
url-keys reused n=1 rev=5
url-keys scanned n=1 rev=2
```

Repeat: `.venv/bin/python3 -m unittest scripts.test_dedup_listings_urls`

Pi: rsync `scripts/dedup_listings.py` only (diff versus the live file was this hash reuse). SIGTERM poll pid 326159; new pid 328615 started 11:46:44 UTC. `NRestarts=0`, health 200. Four-minute watch found no `url-keys reused`.

```text
[11:49:39] url-keys scanned n=123777 rev=2436 11.10s
jobs 37355 rev 2438 job_search 37355
HEALTH 200
```

The 11:49:39 line is the cold derive after recycle. Revision later read 2438 with no second url-keys line, so the window ended before the next qualify.

## Addendum

2026-11-24T12:04:38Z poll log, before the poll recycle in `prune-root-listings-2026-11-24-grok`: `url-keys reused n=123778 rev=2452 0.98s`. The 4-minute window on this node still had no reuse line; this later line is the live confirmation. No new URL-cache node.
