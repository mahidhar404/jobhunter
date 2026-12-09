# ats-activity-batch-2026-12-01-io3

- **owner** — cursor:io3
- **status** — closed
- **parent** — poll-state-batch-2026-11-30-io2
- **type** — change
- **files** — `scripts/ats_board_activity.py`, `scripts/scrape_ats.py`, `scripts/test_ats_board_activity.py`
- **since** — 2026-12-01T06:55-05:00

## Intent

Coalesce per-board `logs/ats_board_activity.json` updates within each `scrape_ats.py` batch into a single atomic write on batch exit (or at most once per 30 s for long batches).

## Hypothesis

If `ats_board_activity` buffers `record_fetch` and `record_listings_fingerprint` operations in memory during a `batch_activity()` context (flushing atomically under `flock` on context exit or every 30 s, while merging against fresh disk state and serving read-your-own-writes from memory) and `scrape_ats.fetch_board_listings` runs inside `batch_activity()`, then per-batch rewrites of `logs/ats_board_activity.json` drop from `2 * N` writes (65 rewrites / ~54.5 MB per 75 s baseline on Pi) to 1 write per batch (≤ 4 rewrites / ≤ 3.4 MB per 75 s, >90% reduction) without changing the JSON schema, cross-process merge safety, board coverage, or freshness.

Belief this fork changes (forks only): n/a — new change node following `poll-state-batch-2026-11-30-io2`.

## Metric

- **name** — atomic disk writes to `ats_board_activity.json` per multi-board batch (local unit test spy count) and projected Pi rewrites / MB per 75 s
- **baseline** — 2 writes/board (`2 * N` per N-board batch); 65 rewrites / 75 s (~52–55 MB in 75 s, ~8 MB/min sustained) on Pi
- **target** — 1 atomic write per N-board batch (≤ 4 rewrites / 75 s on Pi) with 100% board records preserved
- **guardrail** — exact JSON schema preserved; standalone `record_fetch`/`record_listings_fingerprint` outside batch still persist immediately; cross-process concurrent updates merged without loss; all existing `scrape_ats` / `ats_board_activity` / discovery tests pass; no `dashboard/`, `jobs_db.py`, `continuous_poll.py`, autofill, or Pi edits
- **repeat** — `.venv/bin/python -m pytest scripts/test_ats_board_activity.py scripts/test_scrape_ats_platforms.py scripts/test_discovery_incremental.py scripts/test_report_probe_yield.py scripts/test_report_board_misses.py -q`

## Change

1. `scripts/ats_board_activity.py`:
   - Added reentrant `batch_activity(flush_interval_s=30.0)` context manager, `flush_activity()`, and `atexit` safety flush.
   - Buffered `record_fetch` and `record_listings_fingerprint` as per-board delta ops (`_PENDING[path][(plat, slug)]`) while inside `batch_activity()`, preserving immediate disk persistence outside a batch.
   - `get_activity` overlays pending ops on cached disk state for read-your-own-writes consistency.
   - `_flush_locked` acquires exclusive `flock`, reloads fresh disk state (`_load_unlocked(force_reload=True)`) to preserve concurrent writes from other processes, applies all buffered ops in order, and performs one atomic `.json.tmp` + `os.replace` write.
2. `scripts/scrape_ats.py`:
   - Wrapped the worker-pool execution in `fetch_board_listings()` with `with batch_activity():` so all `record_listings_fingerprint` and `record_fetch` calls in an ATS batch coalesce into a single atomic write on batch exit (or at most once per 30 s for long COLD runs).
3. `scripts/test_ats_board_activity.py`:
   - Added 5 unit tests covering batch write coalescing (20 ops / 10 boards → 1 write), concurrent external-writer merge safety, exception-path flush, periodic 30 s flush interval, and end-to-end `scrape_ats.fetch_board_listings` coalescing (6 boards / 12 ops → 1 write).

## Evidence

Verdict: pass. Per-batch atomic writes: `2 * N` (12 writes for 6 boards, 20 writes for 10 boards; Pi baseline 65 rewrites / 75 s, ~52–55 MB) → 1 atomic write per batch (projected ~2–4 rewrites / 75 s, ~1.7–3.4 MB on Pi; >93% reduction). Guardrail: held (153 passed, 1 skipped; exact JSON schema, standalone immediate persistence, cross-process merge safety, zero Pi/dashboard/DB/autofill edits).

## Results (immutable)

- Command:
  `.venv/bin/python -m pytest scripts/test_ats_board_activity.py scripts/test_scrape_ats_platforms.py scripts/test_discovery_incremental.py scripts/test_poll_units.py scripts/test_report_probe_yield.py scripts/test_report_board_misses.py -v`
- Result: `153 passed, 1 skipped in 0.98s` (the 1 skipped test is `LiveProbeTests::test_live_boards`).
- `scripts/test_ats_board_activity.py`: `11 passed` (6 existing + 5 new):
  - `test_batch_coalesces_many_updates_into_single_atomic_write`: 20 ops across 10 boards → `write_calls == 0` mid-batch, `write_calls == 1` on exit; all 10 boards persisted accurately.
  - `test_batch_preserves_concurrent_external_writes_on_flush`: external process write merged cleanly with batched updates.
  - `test_batch_flushes_on_exception`: buffered updates flushed in `finally` on exception.
  - `test_batch_periodic_flush_interval`: 30 s interval flushes mid-batch and remaining updates on exit (2 writes total).
  - `test_scrape_ats_fetch_board_listings_coalesces_activity_writes`: 6 boards (12 ops) in `fetch_board_listings` → `write_calls == 1`, all 6 board records intact.
- Local-only workspace verification; not deployed to Pi (per task guardrail).

## Addendum
