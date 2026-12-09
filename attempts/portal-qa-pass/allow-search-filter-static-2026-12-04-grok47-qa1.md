# allow-search-filter-static-2026-12-04-grok47-qa1

- **owner** — cursor:grok47-qa1
- **status** — closed
- **parent** — measure-open-list-ux-2026-12-04-grok47-qa1
- **type** — change
- **files** — dashboard/http_portal.py, dashboard/test_portal_unified.py
- **since** — 2026-12-04T07:18-05:00

## Intent

Allow portal users to load list_search and filter_drawer static assets so typeahead and Filters drawer can boot.

## Hypothesis

If `_PORTAL_ALLOWED_STATIC` includes `list_search.js|css` and `filter_drawer.js|css` and the shell-assets test asserts them, then portal-session GETs move from 403→200 and JHListSearch/JHFilterDrawer boot without widening allowlist to owner-only `/app.js`.

Belief this fork changes (forks only): Search/filter UX failed because allowlist omitted assets that filters_snapshot injects, not because client logic is broken.

## Metric

- **name** — portal_static_get_status (list_search.js, list_search.css, filter_drawer.js, filter_drawer.css)
- **baseline** — 403 for all four (measure node curl)
- **target** — 200 for all four; `/app.js` remains 403
- **guardrail** — never-submit; portal RBAC still blocks owner admin routes; no real PII
- **repeat** — `python -m pytest dashboard/test_portal_unified.py::test_portal_shell_static_allowed_for_signed_in_user dashboard/test_portal_unified.py::test_portal_user_allowlist_includes_jd_formatter -q` plus Pi curl with portal cookie

## Change

Added `list_search.js`, `list_search.css`, `filter_drawer.js`, `filter_drawer.css` to `_PORTAL_ALLOWED_STATIC` in `http_portal.py`. Extended `test_portal_user_allowlist_includes_jd_formatter` and deferred asset list in `test_portal_shell_static_allowed_for_signed_in_user`. Deployed `http_portal.py` to Pi and restarted `jobhunter-prod.service`.

## Evidence

Verdict: pass. portal_static_get_status 403 → 200 for all four; `/app.js` 403. Guardrail: held.

## Results (immutable)

- pytest: 2 passed (`test_portal_user_allowlist_includes_jd_formatter`, `test_portal_shell_static_allowed_for_signed_in_user`)
- Pi curl after deploy (portal session): list_search.js/css 200, filter_drawer.js/css 200, app.js 403
- Browser after hard refresh: `JHListSearch` stamp list-search-4, `JHFilterDrawer` ver filter-drawer-3, findbar + suggest present; typeahead shows suggestions; drawer opens with 4 sliders + posted pills

## Addendum
