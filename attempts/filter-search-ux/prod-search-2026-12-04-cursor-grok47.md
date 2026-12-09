# prod-search-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — open
- **parent** — typo-jd-2026-12-04-cursor-grok47
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/static/list_search.css, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.html
- **since** — 2026-12-04T06:05-05:00
- **status** — closed

## Intent

Make portal list search feel production-finished (findbar chrome + operators) while keeping keystroke work light: reuse card/index caches and blaze-1 debounce, no catalog refetch per key.

## Hypothesis

If `list_search.js` caches card views and company norms on `noteCatalog`, polishes findbar UX (focus ring, clear, `/`, suggestions, chips, N of M, empty actions), and stamps `list-search-3`, then `node dashboard/test_list_search.js` moves from 24 to 32 assertions without paid search, without touching filter_drawer.js / jd_format.js / skills_extract.js / theme.css, and without per-keystroke catalog fetch or index rebuild.

Belief this fork changes (forks only): prior nodes shipped ranking; Yogesh still doubts production polish + load cost on every key — this node is chrome + cache reuse, not a new ranker.

## Metric

- **name** — assertions in `node dashboard/test_list_search.js`
- **baseline** — 24
- **target** — 32
- **guardrail** — no paid API; no `/api/jobs/search` for portal; blaze-1 180ms debounce stays in portal.js; noteCatalog rebuilds only when catalog signature changes; do not edit filter_drawer.js, jd_format.js, skills_extract.js, theme.css
- **repeat** — `node dashboard/test_list_search.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`list_search.js`: card-view cache keyed by catalog job object identity; companyNorms reused for fuzzy; cheatsheet adds location:/tag:; empty widen CTA; blur hides chips/suggest; stamp `list-search-3`. `list_search.css`: stronger focus ring + clear affordance. `filters_snapshot.js` + boot CSS stamp `list-search-3`. `portal.html` placeholder + aria-keyshortcuts. Left filter_drawer.js and portal.js debounce (180ms blaze-1) untouched.

## Evidence

pass, `node dashboard/test_list_search.js` 24 → 32

Verdict: pass. assertions 24 → 32 (target 32). Guardrail: held. Pi serves `list-search-3` + still `filter-drawer-2`. Debounce remains 180ms in portal.js. noteCatalog same-signature returns false / builds unchanged.

## Results (immutable)

2026-12-04T06:12-05:00. Preflight: Pi already had `list-search-2` / `filter-drawer-2` live (MD5 match Mac). `node dashboard/test_list_search.js` → `pass 32`. `node --check dashboard/static/list_search.js` exit 0.

Pi deploy: backup `/home/yoges/backup-list-search-3-20261204`. rsync `list_search.js`, `list_search.css`, `filters_snapshot.js`, `portal.html`. `systemctl --user restart jobhunter-prod.service` → `active`. `GET /list_search.js?v=list-search-3` 200, body has `indexStats` / `list-search-3`. `filters_snapshot.js` stamps `list-search-3` and still `filter-drawer-2`. Mac/Pi MD5 match for list_search.js/css.

Efficiency: keystrokes only paint suggestions; ranking runs after 180ms debounce via `__jhSearchFlush` / `scheduleSearch`. `ensureFullCatalog("search")` no-ops when catalog already full. `noteCatalog` skips rebuild when length+first+last id unchanged. Rank uses cached card views for portal catalog rows (object identity) and catalog companyNorms for 1-edit company fuzzy.

## Addendum
