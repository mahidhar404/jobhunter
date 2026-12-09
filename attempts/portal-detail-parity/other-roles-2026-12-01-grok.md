# other-roles-2026-12-01-grok

- **owner** — cursor:portal-roles
- **status** — closed
- **parent** — actions-spacing-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-01T17:10-05:00

## Intent

Replace the naked other-roles link on the portal job detail with a compact toggle and a scrollable table of sibling roles.

## Hypothesis

If the portal detail renders a count chip under the action row and a rounded table from catalog fields already on each job, then `portal.js` contains `portal-roles-toggle` and `portal-roles-table` with Title, Location, YOE, Pay, and Posted, `portal.css` caps the scroll near 14 rows, and status-seg, tag gap, and Apply directly stay, without editing `scrape_ats.py` or the catalog allowlist.

Belief this fork changes (forks only): the title-only link list is the wrong shape for other roles.

## Metric

- **name** — other-roles UI markers
- **baseline** — `same-co-link` button plus `portal-same-co-list` title links, sliced to 12
- **target** — `portal-roles-toggle`, `portal-roles-table`, headers Title / Location / YOE / Pay / Posted, em dash for empty cells, scroll `max-height` for 14 rows, cache `portal-roles-1`; existing detail-parity markers still pass
- **guardrail** — `status-seg`, `portal-open-apply`, tag `gap: 6px 10px`, source-chips `margin-top: 16px` stay; no `scrape_ats.py` edit; catalog allowlist unchanged because location, pay, yoe, and date are already projected
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line` and `node --check dashboard/static/portal.js`

## Change

Portal detail other-roles control is a count chip with a chevron under the action row. Expanded state is a rounded table: Title, Location, Mode, YOE, Pay, Posted, Region, Source. Pay, YOE, mode, region, and source use existing tag colors. Empty cells are an em dash. The box scrolls after about 14 rows. Row click uses the existing `data-select-id` path. Cache query is `portal-roles-1`. Catalog allowlist was already projecting location, pay, YOE, date, mode, and region, so it was not changed.

## Evidence

pass. Other-roles markers present; detail-parity pytest 4 passed. Guardrail held: status-seg, Apply directly, tag gap, and Sources spacing remain. Catalog allowlist unchanged.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line` → 4 passed. `node --check dashboard/static/portal.js` exit 0.

Pi backup `/home/yoges/backup-portal-roles-20261201T221133Z`. Rsynced `portal.js`, `portal.css`, `portal.html`. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /portal` 200 with `portal-roles-1` twice. `GET /portal.js?v=portal-roles-1` 200 contains `portal-roles-toggle`, `portal-roles-table`, Title/Location/YOE/Pay/Posted, `status-seg`, `portal-open-apply`, `highlightJdPlain`, `source-chips`; absent `portal-same-co-list`, `same-co-link`, `Copy link`, `Copy JD`, `status-pill`. Served `portal.css` has `#dossier .portal-roles-scroll { max-height: calc(28px + 14 * 32px); }`, `border-radius: 12px`, `gap: 6px 10px`, `margin-top: 16px`, and `detail-tags`.

## Addendum
