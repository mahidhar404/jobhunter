# restore-rules-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **files** — attempts/jd-champion-max/restore_rules.py, attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:40-05:00

## Intent

Put back the dash and equals rule lines that the markdown renderer drops, without adding any other text.

## Hypothesis

If every source line matching `^[-=]{3,}$` is copied into the P0 HTML when that exact run is missing, then dev `mean_fidelity` moves from 0.9846 to above 0.9846 and dev `gate_pass_rate` stays at least 0.9518, with dev `mean_invented` still ≤ 0.10.

Belief this fork changes (forks only): the fidelity gap is the dropped underline, not a need for a model. One variable: restore those lines only.

## Metric

- **name** — dev `mean_fidelity`
- **baseline** — P0 dev mean_fidelity 0.9846, gate_pass_rate 0.9518, mean_invented 0.10
- **target** — dev mean_fidelity > 0.9846, gate_pass_rate ≥ 0.9518, mean_invented ≤ 0.10
- **guardrail** — no invented requirements, no test score unless dev clears the target, no Pi write, no submit
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/restore_rules.py dev`

## Change

`restore_rules.py` appends each source line matching `^[-=]{3,}$` as a paragraph when that exact run is missing from P0 HTML. No other text is added.

## Evidence

Verdict: pass. dev `mean_fidelity` 0.984552 → 0.984675 (target > 0.9846). dev `gate_pass_rate` stayed 0.951807. dev `mean_invented` stayed 0.10. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 attempts/jd-champion-max/restore_rules.py dev` then, because dev cleared the target, `restore_rules.py test`.

Dev n=83: gate_pass_rate 0.951807 (79/83), mean_fidelity 0.984675, mean_gram5 0.996904, mean_invented 0.10, structure_rate 0.9857, jobs_restored 2.
P0 dev was gate 0.951807, fidelity 0.984552, gram5 0.996413, invented 0.10.

Test n=83: gate_pass_rate 0.987952 (82/83), mean_fidelity 0.992029, mean_gram5 0.994951, mean_invented 0.07, structure_rate 0.9853, jobs_restored 1.
P0 test was gate 0.975904 (81/83), fidelity 0.986005, gram5 0.982902, invented 0.07, structure_rate 0.9853.

The test gate change is one job, `hrforyou-data-engineer`: 87 characters, a single `^[-=]{3,}$` line, no letters. `renderMarkdown` drops those lines, so P0 gram5 was 0. Putting the line back makes gram5 1 and the gate passes. No new tokens.

## Addendum
