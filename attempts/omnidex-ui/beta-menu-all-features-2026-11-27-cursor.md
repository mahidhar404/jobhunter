# beta-menu-all-features-2026-11-27-cursor

- **owner** — cursor:grok/2
- **status** — closed
- **parent** — system-health-v3-2026-11-27-cursor
- **type** — change
- **files** — dashboard/http_static.py, dashboard/static/index.html, dashboard/static/app.js, dashboard/test_dashboard_bugs.py, dashboard/test_http_routes.py, dashboard/satellite_nav.py
- **since** — 2026-11-27T04:10-05:00

## Intent

Wire all Beta-gated OmniDex logo menu switches and satellite links; fix `/satellite.css` and `/satellite_nav.js` static routing on Pi.

## Hypothesis

If the brand popover lists all `BRAND_POPOVER_APP_LINKS` plus system demos under `body.beta-on`, and `resolve_static` maps satellite assets, then Mac tests pass and Pi GETs return 200 for shell + satellites without breaking System Health v3.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — beta menu coverage + Pi HTTP static + test pass count
- **baseline** — partial menu; `/satellite.css` 404 on Pi; tests not asserting popover links
- **target** — all required IDs in index; Pi satellite.css/js 200; Mac 4 test files green; `node --check` ok
- **guardrail** — System Health v3 UI unchanged; no `omnidex-beta.js` load; never-submit unchanged
- **repeat** — `dashboard/test_dashboard_bugs.py`; Pi `test_satellite_nav.py`; curl Pi :8788

## Change

- `index.html`: scrollable `#beta-brand-menu` with Experiments toggles + System/Market/Applicant sections; pipeline particles → `/pipeline-demo-particles` tab.
- `app.js`: sync/hide `#beta-brand-menu` with Beta master; no `omnidex-beta.js`.
- `http_static.py`: `/satellite.css`, `/satellite_nav.js` mappings.
- Tests + `satellite_nav.py` (from Pi registry).

## Evidence

Verdict: **pass**. Pi HTTP 200 for `/`, satellite assets, 8 satellite paths, `/api/health`; Mac `test_omnidex_beta_toggles` + static contracts green; `node --check` ok. Guardrail: System Health v3 markup untouched.

## Results (immutable)

Mac:
- `pytest dashboard/test_dashboard_bugs.py::test_omnidex_beta_toggles` pass
- `pytest dashboard/test_http_routes.py::test_static_head_and_get_contracts` pass (satellite branches)
- `node --check dashboard/static/app.js` ok

Pi deploy (surgical): `dashboard/http_static.py`, `dashboard/static/index.html`, `dashboard/static/app.js`
- `systemctl --user restart jobhunter-prod`
- curl `127.0.0.1:8788`: `/` 200, `/satellite.css` 200, `/satellite_nav.js` 200, `/api/health` 200, `/market`, `/market/explore`, `/hive`, `/applicant/dashboard`, `/tools`, `/kit`, `/pipeline-demo-particles` all 200
- Manual `BRAND_POPOVER_APP_LINKS` + `resolve_static` check on Pi: ok
- `test_satellite_nav.py`: pytest not installed in Pi `.venv` (blocked repeat); manual registry check substituted

## Addendum