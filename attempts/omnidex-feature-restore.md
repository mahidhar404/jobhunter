# OmniDex feature restore

- **question** — Which original OmniDex controls, including highlighting, are missing or broken after this session’s theme, portal, and security work?
- **success** — in-scope original controls missing from 0 (this measure) to 0
- **guardrails** — never submit, never CAPTCHA, never guess EEO; no autofill, fastfill, PartyRock, or LinkedIn-resolve edits; do not weaken auth, CSP, or caching
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T12:55-05:00` **open** `cursor:feature-restore` node `restore-features-2026-12-01-grok` parent `none` files: `none`
- `2026-12-01T13:02-05:00` **closed** `cursor:feature-restore` node `restore-features-2026-12-01-grok` evidence `pass`

## restore-features-2026-12-01-grok

- **status** — closed
- **owner** — cursor:feature-restore
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count and restore original OmniDex controls that this session removed.
- **hypothesis** — If this session removed an in-scope original control, the missing-control count versus commit 51f2148 and the Pi pre-session backup is greater than 0.
- **metric** — in-scope controls missing, count; baseline this node; target 0; guardrail auth and CSP unchanged
- **change** — none
- **evidence** — pass, missing 0
- **results** — `attempts/omnidex-feature-restore/restore-features-2026-12-01-grok.md` section Results
- **documents** — `attempts/omnidex-feature-restore/restore-features-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — done — success metric met (0 in-scope controls missing) and guardrails hold — missing 0
