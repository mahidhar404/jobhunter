# measure-open-list-ux-2026-12-04-grok47-qa1

- **owner** — cursor:grok47-qa1
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12-05:00

## Intent

Score Open list / search / Filters on live Pi portal and name any blockers.

## Hypothesis

If we hard-refresh stamped assets and exercise the checklist against Pi portal, then we get a scored pass/fail table (baseline) and zero or named console-breaking blockers without product edits.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — checklist_pass_count
- **baseline** — this node is the baseline
- **target** — ≥13/14 named checks pass; 0 console-breaking errors
- **guardrail** — never-submit; no real applicant PII in evidence; load-efficient observation only
- **repeat** — hard-refresh `https://orangepizero3w.tail393012.ts.net/portal` with stamps blaze, list-search-4, filter-drawer-3, list-density-4, header-compact-4; curl health + browser checklist

Named checks (14):
1. boot / sign-in persistence
2. Open list populates
3. virtualized scroll
4. chips readable / spaced
5. search typeahead
6. search operators
7. Filters drawer sliders
8. Filters drawer pills
9. favorites
10. keyboard j
11. keyboard k
12. keyboard f
13. density
14. no console-breaking errors

## Change

none

## Evidence

Verdict: fail. checklist_pass_count baseline → 3/14 scored pass with 2 deferred-partial (target ≥13/14). Guardrail: held (never-submit; dummy QA account only).

Blocker: portal role GET `/list_search.js|css` and `/filter_drawer.js|css` → 403 JSON `forbidden`, so typeahead + filter drawer never boot (`JHListSearch`/`JHFilterDrawer` absent). Console rejections: `insertBefore` NotFoundError (×4) while search/filter chrome missing.

## Results (immutable)

### Environment
- Pi: `https://orangepizero3w.tail393012.ts.net/portal`
- Stamps present in HTML/JS URLs: blaze-1, list-search-4, filter-drawer-3, list-density-4, header-compact-4
- Disposable portal user id=19 (`*.example.test`), never real PII
- `/api/u/jobs?queue=open&limit=3` → 200, total 8432

### Curl asset probe (portal session cookie)
| path | status |
|---|---|
| list_search.js | 403 |
| list_search.css | 403 |
| filter_drawer.js | 403 |
| filter_drawer.css | 403 |
| fit_filters.js | 200 |
| filters_snapshot.js | 200 |
| portal.js | 200 |

403 body prefix: `{"error":"forbidden","role":"user",...}`

Root cause: `dashboard/http_portal.py` `_PORTAL_ALLOWED_STATIC` omits list_search + filter_drawer assets while `filters_snapshot.js` document.writes them for portal.

### Scorecard (measure)

| # | check | result | evidence |
|---|---|---|---|
| 1 | boot / sign-in persistence | pass | `/api/u/auth/me` authenticated after reload |
| 2 | Open list populates | pass | `#job-list .job-row` count 80 (PAGE_SIZE) |
| 3 | virtualized scroll | partial | code path present in portal.js; not scored live while map stole view / list 0-height mid-run |
| 4 | chips readable / spaced | partial | 284 chip nodes in DOM; visibility not scored while list hidden by map |
| 5 | search typeahead | fail | `jh-search-suggest` never created; JHListSearch absent |
| 6 | search operators | pass | `company:Barclays` → 35 rows (portal.js interpret still works) |
| 7 | Filters drawer sliders | fail | JHFilterDrawer absent; no fd root |
| 8 | Filters drawer pills | fail | same |
| 9 | favorites | not run | blocked behind drawer boot |
| 10 | keyboard j | not run | deferred to post-fix |
| 11 | keyboard k | not run | deferred |
| 12 | keyboard f | not run | deferred |
| 13 | density | not run | deferred |
| 14 | no console-breaking errors | fail | unhandledrejection insertBefore ×4; scripts 403 |

Pass-rate this node: 3 explicit pass / 14 (operators+boot+populate). Fail blockers: asset allowlist.

## Addendum
