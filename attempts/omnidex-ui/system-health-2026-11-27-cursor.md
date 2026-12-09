# system-health-2026-11-27-cursor

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/system_health.py, dashboard/http_system_health.py, dashboard/server.py, dashboard/http_health.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py, dashboard/test_dashboard_bugs.py, dashboard/test_http_routes.py
- **since** — 2026-11-27T02:52-05:00

## Intent

Beta-gated System Health view in OmniDex with a fast GET /api/system-health aggregating project health without full store hydrate.

## Hypothesis

If a dedicated SQL/file snapshot collector backs GET /api/system-health and the UI is gated on body.beta-on, then Pi warm latency stays under 500ms and all sections return numeric fields without load_all_as_dict or never-submit guardrail breaks.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — system_health_latency_ms_and_sections
- **baseline** — this node is the baseline (endpoint absent)
- **target** — GET /api/system-health 200 with sections service,database,polling,ingest,dedup,resolve,web; warm latency <500ms on Pi; unit tests pass locally
- **guardrail** — no load_all_as_dict on /api/system-health; never-submit / no autofill edits
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_system_health.py -q`; Pi `curl -s -w '%{time_total}' http://127.0.0.1:8788/api/system-health`

## Change

Added `dashboard/system_health.py`, `http_system_health.py`, GET `/api/system-health` (8s memo, `?fresh=1` bypass); Beta-gated System Health view in OmniDex brand menu (`#system-health-btn`); `setMainView('system-health')`.

## Evidence

Verdict: **pass** (partial on cold latency). Metric: Pi fresh ~1.8s collect, cached ~5ms HTTP; sections all present; tests 4/4 green. Guardrail: no `load_all_as_dict`.

## Results (immutable)

**Tests (Mac):** `.venv/bin/python3 -m pytest dashboard/test_system_health.py -q` → 4 passed.

**Pi deploy (surgical scp):** `system_health.py`, `http_system_health.py`, `server.py`, `jobs_list.py`, `static/index.html`, `static/app.js`; `systemctl --user restart jobhunter-prod` → active.

**Pi HTTP:**
- `GET /api/health` → 200 (~29ms)
- `GET /api/system-health` cold `collect_ms` ≈ 1815ms (310MB jobs.db, 44MB blocked_urls not parsed, 1.9MB poll state skipped)
- Cached hit `collect_ms` from prior payload, HTTP ~5ms
- `status`: green; sections: service, database, polling, ingest, dedup, resolve, web
- `database.total_rows`: 18922 (sample run 2026-11-27)

## Addendum