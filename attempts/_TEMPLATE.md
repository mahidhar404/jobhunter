# <task title>

Copy this file to `attempts/<task-slug>.md` before the first product edit. Replace every `<placeholder>`. Delete this line.

- **question** — <one sentence>
- **success** — <metric> from <baseline or "unknown — first node measures"> to <target>
- **guardrails** — <what must stay true>. Always include PLAYBOOK rules the task could touch: never submit, never CAPTCHA, never guess EEO, dummy autofill only.
- **status** — exploring

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `<YYYY-MM-DDThh:mm±hh:mm>` **open** `<cursor:id|claude:id>` node `<node-slug>` parent `<none|slug>` files: `<path or none>`

## <node-slug>

- **status** — open
- **owner** — <cursor:id|claude:id>
- **files** — `<path>` | none
- **parent** — none
- **type** — measure | probe | change | reject | fork
- **intent** — <outcome, one sentence>
- **hypothesis** — If <change>, then <metric> moves from <baseline> to <target> without breaking <guardrail>.
- **metric** — <name>, <unit>; baseline <value>; target <value>; guardrail <name>
- **change** — pending
- **evidence** — pending
- **results** — `attempts/<task-slug>/<node-slug>.md` section Results
- **documents** — `attempts/<task-slug>/<node-slug>.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- <YYYY-MM-DD> — <status> — <which stop rule fired> — <metric now>
