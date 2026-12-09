# Attempt graph methodology

- **question** — How should job-hunter agents record exploration so several peers can search at once and stop on a metric?
- **success** — required-section checklist from 0 (no claim / metric / stop rules) to 19/19
- **guardrails** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; do not rewrite immutable Results; do not take another agent’s open node
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-11-24T06:16-05:00` **open** `cursor:grok-4.7` node `upgrade-rules-2026-11-24-grok` parent `none` files: `AGENTS.md`, `CLAUDE.md`, `attempts/README.md`, `attempts/_TEMPLATE.md`, `attempts/_NODE_TEMPLATE.md`, `attempts/load-efficiency.md`, `memory/2026-11-24.md`
- `2026-11-24T06:30-05:00` **closed** `cursor:grok-4.7` node `upgrade-rules-2026-11-24-grok` evidence `pass`

## upgrade-rules-2026-11-24-grok

- **status** — closed
- **owner** — cursor:grok-4.7
- **files** — `AGENTS.md`, `CLAUDE.md`, `attempts/README.md`, `attempts/_TEMPLATE.md`, `attempts/_NODE_TEMPLATE.md`, `attempts/load-efficiency.md`, `memory/2026-11-24.md`
- **parent** — none
- **type** — change
- **intent** — One graph peers can claim, branch, and close on a pre-declared metric.
- **hypothesis** — If a new node file plus an append-only claim line is the lock, and each node names its metric before the edit, then Cursor, Claude Code, and multitask siblings can explore without a second system.
- **metric** — checklist count; baseline 0 of these rules; target 19/19; guardrail hard rules and old Results untouched
- **change** — `AGENTS.md` Attempt graph section, templates, `attempts/README.md`, `CLAUDE.md` pointer, load-efficiency header, memory line
- **evidence** — pass. 19/19 checks. Hard-rule lines still present. Sibling in-flight load-efficiency node docs not rewritten.
- **results** — `attempts/attempt-graph-methodology/upgrade-rules-2026-11-24-grok.md` section Results
- **documents** — `attempts/attempt-graph-methodology/upgrade-rules-2026-11-24-grok.md`

## Stopped

- 2026-11-24 — done — success metric met and guardrails held — checklist 19/19
