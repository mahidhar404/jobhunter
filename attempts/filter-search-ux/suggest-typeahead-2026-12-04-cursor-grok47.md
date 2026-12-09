# suggest-typeahead-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — prod-search-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/static/list_search.css, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.js, dashboard/static/portal.html
- **since** — 2026-12-04T06:49-05:00
- **status** — closed

## Intent

Make portal findbar typeahead feel like marketplace as-you-type search: visible dropdown of companies, titles, locations, skills, and recent queries from the in-memory catalog.

## Hypothesis

If `list_search.js` ranks in-memory company/title/location/skill/recent matches with ~100ms suggest debounce, paints a theme-readable dropdown with match highlight, stamps `list-search-4`, and portal ensures full catalog once on first search focus, then `node dashboard/test_list_search.js` moves from 32 to 40 assertions without network-per-keystroke and without editing filter_drawer.js / theme.css / jd_format.js.

Belief this fork changes (forks only): prior suggest was token/operator-leaning and visually weak; marketplace typeahead is the product belief.

## Metric

- **name** — assertions in `node dashboard/test_list_search.js`
- **baseline** — 32
- **target** — 40
- **guardrail** — no network per keystroke; blaze-1 list debounce stays; no paid API; no filter_drawer.js / theme.css / jd_format.js edits
- **repeat** — `node dashboard/test_list_search.js`

## Change

Marketplace typeahead: title/location/skill indexes; scored suggest (prefix company/title → contains → location → skill → recent); 100ms suggest debounce; highlighted dropdown under input; Esc/arrows/Enter/click; `__jhEnsureCatalog` on first focus; stamp `list-search-4`.

## Evidence

pass, `node dashboard/test_list_search.js` 32 → 40

Verdict: pass. assertions 32 → 40 (target 40). Guardrail: held.

## Results (immutable)

2026-12-04T06:55-05:00. `node dashboard/test_list_search.js` → `pass 40`.

Examples (fixture catalog): `str` → company Stripe; `remote` → location Remote, company Acme Remote Ops, recent; `data eng` → titles Data Engineer / Data Engineering Manager, role data engineer; empty → recent searches.

Pi: backup `/home/yoges/backup-list-search-4-20261204`; rsync list_search.js/css, filters_snapshot.js, portal.js, portal.html; restart `jobhunter-prod.service` active. `GET /list_search.js?v=list-search-4` has highlightMatch; snapshot stamps list-search-4; portal exposes `__jhEnsureCatalog`.

## Addendum
