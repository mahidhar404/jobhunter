# poll-state-path-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — open
- **parent** — dashboard-regression-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/poll_supervisor.py, dashboard/test_system_health.py
- **since** — 2026-11-27T04:55-05:00

## Intent

Fix Pi `/api/system-health` continuous poll snapshot NameError when `system_health` imports `poll_supervisor` without server adoption.

## Hypothesis

If `poll_supervisor` defines `CONTINUOUS_POLL_STATE_FILE` and minimal stdlib imports at module scope, `_continuous_poll_health_snapshot()` works standalone and Pi web log stops warning.

## Metric

- **name** — post-deploy fresh health + log grep
- **baseline** — 4× NameError this boot; snapshot fields empty for poll state
- **target** — GET 200 integrity_ok true; zero new CONTINUOUS_POLL_STATE_FILE warnings after fresh=1
- **guardrail** — no scripts/, fill, PartyRock, LinkedIn resolve edits
- **repeat** — `curl …/api/system-health?fresh=1`; `grep CONTINUOUS_POLL_STATE_FILE` on Pi web log since restart

## Change

Module-level poll log paths under `dashboard/poll_supervisor.py`; `json`/`datetime` imports; `test_continuous_poll_health_snapshot_without_server_adoption` subprocess regression.

## Evidence

pass. Mac subprocess regression ok; Pi fresh GET 200 integrity_ok true; 0× CONTINUOUS_POLL_STATE_FILE warn since boot line 43286 after `?fresh=1`.

## Results (immutable)

Mac: `test_poll_supervisor_defines_continuous_poll_state_path` + `test_continuous_poll_health_snapshot_without_server_adoption` pass.

Pi deploy: `scp dashboard/poll_supervisor.py` → staging. `curl http://127.0.0.1:8788/api/system-health?fresh=1` → status amber, score 95, integrity_ok true, adzuna_us db_6h 24. `grep CONTINUOUS_POLL_STATE_FILE` on lines after latest boot in `logs/jobhunter-web.log` → 0 matches post-fresh.