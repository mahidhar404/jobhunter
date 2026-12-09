# portal-instant-paint-2026-12-01-grok

- **owner** — cursor:grok-portal
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/http_portal.py, dashboard/test_portal_unified.py
- **since** — 2026-12-01T12:18-05:00

## Intent

Paint the signed-in user's last portal catalog and state on reload, then revalidate, and never show that snapshot to a different user.

## Hypothesis

If the portal stores a size-bounded session snapshot keyed by user id and clears it on logout, 401, and user change, and state plus jobs responses send Vary, then a reload paints only that user's list and revalidates with If-None-Match, and pytest plus `node -c` pass, without weakening 403 default-deny.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — per-user session snapshot present, and ETag + private Cache-Control + Vary on portal catalog, state, and jobs responses
- **baseline** — 0 `sessionStorage` portal snapshots in `portal.js`; `/api/u/catalog` already sends all three validators; `/api/u/state` and `/api/u/jobs` send ETag and private Cache-Control and omit Vary
- **target** — snapshot keyed by user id, bounded, quota-safe, cleared on logout / 401 / user change; Vary present on state and jobs; `pytest -q dashboard/test_portal_unified.py` exit 0; `node -c dashboard/static/portal.js` exit 0
- **guardrail** — 403 default-deny on personal routes still returns forbidden; no auth-rule change; never submit, never CAPTCHA, never guess EEO, dummy autofill only
- **repeat** — `.venv/bin/python -m pytest -q dashboard/test_portal_unified.py` and `node -c dashboard/static/portal.js`

## Change

`portal.js` stores a session snapshot keyed `jh-portal-snap:v1:<userId>` (catalog, statuses, both etags), max 480000 chars, and swallows `sessionStorage` quota errors. Reload restores that user's snapshot, paints, then revalidates with If-None-Match. The snapshot is cleared on logout, 401, and a signed-in user id change; other users' keys are dropped on sign-in. `/api/u/state` and `/api/u/jobs` now send `Vary: Cookie`. A caller-supplied Cache-Control replaces the default `no-store` so those 200s send only `private, max-age=0, must-revalidate`. Auth and 403 responses still use `no-store`. Catalog already sent ETag, private Cache-Control, and `Vary: Accept-Encoding`.

## Evidence

pass. pytest 10 passed (exit 0); `node -c dashboard/static/portal.js` exit 0. Baseline 0 session snapshots and missing Vary on state/jobs → both present. Guardrail: held (403 forbidden on `/api/profile` for a portal user; 401 `/api/u/state` stays `no-store`).

Verdict: pass. portal snapshot isolation and cache validators 0 → present (target pytest exit 0 and node -c exit 0). Guardrail: held.

## Results (immutable)

2026-12-01T12:20-05:00 `.venv/bin/python -m pytest -q dashboard/test_portal_unified.py` → `10 passed in 3.07s`, exit 0. Includes `test_portal_list_state_validators_and_snapshot_isolation` (catalog/state/jobs 200 and 304 have ETag, `Cache-Control: private, max-age=0, must-revalidate`, and Vary; portal user `GET /api/profile` is 403 `forbidden`; anonymous `/api/u/state` is 401 `no-store`). `node -c dashboard/static/portal.js` exit 0.

## Addendum
