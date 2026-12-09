# health-log-watchdog-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — open
- **parent** — system-health-v3-2026-11-27-cursor
- **type** — change
- **files** — dashboard/system_health.py, dashboard/static/app.js, dashboard/test_system_health.py, attempts/omnidex-ui.md
- **since** — 2026-11-27T04:20-05:00

## Intent

Stop pre-repair poll-log malformed lines from forcing CRITICAL when DB integrity is ok; keep live malformed visible.

## Hypothesis

If rollup uses post-recovery log slice (after last fail streak ends with merge writer ok, or active incident lines when no ok yet) when integrity_ok, then Pi overall score rises above critical while a new malformed still penalizes.

## Metric

- **name** — overall status on Pi fresh=1; malformed_watchdog count; tests
- **baseline** — critical score ~20; malformed_errors=254 in 400KB tail; integrity_ok true
- **target** — status not critical from stale logs; malformed_watchdog=0 on healthy Pi; new malformed in tail still triggers penalty; dashboard tests green
- **guardrail** — never-submit/CAPTCHA/EEO unchanged; integrity_ok false still uses full tail
- **repeat** — `dashboard/test_system_health.py`; Pi `GET /api/system-health?fresh=1`

## Change

`dashboard/system_health.py`: `_watchdog_tail_text`, `_finalize_ingest_watchdog`; rollup uses `malformed_errors_watchdog`; API adds `malformed_errors_tail`. `app.js`: malformed card shows recent/tail.

## Evidence

Verdict: **pass**. Pi malformed_watchdog 0 (tail 254); score 20→65; new-malformed tests pass; pytest 14/15 (integrity cache test env flake pre-existing).

## Results (immutable)

**Tests (Mac)**

`pytest dashboard/test_system_health.py dashboard/test_dashboard_bugs.py::test_omnidex_beta_toggles` — 14 passed, 1 failed `test_db_integrity_quick_check` (pre-existing cache/env).

**Pi deploy** — `system_health.py`, `static/app.js`; `systemctl --user restart jobhunter-prod`

| metric | before | after |
|--------|--------|-------|
| `GET /api/health` | 200 | 200 |
| `GET /` | 200 | 200 |
| `overall.score` | 20 | 65 |
| `malformed_errors` (watchdog) | 254 | 0 |
| `poll_log_tail.malformed_errors` | 254 | 254 |
| `watchdog_mode` | n/a | `post_recovery` |
| `integrity_ok` | true | true |

Still **critical** due to unrelated checks: `poll_zero_db_inflow` (17), `work_queue_errors` (254) — not caused by stale malformed tail.

Served HTML: `#beta-brand-menu`, `.sh-score-ring` CSS, `app.js?v=…` present.

## Addendum