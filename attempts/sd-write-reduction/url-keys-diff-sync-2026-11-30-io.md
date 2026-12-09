# url-keys-diff-sync-2026-11-30-io

- **owner** — cursor:io
- **status** — closed
- **parent** — url-keys-batch-commit-2026-11-30-io
- **type** — fork
- **files** — `scripts/jobs_db.py` (new `replace_url_keys`), `scripts/known_job_urls.py` (`rebuild_store_url_keys`), `scripts/test_known_job_urls.py`
- **since** — 2026-11-30T17:50-05:00

## Intent

A `url_keys` rebuild writes only the keys that changed, in one transaction, instead of clearing and re-inserting all ~293k keys.

## Hypothesis

If `rebuild_store_url_keys` streams the desired keys into a TEMP table, then deletes the stale rows and inserts the missing ones in one `BEGIN IMMEDIATE` transaction, then `mmcblk1` bytes per live rebuild move from 579.6 MB (462 MB/min burst) to ≤ 10 MB, and a 75 s window that contains a rebuild stays ≤ 40 MB/min. The final `url_keys` set must equal the clear+reinsert result, and `url_keys` must never drop below its pre-rebuild count mid-rebuild.

Belief this fork changes: the parent assumed fsync count was what drove rebuild cost. Measurement shows page rewrite volume is the driver: re-inserting every key into a 46 MB b-tree pair rewrites ~10× its size even when batched.

## Metric

- **name** — `mmcblk1` MB written during a live one-off `rebuild_store_url_keys(force=True)` under `io_trace.py 75` (MB in window and MB/min); unit: WAL frames for a no-op second rebuild.
- **baseline** — 579.6 MB / 462 MB/min (parent Results); clear+reinsert unit test ≥ 100 WAL frames for an unchanged 600-key set.
- **target** — ≤ 10 MB rebuild-attributable (`jobs.db-wal` + `jobs.db`) and window ≤ 40 MB/min; unit < 10 WAL frames for an unchanged set.
- **guardrail** — final key set == desired set (stale keys removed, new keys added); `url_keys` count ≥ pre-rebuild count during the rebuild (no empty window); FULL sync / mmap 0 unchanged; health 200 / integrity / score 100; 26 sources; Chromium alive; no service restart (one restart already used in the parent).
- **repeat** — `.venv/bin/python -m pytest scripts/test_known_job_urls.py scripts/test_jobs_db.py`; Pi: `python3 /tmp/io_trace.py 75` around a one-off `rebuild_store_url_keys(force=True)`.

## Change

- New `jobs_db.replace_url_keys(keys, path=)` stages keys in `temp.url_keys_next` (one `BEGIN` touching only temp). It then runs one `BEGIN IMMEDIATE`: `DELETE … WHERE key NOT IN temp`, then `INSERT OR IGNORE … SELECT FROM temp`, then `COMMIT`. Returns `(added, removed)`.
- `known_job_urls.rebuild_store_url_keys` streams the same desired keys (URL columns + blocked set) into `replace_url_keys` instead of calling `clear_url_keys` + `insert_url_keys`.
- Added test `test_rebuild_store_url_keys_writes_only_the_diff` in `scripts/test_known_job_urls.py`.
- Deployed 22:47:40 UTC with backups `scripts/{jobs_db.py,known_job_urls.py,test_known_job_urls.py}.bak-sdwrite-20261130T224740Z`. **No restart** (the parent used the one allowed restart), so the running poll process (pid 1224161) still holds the parent's batched code in memory until its next restart. Fresh processes (one-off rebuild, subprocess children) load the new code from disk.

## Evidence

Verdict: pass. Live rebuild SD writes 579.6 MB (462 MB/min) → whole 75 s window 33.1 MB (26.4 MB/min), with `jobs.db-wal` 2.84 MB (target ≤ 10 MB, ≤ 40 MB/min). Rebuild time 58.0 s → 16.2 s. Guardrail: held. Key set identical to clear+reinsert, including a damaged copy; `url_keys` min 293,220 = pre-rebuild count over 70 one-second samples; FULL / mmap 0 unchanged; health 200 / integrity ok / score 100; 26 of 26 sources enabled; Chromium pid 70285 alive.

## Results (immutable)

Local tests: the new test failed before the change (`AssertionError: url_keys emptied mid-rebuild`) and passed after. `scripts/test_known_job_urls.py scripts/test_jobs_db.py scripts/test_jobs_db_skip_urls.py scripts/test_continuous_poll.py`: 121 passed. Wider sweep (16 files: apply_urls, ashby_owned_urls, blocked_urls_batch, dedup_listings_urls, heal_owned_url_open_dupes, jobs_db, jobs_db_skip_urls, jobs_lock_single, known_job_urls, poll_batch_pipeline, region_unknown, resolve_apply_urls, scrape_builtin_url, write_discovered_jd/slim/tombstone): 258 passed.

Correctness A/B on a Pi tmpfs snapshot (`/tmp/sdw_ab2.sh`; b = deployed parent code, c = this node):
```
SNAP url_keys 293220
RUN mode=c db=sdw_c.db pre=293220 url_keys=293220 secs=16.8
RUN mode=c db=sdw_cd.db pre=288320 url_keys=293220 secs=19.5   # 5000 keys dropped + 100 stale added first
RUN mode=b db=sdw_b.db pre=293220 url_keys=293220 secs=20.1
SAME c_vs_b: yes
SAME damaged_c_vs_b: yes
STALE_LEFT 0
```

md5 local = Pi: `jobs_db.py c2df3c6e…d528`, `known_job_urls.py cb56cd95…e39a`, `test_known_job_urls.py a38bf15b…2e55741`.

Live SD (one-off `rebuild_store_url_keys(force=True)` process under `python3 /tmp/io_trace.py 75`, ~22:48 UTC): `LIVE_REBUILD2 url_keys 293220 secs 16.2`; window `{"mmcblk1_MB": 33.1, "MB_per_min": 26.42, "GB_per_day": 38.0, "jbd2_logged_MB": 1.44, "jbd2_commits": 23}`. Files: inode 280196 7.24 MB (last mapped to `continuous_poll_skip_urls.json.delta`, which is 90 bytes afterwards, so this is inode reuse by another short-lived file and stays unattributed; the rebuild writes only `jobs.db*`), `ats_board_activity.json` 5.91 MB, `continuous_poll_state.json` 9.41 MB (two inodes), `jobs.db-wal` 2.84 MB (16 fsyncs), `jobs.db-shm` 1.82 MB. `url_keys` sampled 70× at 1 s: min 293,220, max 293,222.

Steady state afterwards (22:50 UTC, `io_trace.py 75`): `{"mmcblk1_MB": 37.94, "MB_per_min": 30.27, "GB_per_day": 43.6, "jbd2_commits": 27}`.

Health (`GET /api/system-health?fresh=1` on 127.0.0.1:8788, 22:49 UTC): HTTP 200, `status green`, `integrity_ok True`, overall `healthy 100`, fail 0, warn 0. Sources 26, enabled 26, disabled 0, open circuits 0; `state_age_s 53.9`. `jobhunter-prod` active. Chromium pid 70285 elapsed 3-11:46 (never restarted). On disk: `_SQLITE_SYNCHRONOUS_DEFAULT = "FULL"`, `_SQLITE_MMAP_BYTES = 0`.

Interval check: learned `interval_s` differs from the 21:43 snapshot for 4 sources: ashby 1200→2400 (back to 1200 in the state file at 22:51), greenhouse 7200→1200, himalayas 1800→900, jobicy 7200→3600. These are written by `poll_adaptive.apply_learned_interval` / `poll_units` EWMA backoff after every run (three of the four got faster). No poll config, interval, source, or term code was edited in this task.

ftrace cleanup: `buffer_size_kb` reset to 1408, no uprobes, no events enabled.

## Addendum
