# Portal detail parity

- **question** — When a portal user opens a job, does the detail pane show the same user-safe case tags, JD search/keyword highlights, and copy/open controls as personal OmniDex?
- **success** — required detail markers in `portal.js` from 0/16 to 16/16, `highlightJdPlain` wraps a search needle and a keyword hit and escapes a script tag, and `multi_opening` survives the public catalog projection
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only. No jobs.db writes, no keyword-gap, cart, poll, health, or apply-URL edit. Keep multi-theme and the profile popover.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-12-01T16:25-05:00` **open** `cursor:portal-detail` node `tags-highlight-copy-2026-12-01-grok` parent `none` files: `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/jd_format.js`, `dashboard/portal_catalog.py`, `dashboard/test_portal_detail_parity.py`
- `2026-12-01T16:32-05:00` **closed** `cursor:portal-detail` node `tags-highlight-copy-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:00-05:00` **open** `cursor:portal-detail-ui` node `actions-spacing-2026-12-01-grok` parent `tags-highlight-copy-2026-12-01-grok` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- `2026-12-01T17:02-05:00` **closed** `cursor:portal-detail-ui` node `actions-spacing-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:10-05:00` **open** `cursor:portal-roles` node `other-roles-2026-12-01-grok` parent `actions-spacing-2026-12-01-grok` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- `2026-12-01T17:12-05:00` **open** `cursor:portal-status` node `status-move-to-2026-12-01-grok` parent `actions-spacing-2026-12-01-grok` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`
- `2026-12-01T17:14-05:00` **closed** `cursor:portal-status` node `status-move-to-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:12-05:00` **closed** `cursor:portal-roles` node `other-roles-2026-12-01-grok` evidence `pass`
- `2026-12-01T17:14-05:00` **open** `cursor:portal-roles` node `other-roles-page-2026-12-01-grok` parent `other-roles-2026-12-01-grok` files: `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- `2026-12-01T17:15-05:00` **closed** `cursor:portal-roles` node `other-roles-page-2026-12-01-grok` evidence `pass`
- `2026-12-01T18:47-05:00` **open** `cursor:portal-roles-cols` node `other-roles-columns-2026-12-01-grok` parent `other-roles-page-2026-12-01-grok` files: `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- `2026-12-01T18:50-05:00` **closed** `cursor:portal-roles-cols` node `other-roles-columns-2026-12-01-grok` evidence `pass`

## tags-highlight-copy-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-detail
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/jd_format.js`, `dashboard/portal_catalog.py`, `dashboard/test_portal_detail_parity.py`
- **parent** — none
- **type** — change
- **intent** — Show every user-safe case tag, highlight JD search terms and keyword hits, and add Copy JD plus Copy link on the portal detail pane.
- **hypothesis** — If the detail pane renders catalog tags and `highlightJdPlain` runs on plain text before `formatJdHtml`, then detail markers move from 0/16 to 16/16 and a script tag stays escaped, without writing jobs.db.
- **metric** — detail markers, count; baseline 0/16; target 16/16; guardrail jobs.db writes stay 0 and `formatJdHtml` XSS sample stays escaped
- **change** — detail badges, `highlightJdPlain`, Copy JD / Copy link; `multi_opening` on the public catalog
- **evidence** — pass. 16/16 markers. pytest 17 passed. Pi `GET /portal` 200 after one restart
- **results** — `attempts/portal-detail-parity/tags-highlight-copy-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/tags-highlight-copy-2026-12-01-grok.md`

## actions-spacing-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-detail-ui
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — tags-highlight-copy-2026-12-01-grok
- **type** — change
- **intent** — Portal job detail drops the redundant Open badge and the Copy link / Copy JD / Open action buttons, and separates tags from the Sources row.
- **hypothesis** — If the detail header omits the open status pill, the action row keeps Apply directly plus a 3-segment status control, and portal.css increases list and detail tag gaps plus the space before Sources, then those markers are present and Copy link / Copy JD / status-pill are absent, without changing OmniDex shell tag gap.
- **metric** — portal detail action and spacing markers; baseline action row has Copy link, Copy JD, and Open plus a header status pill; target status-seg present, those three strings absent, portal tag gap 6px 10px, source-chips margin-top 16px, shell gap stays 4px
- **change** — header status pill removed; 3-segment status control; copy buttons removed from the action row; portal-only tag gap and Sources spacing; deduped source chips
- **evidence** — pass. status-seg present; Copy link, Copy JD, status-pill absent. pytest 24 passed. Pi GET /portal 200
- **results** — `attempts/portal-detail-parity/actions-spacing-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/actions-spacing-2026-12-01-grok.md`

## other-roles-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-roles
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — actions-spacing-2026-12-01-grok
- **type** — change
- **intent** — Replace the naked other-roles link with a count chip and a scrollable sibling table.
- **hypothesis** — If the portal detail renders a count chip under the action row and a rounded table from catalog fields already on each job, then portal.js contains portal-roles-toggle and portal-roles-table with Title, Location, YOE, Pay, and Posted, portal.css caps the scroll near 14 rows, and status-seg, tag gap, and Apply directly stay, without editing scrape_ats.py or the catalog allowlist.
- **metric** — other-roles UI markers; baseline naked same-co-link plus title list; target chip, table columns, em dash, 14-row scroll, portal-roles-1; guardrail existing detail markers
- **change** — count chip with chevron under the action row; expanded table Title, Location, Mode, YOE, Pay, Posted, Region, Source; empty cells em dash; scroll capped at 14 rows. Catalog allowlist unchanged.
- **evidence** — pass. pytest 4 passed. Pi GET /portal 200 with portal-roles-1. Served JS has the table markers; served CSS has the 14-row max-height. status-seg and portal-open-apply remain.
- **results** — `attempts/portal-detail-parity/other-roles-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/other-roles-2026-12-01-grok.md`

## status-move-to-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-status
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`
- **parent** — actions-spacing-2026-12-01-grok
- **type** — change
- **intent** — Portal detail status control offers only the other states as compact move actions, and leaves Apply directly alone.
- **hypothesis** — If the status group renders only keys other than the current queue, each with an arrow and a short label, then portal.js has no is-current status button and no disabled status button, and it contains Add to In progress, Mark applied, and Move to Open, while status-seg, portal-open-apply, and portal-roles-table stay.
- **metric** — status move-button markers; baseline three buttons with the current one disabled; target filter, no is-current, move labels, status-now; guardrail Apply directly and other-roles table
- **change** — status group filters out the current queue; buttons are → Open / → In progress / → Applied with move aria labels; tiny status-now under the title; segment chrome removed so they stay separate actions
- **evidence** — pass. node --check exit 0. pytest 4 passed. Pi GET /portal 200. Served JS: key !== queue 1, is-current 0, Add to In progress 1, Mark applied 1, Move to Open 1, status-now 1, portal-roles-table 1, portal-open-apply 1
- **results** — `attempts/portal-detail-parity/status-move-to-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/status-move-to-2026-12-01-grok.md`

## other-roles-page-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-roles
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — other-roles-2026-12-01-grok
- **type** — change
- **intent** — Page the other-roles table at 10 rows, newest first, without changing move-to status buttons.
- **hypothesis** — If the table slices 10 rows, sorts by posted time descending, and renders prev, next, page numbers, and Page X of Y, those markers appear and Move to Open stays.
- **metric** — page markers; baseline full list; target 10-row pager; guardrail move-to labels
- **change** — 10-row pages, newest-first sort, pager, column order Title Posted Location Pay YOE Mode Region Source
- **evidence** — pass. pytest 4 passed. Pi `/portal` 200 with portal-roles-2. Move to Open remains.
- **results** — `attempts/portal-detail-parity/other-roles-page-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/other-roles-page-2026-12-01-grok.md`

## other-roles-columns-2026-12-01-grok

- **status** — closed
- **owner** — cursor:portal-roles-cols
- **files** — `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — other-roles-page-2026-12-01-grok
- **type** — change
- **intent** — Make other-roles titles OmniDex link blue and let Title wrap so the other columns stay one line.
- **hypothesis** — If title cells use `#3b9eff` and wrap, and the other seven columns use nowrap with content width, then portal.css contains `#3b9eff` on `td.portal-roles-title` and `white-space: nowrap` on the non-title cells, while `ROLES_PAGE_SIZE = 10`, newest-first sort, and the pager stay.
- **metric** — title color and meta-column nowrap; baseline dim grey title and wrapped Posted/Location; target `#3b9eff`, nowrap, `width: 1%`, cache `portal-roles-3`; guardrail pager, 10/page, newest first
- **change** — title `#3b9eff` and wrap; other columns nowrap at content width; cache `portal-roles-3`
- **evidence** — pass. `#3b9eff` 2, `width: 1%` 2, pytest 1 passed, Pi `/portal` 200, page size 10 and Move to Open remain
- **results** — `attempts/portal-detail-parity/other-roles-columns-2026-12-01-grok.md` section Results
- **documents** — `attempts/portal-detail-parity/other-roles-columns-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met and guardrails held — 16/16 markers, pytest 17 passed, Pi portal HTTP 200
- 2026-12-01 — done — actions-spacing pass — status-seg live, copy/open badge gone, pytest 24 passed, Pi `/portal` 200
- 2026-12-01 — done — status-move-to pass — current state omitted from the button group, pytest 4 passed, Pi `/portal` 200
