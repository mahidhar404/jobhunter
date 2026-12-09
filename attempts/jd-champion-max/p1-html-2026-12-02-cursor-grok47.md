# p1-html-2026-12-02-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — p0-plain-2026-12-02-cursor-grok47
- **type** — change
- **files** — attempts/jd-champion-max/results/
- **since** — 2026-12-02T18:32-05:00

## Intent

Use the sanitized HTML sidecar when it has structure, and plain `formatJdHtml` otherwise.

## Hypothesis

If `renderStoredJdHtml` is used when the sidecar yields structural HTML, else `formatJdHtml`, then test `structure_rate` moves from 0.9853 to above 0.9853 without test `gate_pass_rate` falling below 0.9759 and without test `mean_fidelity` falling below 0.9760.

Belief this fork changes (forks only): n/a — first change off the plain-text baseline. The single variable is the HTML sidecar branch.

## Metric

- **name** — test `structure_rate`, with gate and fidelity guards
- **baseline** — P0 test structure_rate 0.9853, gate_pass_rate 0.9759, mean_fidelity 0.9860
- **target** — structure_rate > 0.9853, gate_pass_rate ≥ 0.9759, mean_fidelity ≥ 0.9760
- **guardrail** — no submit, no Pi write, test scored once, no prompt fitting
- **repeat** — `.venv/bin/python3 attempts/jd-champion-max/eval_pipeline.py p1 test`

Tie rule declared before the run: if gate, fidelity, and structure are not strictly better than P0, P0 stays ahead of P1.

## Change

`run_det.js` mode `p1`: `renderStoredJdHtml(html)` when non-empty, else `formatJdHtml(text)`.

## Evidence

Verdict: fail. test `structure_rate` 0.9853, target > 0.9853. test `gate_pass_rate` 0.9277, floor was 0.9759. Guardrail: held (fidelity 0.9834 stayed ≥ 0.9760, but the gate floor broke).

## Results (immutable)

`.venv/bin/python3 attempts/jd-champion-max/eval_pipeline.py p1 dev` then `p1 test`.

Dev n=83: gate_pass_rate 0.9398 (78/83), mean_fidelity 0.9728, mean_gram5 0.9631, mean_invented 9.63, structure_rate 1.0. Fail reasons: gram5 4, invented 4, entity 5.

Test n=83: gate_pass_rate 0.9277 (77/83), mean_fidelity 0.9834, mean_gram5 0.9685, mean_invented 3.69, structure_rate 0.9853 (68 structured), mean_length_ratio 0.9785. Fail reasons: gram5 6, entity 2, invented 1.

P0 test gate was 0.9759 and fidelity 0.9860. Sidecar HTML diverges from `jd_full.txt`, so rendering it drops source 5-grams and adds tokens that are not in the plain posting. A dev-only check that keeps HTML only when it already passes the gate held structure at 0.9857 and gate at 0.9518, the same as P0, with 0 structure gains. Merging missing HTML list items back onto P0 restored lists and raised dev structure to 1.0, but invented spans were 95, 156, 104, and 96, so the gate did not move.

## Addendum
