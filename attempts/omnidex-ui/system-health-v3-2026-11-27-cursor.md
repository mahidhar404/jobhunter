# system-health-v3-2026-11-27-cursor

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — system-health-v2-2026-11-27-cursor
- **type** — change
- **files** — dashboard/system_health.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_system_health.py
- **since** — 2026-11-27T09:06-05:00

## Intent

System Health v3: integrity/malformed/DB inflow backend + fully-expanded bento UI with unmistakable semantic color.

## Hypothesis

If quick_check + per-source db_24h join the collector and UI drops collapsed details for rich always-visible blocks, Yogesh can spot btree corruption and stale poll-with-zero-inflow at a glance; Pi cached latency stays under 15ms.

## Metric

- **name** — system_health_v3_complete
- **baseline** — v2 partial: plain collapsed UI, no integrity/inflow; fresh 2097ms; cached 8.4ms
- **target** — tests green; integrity_ok in payload; all sources have db_24h; UI no collapsed details; Pi cached <15ms; fresh integrity fields populated
- **guardrail** — no load_all_as_dict; never-submit unchanged; web RSS lean
- **repeat** — `.venv/bin/python3 dashboard/test_system_health.py`; `GET /api/system-health?fresh=1` on Pi

## Change

DB `PRAGMA quick_check(1)` (5m cache), poll-log malformed/merge-fail watches, per-source `db_24h`/insert age; v3 bento UI (score ring, checks ribbon, no collapsed `<details>`); cache-bust via server `?v=<build>` on scripts.

## Evidence

Verdict: pass. Pi integrity_ok true; cached return ~0.01ms; UI classes served; tests green; malformed_errors=256 in tail (historical) → critical score 20 until log rotates.

## Results (immutable)

```
Mac: .venv/bin/python3 dashboard/test_system_health.py — all pass
Mac: node --check dashboard/static/app.js — OK

Pi deploy: dashboard/system_health.py, dashboard/static/index.html, dashboard/static/app.js
systemctl --user restart jobhunter-prod — active

GET /api/health → 200
collect_system_health(use_cache=False) on Pi:
  integrity_ok: true
  malformed_errors: 256 (poll log tail historical btree strings)
  overall: critical score 20 (malformed check)
  sources: 25 total, 23 enabled
  max_temp_c: 57.6
  web RSS: 24.8 MB
  collect_ms fresh: ~5888ms
collect_system_health(use_cache=True) return wall: 0.01ms

Served HTML includes sh-score-ring, sh-check-chip, sh-section-head (no collapsed details).
Root cause of "plain" UI: dedup section was `<details>` without `open`; queue errors nested `<details>`; warn chips capped at 6; semantic colors muted vs var(--green). Fixed + full expanded sections. Cache: index ships unversioned script tags; server injects `?v=<build>` on serve (not in static file on disk).
```

## Addendum