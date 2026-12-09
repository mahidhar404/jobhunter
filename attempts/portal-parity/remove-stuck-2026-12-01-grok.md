# remove-stuck-2026-12-01-grok

- **owner** — cursor:portal-stuck
- **status** — closed
- **parent** — filters-finish-2026-12-01-grok
- **type** — change
- **files** — dashboard/static/portal.html, dashboard/static/portal.js, dashboard/test_portal_unified.py, dashboard/test_portal_b.py
- **since** — 2026-12-01T16:22-05:00

## Intent

Remove Stuck as a user-portal target while leaving stored stuck rows and Personal OmniDex unchanged.

## Hypothesis

If the portal drops the Stuck chip, status button, and Start-on option, and folds stored stuck rows into the In Progress list and count, then `/portal` HTML has no Stuck chip and portal pytest stays green, without deleting user_portal rows or editing personal OmniDex.

Belief this fork changes: n/a — root for this request. Parent is the last closed portal-parity node; this change is disjoint in intent (Stuck removal only).

## Metric

- **name** — Stuck chip presence on portal HTML, plus portal pytest
- **baseline** — portal.html has `data-queue="stuck"` and a Stuck status target; this node is the baseline
- **target** — served `/portal` and `/app` HTML contain `data-queue="open"`, `data-queue="in_progress"`, and `data-queue="applied"`, and do not contain `data-queue="stuck"` or the Stuck chip label; `node --check dashboard/static/portal.js` exit 0; portal pytest green
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this task does not fill). No user_portal.db deletes. No jobs.db writes. Personal `index.html` and `app.js` keep Stuck. Do not revert other portal theme or filter edits.
- **repeat** — `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_b.py -q --tb=line` and `node --check dashboard/static/portal.js`

## Change

Portal chips, status buttons, and Start-on are Open / In Progress / Applied only. Stored `stuck` rows are not deleted and the API still accepts `status=stuck`. The client folds those rows into the In Progress count and list, and labels them In Progress. A saved Start-on of stuck becomes In Progress. Personal `index.html` / `app.js` were not edited.

## Evidence

pass. Portal and `/app` HTML `data-queue="stuck"` count 0 (was present). Home `data-queue="stuck"` count 1. Pytest 19 passed. Guardrail held.

Verdict: pass. Stuck chip 1 → 0 on `/portal` and `/app` (target 0). Guardrail: held.

## Results (immutable)

2026-12-01T16:28-05:00. Choice: remove the Stuck chip, the Stuck status button, and the Start-on Stuck option. Leave `user_portal.db` rows. `PUT/GET status=stuck` stays valid with no UI. Existing stuck jobs are counted and listed under In Progress (`displayQueue` maps `stuck` → `in_progress`). Personal OmniDex keeps Stuck.

Repeat: `node --check dashboard/static/portal.js` exit 0. `.venv/bin/python3 -m pytest dashboard/test_portal_unified.py dashboard/test_portal_b.py -q --tb=line` → 19 passed.

Deploy: backup `/home/yoges/backup-portal-nostuck-1622/`. Rsynced `portal.html` and `portal.js` only. One `jobhunter-prod` restart → active. Loopback `GET /portal` 200 (17956 bytes) and `GET /app` 200 (17956 bytes): `data-queue="open"` 1, `data-queue="in_progress"` 1, `data-queue="applied"` 1, `data-queue="stuck"` 0, `>Stuck<` 0, `value="stuck"` 0, `portal-nostuck-1` 1. `GET /portal.js?v=portal-nostuck-1` 200 contains `function displayQueue` and `["open", "in_progress", "applied"]`, and not `stuck: "Stuck"`. `GET /` 200 still has `data-queue="stuck"` 1 and `>Stuck<` 1. `index.html` was not deployed.

Guardrail: held. No user_portal delete. No jobs.db write.

## Addendum
