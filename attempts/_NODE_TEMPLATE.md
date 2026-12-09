# <node-slug>

Copy to `attempts/<task-slug>/<node-slug>.md` before you edit product code. This file is your claim. If the path already exists, you are not the owner: stop and read it.

- **owner** — <cursor:id|claude:id>
- **status** — open
- **parent** — <none|parent-slug>
- **type** — <measure|probe|change|reject|fork>
- **files** — <paths this node may edit, or none>
- **since** — <YYYY-MM-DDThh:mm±hh:mm>

## Intent

<Outcome, one sentence. Not a list of activities.>

## Hypothesis

If <single change>, then <metric> moves from <baseline> to <target> without breaking <guardrail>.

Belief this fork changes (forks only): <one sentence, or "n/a — root">.

## Metric

- **name** — <what you will count or observe>
- **baseline** — <number from parent or measure node, or "this node is the baseline">
- **target** — <pass line>
- **guardrail** — <what must not get worse>
- **repeat** — <command, query, or test name another agent can run>

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

<What you changed, or "none" for measure/reject. One variable.>

## Evidence

<pending until Results exist>

Verdict: <pass|fail|partial|blocked>. <metric> <baseline> → <value> (target <target>). Guardrail: <held|broken>.

`partial` only: passed: <…>. failed: <…>. next: <one fork slug or stop>.

## Results (immutable)

<Append the raw observation once: numbers, command output, test summary, HTTP status, row counts. Do not put secrets or real applicant PII here. Do not edit this section after you leave it. Further output goes in Addendum.>

## Addendum

<Empty unless a later note is required. Append a timestamped paragraph. Do not rewrite Results.>
