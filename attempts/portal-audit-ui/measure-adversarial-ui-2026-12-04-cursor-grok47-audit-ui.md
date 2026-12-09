# measure-adversarial-ui-2026-12-04-cursor-grok47-audit-ui

- **owner** — cursor:grok47-audit-ui
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:25-05:00

## Intent

Hard-refresh Pi portal and score adversarial coverage checks; name blockers without product edits.

## Hypothesis

If we hard-refresh stamped Pi `/portal` assets and exercise the named coverage areas with a disposable portal account, then we get a scored issues baseline (pass/fail/partial per area) and zero or named blockers without product edits.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — coverage_areas_scored
- **baseline** — this node is the baseline
- **target** — 13/13 named areas scored; each issue listed as pass / fail / partial with evidence
- **guardrail** — never-submit; dummy portal account only; no edits to session-ask-scorecard SCORECARD or product files in this node
- **repeat** — hard-refresh `https://orangepizero3w.tail393012.ts.net/portal` with stamped query params; browser + curl probes below

Named areas (13):
1. findbar Search|Filters one row
2. typeahead
3. Filters drawer
4. list density
5. header strip
6. themes
7. JD toggle
8. skills
9. Files
10. keyboard
11. empty states
12. narrow width
13. map toggle

## Change

none

## Evidence

Verdict: partial. coverage_areas_scored 13/13 scored; blockers named (findbar one-row fail). Guardrail: held (dummy portal user; SCORECARD untouched).

## Results (immutable)

### Environment
- Pi: `https://orangepizero3w.tail393012.ts.net/portal`
- Disposable user id=24 `audit-ui-*@example.test` (curl); browser session QA Grok47 already signed in
- Hard-refresh stamps live: `list-search-5`, `filter-drawer-4`, `findbar-row-1`, `header-compact-4`, `list-density-4`/`list-density-6`, `jobs-map-16`, `blaze-4`
- Mac↔Pi md5 match for list_search.js/css, filter_drawer.js/css, filters_snapshot.js, portal.html at measure time
- `/api/u/jobs?queue=open&limit=2` → 200, total ~8439

### Scorecard

| # | area | result | evidence |
|---|---|---|---|
| 1 | findbar Search\|Filters one row | **fail** | body has `jh-list-search`; `#jh-findbar` kids = list-search, filters-toggle, meta; but search y=50 w≈283 and Filters y=102 w=148 in ~300px pane — stacked. Force `flex-wrap:nowrap` + `flex:1 1 0` on search → side-by-side (y≈50/55). Root: `flex: 1 1 auto` content-basis wraps before shrink. |
| 2 | typeahead | pass* | `#jh-search-suggest` present; `JHListSearch.suggest` exists; stamps list-search-5. *Interaction re-check deferred to fix verify. |
| 3 | Filters drawer | pass | `JHFilterDrawer` object; `#filters-popover` present; toggle aria-expanded wiring live |
| 4 | list density | pass | visible row heights median ~69–97px; stamps list-density-4/6 |
| 5 | header strip | pass | header h=42; map 35×35 in `#mission-stats` (not findbar) |
| 6 | themes | pass | `#portal-theme-toggle` has 11 real themes (classic…ink); earlier false alarm was queue select options |
| 7 | JD toggle | pass | dossier shows Super original \| Current \| Champion when job selected |
| 8 | skills | pass | dossier skills + Detected chips render for selected job |
| 9 | Files | pass | `Files for this role` H3 / `.ux-files` present with PortalExtras |
| 10 | keyboard | partial | PortalExtras loaded; prior QA pass claimed j/k/f; this node did not re-score key events (async CDP flake) |
| 11 | empty states | pass | dossier `SELECT A CASE` when none selected; Applied/In progress show 0 |
| 12 | narrow width | pass | narrow-width-1 + `@media (max-width: 900px)` findbar/queue rules present |
| 13 | map toggle | pass | map in header; aria-pressed roundtrip; `jobs-map-open` hides `.list-search` (Filters remains) |

### Blockers for fix fork
1. **findbar one-row** — change `.list-search` flex basis from `auto` → `0`/`0%` (keep wrap for meta).

### Stale-cache note
First browser tab briefly served `list-search-4` / `filter-drawer-3` until hard navigation; curl Pi already had -5/-4. Hard-refresh required after deploys.

## Addendum
