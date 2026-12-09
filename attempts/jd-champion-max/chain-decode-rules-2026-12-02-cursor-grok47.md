# chain-decode-rules-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — entity-decode-2026-12-02-cursor-grok47
- **type** — change
- **files** — attempts/jd-champion-max/chain_decode_rules.py, attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:55-05:00

## Intent

Keep both plain-text fixes: unescape entities, and put back dropped dash or equals lines.

## Hypothesis

If rule-line restore runs on the entity-decoded P0 output, then overall dev `mean_fidelity` moves from 0.984628 to above 0.984628, dev plain-unstructured `mean_fidelity` stays at least 0.999969, dev plain-unstructured `mean_invented` stays 0, and overall dev `gate_pass_rate` stays at least 0.951807.

Belief this fork changes (forks only): entity decode does not put back rule lines, and those lines are a separate deletion. One added variable: the rule-line copy.

## Metric

- **name** — overall dev `mean_fidelity`, with the plain-unstructured floor
- **baseline** — entity-decode dev fidelity 0.984628; plain-unstructured fidelity 0.999969; plain-unstructured invented 0; overall gate 0.951807
- **target** — overall fidelity > 0.984628, unstructured fidelity ≥ 0.999969, unstructured invented = 0, overall gate ≥ 0.951807
- **guardrail** — no new facts, frozen split, test only if dev clears, no Pi write
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/chain_decode_rules.py dev`

## Change

Decode entities, run `formatJdHtml`, then copy missing `^[-=]{3,}$` lines from the original text.

## Evidence

Verdict: pass. overall dev `mean_fidelity` 0.984628 → 0.984751. plain-unstructured dev fidelity stayed 0.999969. plain-unstructured invented stayed 0. overall dev gate stayed 0.951807. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 attempts/jd-champion-max/chain_decode_rules.py dev` then `chain_decode_rules.py test`.

Dev n=83: fidelity 0.984751, gate 0.951807 (79/83), invented 0. Plain-unstructured n=13: fidelity 0.999969, invented 0, gate 1.

Test n=83: gate 0.987952 (82/83), fidelity 0.992057, gram5 0.995020, invented 0, structure_rate 0.9853 (67/68).
Plain-unstructured n=14: gate 1.0 (14/14), fidelity 0.999921, gram5 0.999771, invented 0.
P0 plain-unstructured was gate 0.928571 (13/14), fidelity 0.964121, invented 0.2143.
The 13 letter walls: chain fidelity 0.999915, invented 0, versus P0 fidelity 0.999823, invented 0.2308.

## Addendum
