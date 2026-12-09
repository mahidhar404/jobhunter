# prior-lossless-2026-11-23

Recorded 2026-11-24 from the 2026-11-23 efficiency pass. This document is the immutable record of that attempt. Do not edit the result blocks below. Append only.

## Intent

Cut Pi CPU and RSS without dropping poll sources, dedup rules, or job rows.

## Hypothesis

Full-store hydrates and overlapping maintenance were the waste. URL-column reads, a slim JD selector, a maintenance lock with nice, serial stamp threads, and a small SQLite cache would lower RSS and load while the same sources kept running.

## Change

Shipped to `/home/yoges/job-hunter-staging` and restarted `jobhunter-prod.service` once on 2026-11-23:

- `scripts/dedup_listings.py` streams `iter_job_url_columns` (owned URL rules kept).
- `scripts/backfill_missing_jds.py` selects drip targets from slim SQL and writes per id.
- `scripts/poll_batch_pipeline.py` updates JD, tag, and prune per id.
- `scripts/maintenance_priority.py` plus call sites in poll merge, worker backfill, and Discover children. Scrapers were not wrapped.
- `dashboard/server.py` runs stamp backfills one at a time and drops the jobs snapshot after each.
- `scripts/jobs_db.py` sets a 16 MiB page cache and 64 MiB mmap.

## Evidence

partial. Load and the JD-drip RSS fell. Poll stayed on. A later JD drip was still CPU-heavy, and one merge child still used a lot of RAM.

## Results (immutable)

Before, Pi, 2026-11-23 ~18:46 ET:

- load 3.37, 3.37, 4.00
- jobs 36770
- server.py RSS 1311476 KB, about 58% CPU
- backfill_missing_jds.py --force --limit 5 RSS 728840 KB, about 93% CPU, overlapping a merge
- continuous_poll.py RSS 473512 KB
- jobhunter.worker RSS 385612 KB
- 23 sources on; Adzuna IN and Internshala off
- poll running

After restart, same day ~18:52–18:57 ET:

- load about 1.8 immediately, then about 2.5
- jobs 36770 then 36775
- server.py about 37 MiB before stamps, about 600 MiB while one stamp ran
- backfill --limit 5 about 110–165 MiB and still near 100% CPU
- poll on, user_poll_enabled true, same 23 sources
- unit tests after the selector fix: `IterBackfillCandidatesTests.test_limit_two_sqlite_stream_skips_full_read` OK in 0.007s

## Documents

This file is the full record for the node.
