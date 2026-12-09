# Attempt graph — explore, then solve

One page. The enforceable rules are in [`AGENTS.md`](../AGENTS.md) under **Attempt graph**. Copy [`_TEMPLATE.md`](_TEMPLATE.md) and [`_NODE_TEMPLATE.md`](_NODE_TEMPLATE.md). History that predates this page: [`load-efficiency.md`](load-efficiency.md).

Cursor, Claude Code, and multitask siblings share this directory. The graph is the lock.

## Loop

1. Read `attempts/<task-slug>.md` from disk. Check `git status` so you see the other peer’s dirty files.
2. No file yet: copy `_TEMPLATE.md`. Fill **question**, **success**, **guardrails**.
3. Read every open claim and every `fail` / `reject`. Do not repeat one.
4. No baseline: first node is `measure`, change `none`. That node’s job is a number and a named bottleneck.
5. Write a hypothesis another agent can score: “If <one change>, then <metric> moves from <baseline> to <target> without breaking <guardrail>.”
6. Create the node file (your claim), then append an `open` claim line and a node block. List every product path under `files`.
7. Edit only those paths. One variable.
8. Append `## Results`, then a `closed` claim line with `pass`, `fail`, `partial`, or `blocked`.
9. `pass` and guards hold: graph → `done`, or fork the next bottleneck as a new node. `fail` / `partial`: fork only if one belief changed, else stop.
10. Chat gets path, node, verdict, and the number. Nothing else belongs only in chat.

## What a good node is

- The metric is on the open node **before** the edit.
- Evidence is a number or a named observation, with the command that produced it.
- `pass` means target hit and guardrails held. PLAYBOOK still wins: never submit, never CAPTCHA, never guess EEO, dummy data only for autofill.
- `reject` with change `none` is a successful exploration. Record it so the next agent skips it. See `reject-backfill-early-stop` on the load-efficiency graph.
- `partial` names what failed and the single next fork, or it says `stop`.

## Several agents

| You see | You do |
| --- | --- |
| No graph | Create it, then claim one node |
| Open claim, other owner, same files | Do not edit. Wait, or open a sibling whose `files` are disjoint |
| Open claim, other owner, hypothesis you wanted | Stop. Memory line: `saw claim <slug> <owner>` |
| Their result is a prerequisite | `parent` their slug. Start only after their latest claim line says `closed` |
| Same intent, you already both finished | Keep both Results. New node picks the winner on the **task** metric. `superseded` on the loser. Revert the loser only when those paths are unclaimed |
| Lone `open` line, no node doc, paths clean in `git status` | Append `abandoned` for that owner, then claim your own node. If a node doc exists, do not take it |

Claim line (append; never edit):

```text
- `2026-11-24T06:20-05:00` **open** `cursor:grok/1` node `measure-rss-2026-11-24-grok1` parent `none` files: `none`
- `2026-11-24T06:40-05:00` **closed** `cursor:grok/1` node `measure-rss-2026-11-24-grok1` evidence `pass`
```

Optional memory one-liner (attention, not the lock): `claim attempts/<task>.md <slug> <owner> open`.

One open node per owner per task. At most two open siblings on one parent. At most three open claims on one task. A fourth waits.

## Fork

Parent closed `partial` or `fail`. You can finish: “We were wrong that <belief>.”

- New slug, `type: fork`, `parent: <old>`.
- Same success metric unless you write why it changed.
- Do not reuse their files until they have closed, unless your list does not overlap.
- Append `forked-by: <new-slug>` on the graph. Do not edit their Results.

Two fails in a row on the same chain (parent and child) stop that branch. Write the reason under `## Stopped`.

## Stop

Stop when the success metric is met, when the next idea repeats a closed reject, when you have no falsifiable hypothesis, when a hard rule would break, or when the only files left sit on someone else’s open claim. Put that sentence on the graph. Then tell chat.
