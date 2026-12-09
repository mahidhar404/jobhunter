# measure-url-reuse-next-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — url-hash-reuse-2026-11-24-grok
- **type** — measure
- **files** — none
- **since** — 2026-11-24T06:52-05:00

## Intent

Score the next url-keys line after the cold scan so the hash reuse is either confirmed or shown to miss.

## Hypothesis

If the next qualify after the rev 2436 cold scan runs against unchanged URL columns, the log line is `url-keys reused` in ≤4s. If the columns changed, the line is `url-keys scanned` and `n` is not 123777.

Belief this fork changes: the 4-minute window ended before a second qualify, not because the hash check failed.

## Metric

- **name** — kind, `n`, and seconds on the next `url-keys reused` or `url-keys scanned` line after `rev=2436`
- **baseline** — cold scan `[11:49:39] url-keys scanned n=123777 rev=2436 11.10s`
- **target** — `reused` with seconds ≤ 4, or `scanned` with `n` ≠ 123777. A `scanned` line with `n` = 123777 and seconds > 8 is fail.
- **guardrail** — no product edit, no restart, health 200, jobs ≥ 37355
- **repeat** — Pi: `grep -E "url-keys (reused|scanned)" logs/jobhunter-poll.log` and take the first line after rev 2436

## Change

none

## Evidence

pass. Next line after the cold scan: `url-keys scanned n=123778 rev=2440 11.42s` (n 123777→123778). Health 200. Jobs 37355.

## Results (immutable)

2026-11-24T06:53-05:00, Pi, read-only watch after the rev 2436 cold scan.

```text
NEXT [11:53:18] url-keys scanned n=123778 rev=2440 11.42s
jobs 37355 rev 2440
HEALTH 200
```

`n` moved 123777→123778, so a full derive is the declared pass for a changed column set. Seconds 11.42s, in the same band as the 11.10s cold scan. This line is not a live `url-keys reused`. The reuse path is still the unit test only.

Repeat: first `url-keys` line in `logs/jobhunter-poll.log` after `rev=2436`.

## Addendum
