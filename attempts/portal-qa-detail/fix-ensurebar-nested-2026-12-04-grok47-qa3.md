# fix-ensurebar-nested-2026-12-04-grok47-qa3

- **owner** — cursor:grok47-qa3
- **status** — closed
- **parent** — measure-detail-qa-2026-12-04-grok47-qa3
- **type** — change
- **files** — dashboard/static/portal_extras.js, dashboard/test_portal_extras.js, dashboard/static/portal.js, dashboard/static/portal.html
- **since** — 2026-12-04T07:15-05:00

## Intent

Unblock Files for this role / detail extras by fixing nested Filters `insertBefore`, and keep extras auth retryable after sign-in.

## Hypothesis

If `ensureBar` inserts `#ux-filter-tools` via `anchor.parentNode.insertBefore(host, anchor)` (and `start` clears a latched `authFailed` before `loadBundle`), then `afterRender` completes without NotFoundError, signed-in detail shows “Files for this role” before Similar/Notes, Filters host mounts, and `node dashboard/test_portal_extras.js` exits 0, without breaking never-submit.

## Metric

- **name** — files_heading_present + ensureBar_no_throw + extras_test
- **baseline** — ensureBar throws; Files absent (measure 6/7)
- **target** — no throw; Files heading present when model loaded; test exits 0; checklist 7/7
- **guardrail** — never-submit; no `#ux-bar` list strip; no whole-dashboard rsync
- **repeat** — `node dashboard/test_portal_extras.js`; Pi `/portal_extras.js?v=list-density-6` needle; browser afterRender/detail

## Change

1. `ensureBar`: insert relative to nested `.filters-popover-actions` parent.
2. `start`: reset `authFailed=false` before `loadBundle`; clear `authFailed` on non-401 extras response.
3. Regression DOM mock in `test_portal_extras.js`.
4. Cache bust extras to `list-density-6` (portal.js + portal.html stamps; Pi surgical deploy).

## Evidence

Verdict: pass. files_heading_present false→true; ensureBar_no_throw; extras_test 0. Checklist 6/7→7/7. Guardrail: held (uxBar still absent).

## Results (immutable)

- `node dashboard/test_portal_extras.js` → `portal extras ok` (nested insertBefore mock mounts host before actions).
- Pi deploy: `portal_extras.js` contains `anchor.parentNode.insertBefore` + re-entry auth reset; served as `?v=list-density-6`.
- Browser (cache disabled): after `PortalExtras.start` + bundle, detail headings `[Files for this role, Similar, Your notes]`; `#ux-filter-tools` in Filters; `#ux-bar` absent.
- Other six measure checks held (JD buttons, Detected, chips, 11 themes, live session).

## Addendum
