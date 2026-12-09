# UI polish pass

- **question** — Which concrete OmniDex and portal chrome defects (contrast, clamp, theme tokens, light-theme buttons) can be fixed without a new theme or a feature change?
- **success** — punch-list groups from 7 open to 0 open, with portal pytest and the detail-parity markers still green
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only (this pass does not fill). Portal stays Open / In progress / Applied. Do not weaken RBAC or remove Move to / other-roles.
- **status** — done

## Claims

- `2026-12-02T06:23-05:00` **open** `cursor:ui-polish` node `thorough-2026-12-02-grok` parent `none` files: `dashboard/static/portal.css`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`

## thorough-2026-12-02-grok

- **status** — closed
- **owner** — cursor:ui-polish
- **files** — `dashboard/static/portal.css`, `dashboard/static/omnidex-shell.css`, `dashboard/static/index.html`, `dashboard/static/portal.html`, `dashboard/test_portal_detail_parity.py`
- **parent** — none
- **type** — change
- **intent** — Polish shared OmniDex chrome and portal-only surfaces that fail contrast, clip list text, or ignore theme tokens.
- **hypothesis** — If empty-state and search hint colors move from `--text-mute` to `--text-dim`, list titles clamp to two lines with company ellipsis, skill rows can shrink, other-roles surfaces use theme tokens, and light/off-white restores Filters, move-to, and primary buttons, then the seven punch-list groups go from open to closed without dropping Stuck-absent, Move to, or the portal safety tests.
- **metric** — punch-list groups still open; baseline 7; target 0; guardrail portal queues and tests
- **change** — shared contrast/clamp rules plus portal theme tokens and light-theme button restore; `?v=` `polish=ui-polish-1`
- **evidence** — partial. Local groups 7 → 0. Pytest 25 passed. Prod deploy blocked on Tailscale SSH check.
- **results** — `attempts/ui-polish-pass/thorough-2026-12-02-grok.md` section Results
- **documents** — `attempts/ui-polish-pass/thorough-2026-12-02-grok.md`

- `2026-12-02T06:34-05:00` **closed** `cursor:ui-polish` node `thorough-2026-12-02-grok` evidence `partial`

## Stopped

- 2026-12-02 — stopped — next step is the Tailscale SSH check, which only Yogesh can approve; local metric is met, prod is unchanged — punch-list groups 0 locally, prod still on the previous static files

## Deploy close

- 2026-12-02T06:52-05:00 — prod now serves the polish. See addendum in the node doc. Graph status `done`.

- `2026-12-02T06:52-05:00` **closed** `cursor:grok` node `thorough-2026-12-02-grok` evidence `pass` correction: prod deploy completed after the SSH check; GET / and /portal 200 with `polish=ui-polish-1`
