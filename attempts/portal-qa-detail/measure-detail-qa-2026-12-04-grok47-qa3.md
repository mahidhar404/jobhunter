# measure-detail-qa-2026-12-04-grok47-qa3

- **owner** — cursor:grok47-qa3
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12-05:00

## Intent

Score the seven detail/session QA checks on live Pi portal and name any blockers.

## Hypothesis

If we hard-refresh stamped Pi assets and exercise the seven named checks (JD views, skills+Detected, source chips, themes×11 contrast, Files for this role, extras-in-Filters, live poll no logout), then we get a scored baseline scorecard and zero or named blockers without product edits.

## Metric

- **name** — checklist_pass_count
- **baseline** — this node is the baseline
- **target** — ≥7/7 pass and 0 blockers
- **guardrail** — never-submit / no real PII / no rival peer files (portal.html, jobs_map*, list_search*, filter_drawer*)
- **repeat** — curl Pi `/portal` + stamped assets; `node dashboard/test_{theme_contrast,catalog_tags,portal_extras,skills_extract}.js`; pytest JD/auth/files; browser detail exercise on `https://orangepizero3w.tail393012.ts.net/portal`

## Change

none

## Evidence

Verdict: partial. checklist_pass_count baseline → 6/7 (target ≥7/7). Guardrail: held.

passed: JD Super/Current/Champion; Skills+Detected; source chips click; themes×11 contrast; extras-in-Filters (no `#ux-bar`); live poll no fake logout.
failed: Files for this role (ensureBar `insertBefore` NotFoundError aborted `afterRender` before `paintDetail`).
next: `fix-ensurebar-nested-2026-12-04-grok47-qa3`.

## Results (immutable)

Pi build active on `:8788`. Mac↔Pi md5 MATCH for theme.js/css, jd_format.js, skills_extract.js, catalog_tags.js, portal_extras.js, portal.js at measure start.

| # | Check | Result | Evidence |
| --- | --- | --- | --- |
| 1 | JD Super/Current/Champion | pass | Pi `jd_format.js?v=jd-links-1` has Super original / Current / Champion / installJdView. Live detail showed all three `.jd-view-btn`. |
| 2 | Skills + Detected | pass | Lazy `skills_extract.js?v=skills-tags-6`; detail text had Languages/… and Detected. `node dashboard/test_skills_extract.js` OK. |
| 3 | Source chips click | pass | `openSourceChipFromEvent` in catalog_tags; list chips had `href` + `target=_blank` (expresskaam/greenhouse/…). `test_catalog_tags.js` OK. |
| 4 | Themes ×11 contrast | pass | DOM `[data-theme-choice]` length 11; cycling applied all 11 ids. `test_theme_contrast.js` OK (242 checks, light-min 4.62). |
| 5 | Files for this role | fail | `PortalExtras.afterRender` → `ensureBar` threw `NotFoundError: insertBefore` because `.filters-popover-actions` is nested under `.list-filter-extra`, not a direct child of `#filters-popover`. `paintDetail` never ran → no `#ux-files`. |
| 6 | Extras in Filters not list strip | pass | No `#ux-bar` in portal HTML/DOM. After fix path, Filters showed Show hidden / Hide opened / Export / share / Shortcuts. |
| 7 | Live poll doesn’t logout | pass | `LIVE_SYNC_*` present; boot comments only clear on real 401; session stayed signed-in through `/api/u/auth/me` + catalog fetches; auth view stayed hidden. |

Local: `node dashboard/test_{theme_contrast,catalog_tags,portal_extras,skills_extract}.js` OK; pytest JD view/format/prose/section/raw + auth/files → 20+35 pass.

## Addendum
