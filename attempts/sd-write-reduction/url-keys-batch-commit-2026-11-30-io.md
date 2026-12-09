# url-keys-batch-commit-2026-11-30-io

- **owner** — cursor:io
- **status** — closed
- **parent** — baseline-io-2026-11-30-io
- **type** — change
- **files** — `scripts/jobs_db.py` (`insert_url_keys` only), `scripts/test_jobs_db.py`
- **since** — 2026-11-30T16:45-05:00

## Intent

Make each `insert_url_keys` call one `synchronous=FULL` transaction instead of one autocommit per key, so the `url_keys` rebuild stops issuing a WAL fsync and a jbd2 commit for every URL key.

## Hypothesis

If `jobs_db.insert_url_keys` wraps its `executemany` chunks in a single `BEGIN IMMEDIATE … COMMIT`, then `mmcblk1` writes move from 75.3–88.5 MB/min (108–127 GB/day) to ≤ 40 MB/min, and `jobs.db-wal` fsyncs per inserted key drop from ~1.0 to ≤ 0.01. `synchronous=FULL` and `mmap_size=0` stay, the rebuilt `url_keys` count is ≥ the pre-change set, and all 26 poll sources stay enabled with unchanged intervals.

Belief this fork changes (forks only): n/a — change from the measure node.

## Metric

- **name** — `mmcblk1` MB/min over a 75 s `/proc/diskstats` window (task metric); secondary: `jobs.db-wal` `ext4_sync_file_enter` count ÷ `url_keys` `INSERT` steps during a rebuild (uprobe).
- **baseline** — 75.3 / 88.5 MB/min; 1439 fsyncs / 1437 inserts = 1.00 per key (`baseline-io-2026-11-30-io`).
- **target** — ≤ 40 MB/min; ≤ 0.01 fsync per key; unit test: 600 inserted keys produce < 50 WAL frames (per-row autocommit produces ≥ 600).
- **guardrail** — `PRAGMA synchronous=FULL` / `mmap_size=0` unchanged; `url_keys` count after rebuild ≥ pre-change count; `/api/system-health?fresh=1` HTTP 200, `integrity_ok: true`, score 100; 26 poll sources enabled, intervals unchanged; LinkedIn Chromium (pid 70285) still alive.
- **repeat** — `ssh root@100.126.51.72 'python3 /tmp/io_trace.py 75'`; `bash /tmp/sql_trace.sh 20`; `.venv/bin/python -m pytest scripts/test_jobs_db.py scripts/test_known_job_urls.py`.

## Change

`scripts/jobs_db.py` `insert_url_keys`: `BEGIN IMMEDIATE` before the 400-row `executemany` chunks, `COMMIT` after, `ROLLBACK` + re-raise on error. Test `test_insert_url_keys_commits_once_per_call` added to `scripts/test_jobs_db.py`. Deployed to the Pi 21:43:46 UTC (backups `scripts/jobs_db.py.bak-sdwrite-20261130T214346Z`, `scripts/test_jobs_db.py.bak-sdwrite-20261130T214346Z`); `jobhunter-prod` restarted once at 21:44:07 UTC.

## Evidence

Verdict: partial. passed: WAL fsync per key 1.00 → 0.0026 (target ≤ 0.01); steady-state `mmcblk1` 75.3 / 88.5 → 17.1 MB/min (target ≤ 40) with no rebuild running; key set equivalent; FULL sync kept. failed: one batched full rebuild still writes ~580 MB in ~60 s (462 MB/min burst), so the sustained rate depends on rebuild cadence and is not bounded ≤ 40 MB/min. next: fork `url-keys-diff-sync-2026-11-30-io` (write only the diff in one transaction). Guardrail: held.

## Results (immutable)

Local tests: `.venv/bin/python -m pytest scripts/test_jobs_db.py -k insert_url_keys_commits` failed before the change (`359 not less than 50` WAL frames for 600 keys) and passed after. Suite `scripts/test_jobs_db.py scripts/test_known_job_urls.py scripts/test_jobs_db_skip_urls.py scripts/test_continuous_poll.py`: 120 passed.

Pi diff vs the running copy: one hunk (lines 3130–3143). `md5` local = Pi = `7666aaf9d80e0d19b349b5c33ac8cf51`. Pi has no pytest in `.venv`.

Post-restart steady state (`python3 /tmp/io_trace.py 75`, 21:45:30 UTC, no rebuild running):
`{"window_s": 75.4, "mmcblk1_MB": 21.54, "MB_per_min": 17.14, "GB_per_day": 24.7, "jbd2_logged_MB": 0.76, "jbd2_commits": 9, "writepages_data_MB": 20.52}`. Top files: `continuous_poll_state.json` 11.3 MB (two inodes, ~6 rewrites of 1.9 MB), `ats_board_activity.json` 4.2 MB, `jobs.db-wal` 2.5 MB (0 fsync), `http_cache.db-wal` 0.9 MB. SQL probe (30 s): no `url_keys` inserts; no `jobs.db-wal` fsyncs.

No natural rebuild fired during a 25 min watch (`/tmp/rebuild_watch.py 1500`, 21:47–22:12). Cause: `refresh_poll_skip_urls_after_merge` resets the in-memory skip TTL on every merge with added ids.

A/B on a tmpfs snapshot (`/tmp/sdw_ab.sh`: SQLite backup API from `mode=ro`, libc `fsync`/`fdatasync` uprobes, `rebuild_store_url_keys(force=True)`):
- new: `url_keys=293216 secs=21.0 fsync_calls=766`
- old (backup module): `url_keys=293218 secs=1656.3 fsync_calls=294766`
- The +2 keys come from `blocked_urls.json` changing at 22:21:58 UTC. That is between the new run (~22:13) and the old run's end-of-loop blocked-list load (~22:40); `blocked_keys_now=235048`.

Live `url_keys` before the manual rebuild: 22,965 of 293k. The 21:44 restart killed the in-flight 68 min rebuild, and the pre-restart session was also mid-rebuild (14,168 at 21:41).

Live SD rebuild (one-off `rebuild_store_url_keys(force=True)` process with the new module, under `io_trace.py 75`, ~22:41 UTC): `LIVE_REBUILD url_keys 293220 secs 58.0`; window `{"mmcblk1_MB": 579.6, "MB_per_min": 462.0, "jbd2_logged_MB": 11.65, "jbd2_commits": 437}`; `jobs.db-wal` 453.5 MB flushed (402 fsyncs), `jobs.db` 103.2 MB (checkpoint). The `url_keys` table + autoindex is 46.1 MB (`dbstat`), so a clear-and-reinsert rewrites ~10× its size. By comparison, the old rebuild cost ~43.6 KB per key (baseline window: (28.44 WAL + 33.26 jbd2 + 6.72 db) MB / 1569 keys), about 12.8 GB per full rebuild.

## Addendum
