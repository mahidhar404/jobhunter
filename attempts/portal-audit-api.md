# Portal API/auth edge audit

- **question** — Do keep-alive session isolation, 401-vs-502 boot, portal static allowlist, stamp/catalog/state 304, description/raw, and gzip hold on Pi without regressing server hyper-opt?
- **success** — edge matrix all target statuses; residual bugs fixed; pytest for claimed edges green; Pi deploy verified
- **guardrails** — never submit; never CAPTCHA; never guess EEO; dummy autofill only; no secrets in evidence; do not fight server hyper-opt unless a named regression
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-04T07:26-05:00` **open** `cursor:grok47-audit-api` node `measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api` parent `none` files: `none`
- `2026-12-04T07:27-05:00` **closed** `cursor:grok47-audit-api` node `measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api` evidence `partial`
- `2026-12-04T07:27-05:00` **open** `cursor:grok47-audit-api` node `fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api` parent `measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api` files: `dashboard/portal_standalone.py`, `dashboard/portal_raw_jd.py`, `dashboard/test_portal_audit_api.py`
- `2026-12-04T07:29-05:00` **closed** `cursor:grok47-audit-api` node `fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api` evidence `pass`

## measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api

- **status** — closed
- **owner** — cursor:grok47-audit-api
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Score live Pi + unit auth/API edges so residual bugs are named before edits.
- **hypothesis** — If we probe keep-alive, unauth/portal-user assets, 304 stamp/catalog/state/me/jobs, description/raw, and gzip on Pi loopback (plus focused pytest), then each edge gets a pass/fail cell without product edits.
- **metric** — api_auth_edge_matrix; unit named HTTP statuses; baseline this node; target every named edge at its contract status; guardrail change=none
- **change** — none
- **evidence** — partial — main `:8788` edges pass; standalone static omit list_search/filter_drawer/map/extras/vendor
- **results** — `attempts/portal-audit-api/measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api.md` section Results
- **documents** — `attempts/portal-audit-api/measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api.md`
- forked-by: `fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api`

## fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api

- **status** — closed
- **owner** — cursor:grok47-audit-api
- **files** — `dashboard/portal_standalone.py`, `dashboard/portal_raw_jd.py`, `dashboard/test_portal_audit_api.py`
- **parent** — measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api
- **type** — change
- **intent** — Make standalone serve every portal-allowlisted static asset (and gzip raw JD) so parity matches `:8788`.
- **hypothesis** — If standalone `_STATIC_ASSETS` includes list_search/filter_drawer/map/extras (+ vendor via allowlist) and raw JD sets prefer_gzip, then those assets return 200 on standalone, app.js stays 404, and the audit matrix test passes without touching hyper-opt catalog paths.
- **metric** — standalone_portal_static_parity; baseline missing assets 404; target 200 for allowlisted portal assets + raw prefer_gzip; guardrail no http_portal/server hyper-opt edits
- **change** — expanded standalone static map + vendor resolve; raw prefer_gzip; test_portal_audit_api.py; Pi deploy
- **evidence** — pass — 12 pytest; Pi ka 200/401/401/200; assets 200; app.js 403
- **results** — `attempts/portal-audit-api/fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api.md` section Results
- **documents** — `attempts/portal-audit-api/fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api.md`

## Stopped

- 2026-12-04 — done — API/auth matrix green on Pi; standalone static parity fixed; hyper-opt untouched
