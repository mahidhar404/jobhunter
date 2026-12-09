# typo-jd-2026-12-04-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — google-search-2026-12-03-cursor-grok47
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js
- **since** — 2026-12-04T00:14-05:00

## Intent

Add light free-text fold (case, punctuation, plural, 1-edit company names) and clearer card-snippet `jd:` matching on the portal list, without a paid search API or owner-only JD grep.

## Hypothesis

If `list_search.js` folds needles for case/punctuation/simple plural, applies 1-edit only against company names already in the ranked catalog, expands `jd:` to card snippet/title/tags (not the full JD store), and bumps the cache stamp to `list-search-2`, then `node dashboard/test_list_search.js` moves from 18 passing assertions to 24 without calling `/api/jobs/search`, without a fuzzy library, and without editing portal.js auth paths.

Belief this fork changes (forks only): n/a — root extension after google-search; full-store `jd:` remains blocked for portal users (403 on `/api/jobs/search`).

## Metric

- **name** — assertions in `node dashboard/test_list_search.js`
- **baseline** — 18
- **target** — 24
- **guardrail** — no paid API; no GPL fuzzy lib; portal users still cannot hit `/api/jobs/search`; map button and filter favorites stay; do not edit jd_format.js, skills_extract.js, theme.css, or filter_drawer.js
- **repeat** — `node dashboard/test_list_search.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`list_search.js`: foldVariants (singular/plural), editDistanceAtMost1 (incl. adjacent swap) against company names in the ranked list, expanded `jd:` card bag (snippet/title/tags/company/location/mode/source). Cache stamp `list-search-2` in `filters_snapshot.js` + boot CSS. Documented portal block on `/api/jobs/search`. No portal.js network wiring.

## Evidence

pass, `node dashboard/test_list_search.js` 18 → 24

Verdict: pass. assertions 18 → 24 (target 24). Guardrail: held. No paid API. `jdSearchBlocked === true`. Portal still cannot use owner `/api/jobs/search` (live unauth 401; RBAC test expects portal cookie 403).

## Results (immutable)

2026-12-04T00:16-05:00. `node dashboard/test_list_search.js` printed `pass 24`. `node --check dashboard/static/list_search.js` exit 0.

Pi `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Backup `/home/yoges/backup-list-search-typo-20261204`. rsync `list_search.js`, `filters_snapshot.js`. `systemctl --user restart jobhunter-prod.service` → `active`. `GET /portal` 200. `GET /list_search.js?v=list-search-2` 200, 34949 bytes; body contains `foldVariants`, `editDistanceAtMost1`, `jdSearchBlocked: true`. `GET /api/jobs/search?q=ml` without owner auth → 401 (full JD grep remains owner-only; portal RBAC keeps it off the allowlist).

Still not Google: no stemming beyond simple plural, no synonym graph, no BM25 across full JD for portal users, no typo tolerance on arbitrary skill tokens (only catalog company names), no personalization/autocomplete from the JD store.

## Addendum
