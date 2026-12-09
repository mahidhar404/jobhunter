# Portal QA detail scorecard — 2026-12-04 (cursor:grok47-qa3)

Pi `https://orangepizero3w.tail393012.ts.net/portal` · graph `attempts/portal-qa-detail.md`.

Hard-refresh stamps to trust: `portal.js?v=blaze-3` · extras `list-density-6` · `jd_format.js?v=jd-links-1` · `skills_extract.js?v=skills-tags-6` · `catalog_tags.js?v=source-chips-2` · `theme.js?v=themes-picker-1` · `live=portal-live-4`.

## Scorecard

| # | Ask | Status | How to see / note |
| --- | --- | --- | --- |
| 1 | JD Super / Current / Champion | **pass** | Open job → Description toolbar. Pi `jd-links-1`. |
| 2 | Skills + Detected | **pass** | Detail Skills column + Detected row. Lazy `skills-tags-6`. |
| 3 | Source chips click | **pass** | List/detail chips are `<a target=_blank>` with source URL (`source-chips-2`). |
| 4 | Themes ×11 contrast | **pass** | All 11 `data-theme-choice`; contrast test 242 / light-min 4.62. |
| 5 | Files for this role | **pass** (fixed) | Was blocked by nested Filters `insertBefore`. Now above Similar/Notes when extras model loaded. Cache `list-density-6`. |
| 6 | Extras in Filters not list strip | **pass** | Tools under Filters (`#ux-filter-tools`); no `#ux-bar`. |
| 7 | Live poll doesn’t logout | **pass** | Real 401 only; stayed signed-in across me/catalog sync. `LIVE_SYNC_MS=60000` on Pi. |

**Totals: 7/7 pass · blockers fixed: 1**

## Fix landed this pass

- `dashboard/static/portal_extras.js` — nested `ensureBar` insert + authFailed retry on `start` / successful extras fetch.
- `dashboard/test_portal_extras.js` — nested Filters DOM regression.
- Cache bump `list-density-6` (Mac + Pi). Surgical Pi copy of extras + stamp sed (no whole-dashboard rsync).

## Commands

```bash
node dashboard/test_{portal_extras,theme_contrast,catalog_tags,skills_extract}.js
curl -sf https://orangepizero3w.tail393012.ts.net/api/build
```
