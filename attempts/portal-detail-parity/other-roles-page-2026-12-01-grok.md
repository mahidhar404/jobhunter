# other-roles-page-2026-12-01-grok

- **owner** — cursor:portal-roles
- **status** — closed
- **parent** — other-roles-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-01T17:14-05:00

## Intent

Page the other-roles table at 10 rows, newest posted first, without changing the move-to status buttons.

## Hypothesis

If the expanded table slices 10 rows per page, sorts by posted time descending, and renders prev, next, page numbers, and Page X of Y, then those markers are in portal.js and the move-to labels stay.

Belief this fork changes: a full scroll of every sibling is the wrong shape once a company has dozens of roles.

## Metric

- **name** — other-roles page markers
- **baseline** — one table of every sibling, no pager
- **target** — `ROLES_PAGE_SIZE = 10`, `roles-page`, `Page ` + page + ` of `, column order Title, Posted, Location, Pay, YOE; `Move to Open` still present
- **guardrail** — status move labels and `portal-open-apply` stay; no scrape_ats edit
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line` and `node --check dashboard/static/portal.js`

## Change

Other-roles table shows 10 rows per page, newest posted first. Pager has Prev, page numbers, Next, and Page X of Y. Columns are Title, Posted, Location, Pay, YOE, Mode, Region, Source. Move-to status labels were left in place. Cache query `portal-roles-2`.

## Evidence

pass. Page markers present. `Move to Open` still in portal.js. pytest 4 passed. Pi GET /portal 200.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line` → 4 passed. `node --check dashboard/static/portal.js` exit 0.

Pi backup `/home/yoges/backup-portal-roles-page-20261201T221439Z`. Rsynced `portal.js`, `portal.css`, `portal.html`. One restart → `active`. Loopback `GET /portal` 200 contains `portal-roles-2` and `portal-status-1`. Served JS contains `ROLES_PAGE_SIZE = 10`, `roles-page`, `Page `, `portal-roles-pager`, Title/Posted headers, `Move to Open`, `status-now`, `portal-open-apply`. Old `portal-same-co-list` absent. Served CSS has `#dossier .portal-roles-pager` and `border-radius: 12px`.

## Addendum
