# google-search-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/list_search.js, dashboard/static/list_search.css, dashboard/test_list_search.js, dashboard/static/filters_snapshot.js, dashboard/static/portal.js
- **since** — 2026-12-03T19:36-05:00

## Intent

Make portal job search feel like a single box: plain words rank the jobs already on the card, and operators stay available when someone wants them.

## Hypothesis

If free text ranks exact company and title hits first, keeps an AND of tokens, and falls back to OR only when AND is empty, while `company:` / `jd:` / quotes / `-term` stay strict, then `node dashboard/test_list_search.js` moves from 0 passing assertions to 18 without a paid search API and without editing jd_format.js, skills_extract.js, or theme.css.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — assertions in `node dashboard/test_list_search.js`
- **baseline** — 0 (no list_search module)
- **target** — 18 passing
- **guardrail** — no paid API, no GPL vendor, map button stays, favorites stay in the filter popover, never submit, never CAPTCHA, never guess EEO
- **repeat** — `node dashboard/test_list_search.js`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Research adopted

Ideas only. No InstantSearch, Algolia, or job-board package is vendored.

1. **Empty query stays quiet; a miss names the query and offers a reset.** Algolia InstantSearch.js hits `templates.empty` plus `clearRefinements` (algolia.com conditional-display guide). Adopted as “No jobs for … — try clearing a word or open Filters” with Clear search, Clear a word, and Open Filters.
2. **`/` focuses search and does not fire inside a field. Qualifiers stay in a one-line cheat, not a modal.** GitHub site shortcut `/` or `S` (docs.github.com keyboard shortcuts) and code-search qualifiers (`repo:`, quotes, `NOT`) from “Understanding GitHub Code Search syntax”. Adopted as `/`, operator chips (`company:`, `title:`, `jd:`, quotes, `-word`), and `-term` / `-company:` exclude.
3. **Recent queries when the box is focused and still empty.** Linear search docs: `/` opens search and shows recent searches (linear.app/docs/search). Adopted as a local list of the last 8 queries, plus companies and repeated title phrases taken only from the loaded catalog.
4. **Match count beside the box, hidden when the query is empty.** InstantSearch result state (`nbHits`) and Linear’s “find in view” which filters the current list as you type. Adopted as `N of M` for the current status tab after the other filters, with a 200ms debounce and a pending bar that appears only if the apply is still waiting after 120ms.
5. **One search, filters beside it, not a second search product.** god-plans/god-jobs (MIT) puts keyword search next to workplace/category filters on the same board. Adopted by pinning the existing search to the top of the list column and leaving Filters and the Map button beside it. The existing popover, including favorites, becomes the side drawer. Remotive’s public `search` param is a single partial-match string (remotive-com/remote-jobs-api); that is the simple-text path, not a second API.

## Change

Added `dashboard/static/list_search.js` and `list_search.css`. Portal `computeFiltered` ranks the current tab with `JHListSearch.rank` after the existing list filters. Search input applies on a 200ms debounce and does not write the field back during a catalog poll. `filters_snapshot.js` loads the module before `portal.js`.

## Evidence

pass. `node dashboard/test_list_search.js` → `pass 18` (baseline 0, target 18). `node --check dashboard/static/portal.js` and `node --check dashboard/static/list_search.js` exit 0. Guardrail: held. No paid API. Map button and favorites markup were not removed. jd_format.js, skills_extract.js, and theme.css were not edited.

## Results (immutable)

2026-12-03T19:48-05:00. `node dashboard/test_list_search.js` printed `pass 18`.

Pi `yoges@100.126.51.72` `/home/yoges/job-hunter-staging`. Backup `/home/yoges/backup-list-search-20261203` of `portal.js` and `filters_snapshot.js`. rsync of `list_search.js`, `list_search.css`, `filters_snapshot.js`, `portal.js`. `systemctl --user restart jobhunter-prod.service` → `active`. After the process was listening: `GET /portal` 200. Stamped snapshot query starts `51f2148-bbe112b0-`. That snapshot body contains `list_search.js?v=list-search-1`. `GET /list_search.js?v=list-search-1` 200, 29755 bytes. `GET /list_search.css?v=list-search-1` 200, 5637 bytes. `GET /portal.js` body contains `JHListSearch.rank` once.

## Addendum
