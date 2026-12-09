# db-repair-2026-12-06-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — empty-replies-2026-12-06-cursor-grok47
- **type** — change
- **files** — none (Pi operational DB rebuild/swap only; no repo product edits)
- **since** — 2026-12-06T04:44-05:00

## Intent

Rebuild and swap the corrupt Pi `data/jobs.db` per the Nov 27 runbook (`attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md`) so `/api/stats`, `/api/jobs`, and poll merges succeed again.

## Hypothesis

If `jobhunter-prod` is stopped, corrupt `data/jobs.db` (and `-wal`/`-shm` sidecars) is backed up to a dated backup directory, `data/jobs.db` is rebuilt via rowid-batched `payload_json` copy (plus `meta` and `work_queue`) verified `ok` by `PRAGMA quick_check` and `PRAGMA integrity_check` before atomic swap, and `jobhunter-prod` is started, then `PRAGMA quick_check` moves from `database disk image is malformed` to `ok`, `/api/stats` and `/api/jobs?limit=1` move from `000`/0 B (rc 52) to `200` JSON, total job row count is preserved, and poll merges write cleanly without breaking `/portal` `200` or `/api/u/auth/me` `401`.

Belief this fork changes (forks only): n/a — solving child of `empty-replies-2026-12-06-cursor-grok47` (Yogesh approved DB repair on Pi).

## Metric

- **name** — `PRAGMA quick_check`, `/api/stats` and `/api/jobs?limit=1` HTTP status + bytes on Pi loopback, total `jobs` row count, post-restart poll merge status (no `malformed`/`DatabaseError`)
- **baseline** — parent `empty-replies-2026-12-06-cursor-grok47` (confirmed live pre-stop in Results): `PRAGMA quick_check` raises `DatabaseError: database disk image is malformed`; `/api/stats` `000` / `0` B (rc 52); `/api/jobs?limit=1` `000` / `0` B (rc 52); `SELECT count(*) FROM jobs` `47932` (or latest good backup if unreadable); poll merges failing with `database disk image is malformed`
- **target** — `PRAGMA quick_check` `'ok'` (and `PRAGMA integrity_check` `'ok'`), `/api/stats` and `/api/jobs?limit=1` both HTTP `200` with valid JSON, `jobs` row count preserved, poll merges writing again without `malformed`/`DatabaseError`
- **guardrail** — `/portal` `200` (Pi loopback and `https://orangepizero3w.tail393012.ts.net/portal`), `/api/u/auth/me` `401`; backup corrupt DB + sidecars before swap; never submit/CAPTCHA/guess EEO/real PII; never read secrets/PII/logs raw; never hand-edit `jobs.json`; never disable Tailscale SSH; never rsync whole dashboard; no `rm`
- **repeat** — `PRAGMA quick_check`, `PRAGMA integrity_check`, `SELECT count(*) FROM jobs`, Pi loopback `curl` checks, Mac Tailscale `/portal` `curl`, filtered `journalctl`/merge check

## Change

Pi operational DB rebuild and swap only (no repo product edits): stopped `jobhunter-prod`, backed up corrupt `data/jobs.db` + `-wal`/`-shm` sidecars into `/home/yoges/job-hunter-staging/data-backup-2026-12-06/`, rebuilt `data/jobs.db.rebuilt` via rowid-batched `payload_json` copy (skipping 1 corrupt unreadable rowid `39774` `cummins-data-quality-analyst-senior-1`), copied `meta` + `work_queue` + `sqlite_sequence` + `url_keys` + `url_gen_events` + `slim_rev_events` and rebuilt `job_search` + `job_search_fts` + Pi `region_stamp`/`region_list` triggers and `idx_jobs_open_region_keys`, verified `PRAGMA quick_check` and `PRAGMA integrity_check` = `ok` and `load_merge_slim_jobs` = `47931`, moved live `data/jobs.db` to `data-backup-2026-12-06/swapped-out-20261206T094807Z/`, atomically renamed `data/jobs.db.rebuilt` → `data/jobs.db`, and started `jobhunter-prod`.

## Evidence

Verdict: **pass**. `PRAGMA quick_check`: `DatabaseError: database disk image is malformed` (`Tree 200 page 78357`) → `ok` (`PRAGMA integrity_check`: `ok`); `/api/stats` `000`/0 B (rc 52) → `200`/13168 B JSON; `/api/jobs?limit=1` `000`/0 B (rc 52) → `200`/1258 B JSON; `jobs` row count `47932` index (`47931` readable, `err_rows=1`) → `47931` rebuilt → `47938` post-soak (`+7` new inserts from `himalayas` +3 and `greenhouse` +4, `max_created_at` `2026-12-04T12:32:20Z` → `2026-12-06T09:57:50Z`, `revision` `44154` → `44158`); `malformed_errors_recent=0`. Guardrail: held (`/portal` `200` 32451 B on Pi loopback and `https://orangepizero3w.tail393012.ts.net/portal` from Mac; `/api/u/auth/me` `401` 57 B; backups kept, no `rm`, no secrets/logs read).

## Results (immutable)

**2026-12-06 ~09:44–09:58Z, Orange Pi `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`**

1. **Pre-stop baseline confirmation (09:44–09:47Z):**
   - Disk: `/dev/mmcblk1p1` 114G total, 13G used, **100G avail** (11%).
   - Live files before stop: `data/jobs.db` `440635392` B (421M, sha256 `181337a5b9ef6a64efc35c01bf4b896a069dcc4cfb13b887fb0966917f354683`), `data/jobs.db-shm` `32768` B, `data/jobs.db-wal` `0` B.
   - Read-only DB probe (`mode=ro`): `PRAGMA quick_check(20)` and `PRAGMA integrity_check(100)` raise `DatabaseError: database disk image is malformed`. `/api/system-health?fresh=1` reports `Tree 200 page 78357: btreeInitPage() returns error code 11`, `malformed_recent=84`.
   - Row readability scan: `jobs` index count `47932`; rowid scan `ok=47931, err=1` (`rowid=39774`, id `cummins-data-quality-analyst-senior-1`); `max(created_at)=2026-12-04T12:32:20.284018+00:00`; `work_queue` `ok=24020, err=0` (`24023` by stop time); `meta` `6`; `url_keys` `310086`; `url_gen_events` `513`; `slim_rev_events` `513`; `job_search` `47932`; `job_search_fts` raises `malformed`; hot columns vs `payload_json` parity: `bad_json=0, status_mismatch=0, other_col_mismatch={}`.
   - Loopback endpoints before stop (`127.0.0.1:8788`, no cookie):
     - `/api/health`: `200` `574` B (rc 0)
     - `/api/stats`: `000` `0` B (rc 52)
     - `/api/jobs?limit=1`: `000` `0` B (rc 52)
     - `/portal`: `200` `32451` B (rc 0)
     - `/api/u/auth/me`: `401` `57` B (rc 0)

2. **Stop & backup (Downtime start `2026-12-06T09:48:07Z`):**
   - `systemctl --user stop jobhunter-prod` → `inactive`, zero lingering `jobhunter`/`server.py`/`continuous_poll` processes.
   - Backed up via `cp -p` to `/home/yoges/job-hunter-staging/data-backup-2026-12-06/`:
     - `jobs.db.corrupt-20261206T094807Z` (`440635392` B, sha256 `181337a5b9ef6a64efc35c01bf4b896a069dcc4cfb13b887fb0966917f354683`)
     - `jobs.db.corrupt-20261206T094807Z-shm` (`32768` B)
     - `jobs.db.corrupt-20261206T094807Z-wal` (`0` B)

3. **Rebuild & pre-swap verification (09:48:41–09:53:40Z):**
   - Rebuilt `data/jobs.db.rebuilt` in 269.5s from `jobs.db.corrupt-20261206T094807Z` (`mode=ro`) using `jobs_db._SCHEMA_SQL` + Pi schema extensions (`region_stamp`, `region_list`, `jobs_region_list_ai`, `jobs_region_list_au`, `idx_jobs_open_region_keys`, `job_search`, `job_search_fts`), rowid-batched `payload_json` copy (`500`/tx with per-rowid fallback: `copied=47931`, `err_rows=[(39774, 'database disk image is malformed')]`), plus `meta` (`6`), `work_queue` (`24023`, `wq_errs=0`, `sqlite_sequence` `work_queue=24024` deduplicated to 1 row), `url_keys` (`310086`), `url_gen_events` (`513`), `slim_rev_events` (`513`), checkpointed + switched to `journal_mode=DELETE` cleanly (no stray sidecars).
   - Pre-swap read-only checks on `data/jobs.db.rebuilt` (`399060992` B):
     - `PRAGMA quick_check`: `[('ok',)]`
     - `PRAGMA integrity_check`: `[('ok',)]`
     - Counts: `jobs` `47931`, `meta` `6`, `work_queue` `24023`, `url_keys` `310086`, `url_gen_events` `513`, `slim_rev_events` `513`, `job_search` `47931`, `job_search_fts` `47931`, `idx_jobs_open_region_keys` `8377`, `jobs_db.load_merge_slim_jobs` `47931`.
   - Moved live `data/jobs.db` to `/home/yoges/job-hunter-staging/data-backup-2026-12-06/swapped-out-20261206T094807Z/jobs.db` (`421M`); atomically `mv data/jobs.db.rebuilt data/jobs.db`.

4. **Start & post-soak verification (Downtime end `2026-12-06T09:53:42Z`; total downtime `5m35s`):**
   - `systemctl --user start jobhunter-prod` → `active (running)` at `09:53:40Z`; `GET /api/health` returned `200` (`578` B, `ok: true`) at `09:53:42Z` (web PID 12793, poll PID 12795, worker PID 12796).
   - After ~4 min soak (`09:57:27Z`–`09:58:30Z`):
     - `PRAGMA quick_check`: `[('ok',)]`; `PRAGMA integrity_check`: `[('ok',)]`.
     - `jobs` count: `47938` (`+7` new rows since restart: `himalayas` +3, `greenhouse` +4; `209` rows updated since restart); `max(created_at)`: `2026-12-06T09:57:50.002059+00:00`; `meta.revision`: `44154` → `44158`; `meta.url_generation`: `4780` → `4782`.
     - `/api/system-health?fresh=1`: `ok: true`, `integrity_ok: true`, `malformed_errors: 0` (historical tail `84` pre-recovery), `watchdog_mode: "post_recovery"`, `merge_writer_ok_lines: 15` (`7` at start → `+8` OK merges), `merge_writer_error_lines: 0`, `merge_fail_lines: 0`, `merge_done_count: 1` (`13.73s`), `db_inflow_sources: 2`.
     - `journalctl --user -u jobhunter-prod --since "5 minutes ago" | grep -iE "malformed|DatabaseError"`: `0` matches (user journal ACL unsupported on Pi: `No journal files were opened due to insufficient permissions`; poll log watchdog in `/api/system-health` confirms `0` recent malformed/merge errors).
   - Endpoints after (`127.0.0.1:8788`, no cookie) & Mac Tailscale:
     - `/api/health`: `200` `579` B (`ok: true`)
     - `/api/stats`: `200` `13168` B (valid JSON, `21.00s` cold read)
     - `/api/jobs?limit=1`: `200` `1258` B (valid JSON, `3.47s`, `1224` B at 09:57:27Z)
     - `/portal` (Pi loopback): `200` `32451` B
     - `/api/u/auth/me` (Pi loopback): `401` `57` B (`{"authenticated":false,"error":"authentication required"}`)
     - `https://orangepizero3w.tail393012.ts.net/portal` (from Mac): `200` `32451` B

## Addendum
