# measure-api-auth-edges-2026-12-04-cursor-grok47-audit-api

- **owner** — cursor:grok47-audit-api
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:26-05:00

## Intent

Score live Pi + unit auth/API edges so residual bugs are named before edits.

## Hypothesis

If we probe keep-alive, unauth/portal-user assets, 304 stamp/catalog/state/me/jobs, description/raw, and gzip on Pi loopback (plus focused pytest), then each edge gets a pass/fail cell without product edits.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — api_auth_edge_matrix
- **baseline** — this node is the baseline
- **target** — every named edge at its contract status
- **guardrail** — change=none; no secrets; dummy sessions only
- **repeat** — throwaway portal session on Pi `:8788` + `pytest dashboard/test_portal_account_safety.py dashboard/test_portal_raw_jd.py dashboard/test_portal_unified.py::test_portal_stamp_and_auth_me_304 dashboard/test_portal_unified.py::test_list_apis_gzip_and_304_content_length dashboard/test_portal_unified.py::test_portal_shell_static_allowed_for_signed_in_user -q`

## Change

none

## Evidence

Verdict: partial. api_auth_edge_matrix main-server edges at target; standalone static gap named. Guardrail: held (change=none).

`partial` only: passed: Pi `:8788` keep-alive 200/401/401/200, portal-user assets 200, admin 403, me/stamp/state/catalog/jobs 304 CL=0, description+raw 200, gzip on portal/list_search/jd_format, unauth assets 200, focused pytest 13 passed. failed: `portal_standalone._STATIC_ASSETS` omits list_search/filter_drawer/jobs_map/portal_extras/vendor (would 404). next: `fix-standalone-static-parity-2026-12-04-cursor-grok47-audit-api`.

## Results (immutable)

Pi loopback throwaway user `audit-api-*@example.test` (cleaned) against `jobhunter-prod` `:8788` (Mac digests matched Pi for `http_portal.py` / `server.py` / `portal.js` / `portal_raw_jd.py` / `http_static.py`):

| Edge | Contract | Observed |
| --- | --- | --- |
| keep-alive auth→empty→bogus→stamp | 200/401/401/200 | 200/401/401/200 |
| portal-user list_search/filter_drawer/jd_format/skills (+css) | 200 | 200 |
| portal-user /app.js /api/profile /api/jobs | 403 | 403 |
| unauth same portal assets | 200 | 200 |
| /api/u/auth/me 200→304 + Set-Cookie | 200 then 304 CL=0 | pass |
| /api/u/stamp 200→304 | 200 then 304 CL=0 Vary=Cookie | pass |
| /api/u/state 200→304 gzip | 200 gzip then 304 | pass |
| /api/u/catalog 200→304 gzip | 200 gzip then 304 | pass |
| /api/u/jobs?limit=5 200→304 gzip | 200 gzip then 304 | pass |
| /description + /description/raw | 200; raw unsanitized key `raw` | 200 / 200 |
| unauth /description/raw | 401 | 401 |
| gzip /portal.js /list_search.js /jd_format.js | Content-Encoding: gzip | pass |
| portal.js boot 401 vs transient | only 401 → showAuthView | present on Pi |
| portal_standalone static allowlist parity | serve same portal assets as allowlist | **fail** — missing list_search*, filter_drawer*, jobs_map*, portal_extras*, vendor/* |

Local: `pytest` focused suite → 13 passed (account_safety, raw_jd, stamp/me 304, list gzip/304, shell assets).

## Addendum
