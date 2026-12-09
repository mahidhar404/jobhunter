# health-collect-latency-2026-11-27-cursor-health

- **owner** — cursor:health
- **status** — closed
- **parent** — system-health-full-subsystems-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **since** — 2026-11-27T06:36-05:00

## Intent

Fresh `GET /api/system-health?fresh=1` collect finishes under 800ms without dropping sections or hiding real warnings.

## Hypothesis

If the jobs payload is probed once (candidate-bounded `needs_url`/stub plus one discovered pass for region, `jd_incomplete`, and discovered rows outside that set), resolve reuses those counts, companion units use one `systemctl show`, and non-SQLite sections overlap that SQLite thread, then fresh `collect_ms` moves from 3153ms to under 800ms while `integrity_ok` stays true and the health score does not fall.

Belief this fork changes (forks only): n/a — root latency node. Parent left fresh collect at ~3–4s after adding subsystem fields.

## Metric

- **name** — fresh collect wall time (`collect_ms`)
- **baseline** — 3152.9ms on Pi `GET /api/system-health?fresh=1` (HTTP 200, score 100, `integrity_ok` true, integrity cache hit). Section ms: database 1456.7, resolve 764.4, service 413.8, polling 264.6, dedup 147.8, ingest 59.8, hardware 22.0, web 1.4
- **target** — `collect_ms` < 800 with the same sections present, `integrity_ok` true, score not lower than 100
- **guardrail** — never submit, never CAPTCHA, never guess EEO; no poll/linkedin/chrome edits; do not drop companion units, region_open, discovery india, pipelines, http_cache, work_queue_by_kind, or the CDP probe; do not zero real warnings
- **repeat** — `curl -sS "http://127.0.0.1:8788/api/system-health?fresh=1"` on the Pi and read `collect_ms`, `section_ms`, `overall.score`, `integrity_ok`

## Change

Candidate-bounded needs_url/stub probe plus one discovered pass (region, jd_incomplete, discovered needs_url outside that set). Resolve reuses those counts. Inflow uses the created_at index for db_24h/db_6h and last insert (no full-table lifetime scan). Companion units use one systemctl show. SQL and systemd overlap; listings/log scans run after. Missing job_description column no longer aborts velocity/FTS. http_cache counts use tuple indexes.

## Evidence

pass. Live fresh collect_ms 3152.9 → 697.9 and 764.6 (target <800). Score 100 → 100. integrity_ok true. Guardrail held.

## Results (immutable)

Baseline (Pi `curl http://127.0.0.1:8788/api/system-health?fresh=1`, integrity cache hit): collect_ms 3152.9, score 100, integrity_ok true, HTTP 200. section_ms database 1456.7, resolve 764.4, service 413.8, polling 264.6, dedup 147.8, ingest 59.8, hardware 22.0, web 1.4. needs_url_total 1678. jd_incomplete_open null because `job_description` column query aborted FTS/velocity.

Pi `PRAGMA quick_check(1)` alone: 1289.2ms (cold integrity floor; not in the warm baseline).

After deploy, service restarted, warm integrity cache (the ready-check GET filled it; both fresh calls `cache_hit` true):

- fresh 1: HTTP 200, collect_ms 697.9, curl 0.701s, score 100, integrity_ok true. section_ms database 493.4, resolve 22.4, polling 9.6, service 257.2, hardware 27.5, ingest 82.8, dedup 60.0, web 3.9.
- fresh 2: HTTP 200, collect_ms 764.6, curl 0.771s, score 100, integrity_ok true. section_ms database 499.3, resolve 22.0, polling 9.3, service 230.7, hardware 32.5, ingest 133.8, dedup 69.1, web 4.6.

needs_url_total/open 1678/1678 (same as the full-table count). region_open india 409, unknown 3853, us 8766. jd_incomplete_open 934. fts lag 0. velocity 1h/24h/7d populated. companion units 4 active. discover_india true. pipelines linkedin_resolve_drain + desktop_chrome. work_queue_by_kind present. http_cache rows 6398, pending_fingerprint 245.

Inflow: db_24h/db_6h and last_db_insert_at are exact for sources with a row in 24h (indexed). Lifetime db_total is not scanned. Sources with no row in 24h stay at db_24h 0.

Mac: `.venv/bin/python -m pytest dashboard/test_system_health.py -q` → 32 passed.

## Addendum
