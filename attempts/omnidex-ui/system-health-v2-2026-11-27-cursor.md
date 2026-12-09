# system-health-v2-2026-11-27-cursor

- **owner** — cursor:grok/2
- **status** — open
- **parent** — system-health-2026-11-27-cursor
- **type** — change
- **files** — dashboard/system_health.py, dashboard/http_system_health.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py
- **since** — 2026-11-27T03:05-05:00

## Intent

Upgrade System Health v2: full Pi telemetry, accurate poll state parse with cache, pro UI, fast /api/system-health on Pi.

## Hypothesis

If poll state is mtime-keyed cached (no size skip), hardware/log/SQL collectors are bounded, and UI renders structured sections, then Pi fresh collect <800ms, 23 sources with real ages, overall score accurate, without load_all_as_dict or RSS bloat.

## Metric

- **name** — Pi `/api/system-health?fresh=1` latency; source rows; overall.score; web RSS
- **baseline** — state_file_too_large; cold ~1.8s; cached ~5ms; partial UI
- **target** — fresh <800ms; all sources populated; no state_file_too_large; tests green; RSS lean
- **guardrail** — never submit; no PII in collector; no load_all_as_dict; no full dashboard rsync to Pi
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_system_health.py -q`; Pi curl fresh+cached

## Change

- `dashboard/system_health.py` — v2 collectors: Pi thermals/fan/freq, mtime-keyed poll state parse, log tail metrics, DB velocity/FTS/events, overall score 0–100, section timings.
- `dashboard/static/app.js` + `index.html` — observability UI: hero banner, KPI strip, jump chips, filters/sort table, progress bars.
- `dashboard/test_system_health.py` — log parser, poll cache, rollup tests.

## Evidence

Verdict: **partial**. Pi fresh 2097ms / cached 8.4ms (target fresh <800ms). Sources 25/23 enabled with ages; no `state_file_too_large`. score 90 degraded. Guardrail held.

## Results (immutable)

Mac: `.venv/bin/python3 -m pytest dashboard/test_system_health.py -q` → 7 passed; `node --check dashboard/static/app.js` → OK.

Pi deploy (surgical scp): `system_health.py`, `http_system_health.py`, `static/app.js`, `static/index.html`; `systemctl --user restart jobhunter-prod` → active.

Pi verify `127.0.0.1:8788`:
- `GET /api/health` → 200
- `GET /` → 200
- `GET /api/system-health?fresh=1` → 200: `server_collect_ms=2096.9`, `cached_client_ms=8.4`, `overall=degraded score=90`, `max_temp_c=51.7`, fan manual 0%, `sources=25 enabled=23 with_age=23`, `db_rows=39034`, `web_rss_kb=25784`
- `section_ms`: hardware 13, database 1056.6, polling 41.6, ingest 41.3, dedup 236.7, resolve 690.8, web 13.3
- `state_meta.skipped` absent (no `state_file_too_large`)

## Addendum