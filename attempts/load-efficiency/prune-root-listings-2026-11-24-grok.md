# prune-root-listings-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — measure-side-bottlenecks-2026-11-24-grok
- **type** — change
- **files** — `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`
- **since** — 2026-11-24T07:05-05:00

## Intent

Drop listing dumps that sit directly under `listings/` and are already older than the two-day keep, without touching poll scratch the pruner already handles.

## Hypothesis

If the retention tick also unlinks regular files directly under `listings/` older than two days, then that pile moves from 915 files / 913177545 bytes to 0 files while poll young files stay ≥ 8000 and jobs stay ≥ 37355.

Belief this fork changes: n/a — root. The measure showed the poll pruner never walks those root files.

## Metric

- **name** — regular files directly under `listings/` with mtime older than 2 days, and their bytes
- **baseline** — 915 files, 913177545 bytes, newest age 5383121s; poll young files 8901
- **target** — 0 such files and 0 bytes; poll young files ≥ 8000; jobs ≥ 37355; health 200
- **guardrail** — no autofill; `listings/poll` files younger than 2 days stay; jobs not down; health 200 after one poll recycle
- **repeat** — `python3 -m unittest scripts.test_listing_retention`; Pi count of top-level `listings/*` with mtime older than 172800s

## Change

`prune_old_poll_listings(..., descend=False)` unlinks only files directly in the directory. The retention tick calls that on `listings/` after the existing `listings/poll` batch.

## Evidence

pass. Root files older than 2 days: 913 / 913146249 bytes → 0 / 0 in 0.022s. Poll young 8912, jobs 37355, health 200.

Verdict: pass. root-old bytes 913146249 → 0 (target 0). Guardrail: held.

## Results (immutable)

Unit test on the Mac, `.venv/bin/python3 -m unittest scripts.test_listing_retention`:

```text
Ran 4 tests in 0.023s
OK
```

`test_descend_false_leaves_poll_subdirectory` deleted the root file and left `poll/old-batch.json`.

Pi rsync of `scripts/listing_retention.py`, `scripts/continuous_poll.py`, `scripts/test_listing_retention.py`. SIGTERM poll pid 328615. New pid 330960. `NRestarts=0`, health 200, `degraded_reasons` [].

The new poll had not merged within 90s (`merge writer started` only), so the first unlink was the deployed function, not a log line yet:

```text
before 913 913146249
stats {'deleted': 913, 'bytes': 913146249, 'scanned': 915, 'capped': False, 'root': 'listings'}
elapsed_s 0.022
after 0 0
poll_young 8912 poll_old 15
jobs 37355
health 200
```

Repeat: Pi `listings/` top-level files with mtime older than 172800s. Poll pid 330960 started after the rsync, so later merges call the same `descend=False` path.

## Addendum
