# measure-rev-scan-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — dedup-url-cache-2026-11-24
- **type** — measure
- **files** — none
- **since** — 2026-11-24T06:36-05:00

## Intent

Record how often `jobs.db` revision moves versus how often the dedup URL cache scans, so the next edit has a baseline.

## Hypothesis

If this window is read-only, then the revision delta and the `url-keys scanned` count are the baseline for any later cache-key change, and poll coverage stays up.

Belief this fork changes: n/a — measure, not a fork.

## Metric

- **name** — `meta.revision` delta and `url-keys scanned` lines over one ~40s Pi sample
- **baseline** — this node is the baseline
- **target** — both numbers recorded from the commands below
- **guardrail** — no restart, no product edit, `GET /api/health` 200 at the end
- **repeat** — Pi: read `meta.revision`, sleep 40, read it again; `grep "url-keys scanned" logs/jobhunter-poll.log | tail`

## Change

none

## Evidence

pass. 40s sample: revision delta 0 (2418→2418), `url-keys scanned` count 3→3. Health 200. No product edit.

## Results (immutable)

2026-11-24T06:37-05:00, Pi, read-only.

```text
rev1 2418
scans1 3
rev2 2418
scans2 3
[11:26:30] url-keys scanned n=123770 rev=2412 10.88s
[11:27:22] url-keys scanned n=123770 rev=2415 10.11s
[11:32:21] url-keys scanned n=123770 rev=2418 11.14s
health 200
```

Repeat: read `meta.revision`, `grep -c "url-keys scanned"`, sleep 40, read both again.

Baseline for a later fork: a full scan is about 11s and 123,770 keys, and it tracks revision (2412, 2415, 2418). While revision stayed 2418, scan count did not rise. This window does not show a revision bump with an unchanged URL set, so it does not justify changing the cache key.

## Addendum
