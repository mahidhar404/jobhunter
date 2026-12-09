# feature-subtract-2026-12-01-grok

- **owner** — cursor:portal-subtract
- **status** — closed
- **parent** — force-layout-2026-12-01-grok
- **type** — fork
- **files** — dashboard/static/omnidex-shell.css, dashboard/static/portal.html, dashboard/static/portal.css, dashboard/static/portal.js, dashboard/http_portal.py, dashboard/portal_standalone.py, dashboard/http_static.py, dashboard/server.py, dashboard/dashboard_auth.py
- **since** — 2026-12-01T15:12-05:00

## Intent

Make signed-in /portal a feature subtraction of personal OmniDex: same shell CSS and class names, without admin queues or tools.

## Hypothesis

If the portal loads a verbatim copy of the OmniDex `<style>` block and the signed-in DOM uses those class names with admin nodes omitted, then portal CSS exposes `--radius-sm: 4px` and `.mstat { border-radius: var(--radius-sm) }`, portal HTML has no Coverage/Dupes/Ready chip ids, and the portal pytest modules stay green, without changing index.html.

Belief this fork changes: the prior ops-shell copied names but set `border-radius: 0` on chips, rows, tags, and filters, so it was a separate restyle.

## Metric

- **name** — shared OmniDex radius and chip/list class markers, admin chip ids absent, portal tests
- **baseline** — portal.css sets `border-radius: 0` on `.mstat`, `.job-row`, `.tag`, and `.filters-toggle` (omni-portal-2)
- **target** — `omnidex-shell.css` equals the index.html style block; portal.css does not zero those radii; portal.html uses `ops-shell` / `mstat` / `job-row` / `SELECT A CASE` and lacks `stat-discovery`, `stat-dupes`, `stat-ready`, `timeline-pane`; pytest dashboard/test_portal_unified.py dashboard/test_portal_account_safety.py dashboard/test_security_headers.py pass; node --check portal.js passes; index.html unchanged
- **guardrail** — never submit, never CAPTCHA, never guess EEO; personal OmniDex index.html unchanged; no admin chip ids; RBAC 403 on personal APIs stays
- **repeat** — python compare of omnidex-shell.css to the index.html style block; pytest those three modules; node --check dashboard/static/portal.js; curl Pi /portal and /omnidex-shell.css

## Change

Signed-in portal loads `omnidex-shell.css`, a verbatim copy of the OmniDex `<style>` block, and uses the same ops-shell class names. Admin chips, timeline, and personal tools are not mounted. `portal.css` no longer sets `border-radius: 0` on chips, rows, tags, or filters. `index.html` was not edited.

## Evidence

Verdict: pass. Shared radius markers absent from portal.css (all `border-radius: 0`) → present in served `omnidex-shell.css` (`--radius-sm: 4px`, `--radius-md: 8px`, `--radius-lg: 12px`). Admin chip ids absent. Guardrail: held.

## Results (immutable)

2026-12-01. `omnidex-shell.css` equals the `index.html` `<style>` inner text (`css_match True`, 133661 chars). `portal.css` `border-radius: 0` count is 0 (baseline was chips, rows, tags, and filters at 0).

`node --check dashboard/static/portal.js` exit 0. Pytest `dashboard/test_portal_unified.py` `dashboard/test_portal_account_safety.py` `dashboard/test_security_headers.py`: 20 passed.

Pi backup `/home/yoges/backup-portal-subtract-201601/`. `systemctl --user restart jobhunter-prod.service` once → active. Loopback after restart: `GET /portal` 200 (9925 bytes) with `ops-shell`, `mstat`, `mission-stats`, `job-list`, `SELECT A CASE`, `omnidex-shell.css`, `portal-subtract-1`, and the four queues `open` / `in_progress` / `stuck` / `applied`. Absent: `stat-discovery`, `stat-dupes`, `stat-ready`, `timeline-pane`. `GET /omnidex-shell.css?v=portal-subtract-1` 200 (133756 bytes) contains `--radius-sm: 4px`, `--radius-md: 8px`, `--radius-lg: 12px`, `border-radius: var(--radius-sm);`, `.mstat`, `.job-row`, `.tag`. `GET /portal.css?v=portal-subtract-1` 200 has zero `border-radius: 0`. `GET /portal.js?v=portal-subtract-1` 200 contains `class="job-row`, `status-rail`, `meta-line`, `tag work-mode mode-tag`, `id-band`, and no `/api/jobs`. `GET /` 200 still has `<title>OmniDex</title>` and `--radius-sm: 4px`. `index.html` was not deployed.

## Addendum
