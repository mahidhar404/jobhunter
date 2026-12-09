# dashboard-regression-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — open
- **parent** — beta-menu-all-features-2026-11-27-cursor
- **type** — change
- **files** — dashboard/test_dashboard_bugs.py, dashboard/test_non_us_location.js, dashboard/static/app.js, dashboard/test_discovery_live_particles.py, dashboard/test_fetch_jd.py, dashboard/test_system_health.py
- **since** — 2026-11-27T04:47-05:00

## Intent

Default dashboard regression gate green for health/routes/static/satellite contracts; no autofill/PartyRock/LinkedIn resolve scope.

## Hypothesis

If sqlite-aware patch tests, filters_snapshot JS contract, jobMinYoeDisplay in excessive-YOE hide, discovery_engine clobber assert, fetch-jd 404 mock lock, and system_health main runner are fixed, then regression_gates pass count ≥35/38 (excl. PartyRock + LinkedIn resolve opt-outs) without breaking never-submit guardrails.

## Metric

- **name** — regression_gates pass count (excl. resume_only, jd_incomplete)
- **baseline** — 31/38 default gate; 7 failures
- **target** — 36/38 (same exclusions)
- **guardrail** — no scripts/ edits; no fill/partyrock/linkedin resolve product changes
- **repeat** — `.venv/bin/python3 dashboard/regression_gates.py`

## Change

<pending>

## Evidence

<pending>

## Results (immutable)

<pending>

## Addendum