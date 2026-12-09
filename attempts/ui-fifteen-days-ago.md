# OmniDex about 15 days ago

- **question** — Which saved OmniDex shell is the carefully designed UI from about 2026-11-14 to 2026-11-20, and can it be restored live?
- **success** — mid-November shell candidates from 0 to at least 1 safe restore, then served HTML contains that shell’s markers
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not deploy Nov 23 Windows, Nov 27 Pi, or Oct 13 git as if they were mid-November
- **status** — stopped

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

- `2026-12-01T13:52-05:00` **open** `cursor:ui-15d` node `find-restore-2026-12-01-grok` parent `none` files: `none`
- `2026-12-01T14:00-05:00` **closed** `cursor:ui-15d` node `find-restore-2026-12-01-grok` evidence `blocked`

## find-restore-2026-12-01-grok

- **status** — closed
- **owner** — cursor:ui-15d
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Count real mid-November OmniDex shells before any restore.
- **hypothesis** — If a carefully designed index.html dated 2026-11-10..2026-11-22 exists on Mac git, Pi, or Windows, then the candidate count moves from unknown to at least 1 without breaking the no-wrong-UI guardrail.
- **metric** — mid-November shell candidates, count; baseline unknown (this node); target >= 1; guardrail no deploy of rejected sources
- **change** — none
- **evidence** — blocked. candidates 0 (target >= 1)
- **results** — `attempts/ui-fifteen-days-ago/find-restore-2026-12-01-grok.md` section Results
- **documents** — `attempts/ui-fifteen-days-ago/find-restore-2026-12-01-grok.md`

## Stopped

- 2026-12-01 — stopped — no mid-November index.html after git, Pi backups, Windows branches/stashes/shadow copies; next step needs a human distinctive feature — candidates 0
