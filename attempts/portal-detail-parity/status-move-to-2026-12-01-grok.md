# status-move-to-2026-12-01-grok

- **owner** — cursor:portal-status
- **status** — closed
- **parent** — actions-spacing-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html
- **since** — 2026-12-01T17:12-05:00

## Intent

Portal detail status control offers only the other states as compact move actions, and leaves Apply directly alone.

## Hypothesis

If the status group renders only keys other than the current queue, each with an arrow and a short label, then `portal.js` has no `is-current` status button and no disabled status button, and it contains `Add to In progress`, `Mark applied`, and `Move to Open`, while `status-seg`, `portal-open-apply`, and `portal-roles-table` stay.

Belief this fork changes (forks only): n/a — sibling of the open other-roles claim; this edit does not touch that table.

## Metric

- **name** — status move-button markers
- **baseline** — three status buttons always rendered; current one has `is-current` and `disabled`
- **target** — `key !== queue` filter; zero `is-current`; zero `disabled` on status buttons; strings `Add to In progress`, `Mark applied`, `Move to Open`, and `status-now`; `status-seg`, `portal-open-apply`, and `portal-roles-table` still present
- **guardrail** — Apply directly stays a separate `portal-open-apply` link; other-roles table markers stay; no jobs.db write; never submit
- **repeat** — `node --check dashboard/static/portal.js` and `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line`

## Change

Status group filters out the current queue. Remaining buttons are separate actions: → Open, → In progress, → Applied, with aria labels Move to Open, Add to In progress, and Mark applied. A 10px status-now line sits under the title. Joined segment chrome and the disabled current segment are gone. Apply directly stays its own link. Cache query `move=portal-status-1` added beside `portal-roles-1`.

## Evidence

pass. Status move-button markers: baseline was three buttons with the current one `is-current` and `disabled`; after, `key !== queue` is present, `is-current` is 0, and the three move labels plus `status-now` are present. Guardrail held.

## Results (immutable)

2026-12-01T17:14-05:00 — `node --check dashboard/static/portal.js` exit 0. `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q --tb=line` → 4 passed.

Pi backup `/home/yoges/backup-portal-status-20261201T221316Z`. Rsynced `portal.js`, `portal.css`, `portal.html`. One `systemctl --user restart jobhunter-prod.service` → `active`. Loopback `GET /portal` 200. HTML contains `portal-status-1` (2) and `portal-roles-1` (2). Served `portal.js?v=portal-status-1`: `key !== queue` 1, `Add to In progress` 1, `Mark applied` 1, `Move to Open` 1, `status-now` 1, `is-current` 0, `portal-roles-table` 1, `portal-open-apply` 1. `GET /portal.css?v=portal-status-1` 200.

## Addendum
