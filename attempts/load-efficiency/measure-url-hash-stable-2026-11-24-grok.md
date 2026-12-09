# measure-url-hash-stable-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — measure-rev-scan-2026-11-24-grok
- **type** — measure
- **files** — none
- **since** — 2026-11-24T06:42-05:00

## Intent

Record whether a raw URL-column hash stays put across a `jobs.db` revision bump, and how many seconds that hash takes compared with the 10s key derive.

## Hypothesis

If this window is read-only, then the hash seconds and the before/after hash across one revision change are the baseline for a later cache reuse, and poll coverage stays up.

Belief this fork changes: the prior 40s window saw revision delta 0, so it could not show an unchanged URL-column hash. This node waits for a bump or records that none happened.

## Metric

- **name** — seconds to sha256 the raw URL columns, revision before/after, and whether the two hashes match
- **baseline** — this node is the baseline for hash cost. Poll log derive scans in the same hour are 10.12–11.51s (`url-keys scanned`).
- **target** — hash seconds recorded, both revisions recorded, and match/mismatch recorded. A window with no revision change still records that and the hash seconds.
- **guardrail** — readonly SQLite URI, no product edit, no restart, `GET /api/health` 200 at the end
- **repeat** — Pi: hash `job_url`, `apply_url`, `source_url`, `alternate_urls`, `posting_key` via the URL-column SQL; poll `meta.revision` until it changes or 150s elapses; hash again; curl health

## Change

none

## Evidence

pass. Quiet hash 0.763s at revision 2428 (37352 rows). After the bump, hash 2.812s at revision 2429 (37354 rows), hashes differ. Health 200. No product edit.

## Results (immutable)

2026-11-24T06:43-05:00, Pi, read-only. `ORDER BY id` sha256 of `job_url`, `apply_url`, `source_url`, `alternate_urls`, `posting_key`.

```text
rev1 2428 rows 37352 hash_s 0.763 fp f358edaa3d8e971e
block_keys_sample n=800 s=0.030 keys=1497
rev2 2429 rows 37354 hash_s 2.812 fp 03191a2bd7b7e4be match False waited 10s
HEALTH 200
```

Poll log derive scans in the same hour, for comparison: 10.12s, 10.69s, 11.07s (`url-keys scanned`). The bump that landed during this window added two rows, so the raw-column hash changed. The hash pass is the baseline cost (0.763s quiet, 2.812s while the poll was also scanning). `block_keys_for_url` on 800 URLs was 0.030s, so that helper is not the 11s.

Repeat: Pi python, readonly URI, hash the five URL fields, poll `meta.revision` until it changes or 150s, hash again, `GET /api/health`.

## Addendum
