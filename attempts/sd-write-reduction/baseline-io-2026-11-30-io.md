# baseline-io-2026-11-30-io

- **owner** — cursor:io
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none (Pi-side read-only sampler in `/tmp/io_sample.py`, not a repo path)
- **since** — 2026-11-30T16:35-05:00

## Intent

Record the baseline microSD (`mmcblk1`) write rate and attribute it to processes and files so the change node targets the real top writer.

## Hypothesis

n/a — measure node. Expect one or two writers (poll state JSON, SQLite WAL, or Chromium profile) to account for >50% of `write_bytes`.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — `mmcblk1` sectors written delta (field 10 of `/proc/diskstats`) × 512 over a 75 s window → MB/min and projected GB/day; per-process `/proc/<pid>/io` `write_bytes` / `wchar` delta over the same window; files with mtime inside the window (size, path).
- **baseline** — this node is the baseline.
- **target** — n/a (measure).
- **guardrail** — read-only on Pi; no service restart.
- **repeat** — `ssh root@100.126.51.72 'python3 /tmp/io_sample.py 75'` (script body in Results).

## Change

none

## Evidence

Verdict: pass (measure). Baseline `mmcblk1` = 75.3 MB/min (108.5 GB/day) and 88.5 MB/min (127.4 GB/day) in two 75 s windows. Single cause named: per-key autocommit in `jobs_db.insert_url_keys` during `rebuild_store_url_keys` → ~1 WAL fsync + 1 jbd2 commit per URL key (61 of 111 MB in window 2). Guardrail: held (read-only, no restart).

## Results (immutable)

Kernel `6.6.98-vendor-sun60iw2` has no `CONFIG_TASK_IO_ACCOUNTING`: `/proc/<pid>/io` does not exist for any pid, so per-process `write_bytes`/`wchar` are unavailable. Attribution used ftrace tracepoints instead (root, output streamed to tmpfs `/tmp`). Lifetime counter at 21:33 UTC: 805,872,416 sectors written (412.6 GB) in 3 d 15 h uptime. `/var/log` is already on zram; `/tmp` is tmpfs; root ext4 `commit=120`.

**Window 1** (`/tmp/io_sample.py 75`: diskstats + inotify over `/home/yoges`, `/root`, `/var/lib`, `/var/log.hdd`, `/var/cache`, `/etc`):
`{"window_s": 75.5, "mmcblk1_MB": 94.78, "MB_per_min": 75.33, "GB_per_day": 108.5, "writes_completed": 1971}`.
inotify churn: `jobs.db-wal` recreated 98×, `poll_metrics.jsonl` 576 close-writes, `ats_board_activity.json` 65 atomic rewrites (0.84 MB each), `continuous_poll_state.json` 6 rewrites (1.92 MB each), `http_cache.db-wal` 135 modifies.

**Window 2** (`/tmp/io_trace.py 75`: events `ext4_da_write_begin`, `ext4_writepages_result`, `ext4_sync_file_enter`, `jbd2_run_stats`, `block_rq_issue`; dev 179,1):
`{"window_s": 75.1, "trace_lines": 42070, "mmcblk1_MB": 110.74, "MB_per_min": 88.46, "GB_per_day": 127.4, "blk_rq_write_MB": 110.77, "jbd2_logged_MB": 39.76, "jbd2_commits": 1573, "writepages_data_MB": 70.33, "logical_write_MB": 62.91}`

Physical writes by issuing comm: python3 68.89 MB, jbd2/mmcblk1p1 33.26 MB, kworkers ~8 MB, Chromium (ThreadPoolForeg) 0.13 MB.

Data flushed per file (writepages / fsync count):

| file | flushed MB | fsyncs |
|---|---|---|
| `data/jobs.db-wal` | 28.44 | 1569 |
| `logs/continuous_poll_skip_urls.json` (16.0 MB file) | 20.70 | 0 |
| `logs/continuous_poll_state.json` (1.92 MB) | 8.29 | 0 |
| `data/jobs.db` (checkpoint) | 6.72 | 6 |
| `logs/ats_board_activity.json` (0.84 MB) | 3.36 | 0 |
| `data/http_cache.db-wal` + `.db` | 1.83 | 3 |
| `logs/poll_metrics.jsonl` | 0.10 | 0 |

Writers by thread: TID 1209863 (pid 1209849 `scripts/continuous_poll.py`) 34.7 MB logical + 1559 fsyncs; TID 1209865 (same pid) 17.9 MB (skip-urls JSON); short-lived `scrape_ats` children ~0.84 MB each (`ats_board_activity.json`). jbd2 commits (1573) ≈ WAL fsyncs (1569): every WAL fsync forces a journal commit (~25 KB each).

**SQL probe** (`/tmp/sql_trace.sh 20`: uprobe `sqlstep` on `libsqlite3.so.0.8.6:0x1086ec`, `sql=+0(+248(%x0)):string`, where 248 = `Vdbe.zSql` offset from `sqlite3_sql` disassembly):
- TID 1209863: `INSERT OR IGNORE INTO url_keys(key) VALUES (?)` × 1437, fsync × 1439 in 20 s; `SELECT job_url, apply_url, ...` (from `iter_job_url_columns`) × 433; `CREATE TABLE IF NOT EXISTS url_keys` + connect PRAGMAs × 4 (one per `insert_url_keys` call, ~360 keys per call).
- Only other writers: worker 2 COMMITs, dashboard read-only.

Code path: `continuous_poll.prepare_skip_urls` (skip file older than 900 s) → `known_job_urls.refresh_skip_url_cache` → `rebuild_store_url_keys` (TTL `_URL_KEYS_TTL_S = 900`) → `clear_url_keys` + `jobs_db.insert_url_keys` per ~400-key batch. `connect()` uses `isolation_level=None` (autocommit) and `insert_url_keys` runs `executemany` with no `BEGIN`, so each row is its own `synchronous=FULL` transaction.

Live DB at 21:41 UTC: `url_keys` = 14,168 rows mid-rebuild (vs ~200k keys in the 16 MB skip file), `url_keys_built_at` 20:34:16 UTC, jobs 41,427. At ~72 keys/s, a full rebuild takes about 45 min and restarts 15 min after it finishes. That is a ~75% duty cycle of per-key fsyncs, and `url_keys` dedup membership stays mostly empty while it runs.

Secondary writers (cuts for later nodes): skip-urls 16 MB base rewrite, `continuous_poll_state.json` 1.9 MB rewrite ~5×/min, `ats_board_activity.json` 0.84 MB rewrite per ATS child.

## Addendum
