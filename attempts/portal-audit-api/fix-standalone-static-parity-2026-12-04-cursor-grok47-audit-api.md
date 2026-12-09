# fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api

- **owner** — cursor:grok47-audit-api
- **status** — closed
- **parent** — measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api
- **type** — change
- **files** — dashboard/portal_standalone.py, dashboard/portal_raw_jd.py, dashboard/test_portal_audit_api.py
- **since** — 2026-12-04T07:27-05:00

## Intent

Make standalone serve every portal-allowlisted static asset (and gzip raw JD) so parity matches `:8788`.

## Hypothesis

If standalone `_STATIC_ASSETS` includes list_search/filter_drawer/map/extras (and nested vendor via allowlist+resolve_static) and raw JD sets prefer_gzip, then those assets return 200 on standalone, app.js stays 404, raw gzips, and the audit matrix test passes without touching hyper-opt catalog paths.

Belief this fork changes: measure assumed main-server allowlist was enough; standalone still used a stale hard-coded `_STATIC_ASSETS` subset.

## Metric

- **name** — standalone_portal_static_parity
- **baseline** — list_search/filter_drawer/etc absent from `_STATIC_ASSETS` → 404 on standalone
- **target** — allowlisted portal assets 200; app.js 404 on standalone; `pytest dashboard/test_portal_audit_api.py` pass; raw prefer_gzip
- **guardrail** — do not edit portal_catalog / server hyper-opt paths; never-submit
- **repeat** — `pytest dashboard/test_portal_audit_api.py dashboard/test_portal_raw_jd.py -q`

## Change

Expanded `portal_standalone._STATIC_ASSETS` with list_search/filter_drawer/jobs_map/jobs_geo/portal_extras (+ css); nested vendor/icons via `is_portal_allowed_path` + `resolve_static`; raw JD `prefer_gzip=True`; added `dashboard/test_portal_audit_api.py`; Pi deploy + `jobhunter-prod` restart.

## Evidence

Verdict: pass. standalone_portal_static_parity 404→200 for needed assets; app.js 404; pytest 12 passed; Pi ka 200/401/401/200; portal assets 200; app.js 403 on main. Guardrail: held (no portal_catalog/server hyper-opt edits).

## Results (immutable)

```
pytest dashboard/test_portal_audit_api.py dashboard/test_portal_raw_jd.py \
  dashboard/test_portal_unified.py::test_standalone_runner_serves_portal_only -q
→ 12 passed

Pi after deploy (unit restart, throwaway cleaned):
ka 200 401 401 200
/list_search.js 200 … /skills_extract.js 200 /app.js 403
standalone_static_ok 6
raw_unauth=401 portal=200 portal.js gzip
```

## Addendum
