# system-wide-audit-2026-11-30-cursor-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — none
- **type** — change
- **files** — none (Pi operational only: `data/jobs.db` `work_queue` table rebuild)
- **since** — 2026-11-30T15:40-05:00

## Intent

Restore `/api/system-health?fresh=1` to `integrity_ok: true` after a system-wide audit found b-tree corruption in `work_queue`.

## Hypothesis

If the single unreadable `work_queue` row (id 12862, garbage cell) is dropped by rebuilding only the `work_queue` table (service stopped, backup first), then `PRAGMA integrity_check` moves from `Tree 11 ... invalid page number` to `ok` and `integrity_ok` from false to true, without losing any `jobs` rows (41360) or other work_queue rows (16637 of 16638).

## Metric

- **name** — `integrity_ok` from `/api/system-health?fresh=1`; `PRAGMA integrity_check`; `jobs` row count; work_queue count
- **baseline** — this node is the baseline: integrity failed (Tree 11 page 70246 cell 2), score 35 critical, jobs total_rows 41360, work_queue 16638 (1 unreadable)
- **target** — integrity `ok`, `integrity_ok: true`, jobs rows 41360 (±0), work_queue 16637
- **guardrail** — backup before change; restart `jobhunter-prod` at most once; no autofill/fastfill/PartyRock touch; no jobs.json hand edits; no secrets read
- **repeat** — `curl 127.0.0.1:8788/api/system-health?fresh=1`; python `PRAGMA integrity_check` on `data/jobs.db` mode=ro

## Change

Pi only: test on a scratch backup copy first (`/tmp/jobs_fixtest.db`: copy rows `id<>12862` to `work_queue_new`, drop old, rename, recreate 2 indexes → integrity ok). Then on live: stop service, copy backup `data/jobs.db.corrupt-<ts>`, apply same rebuild, verify, start service.

## Evidence

Verdict: pass. integrity_ok false → true; `integrity_check` Tree 11 error → `ok`; health score 35 critical → 100 healthy (HTTP 200); jobs 41360 → 41360; work_queue 16638 (1 unreadable) → 16640 incl. 3 new rows, bad row dropped. Guardrail: held (backup `data/jobs.db.corrupt-20261130T202845Z`, one service restart, NRestarts 0).

## Results (immutable)

**Baseline audit 2026-11-30 20:27Z (Pi, read-only)**

- health HTTP 200, 1.38s total, collect_ms 1369.5; status red, overall critical score 35, integrity_ok false. Checks: pi_thermal pass (66.6C), ram pass (53.7%), disk pass (10.6%), db_integrity FAIL, work_queue_errors FAIL (69 recent / 752 lifetime). Sections service ok, 26/26 polling sources ok.
- Services: prod/xvfb99/x11vnc/linkedin-chrome all active, NRestarts 0; CDP 18801 responds (Chrome 156). Load 2.40/2.30/2.56; RAM 6.2/11Gi; disk 12G/114G.
- DB: total 41360, discovered 13013, Open queue 11339; open region us 8722 / india 578 / unknown 3713; velocity 1h 60 / 24h 584; needs_url_open 1678; jd_incomplete_open 922; fts lag 0.
- Corruption scoped to `work_queue` (rootpage 11); `jobs` table and indexes clean. One unreadable row id 12862 (garbage created_at/result_json), kind enrich/done. Third corruption in 7 days (11-23, 11-27, now); no kernel I/O errors visible.
- work_queue "errors" are enrich outcomes ("Search did not find a company/ATS apply URL" 52, low_confidence 21, 1 "database is locked"), not system faults; hourly rate declining (16/h → 2/h).

## Addendum

### 2026-11-30T20:30Z post-fix (cursor:sub)

Steps on Pi: scratch-copy test (`/tmp/jobs_fixtest.db`, removed) → `systemctl --user stop jobhunter-prod` → copy backup `data/jobs.db.corrupt-20261130T202845Z` → rebuild work_queue (skip id 12862, recreate idx_work_queue_status + idx_work_queue_kind_status) → start. `/api/system-health?fresh=1` HTTP 200 (6.75s, collect_ms 5959 first cold), status green, score 100, integrity_ok true, all checks pass; work_queue_errors check now pass (error_recent 0, window reset at restart; 753 lifetime are benign enrich "no ATS URL"/low_confidence outcomes).
Open API: `queue=open` 200/1.35s, `region=india` 200/0.54s, `region=us` 200/0.35s. Open 11339 (us 8722, india 578, unknown 3713); jd_incomplete_open 922; needs_url 1678. 24h inserts: adzuna 318, linkedin 280, indeed 152, himalayas 53, jazzhr 22, expresskaam 20, builtin 19, internshala 7 (+ATS). Poll: 26/26 enabled, stale 0, open_circuits 0, merge errors/malformed 0, merge_done p50 4.6s. Per-board ATS slug failures (consecutive_failed 1-12, short circuits) are normal dead-board backoff. JD backfill last run 20:25Z attempted 5 filled 0. LinkedIn: CDP reachable 18801, resolve drain enabled (batch 5 / 90s), session_ready not reported by health (null); no checkpoint/captcha evidence checked beyond that.
Recurrence note: 3rd work_queue/jobs.db corruption in 7 days (11-23, 11-27, 11-30); root cause unknown (eMMC/SD health, unclean writes). Recommend Yogesh review storage health.
