# other-roles-columns-2026-12-01-grok

- **owner** — cursor:portal-roles-cols
- **status** — closed
- **parent** — other-roles-page-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-01T18:47-05:00

## Intent

Make other-roles titles OmniDex link blue and let Title wrap so Posted, Location, Pay, YOE, Mode, Region, and Source stay one line.

## Hypothesis

If title cells use `#3b9eff` and wrap, and the other seven columns use nowrap with content width, then portal.css contains `#3b9eff` on `td.portal-roles-title` and `white-space: nowrap` on the non-title cells, while `ROLES_PAGE_SIZE = 10`, newest-first sort, and the pager stay.

Belief this fork changes: n/a — follow-on after a passed page node. The title column was stealing width and inheriting the dim cell color.

## Metric

- **name** — title color and meta-column nowrap
- **baseline** — title inherits `#8b919a` (`td` beats `.portal-roles-title`); Posted and Location wrap
- **target** — `td.portal-roles-title` color `#3b9eff`; non-title cells `white-space: nowrap` and `width: 1%`; cache `portal-roles-3`
- **guardrail** — pager, 10 per page, newest first, `Move to Open`, `portal-open-apply` stay
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py::test_other_roles_is_a_scroll_table -q --tb=line`

## Change

Title cells use `#3b9eff`, wrap, and keep a minimum width. Posted, Location, Pay, YOE, Mode, Region, and Source stay `white-space: nowrap` at content width (`width: 1%`). Cache query is `portal-roles-3`. Pager, page size, and sort were not edited.

## Evidence

pass. Title color `#3b9eff` (2 rules). Non-title cells `width: 1%` (2). pytest 1 passed. Pi GET /portal 200 with `portal-roles-3` twice. Served JS still has `ROLES_PAGE_SIZE = 10` and `Move to Open`.

Verdict: pass. title color grey `#8b919a` → `#3b9eff` (target `#3b9eff`). Guardrail: held.

## Results (immutable)

`.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py::test_other_roles_is_a_scroll_table -q --tb=line` → 1 passed.

Pi backup `/home/yoges/backup-portal-roles-cols-20261201T234909Z`. Rsynced `portal.css` and `portal.html` only. Diff vs Pi before rsync was this column change. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /portal` 200, `portal-roles-3` count 2. Served CSS `color: #3b9eff` count 2, `width: 1%` count 2. Served JS `ROLES_PAGE_SIZE = 10` count 1, `Move to Open` count 1.

## Addendum
