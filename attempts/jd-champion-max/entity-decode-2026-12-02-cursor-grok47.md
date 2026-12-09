# entity-decode-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **files** — attempts/jd-champion-max/entity_decode.py, attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:48-05:00

## Intent

Stop plain-text walls from losing characters when the posting already contains HTML entities such as `&nbsp;`.

## Hypothesis

If plain text is HTML-unescaped (at most three passes) before `formatJdHtml`, then dev plain-unstructured `mean_fidelity` moves from 0.9994846 to above 0.9994846 and dev plain-unstructured `mean_invented` moves from 0.6154 to below 0.6154, with dev plain-unstructured `gate_pass_rate` staying 1.0 and overall dev `gate_pass_rate` staying at least 0.951807.

Belief this fork changes (forks only): the residual gap on walls is a double-encoded entity, not a missing model. One variable: unescape the plain text before the existing formatter.

## Metric

- **name** — dev plain-unstructured `mean_fidelity`
- **baseline** — 0.9994846; mean_invented 0.6154; gate 1.0; n=13. Overall dev gate 0.951807
- **target** — fidelity > 0.9994846, mean_invented < 0.6154, unstructured gate = 1.0, overall gate ≥ 0.951807
- **guardrail** — no invented requirements, frozen split not reshuffled, no test score unless dev clears, no Pi write
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/entity_decode.py dev`

Plain-unstructured means no HTML sidecar and no heading line or bullet line in the plain text. The frozen test already has 14 such jobs, so no extra slice was added.

## Change

`entity_decode.py` HTML-unescapes the plain text up to three times, runs `formatJdHtml` on that string, and scores against the original stored text.

## Evidence

Verdict: pass. dev plain-unstructured `mean_fidelity` 0.9994846 → 0.9999692 (target > 0.9994846). `mean_invented` 0.6154 → 0.0. unstructured gate stayed 1.0. overall dev gate stayed 0.951807. Guardrail: held.

## Results (immutable)

`.venv/bin/python3 attempts/jd-champion-max/entity_decode.py dev` then `entity_decode.py test`.

Dev plain-unstructured n=13: fidelity 0.9999692, gram5 0.9999385, invented 0.0, gate 1.0. Two jobs were decoded. Overall dev: fidelity 0.984628, gate 0.951807, invented 0.0 (P0 overall invented was 0.10).

Test overall n=83: gate 0.975904 (81/83), fidelity 0.9860 rounded in the summary file, invented 0.0, structure_rate 0.9853. Plain-unstructured n=14: gate 0.9286 (13/14), fidelity 0.9642, invented 0.0. The remaining miss is the rule-line posting, which this node does not touch. P0 plain-unstructured fidelity was 0.964121. This node is above that, and below rule-restore on that subset because the rule line is still dropped.

## Addendum
