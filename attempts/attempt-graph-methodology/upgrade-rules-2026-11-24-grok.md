# upgrade-rules-2026-11-24-grok

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `AGENTS.md`, `CLAUDE.md`, `attempts/README.md`, `attempts/_TEMPLATE.md`, `attempts/_NODE_TEMPLATE.md`, `attempts/load-efficiency.md` (header only), `memory/2026-11-24.md`
- **since** — 2026-11-24T06:16-05:00

## Intent

Make the attempt graph strong enough that Cursor, Claude Code, and multitask siblings can explore in parallel and stop on evidence.

## Hypothesis

If the rules require a node-file claim, a metric named before the edit, and a fork-or-stop step, then peers can share one graph without a second workflow, and the PLAYBOOK hard rules stay intact.

Belief this fork changes: n/a — root. The previous section had six fields and no claim, metric, or stop rule.

## Metric

- **name** — required-section checklist (user deliverables plus the multi-agent add-on)
- **baseline** — this node is the baseline for the checklist. The prior section had intent, hypothesis, change, evidence, results, documents, and immutability. It had no owner, claim line, pre-declared metric, fork procedure, stop rules, or peer merge rule.
- **target** — 19/19 checks pass
- **guardrail** — never-submit, CAPTCHA, EEO, and dummy-autofill language still present; no autofill code; sibling load-efficiency node docs not rewritten
- **repeat** — `python3` checklist in Results (re-open the five files and confirm each phrase)

The checklist was the user’s deliverable list, fixed before the files were scored.

## Change

Replaced the Attempt graph section in `AGENTS.md`. Added `attempts/README.md`, `attempts/_TEMPLATE.md`, `attempts/_NODE_TEMPLATE.md`. Pointed `CLAUDE.md` peer mode at the claim rule. Added a header on `attempts/load-efficiency.md` and left every existing node block and every `## Results` section as it was. One memory line.

## Evidence

pass. Checklist 19/19 (target 19). Guardrail held: `never submit` and `Never submit` still in `AGENTS.md` / `CLAUDE.md`; `attempts/load-efficiency/baseline-2026-11-24.md` still has `## Results (immutable)` and no methodology banner. Three sibling nodes on `attempts/load-efficiency.md` were left untouched aside from the shared header note.

## Results (immutable)

Repeat: from the repo root, the 19-name checklist printed `checks 19 failed none`.

Phrases confirmed present:

- `AGENTS.md`: Checklist, “Create the node file first”, abandoned “all three are true”, “When two agents finish near-duplicates”, “Named before the change”, “When to stop”, “three** open claims”, “Branch and fork”, “Evidence bar”, “post-hoc”, “never submit”, “never solve a CAPTCHA”, “dummy/fixture”, links to README and both templates, “only copy”
- `attempts/README.md`: Loop, Several agents, Fork, Stop
- `attempts/_TEMPLATE.md`: Claims; no Frontier section
- `attempts/_NODE_TEMPLATE.md`: Metric, Hypothesis, Results (immutable)
- `CLAUDE.md`: “Attempt graph claims are the file lock”; “Never submit” still present
- `attempts/load-efficiency.md`: Methodology header; original node headings through `fetch-enrich-slim-load-2026-11-24` still present
- `attempts/load-efficiency/baseline-2026-11-24.md`: Results section unchanged; no Methodology banner

`stat` inode of `AGENTS.md` and `~/.openclaw/workspace/job-hunter/AGENTS.md` was the same (`40593992`). One file, not a second copy.

Load-efficiency headings also included three in-flight nodes (`dedup-url-cache-2026-11-24`, `wal-size-cap-2026-11-24`, `skip-url-atomic-delta-2026-11-24`) with evidence pending. This node did not edit those node docs.

Not committed. Yogesh did not ask for a commit.

## Addendum
