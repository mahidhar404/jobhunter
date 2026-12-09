# empty-replies-2026-12-06-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pi-deploy-2026-12-06-cursor-grok47
- **type** — measure
- **files** — none (no repo or Pi file edited)
- **since** — 2026-12-06T04:38-05:00

## Intent

Find out why Pi loopback `GET /api/stats` and `GET /api/jobs?limit=1` (no cookie) return an empty reply while `/api/health`, `/api/build` are 200 and `/api/u/auth/me` is 401, and classify it as intentional vs bug.

## Hypothesis

If the empty reply is an unhandled exception in the owner handler (not an auth drop), then the web log shows a traceback per request with one named cause, and curl closes in under 1 s (no hang).

Belief this fork changes (forks only): n/a — root of this sub-question.

## Metric

- **name** — HTTP status + body bytes + curl rc for `/api/stats` and `/api/jobs?limit=1` on Pi loopback; traceback cause in `logs/jobhunter-web.log` (Pi staging tree)
- **baseline** — this node is the baseline
- **target** — a single named cause; if a dashboard code bug, fix + deploy; if not, classify and stop
- **guardrail** — no restart, no Pi file edits, no repo product edits, no whole-dashboard rsync; `/portal` 200 and unauth `/api/u/auth/me` 401 unchanged; read-only DB access only (`mode=ro`)
- **repeat** — see Results commands

## Change

none

## Evidence

Verdict: **blocked**. Cause named: `data/jobs.db` on the Pi is corrupt (`sqlite3.DatabaseError: database disk image is malformed`). Not intentional, not an auth gate, not a dashboard code bug. `/api/stats` 000/0 B rc=52 and `/api/jobs?limit=1` 000/0 B rc=52, unchanged (target "correct response" needs a DB rebuild + service stop/swap, which needs Yogesh approval). Guardrail: held (`/portal` 200 32451 B, `/api/u/auth/me` 401 57 B, no restart, no edits).

## Results (immutable)

**2026-12-06 ~09:39–09:41Z, Pi `yoges@100.126.51.72`, `/home/yoges/job-hunter-staging`**

1. Code read (Mac repo). Loopback peer `127.0.0.1` with `Host: 127.0.0.1` hits `Handler._request_is_local_owner_bypass` (`dashboard/server.py` ~2628–2633) → role `owner`. So a no-cookie loopback curl is **not** gated; it runs the full owner handlers (`http_ops.try_handle_get` → `read_jobs()` for `/api/stats`; `http_jobs.handle_get_jobs` → `_cached_jobs_list_response` for `/api/jobs`). There is no middleware that drops unauthenticated requests; unauth non-loopback would get a 401 JSON from `_reject_if_unauthenticated`.

2. Repro (`curl -s -o /tmp/eb.out -w "%{http_code} %{size_download}" --max-time 120 http://127.0.0.1:8788$p`):

| path | code | bytes | curl rc | time |
|------|------|-------|---------|------|
| `/api/stats` | 000 | 0 | 52 (empty reply) | 0.18 s |
| `/api/jobs?limit=1` | 000 | 0 | 52 (empty reply) | 0.76 s |
| `/api/health` | 200 | 574 | 0 | 0.06 s |
| `/api/build` | 200 | 216 | 0 | 0.04 s |
| `/api/u/auth/me` | 401 | 57 | 0 | 0.04 s |
| `/portal` | 200 | 32451 | 0 | 0.04 s |

   Fast close → exception, not hang/timeout.

3. `journalctl --user -u jobhunter-prod` → "No journal files were opened due to insufficient permissions". Server fd 1/2 → `logs/jobhunter-web.log` (Pi staging tree). Tracebacks (filtered, no PII):
   - `/api/stats`: `server.py:3028 do_GET` → `http_ops.py:47 try_handle_get` `stats_read()` → `jobs_store.py:45 read_jobs` → `scripts/jobs_db.py:2699 load_all_as_dict ... fetchall()` → `sqlite3.DatabaseError: database disk image is malformed`
   - `/api/jobs`: `server.py:3051 do_GET` → `http_jobs.py:165 handle_get_jobs` → `http_jobs.py:96 _jobs_list_or_busy` → `jobs_store.py:990 _cached_jobs_list_response` → same `DatabaseError`
   - socketserver `handle_error` prints "Exception occurred during processing of request" and closes the socket with no status line → curl rc 52.

4. Read-only DB probe (`sqlite3.connect("file:data/jobs.db?mode=ro", uri=True)`):
   - `PRAGMA quick_check(20)` → raises `DatabaseError: database disk image is malformed`
   - `SELECT count(*) FROM jobs` → 47932 (index path still readable)
   - `SELECT max(created_at) FROM jobs` → `2026-12-04T12:32:20Z` (no new rows ~45 h)
   - `SELECT count(*) FROM work_queue` → 24008
   - `data/jobs.db` 440635392 B, mtime 2026-12-06 09:39; `-wal` 0 B

5. Spread (last 2 MB of each log, `grep -c malformed`): web 112, poll 81, worker 17. Poll: `continuous_poll: merge writer ats_batch fail write_discovered inproc: database disk image is malformed relevant_new=0`. Web log at current service boot: `warn: startup orphan reconcile failed: database disk image is malformed` plus 5 backfills failing the same way → DB was already corrupt when this service run started (after the Dec 4 Pi outage / power-cycle). Pi `uptime` 1:31 at 09:40Z.

6. History: 4th corruption. Prior `data/jobs.db.corrupt-20261123T151355Z`, `-20261127T081830Z`, `-20261130T202845Z`. Root-cause graph `attempts/db-corruption-root-cause.md` attributes them to the microSD card (Phison FTL tables overwriting DB pages, sdmmc DMA timeouts, unclean power loss). Proven repair recipe: `attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md` (stop service, back up corrupt file, rowid-batched `payload_json` copy into fresh DB + meta + work_queue, `integrity_check` ok, atomic swap, start; ~15 min downtime).

7. Why `/portal` and catalog still look healthy: portal serves `data/portal_catalog_snap/` (dated 2026-12-04 12:28), so the "Open (discovered) 8378" in the parent node is a stale snapshot, not live DB.

**Classification:** not intentional. Not a dashboard code bug: the code is correct for a healthy DB. Secondary robustness gap (not fixed, would be a separate node): an unhandled `sqlite3.DatabaseError` in a GET handler yields a dropped socket (502 behind Tailscale Serve) instead of a 500 JSON body.

**Not done (needs Yogesh):** DB rebuild + swap requires stopping `jobhunter-prod` and replacing prod `data/jobs.db`; poll keeps attempting writes to the corrupt file meanwhile. SD card replacement remains the durable fix per the root-cause graph.

## Addendum
