# thorough-2026-12-02-grok

- **owner** — cursor:ui-polish
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.css, dashboard/static/omnidex-shell.css, dashboard/static/index.html, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-02T06:23-05:00

## Intent

Polish shared OmniDex chrome and portal-only surfaces that fail contrast, clip list text, or ignore theme tokens.

## Hypothesis

If empty-state and search hint colors move from `--text-mute` to `--text-dim`, list titles clamp to two lines with company ellipsis, skill rows can shrink, other-roles surfaces use theme tokens, and light/off-white restores Filters, move-to, and primary buttons, then the seven punch-list groups go from open to closed without dropping Stuck-absent, Move to, or the portal safety tests.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — punch-list groups still open (empty contrast, search hint, list clamp, skills wrap, other-roles tokens, light button restore, settings/status spacing)
- **baseline** — 7 open (this node is the baseline; live `/portal` classic, 1767×994)
- **target** — 0 of those 7 groups still using the pre-change colors or missing the clamp/token rules
- **guardrail** — no Stuck queue on portal, Move to / other-roles markers stay, never submit, no real autofill PII
- **repeat** — `rg` for the old selectors; `node --check` on changed JS if any; pytest `dashboard/test_portal_unified.py` `dashboard/test_portal_account_safety.py` `dashboard/test_security_headers.py` `dashboard/test_portal_detail_parity.py`

## Change

Shared chrome (`omnidex-shell.css` and the same rules in `index.html`): empty state, search placeholder, search icon, and filter labels use `--text-dim`; list company ellipsis; title clamp at 2 lines; skill chips can shrink. Portal: other-roles surfaces use theme tokens; settings sections separated; light/off-white restores Filters, move-to, and primary buttons; profile hit target 32px under 900px. Cache query `polish=ui-polish-1`. Detail-parity assertion now expects `var(--blue, #3b9eff)`.

## Evidence

partial. Punch-list groups 7 → 0 in the working tree. Pytest 25 passed (`test_portal_unified.py`, `test_portal_account_safety.py`, `test_security_headers.py`, `test_portal_detail_parity.py`). No JS changed, so `node --check` was not run. Guardrail: held in source (portal HTML still has no Stuck queue; Move to / other-roles markers unchanged). Prod deploy did not run.

`partial` only: passed: local polish and tests. failed: Pi backup, rsync, and `jobhunter-prod` restart. next: stop until Tailscale SSH check is approved, then deploy the four static files.

## Results (immutable)

2026-12-02T06:32-05:00 — Live `/portal` classic at 1767×994 before the edit: `.dossier-empty` color `rgb(82, 88, 96)` (`--text-mute`); other-roles title `rgb(59, 158, 255)` and even-row background `rgb(7, 7, 7)`; list titles wrapped to three lines in the 300px column. After the edit, `rg` shows `-webkit-line-clamp: 2` in both shells, `.dossier-empty` `var(--text-dim)`, and portal title `var(--blue, #3b9eff)`. Pytest: 25 passed in 4.47s.

SSH `yoges@100.126.51.72` printed `Tailscale SSH requires an additional check` and did not reach a shell. No backup directory was created, no files were rsynced, and `jobhunter-prod` was not restarted. The check URL required a Tailscale login the session did not have.

## Addendum

2026-12-02T06:52-05:00 — Prod deploy after the Tailscale SSH check was approved. Backup `/home/yoges/backup-ui-polish-065013/dashboard/static/` holds the previous `portal.css`, `portal.html`, `omnidex-shell.css`, and `index.html`. Those four files were rsynced to `/home/yoges/job-hunter-staging/dashboard/static/`. `sudo systemctl restart` needed a password and was not used. `systemctl --user restart jobhunter-prod.service` ran once. Unit `active`, `NRestarts=0`. `GET http://127.0.0.1:8788/` → 200, one `polish=ui-polish-1`. `GET http://127.0.0.1:8788/portal` → 200, two `polish=ui-polish-1`. Verdict for the prod gap: pass. No Tailscale setting was changed.
